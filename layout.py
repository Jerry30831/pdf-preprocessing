"""Reproducible local CJK and diagram checks using generated PDFs only."""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
from time import perf_counter

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/pdf-preprocessing/scripts"))
from preprocess import ocr_page, BUNDLED_TESSDATA
from visual_inventory import inventory, render_details, digest
from synthetic import cer

FONTS = {}
TEXT = {
    "jpn": ("東京の気温は上昇した", "大阪の天気は晴れです", "京都の風は弱くなった"),
    "chi_sim": ("北京的气温明显上升", "上海的天气晴朗", "广州的风力逐渐减弱"),
    "chi_tra": ("北京的氣溫明顯上升", "上海的天氣晴朗", "廣州的風力逐漸減弱"),
}
HELD_OUT = {
    "chi_sim": ("学校图书馆开放时间", "设备运行状态正常", "每月销售收入增加"),
    "chi_tra": ("學校圖書館開放時間", "設備運行狀態正常", "每月銷售收入增加"),
}
EXTRA_TEXT = {
    "chi_sim": ("研究报告显示结果", "实验数据分析方法", "城市人口持续增长"),
    "chi_tra": ("研究報告顯示結果", "實驗數據分析方法", "城市人口持續增長"),
}
VALUES = ("42 kPa", "12.5 mm", "3.6 kg", "25 %", "120 V", "80 mL")


def fixture(path, lang, layout):
    lines = TEXT[lang]
    expected = []
    with fitz.open() as doc, fitz.open() as source:
        page = source.new_page(width=720, height=540)
        font = dict(jpn="japan", chi_sim="china-s", chi_tra="china-t")[lang]
        if lang in FONTS:
            font = "localcjk"
            page.insert_font(fontname=font, fontfile=str(FONTS[lang]))
        if layout == "vertical":
            for i, line in enumerate(lines):
                expected.append(line)
                for j, char in enumerate(line):
                    page.insert_text((510-i*48, 65+j*29), char, fontsize=23, fontname=font)
        else:
            n = int(layout)
            for col in range(n):
                for row in range(6):
                    line = lines[col] + " " + VALUES[row]
                    expected.append(line)
                    assert fitz.get_text_length(lines[col], fontname="japan", fontsize=14) < 150
                    page.insert_text((25+col*235, 70+row*45), lines[col], fontsize=14, fontname=font)
                    page.insert_text((175+col*235, 70+row*45), VALUES[row], fontsize=14)
        if ''.join(page.get_text().split()) != ''.join(''.join(expected).split()):
            raise ValueError(f'Fixture font failed to encode every character for {lang}')
        raster = doc.new_page(width=720, height=540)
        raster.insert_image(raster.rect, pixmap=page.get_pixmap(dpi=240))
        doc.save(path)
    return "".join("".join(expected).split())


def evaluate(root, lang, layout):
    path = root / f"{lang}-{layout}.pdf"
    expected = fixture(path, lang, layout)
    start = perf_counter()
    with fitz.open(path) as doc:
        text, info, weak = ocr_page(doc[0], lang+"+eng", 300, 6, BUNDLED_TESSDATA, True)
    elapsed = perf_counter()-start
    compact = "".join(text.split())
    positions = [compact.find(line) for line in TEXT[lang][:3 if layout == "vertical" else int(layout)]]
    order = min(positions) >= 0 and positions == sorted(positions)
    if layout != "vertical":
        order = order and all(compact.rfind(line) < next_pos for line, next_pos in zip(TEXT[lang], positions[1:]))
    exact = sum(bool(re.search(r"(?<![\d.])"+re.escape(value).replace(r"\ ", r"[ \t]*")+r"(?![a-zA-Z])", row))
                for row, value in zip(filter(str.strip, text.splitlines()), VALUES * (0 if layout == "vertical" else int(layout))))
    target = 0 if layout == "vertical" else len(VALUES)*int(layout)
    # Exact anchor matching is intentionally strict. Also check line origins
    # independently so an OCR typo inside a line does not count as reordering.
    anchors = [line[:2] for line in TEXT[lang][:3 if layout == "vertical" else int(layout)]]
    starts = [compact.find(anchor) for anchor in anchors]
    anchor_order = min(starts) >= 0 and starts == sorted(starts) and all(
        compact.rfind(anchor) < start for anchor, start in zip(anchors, starts[1:]))
    return dict(lang=lang, layout=layout, cer=cer(expected, text), order=order, anchor_order=anchor_order,
                exact=exact, target=target, columns=info["columns"], psm=info["psm"],
                confidence=info["mean_word_confidence"], retry=info.get("retry"), weak=weak, seconds=round(elapsed, 2),
                text=text)


