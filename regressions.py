"""Synthetic checks for detached legends and spanning headings."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import json
import hashlib
import fitz
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/pdf-preprocessing/scripts"))
from preprocess import check_row_units, grid_cells, unique_image_lines, deskew_text, paired_measurements, layout, process_pdf, retry_ocr, native_reading_order, strip_reading
from unittest.mock import patch
from visual_inventory import features, content_images, inventory, render_details
from search import search


def main():
    with TemporaryDirectory() as tmp, fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((30, 40), "Test chart")
        page.insert_text((100, 450), "Pressure: 42 kPa", render_mode=3)
        page.insert_text((100, 650), "Mass: 3.6 kg")
        result, count = unique_image_lines(page, fitz.Rect(80,400,380,480),
                                           "Pressure: 42kPa\nMass: 3.6 kg")
        assert result == "Mass: 3.6 kg" and count == 1
        page.draw_rect((50, 150, 250, 300))
        page.insert_text((355, 215), "Legend: series A")
        assert features(page)["review"] == "page"
        panel = doc.new_page()
        panel.draw_rect(panel.rect, fill=(1, 1, 1), color=None)
        panel.draw_rect((100, 120, 310, 290), fill=(0, .1, .2), color=None)
        panel.insert_text((85, 305), "A caption extending beyond the edge of the diagram " * 2)
        region, = features(panel)["regions"]
        assert fitz.Rect(region).contains(panel.search_for("caption")[0])
        assert fitz.Rect(region).contains(fitz.Rect(100, 120, 310, 290))
        panel.insert_text((350, 180), "Series A: 42 kPa")
        region, = features(panel)["regions"]
        assert fitz.Rect(region).contains(panel.search_for("42 kPa")[0])
        panel.insert_text((410, 430), "Legend: series A")
        assert features(panel)["review"] == "page"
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
        with fitz.open() as sample:
            page = sample.new_page(width=550, height=450)
            for row in range(6):
                for x, label in [(65, "圧力1"), (222, "12.5 kPa"), (365, "2.5 kg")]:
                    page.insert_text((x, 115+row*45), label, fontsize=17,
                                     fontname="japan" if x == 65 else "helv")
            pix = page.get_pixmap(dpi=200)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            assert layout(image, True) == ("horizontal_rows", [])
            lines = ["圧力1 12.5 kPa 2.5 kg"]*5 + ["圧力1 12.5 kPa 2.5 ko"]
            for value, expected in [("2.5 kg", True), ("3.5 kg", False)]:
                with patch("preprocess.recognize", return_value=(value, [95])):
                    result, changes = check_row_units(image, "\n".join(lines), None)
                    assert changes[0]["confirmed"] == expected
                    assert result.endswith("2.5 kg" if expected else "2.5 ko")
        from PIL import ImageDraw
        grid = Image.new("RGB", (600,400), "white")
        draw = ImageDraw.Draw(grid)
        for x in (50,300,550):
            draw.line((x,80,x,320),fill="black",width=2)
        for y in (80,200,320):
            draw.line((50,y,550,y),fill="black",width=2)
        assert len(grid_cells(grid)) == 2
        for line, key in [((300,82,300,199), "colspan"), ((52,200,299,200), "rowspan")]:
            sample = grid.copy()
            ImageDraw.Draw(sample).line(line, fill="white", width=3)
            merged = []
            cells = grid_cells(sample, merged=merged)
            assert merged == [{"row":1, "column":1, key:2}]
            assert cells[0][1] is None if key == "colspan" else cells[1][0] is None
        draw.text((60,40), "Heading", fill="black")
        assert not grid_cells(grid)
        margins = []
        assert len(grid_cells(grid, margins=margins)) == 2 and len(margins) == 1
        draw.text((10,150), "Side", fill="black")
        assert not grid_cells(grid, margins=[])
        with fitz.open() as sample:
            columns = sample.new_page(width=600, height=700)
            for x in (30, 320):
                for row in range(10):
                    columns.insert_text((x, 100+row*40), "Example measurements 42 mm", fontsize=14)
            columns.insert_text((292, 665), "42")
            pix = columns.get_pixmap(dpi=144)
            mode, boxes = layout(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), True)
            assert mode == "footer_columns" and len(boxes) == 3
            scan = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            assert deskew_text(scan, True) is None
            corrected = deskew_text(scan.rotate(3.5, fillcolor="white"), True)
            assert corrected and corrected[1] == "footer_columns" and corrected[3] == -3.5
            assert deskew_text(scan.rotate(-3.5, fillcolor="white"), True)[3] == 3.5
            assert boxes[0][3] == boxes[1][3] == boxes[2][1]
            assert boxes[2][0] == 0 and boxes[2][2] == pix.width
            columns.insert_text((45, 45), "A heading across both columns with a long title and a measurement")
            pix = columns.get_pixmap(dpi=144)
            mode, boxes = layout(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), True)
            assert mode == "heading_footer_columns" and len(boxes) == 4
        with fitz.open() as sample:
            page = sample.new_page(width=540, height=400)
            values = ["-12.5 mm", "+3.6 kg", "25.75 %", "0.42 kPa"]
            for i, value in enumerate(values):
                page.insert_text((30, 80+i*45), "Reading")
                page.insert_text((300, 80+i*45), value)
            pix = page.get_pixmap(dpi=144)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            boxes = [(0,0,540,800), (540,0,1080,800)]
            parts = ["Reading\n"*3 + "Reading", "\n".join(values)]
            assert paired_measurements(image, boxes, parts)
            assert not paired_measurements(image, boxes, [parts[0], "A\nB\nC\nD"])
        pdf, md = Path(tmp)/"source.pdf", Path(tmp)/"result.md"
        doc.save(pdf)
        result = process_pdf(pdf, md, pages="3", no_ocr=True)
        assert result["methods"]["text"] == 1
        assert process_pdf(pdf, md, pages="3", no_ocr=True)["cache_hit"]
        assert "A heading" in md.read_text(encoding="utf-8")
        text = "気温 4 2 度、長さ 12. 5 mm 東京 の 気 温"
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
        assert search(md, ["東京の気温"], None, 8)["hits"]
        assert not search(md, ["東京の気温度"], None, 8)["hits"]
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
        with fitz.open() as doc:
            page = doc.new_page()
            page.draw_rect((305,100,550,220), fill=(.1,.2,.3))
            for i in range(6):
                page.insert_text((40,120+i*18), str(i+1))
                page.insert_text((100,120+i*18), f"{i+1}.25")
                page.insert_text((180,120+i*18), f"{i+2}.50")
            page.insert_text((340,120), "1 2 3")
            page.insert_text((340,170), "Legend")
            body, _ = native_reading_order(page)
            assert "1 | 1.25 | 2.50" in body and "6 | 6.25 | 7.50" in body
            assert body.index("6 | 6.25") < body.index("[Figure labels]") < body.index("1 2 3")
            page = doc.new_page()
            page.insert_text((70,50), "A heading across the full width of the article")
            for x, label in ((35, "Left"), (312, "Right")):
                for i in range(20):
                    page.insert_text((x,110+i*20), f"{label} column example number {i+1} of 20")
            body, columns = native_reading_order(page)
            assert columns and body.rindex("Left") < body.index("Right")
            page.insert_text((35, 510), "end.")
            body, columns = native_reading_order(page)
            assert columns and body.index("end.") < body.index("Right")
        with fitz.open() as doc:
            from io import BytesIO
            from PIL import ImageDraw
            page = doc.new_page(width=400, height=300)
            bg = Image.new("RGB", (400, 300), (190, 210, 230))
            buf = BytesIO()
            bg.save(buf, format="PNG")
            page.insert_image(page.rect, stream=buf.getvalue())
            page.insert_text((60, 120), "Native text on a smooth background")
            assert not content_images(page)
            page.insert_image((80,150,170,230), stream=buf.getvalue(), keep_proportion=False)
            report = inventory(doc, [1], Path(tmp)/"images", "fixture", True)
            detail, = render_details(doc, Path(report["inventory"]), [1], 144, 1)
            assert detail["review"] == "image" and detail["images"][0]["bbox"] == [80,150,170,230]
            ImageDraw.Draw(bg).line((10, 100, 320, 100), fill="black")
            buf = BytesIO()
            bg.save(buf, format="PNG")
            page = doc.new_page(width=400, height=300)
            page.insert_image(page.rect, stream=buf.getvalue())
            page.insert_text((60, 120), "Native text over a thin line")
            assert len(content_images(page)) == 1
        with fitz.open() as doc:
            page = doc.new_page(width=520, height=220)
            for i in range(4):
                page.insert_text((24,45+i*45), "東京の気温は42度です。明日は晴れです。",
                                 fontsize=19, fontname="japan")
            pix = page.get_pixmap(dpi=300)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            assert layout(image, True)[0] == "page"
        with patch("preprocess.recognize", side_effect=[("Ti2 | Sample", [60, 95]), ("Ti2 | Sample", [84, 95]), ("Ti2 | Sample", [87, 96])]):
            assert strip_reading(image, None, {"T12"})[0] == "T12 | Sample"
        with patch("preprocess.recognize", return_value=("T12 | Sample", [98, 98])):
            assert strip_reading(image, None, {"T13"}) is None
        with patch("preprocess.recognize", return_value=("T12 | Sample", [95, 60])):
            assert strip_reading(image, None, {"T12"})[0] == "T12 [description unverified]"
    print("PASS: split digit search,  detached legend, heading layout, single column, shared engine and cache")


if __name__ == "__main__":
    main()

