#!/usr/bin/env python3
"""Extract PDF text first, then targeted local OCR; optionally authorized MinerU."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from visual_inventory import inventory, content_images

VERSION = 30
BUNDLED_TESSDATA = Path(__file__).resolve().parent.parent / "assets" / "tessdata"
BASE = "https://mineru.net/api/v1/agent"
LIMIT = 10_000_000
MAX_CHUNK = 10


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def parse_pages(spec: str | None, count: int) -> list[int]:
    if not spec:
        return list(range(1, count + 1))
    selected = set()
    for bit in spec.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", bit.strip())
        if not m:
            raise ValueError(f"Invalid page selection: {bit}")
        a = int(m[1])
        b = int(m[2] or a)
        if not 1 <= a <= b <= count:
            raise ValueError(f"Page range outside 1-{count}: {bit}")
        selected.update(range(a, b + 1))
    return sorted(selected)


def clean(s: str) -> str:
    return s.replace("\x00", "").replace("\r\n", "\n").strip()


def meaningful(s: str) -> int:
    return sum(c.isalnum() for c in s)


def tesseract_languages(data_dir: Path | None = None) -> set[str]:
    if not shutil.which("tesseract"):
        try:
            import tesserocr
            return set(tesserocr.get_languages(str(data_dir or BUNDLED_TESSDATA))[1])
        except (ImportError, RuntimeError, OSError):
            return set()
    try:
        cmd = ["tesseract"] + (["--tessdata-dir", str(data_dir)] if data_dir else []) + ["--list-langs"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=True)
        return {line.strip() for line in r.stdout.splitlines() if re.fullmatch(r"[\w/-]+", line.strip())}
    except (OSError, subprocess.SubprocessError):
        return set()


CJK = {"jpn", "chi_sim", "chi_tra"}


def ink_runs(projection, max_gap):
    """Join neighboring strokes and return half-open spans in preview pixels."""
    spans = []
    for index, active in enumerate(projection):
        if not active:
            continue
        if spans and index-spans[-1][1] <= max_gap:
            spans[-1][1] = index+1
        else:
            spans.append([index, index+1])
    return spans


def aligned_rows(ink):
    """Distinguish widely spaced horizontal rows from vertical glyphs."""
    w, h = ink.size
    rows = ink_runs(ink.getprojection()[1], max(1, h//250))
    if len(rows) < 3:
        return False
    heights = sorted(b-a for a,b in rows)
    typical = heights[len(heights)//2]
    gaps = [b[0]-a[1] for a,b in zip(rows,rows[1:])]
    if sum(g >= typical*.8 for g in gaps) < len(gaps)*.75:
        return False
    aligned = 0
    for a,b in rows:
        band = ink.crop((0,a,w,b))
        cells = ink_runs(band.getprojection()[0], max(typical, w//40))
        if len(cells) >= 2:
            aligned += 1
    return aligned >= len(rows)*.8


def layout(image, cjk):
    from PIL import ImageOps
    preview = image.convert("L")
    preview.thumbnail((1000, 1200))
    ink = ImageOps.invert(preview).point(lambda x: 255 if x > 70 else 0)
    w, h = ink.size
    width, height = image.size
    projection = ink.getprojection()[0]
    # Vertical CJK lines have long, narrow ink bands with substantial overlap.
    if cjk:
        bands = ink_runs(projection, max(1, w//250))
        bounds = [ink.crop((a, 0, b, h)).getbbox() for a, b in bands if b-a >= w*.009]
        if (2 <= len(bounds) <= 30 and
                all(b[3]-b[1] > max(h*.16, 4*(b[2]-b[0])) for b in bounds) and
                min(b[3] for b in bounds)-max(b[1] for b in bounds) > h*.12):
            if aligned_rows(ink):
                return "horizontal_rows", []
            return "vertical", []
    # A centered page number may bridge an otherwise empty column gutter.
    lines = ink_runs(ink.getprojection()[1], max(1, h//250))
    body_end, footer_split = h, height
    if len(lines) >= 5:
        start, end = lines[-1]
        footer = ink.crop((0, start, w, end)).getbbox()
        if (footer and start >= h*.86 and end-start < h*.045
                and start-lines[-2][1] >= h*.035 and footer[2]-footer[0] < w*.14
                and abs(footer[0]+footer[2]-w) < w*.16):
            body_end = start
            footer_split = round((lines[-2][1]+start)*height/(2*h))
    # A single short heading may span the gutters.
    body_start, heading_split = 0, 0
    if len(lines) >= 4:
        top, bottom = lines[0]
        following = lines[1][0]
        if bottom < h*.22 and following-bottom >= h*.025 and bottom-top < h*.08:
            heading = ink.crop((0, top, w, bottom))
            head = heading.getbbox()
            head_runs = ink_runs(heading.getprojection()[0], round(w*.027))
            if head and head[2]-head[0] > w*.5 and len(head_runs) == 1:
                body_start = following
                heading_split = round((bottom+following)*height/(2*h))
    spans = column_spans(ink.crop((0, body_start, w, body_end)), w, h)
    if not spans:
        return "page", []
    if heading_split and not all(head[0] < a[1] and head[2] > b[0]
                                 for a,b in zip(spans, spans[1:])):
        return "page", []
    cuts = column_cuts(spans, width, w)
    boxes = [(a, heading_split, b, footer_split) for a,b in zip(cuts, cuts[1:])]
    mode = "columns"
    if heading_split:
        boxes.insert(0, (0, 0, width, heading_split))
        mode = "heading_columns"
    if footer_split < height:
        boxes.append((0, footer_split, width, height))
        mode = "heading_footer_columns" if heading_split else "footer_columns"
    if len(spans) == 2 and spans[1][1]-spans[1][0] < w*.12:
        if heading_split or footer_split < height:
            return "page", []
        mode = "possible_measurements"
    return mode, boxes


def column_cuts(spans, width, w):
    return [0] + [round((a[1]+b[0])*width/(2*w)) for a,b in zip(spans, spans[1:])] + [width]


def column_spans(ink, w, h):
    projection = ink.getprojection()[0]
    spans = ink_runs(projection, round(w*.027))
    # A detached right-aligned value can create a gap wider than the gutter.
    # Group repeated text/value pairs before measuring column boundaries.
    if 4 <= len(spans) <= 10 and len(spans) % 2 == 0:
        pairs = list(zip(spans[::2], spans[1::2]))
        if all(a[1]-a[0] >= w*.12 and b[1]-b[0] < w*.12 for a, b in pairs):
            spans = [(a[0], b[1]) for a, b in pairs]
    if not 2 <= len(spans) <= 5:
        return []
    for a, b in spans:
        bounds = ink.crop((a, 0, b, ink.height)).getbbox()
        narrow_values = (len(spans) == 2 and a == spans[1][0] and b-a >= w*.04
                         and spans[0][1]-spans[0][0] >= w*.12)
        if (b-a < w*.12 and not narrow_values) or bounds[3]-bounds[1] < h*.12:
            return []
    # A punctuation gap repeated at the same position can resemble a gutter.
    # Require more than one typical line height of clear space between columns.
    rows = ink_runs(ink.getprojection()[1], max(1, h//250))
    heights = sorted(b-a for a,b in rows)
    if heights and min(b[0]-a[1] for a,b in zip(spans, spans[1:])) < heights[len(heights)//2]:
        return []
    return spans


def vertical_languages(lang, data_dir):
    names = [name+"_vert" for name in lang.split("+") if name in CJK]
    if not names:
        return lang, data_dir
    if data_dir and all((data_dir / (name+".traineddata")).is_file() for name in names):
        return "+".join(names), data_dir
    if data_dir is None or data_dir == BUNDLED_TESSDATA:
        return "+".join(names), BUNDLED_TESSDATA
    return lang, data_dir


def recognize(image, lang, psm, data_dir):
    if not shutil.which("tesseract"):
        import tesserocr
        with tesserocr.PyTessBaseAPI(path=str(data_dir or BUNDLED_TESSDATA),
                                     lang=lang, psm=psm) as api:
            api.SetImage(image)
            return clean(api.GetUTF8Text()), api.AllWordConfidences()
    with tempfile.TemporaryDirectory(prefix="pdf-ocr-") as d:
        img = Path(d) / "page.png"
        image.save(img)
        cmd = ["tesseract", str(img), str(Path(d) / "result")]
        if data_dir:
            cmd.extend(["--tessdata-dir", str(data_dir)])
        cmd.extend(["-l", lang, "--psm", str(psm), "txt", "tsv"])
        # Use a file prefix for both outputs, preserving Tesseract's line breaks.
        subprocess.run(cmd, capture_output=True, timeout=180, check=True)
        text = (Path(d) / "result.txt").read_text(encoding="utf-8")
        rows = (Path(d) / "result.tsv").read_text(encoding="utf-8").splitlines()
        scores = [float(row.split("\t")[10]) for row in rows if row.startswith("5\t")]
        return clean(text), scores


def numeric_context(text):
    """Keep numeric runs and adjacent Latin units intact across OCR passes."""
    import unicodedata
    normalized = unicodedata.normalize("NFKC", text)
    values = re.findall(r"[-+−]?\d+(?:[.,:/-]\d+)*[ \t]*(?:[a-zA-Z%°]+|[年月日度元米秒分時个個公斤千克]+)?", normalized)
    return [re.sub(r"[ \t]+", "", value) for value in values]


def refine_vertical(image, text, lang, data_dir):
    """Re-read evenly spaced upright glyphs without rotating individual characters."""
    from PIL import Image, ImageOps
    lines = text.splitlines()
    ink = ImageOps.invert(image.convert("L")).point(lambda x: 255 if x > 70 else 0)
    bands = ink_runs(ink.getprojection()[0], max(1, image.width//200))
    if len(bands) != len(lines) or not 2 <= len(lines) <= 12:
        return text, []
    changes = []
    for index, (a, b) in enumerate(reversed(bands)):
        original = "".join(lines[index].split())
        if not re.fullmatch(r"[\u3400-\u9fff]{4,40}", original):
            continue
        band = ink.crop((a, 0, b, image.height))
        rows = ink_runs(band.getprojection()[1], max(1, image.width//250))
        if len(rows) != len(original):
            continue
        size = round((b-a)*1.2)
        if not 20 <= size <= 240 or any(z-y > size for y,z in rows):
            continue
        line = Image.new("RGB", (size*(len(rows)+1), size*2), "white")
        for i,(y,z) in enumerate(rows):
            line.paste(image.crop((a,y,b,z)), (size*i+size//2, (size*2-z+y)//2))
        alternative, scores = recognize(line.resize((line.width//2, line.height//2)),
                                        lang.removesuffix("_vert"), 7, data_dir)
        alternative = "".join(alternative.split())
        if (not scores or len(alternative) != len(original)
                or not re.fullmatch(r"[\u3400-\u9fff]+", alternative)):
            continue
        diff = [i for i, (x,y) in enumerate(zip(original, alternative)) if x != y]
        if len(diff) <= 1:
            probe, second = recognize(line.resize((line.width*3//5, line.height*3//5)),
                                      lang.removesuffix('_vert'), 7, data_dir)
            probe = ''.join(probe.split())
            if probe == original:
                continue
            if probe != alternative:
                if not second or sum(second)/len(second) < 90 or len(probe) != len(original):
                    continue
                check, third = recognize(line.resize((line.width*2//5, line.height*2//5)),
                                         lang.removesuffix('_vert'), 7, data_dir)
                if not third or sum(third)/len(third) < 90 or ''.join(check.split()) != probe:
                    continue
                alternative = probe
                diff = [i for i, (x,y) in enumerate(zip(original, alternative)) if x != y]
                if len(diff) != 1 or not re.fullmatch(r'[一-鿿]+', alternative):
                    continue
            elif sum(scores)/len(scores) < 85:
                continue
        if 1 < len(diff) <= 3:
            probe, second = recognize(line.resize((line.width*3//4, line.height*3//4)),
                                      lang.removesuffix("_vert"), 7, data_dir)
            if not second or sum(second)/len(second) < 80 or "".join(probe.split()) != alternative:
                continue
        if 1 <= len(diff) <= 3:
            changes.append({"line": index+1, "initial": original, "retry": alternative})
            lines[index] = alternative
    return "\n".join(lines) if changes else text, changes


def refine_labels(image, text, lang, data_dir):
    """Check punctuation at a wide gap between a CJK label and its measurement."""
    from PIL import ImageOps
    lines = text.splitlines()
    pattern = re.compile(r'^([\u3400-\u9fff]{4,})[ \t]*[。“”«»][ \t]*(\d+(?:\.\d+)?[ \t]*(?:%|[A-Za-z]+))$')
    matches = [(i, pattern.fullmatch(line)) for i,line in enumerate(lines)]
    matches = [(i,m) for i,m in matches if m]
    labels = [re.match(r"^([\u3400-\u9fff]{4,})[ \t]*\d", line) for line in lines]
    variants = {m[1] for m in labels if m}
    if len(variants) == 2:
        x, y = variants
        if len(x) == len(y) and sum(a != b for a,b in zip(x,y)) == 1:
            matches.extend((i, m) for i,m in enumerate(labels) if m)
    if not matches or len(matches) > 12:
        return text, []
    ink = ImageOps.invert(image.convert("L")).point(lambda x: 255 if x > 70 else 0)
    rows = ink_runs(ink.getprojection()[1], max(1, image.width//125))
    if len(rows) != len(lines):
        return text, []
    changes = []
    for i, match in matches:
        a,b = rows[i]
        band = ink.crop((0,a,image.width,b))
        runs = ink_runs(band.getprojection()[0], max(1, image.width//125))
        if len(runs) < 2:
            continue
        left,right = max(zip(runs,runs[1:]),key=lambda pair:pair[1][0]-pair[0][1])
        if right[0]-left[1] < (b-a)*1.5:
            continue
        pad = (b-a)//3
        label, scores = recognize(image.crop((0,max(0,a-pad),left[1]+pad,min(image.height,b+pad))),
                                  lang.split("+")[0], 7, data_dir)
        if match.re is not pattern:
            crop = image.crop((0,max(0,a-pad),left[1]+pad,min(image.height,b+pad)))
            readings = []
            for scale in (.6, .75):
                resized = crop.resize((int(crop.width*scale),int(crop.height*scale)))
                check, confidence = recognize(resized, lang.split("+")[0], 7, data_dir)
                if confidence and sum(confidence)/len(confidence) >= 85:
                    readings.append("".join(check.split()))
            if len(readings) == 2 and readings[0] == readings[1] and readings[0] in variants and readings[0] != match[1]:
                changes.append({"row": i+1, "initial": lines[i]})
                lines[i] = readings[0] + lines[i][len(match[1]):]
            continue
        if scores and sum(scores)/len(scores) >= 85 and "".join(label.split()) == match[1]:
            changes.append({"row": i+1, "initial": lines[i]})
            lines[i] = match[1] + " " + match[2]
    return "\n".join(lines) if changes else text, changes


def confirm_measurement(image, text, candidate, data_dir):
    """Check a single changed measurement against its isolated source row."""
    from PIL import ImageOps
    first = text.splitlines()
    second = candidate.splitlines()
    if len(first) != len(second) or not 1 <= len(first) <= 100:
        return None
    changed = [i for i, (a, b) in enumerate(zip(first, second))
               if numeric_context(a) != numeric_context(b)]
    if len(changed) != 1:
        return None
    index = changed[0]
    original, alternate = first[index], second[index]
    values = numeric_context(alternate)
    if len(values) != 1 or len(numeric_context(original)) != 1:
        return None
    if not re.fullmatch(r"\d+(?:\.\d+)?(?:%|[A-Za-z]+)", values[0]):
        return None
    suffix = re.compile(r"\d+(?:\.\d+)?[ \t]*(?:%|[A-Za-z]+)$")
    old, new = suffix.search(original), suffix.search(alternate)
    if not old or not new or original[:old.start()].strip() != alternate[:new.start()].strip():
        return None
    ink = ImageOps.invert(image.convert("L")).point(lambda x: 255 if x > 70 else 0)
    rows = ink_runs(ink.getprojection()[1], max(1, image.width//125))
    if len(rows) != len(first):
        return None
    top, bottom = rows[index]
    band = ink.crop((0, top, image.width, bottom))
    runs = ink_runs(band.getprojection()[0], max(1, image.width//125))
    if len(runs) < 2:
        return None
    left, right = max(zip(runs, runs[1:]), key=lambda pair: pair[1][0]-pair[0][1])
    if right[0]-left[1] < (bottom-top)*1.5:
        return None
    pad = (bottom-top)//3
    bounds = (left[1], max(0, top-pad), image.width, min(image.height, bottom+pad))
    check, scores = recognize(image.crop(bounds), "eng", 7, data_dir)
    if not scores or min(scores) < 80 or re.sub(r"\s+", "", check) != values[0]:
        return None
    first[index] = original[:old.start()] + new.group()
    return "\n".join(first), {"row": index+1, "value": values[0], "confidence": min(scores)}


def retry_ocr(image, text, scores, lang, psm, data_dir, scale):
    """Keep usable first-pass text if an optional retry fails or changes values."""
    from PIL import Image
    metadata = {"scale": scale, "selected": False}
    try:
        resized = image.resize((max(1, int(image.width*scale)), max(1, int(image.height*scale))),
                               Image.Resampling.BICUBIC)
        candidate, other = recognize(resized, lang, psm, data_dir)
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        metadata["error"] = type(exc).__name__
        return text, scores, metadata
    first = sum(scores)/len(scores)
    second = sum(other)/len(other) if other else 0
    metadata.update(initial_confidence=round(first, 1), retry_confidence=round(second, 1),
                    disagreement="".join(candidate.split()) != "".join(text.split()),
                    numeric_conflict=numeric_context(candidate) != numeric_context(text))
    if metadata["numeric_conflict"]:
        metadata["values"] = {"initial": numeric_context(text), "retry": numeric_context(candidate)}
        if psm == 6 and second >= first + 2:
            try:
                confirmed = confirm_measurement(image, text, candidate, data_dir)
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
                metadata["error"] = type(exc).__name__
                return text, scores, metadata
            if confirmed:
                corrected, metadata["confirmed_measurement"] = confirmed
                return corrected, scores, metadata
    if (second >= first + 2 and meaningful(candidate) >= meaningful(text)
            and not metadata["numeric_conflict"]):
        metadata["selected"] = True
        return candidate, other, metadata
    return text, scores, metadata


def paired_measurements(image, boxes, parts):
    """Only join two columns when isolated values align with their labels."""
    from PIL import ImageOps
    left, right = [part.splitlines() for part in parts]
    if len(left) != len(right) or len(left) < 3:
        return False
    if not all(re.fullmatch(r"[-+−]?\d+(?:[.,]\d+)?\s*(?:[%°℃]|[a-zA-Z]{1,5})", value.strip())
               for value in right):
        return False
    if not all(meaningful(label) >= 3 and not re.search(r"\d", label) for label in left):
        return False
    spans = []
    for box in boxes:
        ink = ImageOps.invert(image.crop(box).convert("L")).point(lambda x: 255 if x > 70 else 0)
        spans.append(ink_runs(ink.getprojection()[1], max(1, image.width//125)))
    if any(len(rows) != len(left) for rows in spans):
        return False
    return all(min(b,d) > max(a,c) for (a,b),(c,d) in zip(*spans))


def check_column_values(image, text, data_dir):
    """Independently verify aligned measurements after deskewing."""
    from PIL import ImageOps
    lines = text.splitlines()
    if not 3 <= len(lines) <= 50:
        return text, []
    suffix = re.compile(r"[-+−]?\d+(?:\.\d+)?\s*(?:[A-Za-z]{1,5}|%)$")
    matches = [suffix.search(line) for line in lines]
    if not all(matches):
        return text, []
    ink = ImageOps.invert(image.convert("L")).point(lambda n: 255 if n > 70 else 0)
    runs = ink_runs(ink.getprojection()[0], max(1, image.width//125))
    if len(runs) < 2:
        return text, []
    left, right = max(zip(runs, runs[1:]), key=lambda pair: pair[1][0]-pair[0][1])
    if right[0]-left[1] < image.width*.05:
        return text, []
    crop = image.crop((left[1], 0, image.width, image.height))
    other, scores = recognize(crop, "eng", 6, data_dir)
    values = other.splitlines()
    if len(values) != len(lines) or not scores or sum(scores)/len(scores) < 75:
        return text, []
    rows = ink_runs(ink.getprojection()[1], max(1, image.width//125))
    if len(rows) != len(lines):
        return text, []
    changes = []
    for i, (old, value) in enumerate(zip(matches, values)):
        if not suffix.fullmatch(value) or numeric_context(old.group()) == numeric_context(value):
            continue
        top, bottom = rows[i]
        pad = (bottom-top)//2
        isolated = crop.crop((0, max(0,top-pad), crop.width, min(crop.height,bottom+pad)))
        confirmed, confidence = recognize(isolated, "eng", 7, data_dir)
        change = {"line": i+1, "initial": old.group(), "retry": value, "confirmed": False}
        if (confidence and min(confidence) >= 80 and numeric_context(confirmed) == numeric_context(value)
                and re.sub(r"[0-9.\s]", "", value) == re.sub(r"[0-9.\s]", "", old.group())):
            lines[i] = lines[i][:old.start()] + value
            change["confirmed"] = True
        changes.append(change)
    return "\n".join(lines) if changes else text, changes


def deskew_text(image, cjk):
    """Recover skewed text only when rotation strongly aligns text rows."""
    from PIL import Image
    preview = image.convert("L")
    preview.thumbnail((480, 480))
    ink = preview.point(lambda v: 1 if v < 170 else 0)
    def alignment(angle):
        rotated = ink.rotate(angle, expand=True)
        data = rotated.tobytes()
        w = rotated.width
        return sum(sum(data[i:i+w])**2 for i in range(0, len(data), w))
    baseline = alignment(0)
    if not baseline:
        return None
    angle = max((i / 2 for i in range(-10, 11)), key=alignment)
    if abs(angle) < 1 or alignment(angle) < baseline * 1.35:
        return None
    rotated = image.rotate(angle, expand=True, fillcolor="white", resample=Image.Resampling.BICUBIC)
    mode, boxes = layout(rotated, cjk)
    if not boxes:
        if not grid_cells(rotated, margins=[]):
            return None
        mode = "grid"
    return rotated, mode, boxes, angle


def grid_cells(image, *, margins=None, merged=None):
    """Recognize a closed rectangular grid with continuous row and column lines."""
    from PIL import ImageOps
    ink = ImageOps.invert(image.convert("L")).point(lambda n: 1 if n > 90 else 0)
    w, h = ink.size
    data = ink.tobytes()
    horizontal = [sum(data[i:i+w]) >= w*.55 for i in range(0, len(data), w)]
    vertical = [sum(data[i::w]) >= h*.4 for i in range(w)]
    xs, ys = ink_runs(vertical, 2), ink_runs(horizontal, 2)
    # A divider may only appear across a subset of the table.
    if len(xs) >= 2 and len(ys) >= 2:
        left, right = xs[0][0], xs[-1][1]
        top, bottom = ys[0][0], ys[-1][1]
        inner = ink.crop((left, top, right, bottom))
        data_inner = inner.tobytes()
        cols = [sum(data_inner[i::inner.width]) >= inner.height*.45 for i in range(inner.width)]
        rows = [sum(data_inner[i:i+inner.width]) >= inner.width*.45
                for i in range(0,len(data_inner),inner.width)]
        xs = [(a+left,b+left) for a,b in ink_runs(cols,2)]
        ys = [(a+top,b+top) for a,b in ink_runs(rows,2)]
    if not (3 <= len(xs) <= 9 and 3 <= len(ys) <= 21):
        return []
    if (len(xs)-1)*(len(ys)-1) > 60 or any(b-a > 15 for a,b in xs+ys):
        return []
    for x,y in ((sum(a)//2,sum(b)//2) for a in xs for b in ys):
        if not ink.crop((x-3,y-3,x+4,y+4)).getbbox():
            return []
    for bands in (xs,ys):
        if any(b[0]-a[1] < 40 for a,b in zip(bands,bands[1:])):
            return []
    # Do not replace prose outside the grid with table-only output.
    bounds = (xs[0][0], ys[0][0], xs[-1][1], ys[-1][1])
    outside = ink.copy()
    outside.paste(0, (bounds[0]-4, bounds[1]-4, bounds[2]+4, bounds[3]+4))
    if outside.getbbox():
        if margins is None:
            return []
        # Keep any text above and below a grid. Side notes need full-page review.
        if outside.crop((0, bounds[1]-4, w, bounds[3]+4)).getbbox():
            return []
        for box in [(0,0,w,bounds[1]-4), (0,bounds[3]+4,w,h)]:
            if box[3] > box[1] and outside.crop(box).getbbox():
                margins.append(box)
    cells = [[(a[1]+2,c[1]+2,b[0]-2,d[0]-2) for a,b in zip(xs,xs[1:])]
             for c,d in zip(ys,ys[1:])]
    if merged is not None:
        merge_grid_cells(ink, cells, xs, ys, merged)
    return cells


def merge_grid_cells(ink, cells, xs, ys, merged):
    """Combine adjacent cells only when the dividing stroke is absent."""
    def missing(box):
        return not ink.crop(box).getbbox()

    for i, row in enumerate(cells):
        start = 0
        for j in range(1, len(row)+1):
            if j < len(row) and missing((xs[j][0]-1, row[j][1], xs[j][1]+1, row[j][3])):
                continue
            if j-start > 1:
                a,b,_,d = row[start]
                row[start] = (a,b,row[j-1][2],d)
                for k in range(start+1,j):
                    row[k] = None
                merged.append({"row":i+1, "column":start+1, "colspan":j-start})
            start = j
    for j in range(len(cells[0])):
        start = 0
        for i in range(1, len(cells)+1):
            if i < len(cells) and cells[i][j] and cells[i-1][j]:
                a,_,c,_ = cells[i][j]
                if c == cells[i-1][j][2] and missing((a,ys[i][0]-1,c,ys[i][1]+1)):
                    continue
            if i-start > 1:
                a,b,c,_ = cells[start][j]
                cells[start][j] = (a,b,c,cells[i-1][j][3])
                for k in range(start+1,i):
                    cells[k][j] = None
                merged.append({"row":start+1, "column":j+1, "rowspan":i-start})
            start = i


def read_grid(image, lang, data_dir, *, deskewed=False):
    margins, merged = [], []
    cells = grid_cells(image, margins=margins, merged=merged)
    if not cells:
        return None
    from PIL import ImageOps
    lines, scores, changes = [], [], []
    for row in cells:
        values = []
        for box in row:
            if box is None:
                values.append("")
                continue
            crop = image.crop(box)
            if crop.convert("L").getextrema()[0] >= 180:
                values.append("")
                continue
            ink = ImageOps.invert(crop.convert("L")).point(lambda n: 255 if n > 90 else 0)
            if deskewed and ink.getbbox():
                crop = ImageOps.expand(crop.crop(ink.getbbox()), border=16, fill="white")
                ink = ImageOps.invert(crop.convert("L")).point(lambda n: 255 if n > 90 else 0)
            runs = ink_runs(ink.getprojection()[1], max(1,crop.height//35))
            multiline = len(runs) > 1
            if multiline:
                segments, confidence = [], []
                for top,bottom in runs:
                    tight = ink.crop((0,top,crop.width,bottom)).getbbox()
                    part = ImageOps.expand(crop.crop((tight[0], top, tight[2], bottom)), border=15, fill="white")
                    result, scores_line = recognize(part, lang, 7, data_dir)
                    if not result or not scores_line:
                        return None
                    if "eng" in lang.split("+") and not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", result):
                        alt, alt_scores = recognize(part, "eng", 7, data_dir)
                        if alt_scores and min(alt_scores) >= 80 and numeric_context(alt) == numeric_context(result):
                            result, scores_line = alt, alt_scores
                    elif lang.startswith("chi_sim"):
                        alt, alt_scores = recognize(part.resize((part.width//2, part.height//2)), lang, 7, data_dir)
                        if (alt_scores and min(alt_scores) >= 75 and min(alt_scores) > min(scores_line)
                                and meaningful(alt) == meaningful(result) and numeric_context(alt) == numeric_context(result)):
                            result, scores_line = alt, alt_scores
                    segments.append(result)
                    confidence.extend(scores_line)
                text = " ".join(segments)
            else:
                text, confidence = recognize(crop, lang, 7, data_dir)
            if not text or not confidence:
                return None
            if "eng" in lang.split("+") and re.fullmatch(r"[-+−]?\d+(?:[.,]\d+)?\s*[a-zA-Z%]+", text):
                sample = crop.resize((crop.width//2,crop.height//2)) if deskewed else crop
                alternate, second = recognize(sample, "eng", 7, data_dir)
                if second and min(second) >= 70 and numeric_context(text.lower()) == numeric_context(alternate.lower()):
                    text, confidence = alternate, second
            elif (not multiline and lang.startswith("chi_sim")
                  and (re.search(r"[\u3400-\u9fff]", text) or min(confidence) < 65)):
                sample = image.crop(box) if deskewed else crop
                alternate, second = recognize(sample.resize((sample.width//2,sample.height//2)), 'chi_sim', 7, data_dir)
                if (second and min(second) >= 85 and (deskewed or sum(second)/len(second) >= sum(confidence)/len(confidence)+3)
                        and numeric_context(text) == numeric_context(alternate)
                        and (meaningful(text) == meaningful(alternate)
                             or (min(confidence) < 65 and re.fullmatch(r"[㐀-鿿]{2,}\d+", alternate)))):
                    text, confidence = alternate, second
            scores.extend(confidence)
            values.append(text)
        lines.append(values)
    if "eng" in lang.split("+"):
        for col, values in enumerate(zip(*lines)):
            units = [re.fullmatch(r"[-+−]?\d+(?:[.,]\d+)?\s*([a-zA-Z%]+)", value) for value in values]
            expected = [m[1] for m in units if m]
            from collections import Counter
            if not expected:
                continue
            unit, count = Counter(expected).most_common(1)[0]
            if count < 3 or count*3 < len(expected)*2:
                continue
            for i, match in enumerate(units):
                if not values[i] or (match and match[1] == unit):
                    continue
                crop = image.crop(cells[i][col])
                if deskewed:
                    bounds = ImageOps.invert(crop.convert("L")).point(lambda n: 255 if n > 90 else 0).getbbox()
                    if bounds:
                        crop = ImageOps.expand(crop.crop(bounds), border=16, fill="white")
                    crop = crop.resize((crop.width//2, crop.height//2))
                alternate, confidence = recognize(crop, "eng", 7, data_dir)
                if not confidence or min(confidence) < 75:
                    tight = ImageOps.invert(crop.convert("L")).point(lambda n: 255 if n > 80 else 0).getbbox()
                    if not tight:
                        continue
                    small = ImageOps.expand(crop.crop(tight), border=16, fill="white")
                    check, confidence = recognize(small.resize((small.width//2,small.height//2)), "eng", 7, data_dir)
                    if numeric_context(check) != numeric_context(alternate):
                        continue
                if deskewed and match and match[1].lower() == unit.lower() and alternate.lower().endswith(unit.lower()):
                    raw = image.crop(cells[i][col])
                    alternate, confidence = recognize(raw, "eng", 7, data_dir)
                    if not confidence or min(confidence) < 75:
                        alternate, confidence = recognize(raw.resize((raw.width//2,raw.height//2)), "eng", 7, data_dir)
                if match and numeric_context(values[i][:-len(match[1])] + unit) != numeric_context(alternate):
                    continue
                if (confidence and min(confidence) >= 75 and re.fullmatch(
                        r"[-+−]?\d+(?:[.,]\d+)?\s*" + re.escape(unit), alternate)):
                    changes.append({"row":i+1, "column":col+1, "initial":values[i], "retry":alternate})
                    lines[i][col] = alternate
    lines = [" | ".join(row) for row in lines]
    for box in margins:
        text, confidence = recognize(image.crop(box), lang, 6, data_dir)
        if not text or not confidence:
            return None
        scores.extend(confidence)
        if box[1] == 0:
            lines.insert(0, text)
        else:
            lines.append(text)
    if not scores or sum(scores)/len(scores) < 60:
        return None
    return "\n".join(lines), {"layout":"grid", "languages":lang, "psm":7,
            "mean_word_confidence":round(sum(scores)/len(scores),1), "columns":len(cells[0]),
            "rows":len(cells), "merged_cells":merged, "margin_blocks":len(margins), "low_confidence_words":sum(s < 50 for s in scores),
            "review_required":True, "refinements":changes,
            "split_digits":any(re.search(r"\d[ \t]+\d", line) for line in lines)}, False


def row_cells(image):
    """Require the same separated fields on every row before splitting a borderless table."""
    from PIL import ImageOps
    ink = ImageOps.invert(image.convert("L")).point(lambda n: 255 if n > 70 else 0)
    w, h = ink.size
    rows = ink_runs(ink.getprojection()[1], max(1, h//250))
    if not 3 <= len(rows) <= 20:
        return []
    columns = ink_runs(ink.getprojection()[0], max(w//40, max(b-a for a,b in rows)))
    if not 2 <= len(columns) <= 8 or len(rows)*len(columns) > 60:
        return []
    cells = []
    for y,z in rows:
        line = []
        for x,u in columns:
            if not ink.crop((x,y,u,z)).getbbox():
                return []
            pad = min(15, (z-y)//3)
            line.append((max(0,x-pad),max(0,y-pad),min(w,u+pad),min(h,z+pad)))
        cells.append(line)
    return cells


def check_row_units(image, text, data_dir):
    """Verify inconsistent units against the individual cells, retaining the page reading."""
    lines = text.splitlines()
    if not 3 <= len(lines) <= 20:
        return text, []
    pattern = re.compile(r"[-+−]?\d+(?:[.,]\d+)?\s*([A-Za-z]{1,5}|%)$")
    matches = [pattern.search(line) for line in lines]
    if not all(matches) or len({m[1] for m in matches}) == 1:
        return text, []
    cells = row_cells(image)
    if len(cells) != len(lines):
        return text, []
    from collections import Counter
    unit, count = Counter(m[1] for m in matches).most_common(1)[0]
    if count < 3 or count*3 < len(lines)*2:
        return text, []
    changes = []
    for index, match in enumerate(matches):
        if match[1] == unit:
            continue
        crop = image.crop(cells[index][-1])
        result, scores = recognize(crop, "eng", 7, data_dir)
        if not scores or min(scores) < 75:
            smaller = crop.resize((crop.width//2, crop.height//2))
            retry, second = recognize(smaller, "eng", 7, data_dir)
            if numeric_context(retry) == numeric_context(result):
                result, scores = retry, second
        change = {"line":index+1, "initial":match.group(), "retry":result, "confirmed":False}
        if (scores and min(scores) >= 75 and pattern.fullmatch(result)
                and result.endswith(unit) and numeric_context(result) == numeric_context(match.group()[:-len(match[1])]+unit)):
            lines[index] = lines[index][:match.start(1)] + unit
            change["confirmed"] = True
        changes.append(change)
    return "\n".join(lines), changes


def ocr_page(page, lang, dpi, psm, data_dir, auto):
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    image.info["dpi"] = (dpi, dpi)
    cjk = bool(set(lang.split("+")) & CJK)
    mode, boxes = layout(image, cjk) if auto else ("manual", [])
    angle = None
    if mode == "page" and psm == 6 and image.width * image.height <= 20_000_000:
        try:
            grid = read_grid(image, lang, data_dir)
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
            grid = None
        if grid:
            return grid
        adjusted = deskew_text(image, cjk)
        if adjusted:
            image, mode, boxes, angle = adjusted
            if mode == "grid":
                try:
                    grid = read_grid(image, lang, data_dir, deskewed=True)
                except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
                    grid = None
                if grid:
                    grid[1]["deskew"] = angle
                    return grid
                mode = "page"
    if mode == "vertical" or psm == 5:
        psm = 5
        lang, data_dir = vertical_languages(lang, data_dir)
    if boxes and psm == 3:
        psm = 6
    parts, scores = [], []
    column_retries = []
    refinements = []
    for index, box in enumerate(boxes or [None]):
        single_line = (mode.startswith("heading_") and index == 0 or
                       "footer" in mode and index == len(boxes)-1)
        region_psm = 7 if single_line else psm
        crop = image.crop(box) if box else image
        text, confidence = recognize(crop, lang, region_psm, data_dir)
        if (boxes and region_psm == 6 and ({"chi_sim", "chi_tra"} & set(lang.split("+")))
                and confidence and sum(confidence)/len(confidence) < 90
                and crop.width * crop.height <= 30_000_000):
            text, confidence, attempt = retry_ocr(crop, text, confidence, lang, region_psm, data_dir, .75)
            column_retries.append({"region": index+1, **attempt})
        if boxes and region_psm == 6 and lang.split("+")[0] in {"chi_sim", "chi_tra"}:
            try:
                text, changes = refine_labels(crop, text, lang, data_dir)
                refinements.extend({"region": index+1, **item} for item in changes)
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
                refinements.append({"region": index+1, "error": type(exc).__name__})
        if angle is not None and region_psm == 6 and "eng" in lang.split("+"):
            try:
                text, changes = check_column_values(crop, text, data_dir)
                refinements.extend({"region": index+1, **item} for item in changes)
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
                refinements.append({"region": index+1, "error": type(exc).__name__})
        if mode == "horizontal_rows" and "eng" in lang.split("+") and image.width*image.height <= 20_000_000:
            try:
                text, refinements = check_row_units(image, text, data_dir)
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
                refinements = [{"error": type(exc).__name__}]
        parts.append(text)
        scores.extend(confidence)
    retry = None
    if psm == 5 and lang in {"chi_sim_vert", "chi_tra_vert"} and scores:
        first = sum(scores)/len(scores)
        if first < 80:
            scale = .75 if lang == "chi_sim_vert" else 1.25
            if image.width * image.height * scale**2 <= 30_000_000:
                parts[0], scores, retry = retry_ocr(image, parts[0], scores, lang, psm, data_dir, scale)
    if mode == "vertical" and lang in {"chi_sim_vert", "chi_tra_vert"}:
        try:
            parts[0], refinements = refine_vertical(image, parts[0], lang, data_dir)
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
            refinements = [{"error": type(exc).__name__}]
    has_footer = "footer" in mode
    has_heading = mode.startswith("heading_")
    body = parts[int(has_heading):len(parts)-int(has_footer)]
    column_count = len(body)
    paired = len(body) == 2 and paired_measurements(image, boxes[int(has_heading):][:2], body)
    if mode == "possible_measurements" and not paired:
        text, scores = recognize(image, lang, psm, data_dir)
        parts, boxes, mode, column_count = [text], [], "page", 1
        column_retries, refinements = [], []
    if paired:
        left, right = [part.splitlines() for part in body]
        parts[int(has_heading):len(parts)-int(has_footer)] = [
            "\n".join(a + "  " + b for a,b in zip(left, right))]
        column_count = 1
        mode = "measurement_rows"
    mean = round(sum(scores)/len(scores), 1) if scores else None
    info = {"layout": mode, "languages": lang, "psm": psm, "mean_word_confidence": mean, "columns": column_count,
            "low_confidence_words": sum(score < 50 for score in scores)}
    if angle is not None:
        info["deskew"] = angle
    if refinements:
        info["refinements"] = refinements
    if column_retries:
        info["column_retries"] = column_retries
    if retry:
        info["retry"] = retry
    info["split_digits"] = any(re.search(r"\d[ \t]+\d|\d[ \t]+[.,][ \t]*\d|\d[.,][ \t]+\d", part) for part in parts)
    if mode == "vertical":
        preview = image.convert("L")
        preview.thumbnail((1000, 1200))
        ink = preview.point(lambda x: 255 if x < 185 else 0)
        bands = ink_runs(ink.getprojection()[0], max(1, ink.width//250))
        expected = sum(b-a >= ink.width*.009 for a,b in bands)
        observed = sum(bool(line.strip()) for line in parts[0].splitlines())
        if observed != expected:
            info["vertical_line_mismatch"] = {"visible": expected, "recognized": observed}
    info["review_required"] = bool(boxes or info["split_digits"]
                                   or info["low_confidence_words"] or psm == 5 or angle is not None or mode == "horizontal_rows")
    weak = any(meaningful(part) < 4 for part in (parts[:-1] if has_footer else parts))
    return "\n\n".join(parts), info, weak or not parts[-1].strip()


def request(url: str, method: str = "GET", data: bytes | None = None, headers: dict | None = None) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("MinerU returned a non-HTTPS URL")
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=45) as resp:
        if not resp.geturl().startswith("https://"):
            raise ValueError("MinerU redirected to a non-HTTPS URL")
        return resp.read()


def api(path: str, data: dict | None = None) -> dict:
    body = None if data is None else json.dumps(data).encode()
    raw = request(BASE + path, "GET" if data is None else "POST", body,
                  {"Content-Type": "application/json"} if data is not None else None)
    result = json.loads(raw)
    if result.get("code") != 0:
        raise RuntimeError(f"MinerU API error {result.get('code')}: {result.get('msg', 'unknown')}")
    return result["data"]


def cloud_parse(pdf: bytes, language: str, timeout: int) -> str:
    result = api("/parse/file", {"file_name": "selected-pages.pdf", "language": language,
          "is_ocr": True, "enable_table": True, "enable_formula": True})
    task_id = result["task_id"]
    if not re.fullmatch(r"[\w-]+", task_id):
        raise ValueError("Invalid MinerU task ID")
    request(result["file_url"], "PUT", pdf)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        status = api("/parse/" + task_id)
        if status["state"] == "done":
            md = clean(request(status["markdown_url"]).decode("utf-8"))
            if not md:
                raise RuntimeError("MinerU returned empty Markdown")
            return md
        if status["state"] == "failed":
            raise RuntimeError(f"MinerU parsing failed: {status.get('err_msg', 'unknown')}")
        time.sleep(3)
    raise TimeoutError("MinerU parsing timed out")


def subset_pdf(doc, nums: list[int]) -> bytes:
    import fitz
    with fitz.open() as out:
        for n in nums:
            out.insert_pdf(doc, from_page=n-1, to_page=n-1)
        return out.tobytes(garbage=4, deflate=True)


def groups(nums: list[int]):
    current = []
    for n in nums:
        if current and (n != current[-1] + 1 or len(current) == MAX_CHUNK):
            yield current
            current = []
        current.append(n)
    if current:
        yield current


def cloud_chunks(doc, nums):
    blob = subset_pdf(doc, nums)
    if len(blob) <= LIMIT:
        yield nums, blob
    elif len(nums) > 1:
        mid = len(nums) // 2
        yield from cloud_chunks(doc, nums[:mid])
        yield from cloud_chunks(doc, nums[mid:])
    else:
        yield nums, None


def page_label(nums: list[int]) -> str:
    return str(nums[0]) if len(nums) == 1 else f"{nums[0]}–{nums[-1]}"


def write_atomic(path: Path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(value)
        tmp = Path(f.name)
    tmp.replace(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--pages", help="1-based page selection, e.g. 1-3,6")
    p.add_argument("--ocr-lang", default="eng", help="Tesseract languages, e.g. jpn+eng")
    p.add_argument("--tessdata-dir", type=Path, help="Optional custom directory of trusted Tesseract language data")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--vertical", action="store_true", help="Right-to-left vertical CJK text, PSM 5")
    p.add_argument("--psm", type=int, help="Tesseract page segmentation mode; default 6 for Japanese/Chinese, otherwise 3")
    p.add_argument("--min-chars", type=int, default=30, help="Minimum native characters for weak mixed-layer warning")
    p.add_argument("--force-ocr", action="store_true")
    p.add_argument("--no-ocr", action="store_true")
    p.add_argument("--allow-mineru", action="store_true", help="Explicitly authorized cloud upload for unresolved pages")
    p.add_argument("--mineru-language", default="japan")
    p.add_argument("--mineru-timeout", type=int, default=300)
    p.add_argument("--refresh", action="store_true")
    a = p.parse_args()
    try:
        result = process_pdf(**vars(a))
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))


def side_panels(page, blocks):
    """Keep text inside a filled figure separate from adjacent tabular rows."""
    import fitz
    if page.rotation or len(blocks) < 8:
        return None
    panels = []
    try:
        paths = page.get_drawings()
    except (ValueError, RuntimeError):
        return None
    for path in paths:
        rect, fill = path["rect"], path.get("fill")
        if (not fill or min(fill) > .92 or rect.width < page.rect.width*.18
                or rect.height < 45 or rect.get_area() > page.rect.get_area()*.4):
            continue
        inner = [b for b in blocks if rect.contains(fitz.Rect(b[:4]))]
        neighbors = [b for b in blocks if b[2] < rect.x0 and rect.y0 <= b[1] < rect.y1]
        if len(inner) >= 2 and len(neighbors) >= 3 and all(
                len(b[4].strip().splitlines()) >= 2 for b in neighbors[:3]):
            panels.append((rect, inner))
    if not panels:
        return None
    if any(a.intersects(b) for i,(a,_) in enumerate(panels) for b,_ in panels[i+1:]):
        return None
    sections = []
    for block in blocks:
        if any(block in inner for _,inner in panels):
            continue
        text = block[4].strip()
        if any(block[2] < rect.x0 and rect.y0 <= block[1] <= rect.y1+45 for rect,_ in panels):
            text = " | ".join(text.splitlines())
        sections.append((block[1], block[0], text))
    for rect, inner in panels:
        text = "\n".join(b[4].strip() for b in sorted(inner, key=lambda b:(b[1],b[0])))
        # End a table at the last aligned row rather than at a fixed page offset.
        rows = [b for b in blocks if b[2] < rect.x0 and rect.y0 <= b[1] <= rect.y1+45
                and len(b[4].strip().splitlines()) >= 2]
        sections.append((max(b[1] for b in rows), rect.x0, "[Figure labels]\n"+text))
    return "\n".join(t for _,_,t in sorted(sections))


def native_reading_order(page):
    """Use block order for dense prose columns, preserving spanning headers and footers."""
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    panels = side_panels(page, blocks)
    if panels:
        return panels, False
    midpoint = page.rect.width / 2
    left = [b for b in blocks if b[2] <= midpoint+2]
    right = [b for b in blocks if b[0] >= midpoint-2 and b not in left]
    def prose(items):
        return [b for b in items if b[2]-b[0] > page.rect.width*.26 and meaningful(b[4]) >= 12]
    a, b = prose(left), prose(right)
    if min(len(a),len(b)) < 8 or page.rotation:
        return clean(page.get_text("text", sort=True)), False
    top = max(min(x[1] for x in a),min(x[1] for x in b))
    bottom = min(max(x[3] for x in a),max(x[3] for x in b))
    if bottom-top < page.rect.height*.35:
        return clean(page.get_text("text", sort=True)), False
    start = min(min(x[1] for x in a),min(x[1] for x in b))
    spanning = [x for x in blocks if x not in left and x not in right and x[3] <= top]
    if spanning:
        start = max(start, max(x[3] for x in spanning))
    end = max(max(x[3] for x in a),max(x[3] for x in b))
    # A short final line belongs to its column, even if too short to qualify as prose.
    for block in sorted(left + right, key=lambda x: x[1]):
        if end-1 <= block[1] <= end+15 and block[3] < page.rect.height*.9:
            end = max(end, block[3])
    head = [x for x in blocks if x[3] <= start+1]
    tail = [x for x in blocks if x[1] >= end-1]
    body = [x for x in blocks if x not in head and x not in tail]
    if any(x not in left and x not in right for x in body):
        return clean(page.get_text("text", sort=True)), False
    groups = [head, [x for x in body if x in left], [x for x in body if x in right], tail]
    text = "\n\n".join("\n".join(x[4].strip() for x in sorted(group,key=lambda x:(x[1],x[0])))
                          for group in groups if group)
    if re.search(r"[㐀-鿿]", text):
        # Native CJK typesetting can insert spaces inside decimal percentages.
        text = re.sub(r"(?<=\d)\.[ 	]+(?=\d+[ 	]*[%％])", ".", text)
    return text, True


def strip_reading(crop, data_dir, identifiers):
    """Use the text layer to resolve ambiguous glyphs in screenshot identifiers."""
    from PIL import ImageOps
    readings = []
    for scale in (2, 3, 4):
        scaled = ImageOps.expand(crop.resize((crop.width*scale, crop.height*scale)),
                                 border=10, fill="white")
        value, scores = recognize(scaled, "eng", 7, data_dir)
        match = re.fullmatch(r"([A-Z][A-Za-z0-9]{1,5})\s*\|\s*(.+)", value)
        if not match or not scores:
            continue
        code = match[1][0] + match[1][1:].translate(str.maketrans({"O":"0", "i":"1", "I":"1"}))
        if code not in identifiers:
            continue
        confidence = round(sum(scores)/len(scores), 1)
        readings.append((code, match[2], confidence, scores[-1]))
        if scale == 2 and confidence >= 85 and meaningful(match[2]) >= 3:
            return code + " | " + match[2], confidence
    for code, description, confidence, _ in readings:
        agrees = [score for key, label, score, last in readings if key == code and label == description and last >= 80]
        consistent = [last for key, label, _, last in readings if key == code and label == description]
        if (len(agrees) >= 2 and max(agrees) >= 80 or
                len(consistent) == 3 and min(consistent) >= 70 and max(consistent) >= 85) and meaningful(description) >= 3:
            return code + " | " + description, max(score for key, label, score, _ in readings if key == code and label == description)
    for code, _, confidence, _ in readings:
        agrees = [score for key, _, score, _ in readings if key == code]
        if len(agrees) >= 2 and max(agrees) >= 70:
            return code + " [description unverified]", max(agrees)
    return None


def screenshot_labels(image, data_dir, identifiers):
    """Find aligned light strips on a dark background and verify individual labels."""
    if not identifiers or image.width < 400 or image.height < 150:
        return []
    gray = image.convert("L")
    if sum(gray.histogram()[:100]) < image.width*image.height*.45:
        return []
    mask = gray.point(lambda x: 255 if x >= 205 else 0)
    # A stable row gutter separates a typical list of labels from the illustration.
    sample = mask.crop((0,0,image.width//4,image.height))
    rows = ink_runs(sample.getprojection()[1], 1)
    if not 4 <= len(rows) <= 40:
        return []
    labels = []
    for a,b in rows:
        if not 12 <= b-a <= 70:
            continue
        band = sample.crop((0,a,sample.width,b))
        bounds = band.getbbox()
        if not bounds or bounds[2]-bounds[0] < (b-a)*4:
            continue
        left, right = bounds[0], bounds[2]
        crop = image.crop((left+int((b-a)*3.8),a+2,right-2,b-2))
        if crop.width < 20:
            continue
        try:
            result = strip_reading(crop, data_dir, identifiers)
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
            continue
        if result:
            value, confidence = result
            labels.append({"text":value,"confidence":confidence,"bbox":[left,a,right,b]})
    return labels


def unique_image_lines(page, rect, text):
    """Remove only exact repeats already present within this image's bounds."""
    from collections import Counter
    import unicodedata
    def key(line):
        return "".join(unicodedata.normalize("NFKC", line).split())
    existing = Counter(key(line) for line in page.get_text("text", clip=rect).splitlines() if line.strip())
    kept = []
    removed = 0
    for line in text.splitlines():
        value = key(line)
        if value and existing[value]:
            existing[value] -= 1
            removed += 1
        else:
            kept.append(line)
    return "\n".join(kept).strip(), removed