def diagrams(root):
    path = root / "diagrams.pdf"
    with fitz.open() as doc:
        p = doc.new_page(width=720, height=750)
        p.insert_text((40, 40), "Measurement report")
        for x in range(64, 365, 50):
            p.draw_line((x, 160), (x, 340), color=(.8,.8,.8))
        for y in range(160, 341, 30):
            p.draw_line((64, y), (364, y), color=(.8,.8,.8))
        p.draw_polyline([(64,320),(180,250),(265,270),(364,180)], color=(0,0,1), width=3)
        p.insert_text((60, 145), "Pressure (kPa)")
        p.insert_text((275, 363), "Time (s)")
        p.draw_line((367, 180), (439, 120))
        p.draw_line((367, 180), (379, 179))
        p.draw_line((367, 180), (371, 168))
        p.insert_text((445, 122), "Peak 42 kPa")
        p.draw_line((440, 270), (478, 270), color=(0,0,1), width=3)
        p.insert_text((485, 274), "Series A")
        p.insert_text((64, 392), "Figure 1. Operating pressure")
        for x in (64, 185, 310, 430):
            p.draw_line((x, 480), (x, 570))
        for y in (480, 510, 540, 570):
            p.draw_line((64, y), (430, y))
        for x, label in ((75,"Sample"),(195,"Mass (kg)"),(320,"Length (mm)")):
            p.insert_text((x, 500), label)
        p.insert_text((75, 530), "A")
        p.insert_text((195, 530), "3.6")
        p.insert_text((320, 530), "12.5")
        p.insert_text((64, 600), "Table 1. Specimen dimensions")
        p = doc.new_page()
        p.insert_text((50, 50), "Dense sketch")
        for i in range(160):
            p.draw_line((40, 100+i), (350, 220-i))
        p = doc.new_page()
        p.insert_text((50, 50), "Annotated drawing")
        p.draw_rect((75, 160, 250, 260))
        p.add_text_annot((270, 180), "Check units")
        doc.save(path)
    with fitz.open(path) as doc:
        report = inventory(doc, [1,2,3], root/"visual", digest(path), True)
        details = render_details(doc, Path(report["inventory"]), [1,2,3], 144)
        chart, table = fitz.Rect(60, 110, 527, 395), fitz.Rect(64, 480, 430, 603)
        boxes = [fitz.Rect(i["bbox"]) for i in details[0]["images"]]
        assert details[1]["review"] == details[2]["review"] == "page"
        assert any(b.contains(chart) and b.contains(fitz.Rect(440, 260, 530, 278)) for b in boxes)
        assert any(b.contains(table) for b in boxes)
        return {"review": [d["review"] for d in details], "boxes": [list(b) for b in boxes],
                "chart_covered": any(b.contains(chart) for b in boxes),
                "table_covered": any(b.contains(table) for b in boxes),
                "area_fraction": round(sum(b.get_area() for b in boxes)/doc[0].rect.get_area(), 3)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path)
    parser.add_argument("--sim-font", type=Path, help="Optional local simplified Chinese font")
    parser.add_argument("--tra-font", type=Path, help="Optional local traditional Chinese font")
    parser.add_argument("--extended", action="store_true", help="Additional Chinese samples")
    parser.add_argument("--additional", action="store_true", help="Additional CJK validation set")
    args = parser.parse_args()
    if args.additional:
        TEXT.update(HELD_OUT)
    if args.extended:
        TEXT.update(EXTRA_TEXT)
    if args.sim_font:
        FONTS["chi_sim"] = args.sim_font
    if args.tra_font:
        FONTS["chi_tra"] = args.tra_font
    with tempfile.TemporaryDirectory() as tmp:
        root = args.work or Path(tmp)
        root.mkdir(exist_ok=True, parents=True)
        print(json.dumps(diagrams(root)), flush=True)
        for language in EXTRA_TEXT if args.extended else HELD_OUT if args.additional else TEXT:
            for mode in (("vertical", "3") if args.extended else ("vertical", "2", "3")):
                result = evaluate(root, language, mode)
                print(json.dumps(result, ensure_ascii=False), flush=True)


