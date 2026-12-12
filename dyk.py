import re, html
GRIM = re.compile(r"\b(suicide|suicid|murder|murdered|killed himself|killed herself|rape|raped|overdose|overdosed|sexual abuse|molest|paedophil|pedophil|self-harm|lynch|massacre|execut)", re.I)

def hooks(wikitext):
    for ln in wikitext.split("\n"):
        m = re.match(r"^\*\s*(?:\.\.\.|…)\s*that\s+(.*)$", ln)
        if not m: continue
        raw = m.group(1).strip()
        bold = re.findall(r"'''+\s*\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]", raw)
        yield raw, [b.strip() for b in bold]

def clean(raw):
    s = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    s = re.sub(r"''\s*\((?:pictured|left|right|centre|center|top|bottom|above|below)[^)]*\)\s*''", "", s, flags=re.I)
    s = re.sub(r"\((?:pictured|left|right|centre|center)[^)]*\)", "", s, flags=re.I)
    for _ in range(3): s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", s)
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.?])", r"\1", s)
    return s
