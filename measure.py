import argparse, json, math
from pathlib import Path
import fitz
from PIL import Image
def billing_image_tokens(w,h,detail='high'):
    # OpenAI's published gpt-5.6-sol patch accounting rules; not ChatGPT's usage meter.
    limit=2048 if detail=='high' else 65535
    budget=2500 if detail=='high' else None
    ratio=min(1,limit/max(w,h))
    w,h=round(w*ratio),round(h*ratio)
    def patches(w,h): return math.ceil(w/32)*math.ceil(h/32)
    if budget and patches(w,h)>budget:
        s=math.sqrt(32**2*budget/(w*h))
        s*=min(math.floor(w*s/32)/(w*s/32),math.floor(h*s/32)/(h*s/32))
        w,h=math.floor(w*s+1e-8),math.floor(h*s+1e-8)
    return math.ceil(patches(w,h)*1.2-1e-8)
def tokens(text):
    import tiktoken
    return len(tiktoken.get_encoding('o200k_base').encode(text,disallowed_special=()))
def page_costs(pdf,dpi):
    with fitz.open(pdf) as f:
        return [billing_image_tokens(math.ceil(p.rect.width*dpi/72),math.ceil(p.rect.height*dpi/72)) for p in f]
def calc(pdf, md):
    m=json.loads(md.with_suffix(md.suffix+'.json').read_text(encoding='utf-8'))
    vinv=md.with_suffix('.visual')
    v=json.loads((vinv/'inventory.json').read_text(encoding='utf-8'))
    if m['source_sha256'] != v['source_sha256']:
        raise ValueError('Markdown and visual inventory belong to different source PDFs')
    import hashlib
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != m['source_sha256']:
        raise ValueError('Source PDF does not match manifest')
    if hashlib.sha256(md.read_bytes()).hexdigest() != m['markdown_sha256']:
        raise ValueError('Markdown does not match manifest')
    if v.get('overview_error') or m['unresolved_pages']:
        raise ValueError('Unresolved pages or missing overviews: not a complete comparison')
    if m['settings']['pages'] != list(range(1, m['source_pages'] + 1)) or v['selected_pages'] != m['settings']['pages']:
        raise ValueError('This benchmark requires complete-document extraction')
    page_bills=page_costs(pdf,144)
    b=sum(page_bills)
    b_72=sum(page_costs(pdf,72))
    native_count=tokens(md.read_text(encoding='utf-8'))
    overhead=0
    for s in v['overview_sheets']:
        with Image.open(vinv/s['file']) as im: overhead+=billing_image_tokens(*im.size)
    count=len(v['visual_candidates'])
    # Sensitivity: additional page images reviewed in a full-document workflow.
    candidate_bills=[page_bills[i-1] for i in v['visual_candidates']]
    k10=math.ceil(count*.10) if count else 0
    k25=math.ceil(count*.25) if count else 0
    detail10=sum(sorted(candidate_bills,reverse=True)[:k10])
    detail25=sum(sorted(candidate_bills,reverse=True)[:k25])
    base=native_count+overhead
    results={'pages':len(page_bills),'native_or_ocr_methods':m['methods'],'candidate_pages':count,'overview_sheets':len(v['overview_sheets']),
        'baseline_image_tokens_144dpi':b,'baseline_image_tokens_72dpi':b_72,'markdown_tokens_o200k':native_count,'overview_image_tokens_estimated':overhead,
        'hybrid_overview_total':base,'saving_overview_pct':100*(1-base/b),
        'hybrid_10pct_detail_pages':k10,'hybrid_10pct_detail_total':base+detail10,'saving_10pct_detail_pct':100*(1-(base+detail10)/b),
        'hybrid_25pct_detail_pages':k25,'hybrid_25pct_detail_total':base+detail25,'saving_25pct_detail_pct':100*(1-(base+detail25)/b),
        'hybrid_all_candidate_detail_total':base+sum(candidate_bills),'saving_all_candidate_detail_pct':100*(1-(base+sum(candidate_bills))/b)}
    # Use the same pixel bounds as 144 dpi detail rendering, including full fallbacks.
    detail = 0
    full_pages = 0
    with fitz.open(pdf) as doc:
        for entry in v["pages"]:
            n = entry["page"]
            if n not in v["visual_candidates"]:
                continue
            if not entry["regions"]:
                full_pages += 1
                detail += page_bills[n-1]
                continue
            for box in entry["regions"]:
                rect = (fitz.Rect(box) & doc[n-1].rect) * fitz.Matrix(2, 2)
                detail += billing_image_tokens(rect.irect.width, rect.irect.height)
    results.update(region_fallback_pages=full_pages, hybrid_all_region_detail_total=base+detail,
                   saving_all_region_detail_pct=100*(1-(base+detail)/b))
    return results


def main():
    parser=argparse.ArgumentParser(description="Estimate same-scope full-page versus hybrid input token costs; not measured API billing.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("markdown", type=Path, help="Markdown output from preprocess.py, with its sidecars")
    args=parser.parse_args()
    result=calc(args.pdf, args.markdown)
    print(json.dumps({"measurement_scope": "Markdown tokenizer count; image token estimates from prior GPT-5.6 Sol high-detail rules; excludes overhead and output; not actual API or ChatGPT usage", "result": result}, indent=2))

if __name__ == "__main__":
    main()
