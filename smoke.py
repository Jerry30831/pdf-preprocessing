"""Local self-contained smoke test. No private files or network calls."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil
import importlib.util

import fitz

SKILL = Path(__file__).resolve().parents[1] / "skill" / "pdf-preprocessing"

def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        pdf = root / "fixture.pdf"
        output = root / "fixture.md"
        doc = fitz.open()
        p = doc.new_page()
        text = "Public synthetic test: the measured value is forty-two units."
        box = fitz.Rect(40, 45, 550, 140)
        p.insert_textbox(box, text, fontsize=15)
        p = doc.new_page()
        p.insert_textbox(box, "Diagram: Node A leads to Node B. The relationship is directional.", fontsize=15)
        p.draw_rect(fitz.Rect(70, 180, 150, 230))
        p.draw_rect(fitz.Rect(240, 180, 320, 230))
        p.draw_line(fitz.Point(150, 205), fitz.Point(240, 205))
        p.draw_line(fitz.Point(230, 197), fitz.Point(240, 205))
        p.draw_line(fitz.Point(230, 213), fitz.Point(240, 205))
        # Raster-only page derived solely from the synthetic text page.
        pic = doc[0].get_pixmap(dpi=220, alpha=False)
        p = doc.new_page()
        p.insert_image(p.rect, pixmap=pic)
        doc.save(pdf)
        doc.close()
        command = [sys.executable, str(SKILL / "scripts" / "preprocess.py"),
                   str(pdf), "--out", str(output), "--ocr-lang", "eng"]
        has_ocr = shutil.which("tesseract") is not None or importlib.util.find_spec("tesserocr") is not None
        result = json.loads(subprocess.check_output(command, text=True))
        assert result["methods"]["text"] == 2, result
        assert result["visual"]["candidate_count"] == 2, result
        assert result["visual"]["overview_error"] is None, result
        assert result["visual"]["raster_unknown_count"] == 1, result
        assert text in output.read_text(encoding="utf-8")
        inventory = json.loads(Path(result["visual"]["inventory"]).read_text(encoding="utf-8"))
        assert inventory["pages"][1]["review"] == "regions"
        assert inventory["pages"][2]["review"] == "page"
        detail = [sys.executable, str(SKILL / "scripts" / "visual_inventory.py"),
                  str(pdf), "--outdir", str(output.with_suffix(".visual")), "--detail-pages", "2-3"]
        images = json.loads(subprocess.check_output(detail, text=True))["details"]
        crop = images[0]["images"][0]
        assert fitz.Rect(crop["bbox"]).contains(fitz.Rect(70, 180, 320, 230))
        assert images[1]["review"] == "page"
        assert Path(crop["path"]).is_file()
        search = [sys.executable, str(SKILL / "scripts" / "search.py"), str(output), "directional"]
        matches = json.loads(subprocess.check_output(search, encoding="utf-8"))
        assert [hit["pages"] for hit in matches["hits"]] == [[2]]
        if has_ocr:
            assert result["methods"]["ocr"] == 1, result
            assert result["unresolved_pages"] == [], result
            cached = json.loads(subprocess.check_output(command, text=True))
            assert cached["cache_hit"] is True, cached
        else:
            assert result["unresolved_pages"] == [3], result
            print("Tesseract unavailable: OCR success/cache checks skipped")
        print("PASS: native text, visual flags and raster-only detection; OCR/cache checked when available.")

if __name__ == "__main__":
    main()