def image_supplement(page, lang, dpi, data_dir, identifiers):
    import fitz
    from PIL import Image
    parts, scores, regions = [], [], []
    for item in content_images(page):
        rect = fitz.Rect(item["bbox"]) & page.rect
        if rect.is_empty:
            continue
        pix = page.get_pixmap(clip=rect, dpi=dpi, alpha=False)
        image = Image.frombytes("RGB", (pix.width,pix.height),pix.samples)
        text, words = recognize(image, lang, 11, data_dir)
        confidence = round(sum(words)/len(words), 1) if words else None
        grid = None
        if image.width*image.height <= 20_000_000 and (confidence is None or confidence < 70):
            try:
                grid = read_grid(image, lang, data_dir)
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
                grid = None
            if grid:
                text, details, _ = grid
                confidence = details["mean_word_confidence"]
        accepted = bool(confidence is not None and confidence >= 70 and meaningful(text) >= 4)
        regions.append({"bbox":list(rect),"words":len(words),"confidence":confidence,
                        "accepted":accepted})
        if grid:
            regions[-1]["grid"] = details
        if accepted:
            text, removed = unique_image_lines(page, rect, text)
            if removed:
                regions[-1]["duplicate_lines"] = removed
            if text:
                parts.append(text)
        elif "eng" in lang.split("+"):
            labels = screenshot_labels(image, data_dir, identifiers)
            if labels:
                regions[-1]["labels"] = labels
                parts.extend(item["text"] for item in labels)
        scores.extend(words)
    return "\n\n".join(parts), {"layout":"image_regions","regions":regions,
           "mean_word_confidence":round(sum(scores)/len(scores),1) if scores else None,
           "review_required":True,"split_digits":any(re.search(r"\d[ \t]+\d",x) for x in parts)}


