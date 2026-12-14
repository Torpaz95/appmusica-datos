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


def protected(raw):
    """Títulos y nombres que no se deben traducir: lo que va en cursiva (''Silk Worms''), entre
    comillas ("I Only Have Eyes for You") o en negrita (el artista). La app los deja tal cual al
    traducir (caso «gusanos de seda», 14/12/2026)."""
    out = []
    for m in re.finditer(r"'''+(.+?)'''+", raw):
        out.append(clean(m.group(1)))
    sin_negrita = re.sub(r"'''+(.+?)'''+", r"\1", raw)
    for m in re.finditer(r"''(.+?)''", sin_negrita):
        out.append(clean(m.group(1)))
    for m in re.finditer(r'"([^"]{2,80})"', clean(raw)):
        out.append(m.group(1).strip())
    res = []
    for t in out:
        t = t.strip(" ,.;:")
        if len(t) >= 2 and t not in res and any(c.isalpha() for c in t):
            res.append(t)
    return res
