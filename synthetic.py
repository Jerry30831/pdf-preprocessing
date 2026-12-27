"""Local synthetic test. No private documents, uploads or model calls."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

import fitz
from measure import billing_image_tokens, tokens
from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "skill/pdf-preprocessing/scripts"
LINES = {
    "eng": "Measured temperature 42 degrees Celsius",
    "jpn+eng": "東京の気温は42度です。明日は晴れです。",
    "chi_sim+eng": "今天的气温是42度。明天的天气晴朗。",
    "chi_tra+eng": "今天的氣溫是42度。明天的天氣晴朗。",
}


def fixture(path, lang):
    text = LINES[lang]
    with fitz.open() as doc, fitz.open() as source:
        page = source.new_page(width=520, height=220)
        font = "helv" if lang == "eng" else "japan"
        for i in range(4):
            page.insert_text((24, 45 + i*45), text, fontsize=19, fontname=font)
        pix = page.get_pixmap(dpi=220)
        p = doc.new_page()
        p.insert_text((40, 50), "Quarterly results and operating conditions for all locations")
        p.insert_image(fitz.Rect(35, 150, 555, 370), pixmap=pix)
        p = doc.new_page(width=520, height=220)
        p.insert_image(p.rect, pixmap=pix)
        doc.save(path)
    return text * 4


def cer(reference, output):
    row = list(range(len(reference)+1))
    for i, char in enumerate("".join(output.split()), 1):
        new = [i]
        for j, expected in enumerate(reference, 1):
            new.append(min(row[j]+1, new[-1]+1, row[j-1]+(char != expected)))
        row = new
    return round(row[-1]/len(reference), 4)


def run(command):
    start = perf_counter()
    result = json.loads(subprocess.check_output(command, encoding="utf-8"))
    return result, round(perf_counter()-start, 3)


def evaluate(directory, lang):
    pdf = directory / "sample.pdf"
    md = directory / "sample.md"
    reference = fixture(pdf, lang)
    cmd = [sys.executable, str(SCRIPTS / "preprocess.py"), str(pdf), "--out", str(md),
           "--ocr-lang", lang]
    result, elapsed = run(cmd)
    cached, repeat = run(cmd)
    content = md.read_text(encoding="utf-8")
    raster = content.split("## PDF page 2", 1)[1].split("\n\n", 2)[-1]
    info = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))["pages"][0]["ocr"]
    return {"language": lang, "split_digits": info["split_digits"], "methods": result["methods"], "unresolved": result["unresolved_pages"],
            "mixed_number": "42" in content.split("## PDF page 2")[0],
            "raster_cer_without_whitespace": cer("".join(reference.split()), raster),
            "seconds": elapsed, "repeat_seconds": repeat, "cache_hit": cached["cache_hit"]}


def columns(directory):
    pdf = directory / "columns.pdf"
    md = directory / "columns.md"
    with fitz.open() as doc, fitz.open() as source:
        p = source.new_page()
        for x, label in ((30, "LEFT"), (340, "RIGHT")):
            for i in range(8):
                p.insert_text((x, 90+i*30), f"{label} sample number {i+1}", fontsize=16)
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=p.get_pixmap(dpi=200))
        doc.save(pdf)
    result, elapsed = run([sys.executable, str(SCRIPTS / "preprocess.py"), str(pdf), "--out", str(md)])
    content = md.read_text(encoding="utf-8")
    return {"columns": json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))["pages"][0]["ocr"],
            "order_ok": 0 < content.rfind("LEFT") < content.find("RIGHT"),
            "seconds": elapsed}


def visual(directory):
    pdf = directory / "visual.pdf"
    md = directory / "visual.md"
    with fitz.open() as doc:
        for i in range(6):
            p = doc.new_page()
            p.insert_text((40, 50), "Experiment overview")
            p.draw_rect(fitz.Rect(115, 180, 385, 310))
            p.draw_line((125, 290), (360, 208))
            p.draw_line((345, 205), (360, 208))
            p.draw_line((352, 222), (360, 208))
            p.insert_text((120, 170), "Pressure (kPa)")
            p.insert_text((285, 200), "Peak 42 kPa")
            p.insert_text((280, 330), "Time (s)")
            p.insert_text((120, 330), "Run A")
        doc.save(pdf)
    result, elapsed = run([sys.executable, str(SCRIPTS / "preprocess.py"), str(pdf),
                           "--out", str(md), "--no-ocr"])
    if result["unresolved_pages"]:
        raise RuntimeError("Incomplete text extraction")
    report = result["visual"]
    overview = 0
    for sheet in report["overview_sheets"]:
        with Image.open(sheet["path"]) as image:
            overview += billing_image_tokens(*image.size)
    detail, _ = run([sys.executable, str(SCRIPTS / "visual_inventory.py"), str(pdf),
                     "--outdir", str(md.with_suffix(".visual")), "--detail-pages", "1-6"])
    files = set()
    cost = 0
    for entry in detail["details"]:
        for item in entry["images"]:
            assert fitz.Rect(item["bbox"]).contains(fitz.Rect(115, 155, 385, 335))
            files.add(item["path"])
            with Image.open(item["path"]) as image:
                cost += billing_image_tokens(*image.size)
    markdown = tokens(md.read_text(encoding="utf-8"))
    full = 6 * billing_image_tokens(1190, 1684)
    return {"full_page_estimate": full, "markdown_o200k": markdown, "overview_estimate": overview,
            "detail_estimate_without_reuse": cost, "hybrid_estimate": markdown+overview+cost,
            "distinct_detail_files": len(files), "seconds": elapsed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, help="Keep synthetic files in a new directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = args.work or Path(temp)
        if args.work:
            root.mkdir(parents=True)
        print(json.dumps(columns(root)), flush=True)
        print(json.dumps(visual(root), ensure_ascii=False), flush=True)
        for lang in LINES:
            directory = root / lang
            directory.mkdir()
            print(json.dumps(evaluate(directory, lang), ensure_ascii=False), flush=True)

