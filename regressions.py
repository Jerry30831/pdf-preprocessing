"""Synthetic checks for detached legends and spanning headings."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import fitz
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/pdf-preprocessing/scripts"))
from preprocess import layout, process_pdf
from visual_inventory import features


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
    print("PASS: detached legend, heading layout, single column, shared engine and cache")


if __name__ == "__main__":
    main()

