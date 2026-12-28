"""Post-render PDF checks with pypdf.

Responsible for: page count, per-page text, required headings, embedded fonts.
Not responsible for visual quality (checked by looking at page images) or facts.
Key export: check_pdf(path, city) -> list[str] of problems; empty means pass.
Why text extraction: it proves Chinese glyphs are real text, not tofu or an image.
"""
import unicodedata

from pypdf import PdfReader

REQUIRED = ("行程安排", "交通", "住宿区域建议", "大致预算", "待客户确认", "需核实", "附录")
MAX_PAGES = 3
MIN_PAGE_CHARS = 150  # a page below this is effectively blank


def _unembedded(page):
    """Names of fonts on the page that are neither embedded nor Type3."""
    bad = []
    fonts = (page.get("/Resources") or {}).get("/Font") or {}
    for key in fonts:
        f = fonts[key].get_object()
        sub = f.get("/Subtype")
        if sub == "/Type3":
            continue
        targets = [d.get_object() for d in f.get("/DescendantFonts", [])] or [f]
        for t in targets:
            desc = (t.get("/FontDescriptor") or {}).get_object() if t.get("/FontDescriptor") else {}
            if not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                bad.append(str(f.get("/BaseFont", key)))
    return bad


def check_pdf(path, city):
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # pypdf raises several unrelated types on corrupt input
        return ["PDF cannot be opened: %s" % exc]
    errs = []
    n = len(reader.pages)
    if n != MAX_PAGES:
        errs.append("page count is %d, expected exactly %d" % (n, MAX_PAGES))
    # NFKC: macOS CJK fonts extract as Kangxi radicals (e.g. U+2F8F for 行); fold them back.
    texts = [unicodedata.normalize("NFKC", p.extract_text() or "") for p in reader.pages]
    for i, t in enumerate(texts, 1):
        if len(t.strip()) < MIN_PAGE_CHARS:
            errs.append("page %d has only %d chars of text (blank or garbled)" % (i, len(t.strip())))
    whole = "\n".join(texts)
    for h in REQUIRED:
        if h not in whole:
            errs.append("missing section heading: %s" % h)
    if city not in whole:
        errs.append("city name %s not found in extracted text" % city)
    for i, p in enumerate(reader.pages, 1):
        for name in _unembedded(p):
            errs.append("page %d: font not embedded: %s" % (i, name))
    return errs
