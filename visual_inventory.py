#!/usr/bin/env python3
"""Conservative PDF visual triage and compact page-overview sheets, entirely local."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

VERSION = 7


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def select_pages(spec, count):
    if not spec:
        return list(range(1, count + 1))
    result = set()
    for token in spec.split(","):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", token.strip())
        if not match:
            raise ValueError(f"Invalid page selection: {token}")
        start, end = int(match[1]), int(match[2] or match[1])
        if not 1 <= start <= end <= count:
            raise ValueError(f"Page selection outside 1–{count}: {token}")
        result.update(range(start, end + 1))
    return sorted(result)


def content_images(page):
    """Remove only opaque, smooth page backgrounds. Keep scans and uncertain images."""
    import fitz
    images = page.get_image_info()
    if not images or not page.get_text().strip() or page.rotation:
        return images
    first = images[0]
    if not fitz.Rect(first["bbox"]).contains(page.rect) or first.get("has-mask"):
        return images
    if first["width"] * first["height"] > 4_000_000:
        return images
    try:
        from io import BytesIO
        from PIL import Image, ImageChops
        block = next(b for b in page.get_text("dict")["blocks"] if b["type"] == 1)
        if block["bbox"] != first["bbox"] or block.get("mask"):
            return images
        with Image.open(BytesIO(block["image"])) as source:
            if source.mode == "RGBA" and source.getchannel("A").getextrema() != (255, 255):
                return images
            if source.mode not in ("RGB", "L", "RGBA"):
                return images
            image = source.convert("RGB")
        # Inspect original pixels so thin lines and small print survive the test.
        for dx, dy in ((1, 0), (0, 1)):
            delta = ImageChops.difference(image, ImageChops.offset(image, -dx, -dy))
            edges = delta.crop((0, 0, image.width-dx, image.height-dy))
            if any(high > 12 for _, high in edges.getextrema()):
                return images
        return images[1:]
    except (OSError, ValueError, KeyError, StopIteration, RuntimeError):
        return images


def article_regions(bounds, images, paths, labels):
    """Keep small marginal graphics separate from two-column body text."""
    import fitz
    if not images or len(labels) < 25 or len(images) > 8:
        return []
    boxes = [fitz.Rect(i["bbox"]) & bounds for i in images]
    if any(b.y0 < bounds.height*.88 and b.y1 > bounds.height*.12 for b in boxes):
        return []
    if sum(b.get_area() for b in boxes) > bounds.get_area()*.03:
        return []
    grid = fitz.Rect()
    for path in paths:
        r = path["rect"]
        if r.height <= 2 and r.y1 < bounds.height*.12 and r.width > bounds.width*.5:
            continue
        if any(item[0] != "l" for item in path["items"]) or min(r.width, r.height) > 2:
            return []
        grid |= r + (-1,-1,1,1)
    if not grid.is_empty:
        if grid.get_area() > bounds.get_area()*.2 or grid.y0 < bounds.height*.12:
            return []
        boxes.append(grid)
    clips = []
    for box in boxes:
        clip = (box + (-8,-8,8,8)) & bounds
        for label in labels:
            if clip.intersects(label):
                clip |= label
        for other in list(clips):
            if clip.intersects(other):
                clip |= other
                clips.remove(other)
        clips.append(clip & bounds)
    if sum(b.get_area() for b in clips) > bounds.get_area()*.35:
        return []
    return [list(b) for b in sorted(clips, key=lambda b: (b.y0,b.x0))]


def panel_regions(page, images, paths, lines):
    """Localize filled diagrams and tables while retaining their surrounding labels."""
    import fitz
    bounds = page.rect
    seeds = [fitz.Rect(i["bbox"]) & bounds for i in images]
    cells = []
    for path in paths:
        rect, fill = path["rect"], path.get("fill")
        if fill and min(fill) < .65 and rect.width > 18 and rect.height > 10:
            if rect.height >= 45:
                seeds.append(rect)
            else:
                cells.append(rect)
    if not seeds and not cells:
        return []
    for cell in cells:
        if not any(r.contains(cell) for r in seeds):
            seeds.append(cell)
    if not seeds or len(seeds) > 50:
        return []
    # Join aligned header cells before extending over the table body.
    groups = []
    for r in sorted(seeds, key=lambda r:(r.y0,r.x0)):
        box = fitz.Rect(r)
        for other in list(groups):
            if (box + (-3,-3,3,3)).intersects(other):
                box |= other
                groups.remove(other)
        groups.append(box)
    clips = []
    for box in groups:
        if box.height < 45:
            below = [line for line in lines if box.y1 <= line.y0 <= box.y1+240
                     and line.x0 >= box.x0-3 and line.x1 <= box.x1+3]
            for line in sorted(below,key=lambda x:x.y0):
                if line.y0 > box.y1+18:
                    break
                box |= line
        clip = (box + (-14,-20,14,22)) & bounds
        for line in lines:
            if clip.intersects(line) and line.width < box.width*1.25:
                clip |= line
        # A legend may sit beside a filled chart without a connecting stroke.
        for label in lines:
            if (label.width < bounds.width*.35 and label.y0 < box.y1 and label.y1 > box.y0
                    and (0 <= label.x0-box.x1 <= 72 or 0 <= box.x0-label.x1 <= 72)):
                clip |= label + (-6,-6,6,6)
        # Never cut a caption or a table row in half.
        for line in lines:
            if clip.intersects(line) and not clip.contains(line):
                clip |= line
        clips.append(clip & bounds)
    # Include all shaded rows beneath a table header.
    for clip in clips:
        for path in sorted(paths, key=lambda p:p["rect"].y0):
            rect, fill = path["rect"], path.get("fill")
            if (fill and min(fill) >= .8 and 10 < rect.height <= 40
                    and rect.x0 >= clip.x0 and rect.x1 <= clip.x1 and clip.y0 <= rect.y0 <= clip.y1+8):
                clip |= rect
    # Keep text and diagrams together when the two padded regions overlap.
    merged = []
    for box in clips:
        for other in list(merged):
            if box.intersects(other):
                box |= other
                merged.remove(other)
        merged.append(box)
    if len(merged)>8 or sum(r.get_area() for r in merged)>bounds.get_area()*.75:
        return []
    for path in paths:
        r, fill = path["rect"], path.get("fill")
        if any(box.contains(r) for box in merged):
            continue
        if fill and min(fill) >= .78 and (r.width >= bounds.width*.6 or r.height < 3):
            continue
        if fill and min(fill) > .7 and r.height <= 27 and r.width < 110 and any(
                r.intersects(label) for label in lines):
            continue
        if r.width < 17 and r.height < 18 and any(
                (r + (-12,-12,12,12)).intersects(label) for label in lines):
            continue
        if fill and min(fill) >= .8 and r.height < 42 and any(
                box.y0 <= r.y0 <= box.y1+14 and r.x0 >= box.x0 and r.x1 <= box.x1 for box in merged):
            continue
        if fill and r.width <= 3 and r.height < 70:
            continue
        if r.height <= 2 and fill and all(item[0] == "re" for item in path["items"]):
            continue
        return []
    return [list(r) for r in sorted(merged,key=lambda b:(b.y0,b.x0))]


def regions(page, images, paths, reasons):
    """Return conservative review hints in unrotated PDF points."""
    import fitz
    bounds = page.rect
    if (page.rotation or not page.get_text().strip() or len(paths) > 200
            or len(images) > 20 or any(r not in ("embedded_image", "vector_drawings_or_arrows", "spatial_text_layout", "arrow_text_symbol")
                                      for r in reasons)):
        return []
    boxes = [fitz.Rect(i["bbox"]) for i in images] + [fitz.Rect(p["rect"]) for p in paths]
    lines = [line for block in page.get_text("dict", flags=0)["blocks"]
             for line in block.get("lines", [])]
    labels = [fitz.Rect(line["bbox"]) for line in lines]
    if not boxes or any(path.get("width", 0) and path["width"] > 8 for path in paths):
        return []
    if len(labels) > 300 or any(len(path["items"]) > 1000 for path in paths):
        return []
    if not any(re.match(r"^(?:legend\b|凡例|图例|圖例)", "".join(span["text"] for span in line["spans"]).strip(), re.I)
               for line in lines):
        article = article_regions(bounds, images, paths, labels)
        if article:
            return article
        panels = panel_regions(page, images, paths, labels)
        if panels:
            return panels
    if len(paths) > 120 or any(len(path["items"]) > 200 for path in paths):
        return []
    # Preserve zero-width lines and join nearby components before attaching labels.
    pending = [box + (-4, -4, 4, 4) for box in boxes]
    result = []
    while pending:
        box = pending.pop()
        while True:
            nearby = box + (-24, -24, 24, 24)
            match = next((item for item in pending + labels if nearby.intersects(item)), None)
            if match is None:
                break
            box |= match
            (pending if match in pending else labels).remove(match)
        clip = (box + (-32, -32, 32, 32)) & bounds
        if clip.is_empty or clip.get_area() > bounds.get_area() * 0.65:
            return []
        result.append(list(clip))
    # Adjacent legend swatches and captions can form separate drawing groups.
    # Join overlapping padded clips, including transitive overlaps.
    merged = []
    while result:
        box = fitz.Rect(result.pop())
        while True:
            match = next((r for r in result if box.intersects(fitz.Rect(r))), None)
            if match is None:
                break
            result.remove(match)
            box |= fitz.Rect(match)
        merged.append(list(box))
    result = merged
    if any(fitz.Rect(r).get_area() > bounds.get_area() * .65 for r in result):
        return []
    if len(result) > 6 or sum(fitz.Rect(r).get_area() for r in result) > bounds.get_area() * 0.7:
        return []
    # A distant legend may be semantically linked even without a leader line.
    for line in lines:
        text = "".join(span["text"] for span in line["spans"]).strip()
        if re.match(r"^(?:legend\b|凡例|图例|圖例)", text, re.I):
            if not any(fitz.Rect(r).contains(fitz.Rect(line["bbox"])) for r in result):
                return []
    # A detached short label near a figure is ambiguous. Keep the full page.
    for label in labels:
        if any((fitz.Rect(r) + (-32,-32,32,32)).intersects(label) and
               not fitz.Rect(r).contains(label) for r in result):
            return []
    return sorted(result, key=lambda r: (r[1], r[0]))


def features(page):
    import fitz
    reasons = []
    # Any image or vector drawing is a conservative candidate. Decorations will
    # sometimes be flagged; that is safer than silently missing a small arrow.
    text = page.get_text("text")
    try:
        images = content_images(page)
        coverage = min(1.0, sum(max(0.0, (page.rect & fitz.Rect(i["bbox"])).get_area()) for i in images) / max(1.0, page.rect.get_area()))
    except Exception:
        images, coverage = [], 0.0
        reasons.append("image_detection_failed")
    if images:
        reasons.append("embedded_image")
        if coverage >= 0.75 or not text.strip():
            reasons.append("raster_content_unknown")
    try:
        paths = page.get_drawings()
        if paths:
            reasons.append("vector_drawings_or_arrows")
    except Exception:
        paths = []
        reasons.append("vector_detection_failed")
    try:
        if any(page.annots() or []):
            reasons.append("annotations")
    except Exception:
        reasons.append("annotation_detection_failed")
    if re.search(r"[\u2190-\u21ff\u27f0-\u27ff\u2900-\u297f]", text):
        reasons.append("arrow_text_symbol")
    # Spatially separated, horizontally adjacent text blocks can encode chart
    # labels, columns, or diagram nodes even without an explicit drawing object.
    try:
        blocks = [fitz.Rect(b[:4]) for b in page.get_text("blocks") if b[6] == 0 and str(b[4]).strip()]
        for i, a in enumerate(blocks[:200]):
            if any(min(a.y1, b.y1) - max(a.y0, b.y0) > 2 and
                   (a.x1 + 5 < b.x0 or b.x1 + 5 < a.x0) for b in blocks[i+1:200]):
                reasons.append("spatial_text_layout")
                break
    except Exception:
        reasons.append("layout_detection_failed")
    if not text.strip() and not images and not paths:
        reasons.append("blank_or_unclassified")
    try:
        clips = regions(page, images, paths, reasons) if reasons else []
    except (ValueError, RuntimeError, KeyError):
        clips = []
        reasons.append("region_detection_failed")
    return {"regions": clips, "review": "regions" if clips else "page" if reasons else "none",
            "candidate": bool(reasons), "reasons": reasons, "image_count": len(images),
            "image_coverage_approx": round(coverage, 3), "drawing_count": len(paths)}


def make_sheets(doc, page_numbers, outdir):
    import fitz
    from PIL import Image, ImageDraw
    files = []
    # Up to six page previews, with compact page labels and no downsampling of
    # the original. This is triage only, never detail-level evidence.
    cols, rows, tile_w, tile_h = 2, 3, 620, 410
    for start in range(0, len(page_numbers), cols*rows):
        batch = page_numbers[start:start+cols*rows]
        canvas = Image.new("RGB", (cols*tile_w, ((len(batch)+cols-1)//cols)*tile_h), "#e7e7e7")
        draw = ImageDraw.Draw(canvas)
        for j, n in enumerate(batch):
            page = doc[n-1]
            scale = min((tile_w-16)/max(1,page.rect.width), (tile_h-30)/max(1,page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale), colorspace=fitz.csRGB, alpha=False)
            im = Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
            x=(j%cols)*tile_w; y=(j//cols)*tile_h
            draw.rectangle((x+2,y+2,x+tile_w-3,y+tile_h-3),fill="white")
            draw.text((x+8,y+5),f"PDF page {n}",fill="black")
            canvas.paste(im,(x+(tile_w-im.width)//2,y+24+(tile_h-30-im.height)//2))
        name = f"overview-{start//(cols*rows)+1:04}.jpg"
        path = outdir/name
        canvas.save(path,quality=88)
        files.append({"file":name,"pages":batch,"sha256":digest(path)})
    return files


def inventory(doc, pages, outdir, source_hash, refresh=False):
    outdir=Path(outdir)
    outdir.mkdir(parents=True,exist_ok=True)
    manifest=outdir/"inventory.json"
    if not refresh and manifest.exists():
        try:
            old=json.loads(manifest.read_text(encoding="utf-8"))
            if (old["version"]==VERSION and old["source_sha256"]==source_hash and old["selected_pages"]==pages
                and not old.get("overview_error") and all((outdir/x["file"]).is_file() and digest(outdir/x["file"])==x["sha256"]
                        for x in old["overview_sheets"])):
                return summary(old,manifest)
        except (OSError,ValueError,KeyError):
            pass
    measurements=[{"page":n,**features(doc[n-1])} for n in pages]
    candidates=[x["page"] for x in measurements if x["candidate"]]
    sheets=[]; error=None
    if candidates:
        try:
            sheets=make_sheets(doc,candidates,outdir)
        except Exception as exc:
            error=type(exc).__name__
    report={"version":VERSION,"source_sha256":source_hash,"selected_pages":pages,
            "visual_candidates":candidates,
            "raster_unknown_pages":[x["page"] for x in measurements if "raster_content_unknown" in x["reasons"]],
            "pages":measurements,"overview_sheets":sheets,"overview_error":error}
    import tempfile
    with tempfile.NamedTemporaryFile(dir=outdir, delete=False, mode="w", encoding="utf-8") as tmp:
        json.dump(report, tmp, ensure_ascii=False, indent=2)
    Path(tmp.name).replace(manifest)
    return summary(report,manifest)


def summary(report,manifest):
    return {"inventory":str(manifest),
            "candidate_count":len(report["visual_candidates"]),
            "raster_unknown_count":len(report["raster_unknown_pages"]),
            "overview_sheets":[{"path":str(manifest.parent/s["file"]),"pages":s["pages"]} for s in report["overview_sheets"]],
            "overview_error":report["overview_error"]}


def render_details(doc, manifest, pages, dpi, image_index=None):
    import fitz
    import tempfile
    report = json.loads(manifest.read_text(encoding="utf-8"))
    if not set(pages).issubset(report["selected_pages"]):
        raise ValueError("Detail pages outside inventory")
    def render(page, rect):
        pix = page.get_pixmap(dpi=dpi, clip=rect, alpha=False)
        data = pix.tobytes("png")
        name = hashlib.sha256(data).hexdigest() + ".png"
        target = manifest.parent / name
        if not target.is_file() or digest(target) != target.stem:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
                tmp.write(data)
            Path(tmp.name).replace(target)
        return {"path": str(target), "bbox": list(rect)}

    details = []
    for entry in report["pages"]:
        n = entry["page"]
        if n in pages:
            page = doc[n-1]
            clips = entry["regions"] or [list(page.rect)]
            review = "regions" if entry["regions"] else "page"
            if image_index is not None:
                images = [fitz.Rect(item["bbox"]) & page.rect for item in content_images(page)]
                images = [rect for rect in images if not rect.is_empty]
                if not 1 <= image_index <= len(images):
                    raise ValueError(f"Page {n} has {len(images)} content images")
                clips = [images[image_index-1]]
                review = "image"
            details.append({"page": n, "dpi": dpi, "review": review,
                            "images": [render(page, fitz.Rect(box)) for box in clips]})
    return details


def main():
    import fitz
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf",type=Path)
    p.add_argument("--outdir",type=Path,required=True)
    p.add_argument("--pages")
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--detail-pages", help="Render selected regions or full fallback pages")
    p.add_argument("--detail-image", type=int, help="One-based image number on a single --detail-pages page")
    p.add_argument("--detail-dpi", type=int, default=144)
    a=p.parse_args()
    if a.detail_image is not None and not a.detail_pages:
        p.error("--detail-image requires --detail-pages")
    if not 72 <= a.detail_dpi <= 300:
        p.error("Detail DPI must be 72–300")
    with fitz.open(a.pdf) as doc:
        if doc.needs_pass:
            p.error("Password-protected PDF: obtain authorized unlocked copy")
        result = inventory(doc, select_pages(a.pages,len(doc)), a.outdir, digest(a.pdf), a.refresh)
        if a.detail_pages:
            pages = select_pages(a.detail_pages, len(doc))
            if a.detail_image is not None and len(pages) != 1:
                p.error("--detail-image requires exactly one detail page")
            try:
                result["details"] = render_details(doc, Path(result["inventory"]), pages,
                                                    a.detail_dpi, a.detail_image)
            except ValueError as exc:
                p.error(str(exc))
        print(json.dumps(result, ensure_ascii=False))


if __name__=="__main__":
    main()
