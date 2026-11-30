"""Prototipo: miembros de una banda a partir del texto de Wikipedia (es / en)."""
import re
import unicodedata

MEMBER_HEADING = re.compile(
    r"(?i)(miembros|integrantes|componentes|formaci[oó]n|alineaci[oó]n|members|personnel|line-?up)")
NOT_MEMBERS = re.compile(r"(?i)(l[ií]nea (del|de) tiempo|timeline|cronolog|discograf|galer|referencias|"
                         r"references|tour|gira|premio|award)")
FORMER = re.compile(r"(?i)(antiguo|antigua|anterior|former|past|pasad|early|primeros|iniciales|exmiembro|ex miembro|ex-miembro|"
                    r"ex integrante|exintegrante|excomponente|ex componente|\bex\b)")
CURRENT = re.compile(r"(?i)(actual|current|present)")
TOURING = re.compile(r"(?i)(gira|touring|session|sesi[oó]n|invitad|guest|live|en directo|apoyo|additional|adicional|temporar|temporal|other|otros|otras|contribut|colaborad|collaborat|fifth|quinto)")


def strip_markup(s):
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&ndash;", "–").replace("&mdash;", "—")
    s = re.sub(r"(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", s)
    s = re.sub(r"(?is)<!--.*?-->", "", s)
    s = re.sub(r"(?is)<small>.*?</small>", "", s)
    s = re.sub(r"(?i)\{\{\s*(small|nowrap)\s*\|([^{}]*)\}\}", lambda m: "" if re.search(r"\d", m.group(2)) else m.group(2), s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"'''?", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    return s.strip()


def first_link(s):
    m = re.search(r"\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]", s)
    return m.group(1).strip() if m else None


def split_roles(text):
    text = re.sub(r"\([^)]*\)", "", text)      # años y notas entre paréntesis
    text = re.sub(r"\s+", " ", text).strip(" .;:-–—")
    parts = re.split(r"\s*(?:,|;|/|\s+y\s+|\s+and\s+|\s+&\s+)\s*", text)
    out = []
    for p in parts:
        p = p.strip(" .;:-–—")
        if 1 < len(p) <= 40 and not re.search(r"\d{4}", p) and p.lower() not in ("etc",) \
                and not STATUS_ROLE.match(p):
            out.append(p)
    return out


def parse_line(line):
    """«* [[Nombre]] – papeles (años)» / «* Nombre: papeles» → (nombre, enlace, papeles)."""
    body = line.replace("&nbsp;", " ").replace("&ndash;", "–").replace("&mdash;", "—").lstrip("*#: ").strip()
    if not body:
        return None
    link = first_link(body)
    # El nombre termina en el primer separador fuera de corchetes.
    depth = 0
    cut = None
    paren = None
    i = 0
    while i < len(body):
        c = body[i]
        if body.startswith("[[", i) or body.startswith("{{", i):
            depth += 1; i += 2; continue
        if body.startswith("]]", i) or body.startswith("}}", i):
            depth -= 1; i += 2; continue
        if depth == 0:
            for sep in (" – ", " — ", " − ", " - ", ": ", " : ", "–", "—", "−"):
                if body.startswith(sep, i):
                    cut = (i, i + len(sep)); break
            if cut:
                break
            if c == "(" and i > 0 and paren is None:
                paren = i
        i += 1
    in_paren = False
    if cut is None and ", " in body:
        # «Nombre, voz, guitarra»: la coma separa el nombre de los papeles si lo que sigue son papeles.
        k = body.index(", ")
        if (paren is None or k < paren) and ROLE_WORD.search(strip_markup(body[k + 2:])):
            cut = (k, k + 2)
    if cut is None and paren is not None:
        # «Nombre (papeles)»: los papeles van entre paréntesis.
        cut = (paren, paren)
        in_paren = True
    name_raw, rest = (body[:cut[0]], body[cut[1]:]) if cut else (body, "")
    if in_paren:
        rest = re.sub(r"^\(|\)\s*$", "", strip_markup(rest).strip())
    name = strip_markup(name_raw).strip(" ,")
    paren = re.search(r"\(([^)]*)\)\s*$", name)
    alias = paren.group(1).strip() if paren and not re.search(r"\d", paren.group(1)) else None
    name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
    if alias:
        name = f"{name}\x00{alias}"
    if not looks_like_name(name):
        return None
    roles = split_roles(strip_markup(rest))
    # Si el enlace no es del nombre (p. ej. enlace a un instrumento), no se usa.
    if link and norm(strip_markup(f"[[{link}]]")) not in norm(strip_markup(name_raw)) and \
            norm(name) not in norm(link):
        link = None
    return name, link, roles


ROLE_WORD = re.compile(r"(?i)(voz|voces|vocal|guitar|bajo|bass|bater|drum|teclad|key|piano|percus|coros?\b|"
                       r"\bdj\b|sint|synth|viol[ií]n|violin|saxo|trompet|trumpet|flaut|flute|produc|programa|"
                       r"rap|cello|chelo|[oó]rgano|organ|arm[oó]nica|harmonica|banjo|mandolin|ukelele|ukulele|"
                       r"turntabl|platos|samples?)")
JUNK_NAME = re.compile(r"(?i)(\[\[|\]\]|\{\{|\}\}|\||=|https?:|^see\b|\bsection\b|\bsecci[oó]n\b|contributors|colaboradores|^v[ée]anse?|^list of|^lista de|^anexo|"
                       r"sources?\b|\btour\b|\bgira\b|^miembros|^members|^former|^current|^antiguos)")
STATUS_ROLE = re.compile(r"(?i)^(inactiv[oa]|inactive|hiatus|fallecid[oa]|deceased|died|retired|retirad[oa])$")


def looks_like_name(name):
    return 3 <= len(name) <= 60 and not re.search(r"\d{4}", name) and not JUNK_NAME.search(name) \
        and "," not in name and len(name.split()) <= 7 and re.search(r"[^\W\d_]", name) is not None


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", s).strip()


def members_section(text):
    """Miembros de la sección «Miembros / Band members»: lista de (nombre, enlace, papeles, antiguo)."""
    heads = list(re.finditer(r"(?m)^(={2,6})\s*(.*?)\s*\1\s*$", text))
    out = []
    for k, h in enumerate(heads):
        level = len(h.group(1))
        title = h.group(2)
        if not MEMBER_HEADING.search(title) or NOT_MEMBERS.search(title) or TOURING.search(title):
            continue
        state = True if FORMER.search(title) else (False if CURRENT.search(title) else None)
        end = len(text)
        for h2 in heads[k + 1:]:
            if len(h2.group(1)) <= level:
                end = h2.start(); break
        section = text[h.end():end]
        skipping = False
        for raw in section.split("\n"):
            line = raw.strip()
            sub = re.match(r"^(={2,6})\s*(.*?)\s*\1$", line)
            marker = None
            if sub:
                marker = sub.group(2)
            elif line.startswith(";"):
                marker = line[1:]
            elif re.match(r"^'''[^']+'''\s*:?\s*$", line) or re.match(r"^[A-Za-zÁÉÍÓÚáéíóúñ ]{3,40}:$", line):
                marker = line
            if marker is not None:
                skipping = bool(NOT_MEMBERS.search(marker) or TOURING.search(marker))
                if FORMER.search(marker):
                    state = True
                elif CURRENT.search(marker):
                    state = False
                continue
            if skipping or not line.startswith("*") or line.startswith("**"):
                continue
            p = parse_line(line)
            if p:
                out.append((*p, state))
        if out:
            break
    return out


def infobox_field(text, names):
    for n in names:
        m = re.search(r"(?is)\|\s*" + re.escape(n).replace(r"\ ", r"[ _]") + r"\s*=(.*?)(?=\n\s*\||\n\}\})", text)
        if m and m.group(1).strip():
            return m.group(1)
    return None


def infobox_names(field):
    if not field:
        return []
    field = re.sub(r"(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", field)
    items = re.split(r"(?i)<br\s*/?>|\n\*|\n|\{\{\s*(?:hlist|flatlist|plainlist|unbulleted list)\s*\|", field)
    items = [x for part in items for x in part.split("|")] if "{{" in field else items
    out = []
    for it in items:
        link = first_link(it)
        name = strip_markup(it).strip(" *,}")
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
        if looks_like_name(name):
            out.append((name, link))
    return out


CURRENT_FIELDS = ["current_members", "members", "miembros", "integrantes", "componentes", "miembros actuales"]
FORMER_FIELDS = ["past_members", "former_members", "exmiembros", "ex miembros", "ex_miembros", "antiguos miembros",
                 "exintegrantes", "ex integrantes", "ex-integrantes", "excomponentes", "miembros anteriores"]


def members_from_article(text):
    section = members_section(text)
    current = infobox_names(infobox_field(text, CURRENT_FIELDS))
    former = infobox_names(infobox_field(text, FORMER_FIELDS))
    return section, current, former


# ------------------------------------------------------------------ combinar fuentes

ROLE_EN_ES = [
    ("lead vocals", "voz principal"), ("backing vocals", "coros"), ("vocals", "voz"), ("vocal", "voz"),
    ("lead guitar", "guitarra líder"), ("rhythm guitar", "guitarra rítmica"), ("bass guitar", "bajo"),
    ("guitars", "guitarra"), ("guitar", "guitarra"), ("bass", "bajo"), ("drums", "batería"),
    ("percussion", "percusión"), ("keyboards", "teclados"), ("keyboard", "teclados"), ("piano", "piano"),
    ("synthesizers", "sintetizadores"), ("synthesizer", "sintetizador"), ("synths", "sintetizadores"),
    ("turntables", "platos"), ("programming", "programación"), ("samples", "samples"),
    ("saxophone", "saxofón"), ("trumpet", "trompeta"), ("trombone", "trombón"), ("violin", "violín"),
    ("cello", "violonchelo"), ("flute", "flauta"), ("harmonica", "armónica"), ("organ", "órgano"),
    ("rapping", "rap"), ("screamed vocals", "voces guturales"), ("unclean vocals", "voces guturales"),
    ("clean vocals", "voces limpias"), ("lyrics", "letras"), ("songwriter", "compositor"),
]


def role_to_es(r):
    low = r.lower()
    for en, es in ROLE_EN_ES:
        if low == en:
            return es
    return r


def merge(wikidata, article_es, article_en):
    """wikidata: [(id, nombre, [papeles], antiguo)]; article_*: texto o None.
    Devuelve [(nombre, enlace/id, [papeles], antiguo, fuentes)]."""
    out = []
    import difflib
    def same(a, b):
        a, b = norm(a), norm(b)
        if not a or not b:
            return False
        if a == b or (len(a) > 4 and len(b) > 4 and (a in b or b in a)):
            return True
        wa, wb = a.split(), b.split()
        # Mismo apellido y un nombre es abreviatura del otro («Oli Sykes» / «Oliver Sykes»).
        if len(wa) >= 2 and len(wb) >= 2 and wa[-1] == wb[-1] and \
                (wa[0].startswith(wb[0]) or wb[0].startswith(wa[0])) and min(len(wa[0]), len(wb[0])) >= 3:
            return True
        return difflib.SequenceMatcher(None, a, b).ratio() >= 0.88
    def find(names, link):
        for e in out:
            known = e["names"] + ([e["link"]] if e.get("link") else [])
            if any(same(x, y) for x in names + ([link] if link else []) for y in known):
                return e
        return None
    for qid, name, roles, former in wikidata:
        out.append(dict(name=name, names=[name], id=qid, link=None, roles=list(roles), former=former, src={"wd"}))
    for lang, text in (("es", article_es), ("en", article_en)):
        if not text:
            continue
        section, cur, past = members_from_article(text)
        rows = [(n, l, r, f) for n, l, r, f in section]
        rows += [(n, l, [], False) for n, l in cur] + [(n, l, [], True) for n, l in past]
        for name, link, roles, former in rows:
            names = name.split("\x00")
            name = names[0]
            e = find(names, link)
            roles = [role_to_es(x) for x in roles]
            if e is None:
                e = dict(name=name, names=list(names), id=None, link=link, roles=[], former=former, src=set())
                out.append(e)
            e["src"].add(lang)
            e["seen"] = True
            if e["name"] == e["name"].lower() and name != name.lower() and norm(name) == norm(e["name"]):
                e["name"] = name
            e["names"] += [x for x in names if x not in e["names"]]
            if not e["roles"] and roles:
                e["roles"] = roles
            if e["link"] is None and link:
                e["link"] = link
            if former is not None and "wd_end" not in e["src"] and lang in ("es", "en") and section:
                # La sección de miembros de Wikipedia dice si es actual o antiguo.
                if any(norm(name) == norm(s[0].split("\x00")[0]) for s in section):
                    e["former"] = former
    return out


def instruments_from_article(text):
    field = infobox_field(text, ["instrumento", "instrumentos", "instrument", "instruments"])
    if not field:
        return []
    flat = re.sub(r"(?i)<br\s*/?>", ",", field)
    flat = re.sub(r"(?i)\{\{\s*(hlist|flatlist|plainlist|ubl|unbulleted list)\s*\|", "", flat)
    flat = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", flat).replace("}}", "")
    flat = re.sub(r"[|*•]", ",", flat)
    out = []
    for r in split_roles(strip_markup(flat)):
        r = role_to_es(r)
        if r not in out:
            out.append(r)
    return out[:5]