def process_pdf(pdf: Path, out: Path, *, pages=None, ocr_lang="eng", tessdata_dir=None,
                dpi=300, vertical=False, psm=None, min_chars=30, force_ocr=False,
                no_ocr=False, allow_mineru=False, mineru_language="japan",
                mineru_timeout=300, refresh=False):
    """Run the shared engine and return a summary. Cloud fallback is opt-in."""
    import fitz
    a = argparse.Namespace(**locals())
    a.pdf, a.out = Path(pdf), Path(out)
    if a.pdf.resolve() == a.out.resolve() or a.out.suffix.lower() != ".md":
        raise ValueError("Output must be a separate .md file")
    if not 100 <= dpi <= 600 or min_chars < 1 or (no_ocr and force_ocr) or (vertical and psm is not None):
        raise ValueError("Invalid OCR settings")
    source_hash = digest(a.pdf)
    manifest_path = a.out.with_suffix(a.out.suffix + ".json")
    required = set(a.ocr_lang.split("+"))
    psm = 5 if a.vertical else a.psm if a.psm is not None else (6 if required & {"jpn", "chi_sim", "chi_tra"} else 3)
    data_dir = a.tessdata_dir
    data_source = "custom" if data_dir else "system"
    available = tesseract_languages(data_dir) if not a.no_ocr else set()
    # Prefer the consistently available bundled data when any requested pack is missing.
    if not a.no_ocr and not data_dir and not required.issubset(available) and BUNDLED_TESSDATA.is_dir():
        bundled = tesseract_languages(BUNDLED_TESSDATA)
        if required.issubset(bundled):
            data_dir, data_source, available = BUNDLED_TESSDATA, "bundled", bundled
    if not a.no_ocr and not shutil.which("tesseract") and not data_dir:
        data_dir, data_source = BUNDLED_TESSDATA, "bundled"
    missing = sorted(required - available)
    with fitz.open(str(a.pdf)) as doc:
        if not doc.is_pdf:
            raise ValueError("Input is not a PDF")
        if doc.needs_pass:
            raise ValueError("Password-protected PDF: obtain authorized unlocked copy")
        selected = parse_pages(a.pages, len(doc))
        visual = inventory(doc, selected, a.out.with_suffix(".visual"), source_hash, a.refresh)
        visual_pages = {item["page"]: item for item in
                        json.loads(Path(visual["inventory"]).read_text(encoding="utf-8"))["pages"]}
        settings = {"version": VERSION, "auto_layout": a.psm is None and not a.vertical,
                    "engine": shutil.which("tesseract") or "tesserocr",
                    "data_dir": str(data_dir.resolve()) if data_dir else None, "pages": selected, "ocr_lang": a.ocr_lang,
                    "dpi": a.dpi, "psm": psm, "min_chars": a.min_chars, "force_ocr": a.force_ocr,
                    "no_ocr": a.no_ocr, "missing_languages": missing, "tessdata_source": data_source, "allow_mineru": a.allow_mineru,
                    "mineru_language": a.mineru_language}
        if not a.refresh and a.out.is_file() and manifest_path.is_file():
            try:
                cached = json.loads(manifest_path.read_text(encoding="utf-8"))
                if (cached["source_sha256"] == source_hash and cached["settings"] == settings
                        and not cached["unresolved_pages"] and cached["markdown_sha256"] == digest(a.out)):
                    return {"cache_hit": True, "markdown": str(a.out), "manifest": str(manifest_path),
                                      "methods": cached["methods"], "unresolved_pages": [], "visual": visual}
            except (OSError, ValueError, KeyError):
                pass
        records = {}
        identifiers = set()
        if not a.no_ocr and not a.force_ocr and "eng" in required:
            for number in selected:
                identifiers.update(re.findall(r"\b[A-Z]\d{2,5}\b", doc[number-1].get_text()))
        for n in selected:
            page = doc[n-1]
            native, columns = native_reading_order(page)
            count = meaningful(native)
            features = visual_pages[n]
            mixed = count > 0 and bool(features["image_count"] or "image_detection_failed" in features["reasons"])

            needs = a.force_ocr or count == 0 or mixed
            if not needs:
                records[n] = {"method": "text", "text": native, "note": ""}
                continue
            note = ""
            info = None
            if a.no_ocr:
                note = "OCR disabled"
            elif missing:
                note = "Local OCR language packs unavailable: " + ", ".join(missing)
            else:
                try:
                    background = (mixed and features["image_count"] and
                                  features["image_count"] < len(page.get_image_info()))
                    if (mixed and (count >= a.min_chars or background) and not a.force_ocr and a.psm is None
                            and not a.vertical and not page.rotation and features["image_count"]
                            and (features["image_coverage_approx"] < .5 or background)):
                        supplement, info = image_supplement(page, a.ocr_lang, a.dpi, data_dir, identifiers)
                        info["native_columns"] = columns
                        if count < a.min_chars:
                            info["weak_native_layer"] = True
                        content = native
                        if supplement:
                            content += "\n\n[Image OCR; verify against original]\n" + supplement
                        records[n] = {"method":"ocr","text":content,"ocr":info,
                                      "note":"Native text with image-only OCR. Check visual inventory."}
                        if any(not r["accepted"] for r in info["regions"]):
                            records[n]["note"] += " Some image text unverified; inspect original."
                        continue
                    ocr, info, weak = ocr_page(page, a.ocr_lang, a.dpi, psm, data_dir, a.psm is None and not a.vertical)
                    if weak or info["mean_word_confidence"] is None or info["mean_word_confidence"] < 50:
                        note = "Insufficient or low-confidence OCR; inspect original."
                    else:
                        content = ocr
                        if mixed and count < a.min_chars:
                            info["weak_native_layer"] = True
                        if mixed:
                            native_compact = "".join(native.split())
                            ocr_compact = "".join(ocr.split())
                            if native_compact == ocr_compact:
                                content = native
                                info["duplicate_text"] = True
                            elif native_compact not in ocr_compact:
                                content = native + "\n\n[Full-page OCR; possible overlap]\n" + ocr
                        records[n] = {"method": "ocr", "text": content, "ocr": info,
                                      "note": "OCR; verify important details against original."}
                        if any(item.get("confirmed") is False for item in info.get("refinements", [])):
                            records[n]["note"] += " Numeric disagreement; verify values and units against original."
                        if info.get("vertical_line_mismatch"):
                            records[n]["note"] += " Vertical line count mismatch; inspect this page."
                        attempts = [info.get("retry", {}), *info.get("column_retries", [])]
                        if any(item.get("confirmed_measurement") for item in attempts):
                            records[n]["note"] += " Measurement checked by isolated OCR; verify against original."
                        if any(item.get("numeric_conflict") and not item.get("confirmed_measurement")
                               for item in attempts):
                            records[n]["note"] += " Numeric disagreement; verify values and units against original."
                        if any(item.get("error") for item in attempts):
                            records[n]["note"] += " OCR retry failed; initial result retained."
                        if any(item.get("disagreement") for item in attempts):
                            records[n]["note"] += " OCR passes disagree; inspect this page."
                        continue
                except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
                    note = "Local OCR failed: " + type(exc).__name__
            records[n] = {"method": "unresolved", "text": native, "note": note, "ocr": info}
            if info and ocr:
                records[n]["text"] += "\n\n[Unverified OCR]\n" + ocr
        unresolved = [n for n in selected if records[n]["method"] == "unresolved"]
        if a.allow_mineru and unresolved:
            # Only unresolved selected pages are included in the uploaded derivative.
            for group in groups(unresolved):
                for nums, blob in cloud_chunks(doc, group):
                    try:
                        if blob is None:
                            raise ValueError("Single page exceeds 10 MB")
                        md = cloud_parse(blob, a.mineru_language, a.mineru_timeout)
                        for n in nums:
                            records[n]["method"] = "mineru"
                            records[n]["note"] = "Cloud OCR; verify important details. Page boundaries within this chunk are not asserted."
                            records[n]["cloud_pages"] = nums
                        records[nums[0]]["cloud_text"] = md
                    except Exception as exc:
                        # Don't print signed URLs, upload responses or extracted content.
                        for n in nums:
                            records[n]["note"] += "; MinerU unavailable/failed (" + type(exc).__name__ + ")"
                        # Avoid repeatedly hitting unavailable or rate-limited network.
                        break
                else:
                    continue
                break
        parts = ["# PDF extracted content", f"Source: {a.pdf.name}", f"SHA-256: {source_hash}",
                 "Page numbers are original PDF page numbers (1-based). OCR and extracted layout may be imperfect."]
        offsets = {}
        for n in selected:
            r = records[n]
            start = len(parts)
            if r["method"] == "mineru":
                if "cloud_text" in r:
                    parts.extend([f"## PDF pages {page_label(r['cloud_pages'])} — MinerU", r["note"], r["cloud_text"]])
                    offsets[n] = (start, len(parts))
                continue
            parts.append(f"## PDF page {n} — {r['method']}")
            if r["note"]:
                parts.append(f"[{r['note']}]")
            parts.append(r["text"] or "[No reliable text extracted; inspect the original page if relevant.]")
            offsets[n] = (start, len(parts))
        # Index character offsets in normalized UTF-8 text, independent of PDF headings.
        positions = [0]
        for part in parts:
            positions.append(positions[-1] + len(part) + 2)
        write_atomic(a.out, "\n\n".join(parts) + "\n")
        methods = {m: sum(records[n]["method"] == m for n in selected) for m in ("text", "ocr", "mineru", "unresolved")}
        unresolved = [n for n in selected if records[n]["method"] == "unresolved"]
        manifest = {"source_sha256": source_hash, "source_name": a.pdf.name, "source_pages": len(doc),
                    "markdown_sha256": digest(a.out), "settings": settings, "methods": methods,
                    "unresolved_pages": unresolved,
                    "pages": [{"page": n, "method": records[n]["method"], "note": records[n]["note"],
                               **({"span": [positions[offsets[n][0]], positions[offsets[n][1]]-2]} if n in offsets else {}),
                               **({"ocr": records[n]["ocr"]} if records[n].get("ocr") else {}),
                               **({"cloud_pages": records[n]["cloud_pages"]} if "cloud_pages" in records[n] else {})}
                              for n in selected]}
        write_atomic(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        return {"cache_hit": False, "markdown": str(a.out), "manifest": str(manifest_path),
                          "methods": methods, "unresolved_pages": unresolved,
                          "missing_ocr_languages": missing, "tessdata_source": data_source, "visual": visual}


if __name__ == "__main__":
    main()




