"""Synthetic checks for detached legends and spanning headings."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import json
import hashlib
import fitz
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/pdf-preprocessing/scripts"))
from preprocess import layout, process_pdf, retry_ocr
from unittest.mock import patch
from visual_inventory import features
from search import search


def main():
    with TemporaryDirectory() as tmp, fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((30, 40), "Test chart")
        page.draw_rect((50, 150, 250, 300))
        page.insert_text((355, 215), "Legend: series A")
        assert features(page)["review"] == "page"
        page = doc.new_page()
        page.insert_text((35, 45), "A heading across both columns with a long title and a measurement")
        for x in (40, 320):
            for i in range(7):
                page.insert_text((x, 100+i*34), "Column text and values 42 kPa", fontsize=14)
        pix = page.get_pixmap(dpi=144)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        mode, boxes = layout(image, True)
        assert mode == "heading_columns" and len(boxes) == 3
        assert boxes[0][3] == boxes[1][1] == boxes[2][1]
        assert boxes[1][2] == boxes[2][0]
        assert layout(image.crop((0, 0, boxes[1][2], image.height)), True)[0] == "page"
        pdf, md = Path(tmp)/"source.pdf", Path(tmp)/"result.md"
        doc.save(pdf)
        result = process_pdf(pdf, md, pages="2", no_ocr=True)
        assert result["methods"]["text"] == 1
        assert process_pdf(pdf, md, pages="2", no_ocr=True)["cache_hit"]
        assert "A heading" in md.read_text(encoding="utf-8")
        text = "気温 4 2 度、長さ 12. 5 mm"
        md.write_text(text, encoding="utf-8")
        manifest = {"markdown_sha256": hashlib.sha256(md.read_bytes()).hexdigest(),
                    "source_pages": 1, "unresolved_pages": [],
                    "pages": [{"page": 1, "method": "ocr", "span": [0, len(text)],
                               "ocr": {"split_digits": True}}]}
        md.with_suffix(".md.json").write_text(json.dumps(manifest), encoding="utf-8")
        hits = search(md, ["42"], None, 8)["hits"]
        assert hits[0]["possible_split_digits"] and "4 2" in hits[0]["excerpt"]
        assert search(md, ["12.5"], None, 8)["hits"][0]["possible_split_digits"]
        assert not search(md, ["125"], None, 8)["hits"]
        assert not search(md, ["43"], None, 8)["hits"]
        for candidate in ("温度 43 度", "温度 42 元", "温度 -42 度"):
            with patch("preprocess.recognize", return_value=(candidate, [95])):
                text, _, meta = retry_ocr(image, "温度 42 度", [70], "chi_sim_vert", 5, None, .75)
                assert text == "温度 42 度" and meta["numeric_conflict"]
        with patch("preprocess.recognize", side_effect=TimeoutError):
            text, _, meta = retry_ocr(image, "温度 42 度", [70], "chi_sim_vert", 5, None, .75)
            assert text == "温度 42 度" and meta["error"] == "TimeoutError"
        # One isolated row must agree with the alternate, including its unit.
        with fitz.open() as doc:
            row = doc.new_page(width=400, height=120)
            row.insert_text((20, 60), "Reading", fontsize=16)
            row.insert_text((240, 60), "25 %", fontsize=16)
            pix = row.get_pixmap(dpi=200)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for third, expected in (("25 %", "Reading 25 %"), ("26 %", "Reading 259%"),
                                    ("25 kg", "Reading 259%")):
                with patch("preprocess.recognize", side_effect=[("Reading 25 %", [95]), (third, [90])]):
                    text, _, meta = retry_ocr(image, "Reading 259%", [70], "chi_tra+eng", 6, None, .75)
                    assert text == expected
                    assert bool(meta.get("confirmed_measurement")) == (third == "25 %")
        for old, new in (("Reading -25%", "Reading 25%"), ("Date 2025-02-10", "Date 2025-02-11"),
                         ("Reading 42 kg 25%", "Reading 42 kg 26%"), ("Reading 25 kg", "Reading 25 g")):
            with patch("preprocess.recognize", return_value=(new, [95])):
                result, _, meta = retry_ocr(image, old, [65], "chi_sim+eng", 6, None, .75)
                assert result == old and meta["numeric_conflict"]
    print("PASS: split digit search,  detached legend, heading layout, single column, shared engine and cache")


if __name__ == "__main__":
    main()

