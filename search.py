"""Find bounded literal excerpts in verified preprocessing output."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

from preprocess import digest, parse_pages


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def search(path, terms, pages, limit):
    manifest = json.loads(path.with_suffix(path.suffix + ".json").read_text(encoding="utf-8"))
    if digest(path) != manifest["markdown_sha256"]:
        raise ValueError("Markdown hash mismatch")
    if any("span" not in r and "cloud_pages" not in r for r in manifest["pages"]):
        raise ValueError("Run preprocess.py to rebuild the page index")
    scope = set(parse_pages(pages, manifest["source_pages"]))
    text = path.read_text(encoding="utf-8")
    literals = [re.escape(normalize(term)) for term in terms]
    pattern = re.compile("|".join(literals))
    variants = []
    for term in terms:
        value = normalize(term)
        if re.fullmatch(r"\d+(?:[.,]\d+)?", value) and 1 < len(value) <= 20:
            # Require actual spacing and avoid matching fragments of larger decimals.
            gaps = [re.escape(c) for c in value]
            for i in range(1, len(gaps)):
                pieces = [r"[ \t]+" if j == i else r"[ \t]*" for j in range(1, len(gaps))]
                body = gaps[0] + "".join(gap + char for gap, char in zip(pieces, gaps[1:]))
                variants.append(r"(?<!\d)(?<!\d[.,])" + body + r"(?!\d|[.,]\d)")
    spaced = re.compile("|".join(literals + variants)) if variants else pattern
    hits = []
    for record in manifest["pages"]:
        numbers = record.get("cloud_pages", [record["page"]])
        if not scope.issuperset(numbers) or "span" not in record:
            continue
        start, end = record["span"]
        section = normalize(text[start:end])
        next_start = 0
        active = spaced if record.get("ocr", {}).get("split_digits") else pattern
        for match in active.finditer(section):
            if match.start() < next_start:
                continue
            left = max(next_start, match.start()-120)
            next_start = min(len(section), match.end()+120)
            hits.append({"pages": numbers, "method": record["method"],
                         "excerpt": section[left:next_start],
                         **({"possible_split_digits": True} if re.search(r"\d[ \t]+[\d.,]|[.,][ \t]+\d", match.group()) else {})})
            if len(hits) > limit:
                break
        if len(hits) > limit:
            break
    return {"hits": hits[:limit], "truncated": len(hits) > limit,
            "unresolved_pages": sorted(scope.intersection(manifest["unresolved_pages"]))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", type=Path)
    parser.add_argument("terms", nargs="+")
    parser.add_argument("--pages")
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or any(not t.strip() or len(t) > 100 for t in args.terms):
        parser.error("Use nonempty terms up to 100 characters and a limit from 1 to 100")
    try:
        print(json.dumps(search(args.markdown, args.terms, args.pages, args.limit), ensure_ascii=False))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))

