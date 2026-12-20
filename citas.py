"""Extrae citas de músicos de Wikiquote evitando letras de canciones (D1)."""
import re, html

SONG = re.compile(r"\b(songs?|lyrics?|canci[oó]n|canciones|letras?|canzon[ei]|testo|testi|chansons?|paroles|lied|lieder|songtext|can[cç][aã]o|can[cç][oõ]es|album|álbum|albums|single|track|tracks|réf chanson|réf album|cancionero|verso|versos|in song|liner notes|poem|poema|poesia|poésie|gedicht|texto de|texte de|text von|testo di|estribillo|estrofas?|refrain|ritornello|chorus|strophe|couplet)\b", re.I)
PRESS = re.compile(r"(interview|entrevista|intervista|entretien|entrevue|magazine|revista|zeitschrift|rivista|newspaper|peri[oó]dico|diario|jornal|giornale|journal|zeitung|rolling stone|nme|kerrang|spin|billboard|guitar world|playboy|guardian|times|mtv|bbc|radio|r[aá]dio|television|televisi[oó]n|televis[aã]o|fernsehen|televisione|tv|documentar|documental|dokumentation|documentário|documentaire|speech|discurso|rede\b|discorso|discours|press conference|conferencia de prensa|rueda de prensa|pressekonferenz|conferenza stampa|autobiograph|autobiograf|memoir|memorias|mémoires|twitter|tweet|instagram|facebook|blog|podcast|https?://|\bisbn\b|chronicles)", re.I)
BAD_SECTION = re.compile(r"(lyric|song|canci|cancion|verso|canzon|testi|chanson|parole|lied|songtext|can[cç]|album|álbum|misattribut|disputed|dubious|attributed|atribuid|attribu|zugeschrieben|attribuit|unsourced|sin fuente|ohne quelle|unbelegt|sans source|senza fonte|sem fonte|about|sobre|über|bezug|sur |à propos|su |citazioni su|quotes about|stage banter|see also|véase|siehe|voir aussi|vedi anche|ver também|external|enlaces|weblinks|liens|collegamenti|ligações|referenc|referências|note|notas|bibliograf|filmograf|altri progetti|other)", re.I)

def strip_markup(s):
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    for _ in range(3):
        s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", s)
    s = re.sub(r"\[https?://\S+\]", "", s)
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def refs(s):
    return " ".join(re.findall(r"<ref[^>]*>(.*?)</ref>", s, flags=re.S))

def split_templates(text, names):
    """Devuelve [(params_dict, start, end)] de las plantillas con esos nombres (anidadas permitidas)."""
    out = []
    low = text.lower()
    for name in names:
        i = 0
        while True:
            i = low.find("{{" + name.lower(), i)
            if i < 0: break
            depth, j = 0, i
            while j < len(text):
                if text.startswith("{{", j): depth += 1; j += 2; continue
                if text.startswith("}}", j):
                    depth -= 1; j += 2
                    if depth == 0: break
                    continue
                j += 1
            body = text[i + 2:j - 2]
            parts, d, cur = [], 0, ""
            k = 0
            while k < len(body):
                if body.startswith("{{", k) or body.startswith("[[", k): d += 1; cur += body[k:k+2]; k += 2; continue
                if body.startswith("}}", k) or body.startswith("]]", k): d -= 1; cur += body[k:k+2]; k += 2; continue
                if body[k] == "|" and d == 0: parts.append(cur); cur = ""; k += 1; continue
                cur += body[k]; k += 1
            parts.append(cur)
            params = {}
            for idx, p in enumerate(parts[1:]):
                if "=" in p.split("\n")[0] or re.match(r"\s*[\w ]+\s*=", p):
                    key, _, v = p.partition("=")
                    params[key.strip().lower()] = v.strip()
                else:
                    params[str(idx + 1)] = p.strip()
            out.append((params, i, j))
            i = j
    return sorted(out, key=lambda t: t[1])

def sections_at(text):
    """Lista de (posición, ruta de títulos) para saber en qué sección está cada cita."""
    marks = [(0, [])]
    stack = []
    for m in re.finditer(r"^(={2,6})\s*(.*?)\s*\1\s*$", text, flags=re.M):
        lvl = len(m.group(1))
        stack = [t for t in stack if t[0] < lvl] + [(lvl, m.group(2))]
        marks.append((m.start(), [t[1] for t in stack]))
    return marks

def path_for(marks, pos):
    p = []
    for start, path in marks:
        if start <= pos: p = path
        else: break
    return p

def section_ok(path):
    for h in path:
        if re.search(r"''|<i>", h): return False   # títulos en cursiva = discos/canciones/obras
        if BAD_SECTION.search(h + " "): return False
    return True

SENSITIVE = re.compile(r"(\bgays?\b|schwul|\bgai\b|homosex|lesbi|\bjew|jüd|judí|judeu|\bjuif|ebre[oi]|nazi|hitler|\brap(e|ed|ing)\b|viola(r|da|ción)|vergewalt|stupr|estupr|suicid|selbstmord|\bkill|\bmat(ar|é|aron)\b|töte|uccid|\btuer\b|\bdrug|droga|drogue|heroin|hero[ií]na|cocain|coca[ií]na|kokain|\bsex|fuck|shit|\bmerd|mierda|scheiß|scheiss|pussy|nigg|\bnegr[oa]s?\b|nègre|racis|rassis|razzis|bitch|\bputa|\bhure|putain|whore|\bdick|\bcock|porn)", re.I)

def good_text(q):
    if "//" in q or q.count('"') % 2 or q.count("«") != q.count("»"): return False
    if not (40 <= len(q) <= 260): return False
    if re.search(r"<br|<poem|\n| / ", q): return False
    if not re.search(r"[.!?…»\"”]$", q): return False
    return True

def _norm(t):
    return " " + re.sub(r"[^\w]+", " ", t.lower()).strip() + " "


def extract(lang, wikitext, name, works=()):
    """[works]: títulos de discos del artista. Si la fuente de una cita nombra uno, la cita sale
    de ese disco (es letra) y se descarta: caso Jacques Brel, «texto de Les Marquises» (20/12/2026)."""
    out = []
    nombre = _norm(name)
    works_set = {w for w in (_norm(t) for t in works if len(t.strip()) >= 4) if w != nombre}
    marks = sections_at(wikitext)
    def add(raw, source, pos):
        path = path_for(marks, pos)
        if not section_ok(path): return
        if re.search(r"<br|<poem", raw, re.I): return
        q = strip_markup(raw).strip(" «»\"“”„").strip()
        q = re.sub(r"^[«\"“„]|[»\"”]$", "", q).strip()
        q = re.sub(r"[»\"”]+(?=[.!?…]*$)", "", q).strip()
        q = re.sub(r"([.!?…])\.$", r"\1", q)
        src = strip_markup(source) if source else ""
        if not src or SONG.search(source) or SONG.search(src): return
        if not PRESS.search(source): return
        # «Menciones en GLibros» (búsqueda de Google Libros): no dice de dónde sale la frase; muchas
        # son letras (Sabina, 20/12/2026).
        if re.search(r"tbm=bks|menciones\]?\s+en\s+glibros", source, re.I): return
        # La fuente empieza por un título en cursiva (la obra: «''Óleo de mujer con sombrero''. Citado
        # por…») y no nombra prensa, entrevista ni nada parecido: es una canción o un poema.
        if re.match(r"\s*(<ref[^>]*>)?\s*\[*\s*''", source) and not PRESS.search(re.sub(r"https?://\S+", "", source)): return
        # Solo cuenta si el título va en cursiva en la fuente (así se citan las obras): evita
        # falsos positivos con discos que se llaman como el artista («Madonna») o palabras comunes.
        cursivas = {_norm(strip_markup(m)) for m in re.findall(r"''([^']{2,120})''", source or "")}
        if cursivas & works_set: return
        if not good_text(q + ("." if q and q[-1].isalnum() else "")): return
        if q and q[-1].isalnum(): q += "."
        out.append({"q": q, "src": src[:200], "sec": " / ".join(strip_markup(h) for h in path)})
    if lang in ("fr", "pt"):
        names = ["citation", "Citation"] if lang == "fr" else ["Citação temática", "Citação"]
        tpls = split_templates(wikitext, names)
        for idx, (p, s, e) in enumerate(tpls):
            raw = p.get("citation") or p.get("citação") or p.get("1") or ""
            after = wikitext[e:e + 600]
            nxt = tpls[idx + 1][1] if idx + 1 < len(tpls) else len(wikitext)
            after = wikitext[e:min(nxt, e + 600)]
            if lang == "fr":
                m = re.search(r"\{\{Réf[^\n]*", after)
                source = after[:after.find("\n\n")] if "\n\n" in after else after
            else:
                source = " ".join(p.get(k, "") for k in ("fonte", "data", "nota"))
            if p.get("autor") and strip_markup(p["autor"]).lower() not in name.lower() and name.lower() not in strip_markup(p["autor"]).lower():
                continue
            add(raw, source, s)
        return out
    lines = wikitext.split("\n")
    pos = 0
    i = 0
    offs = []
    for ln in lines: offs.append(pos); pos += len(ln) + 1
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^\*(?!\*)", ln):
            raw = ln[1:]
            src_lines = []
            j = i + 1
            while j < len(lines) and (lines[j].startswith("**") or lines[j].startswith(":") or lines[j].startswith("*:")):
                src_lines.append(lines[j]); j += 1
            source = refs(raw) + " " + " ".join(src_lines)
            if lang == "de":
                m = re.search(r"\s[-–—]\s*(.+)$", raw)
                if m: source += " " + m.group(1); raw = raw[:m.start()]
            if lang == "it":
                # la línea ":''original''" no es la fuente
                source = refs(raw) + " " + " ".join(l for l in src_lines if l.startswith("**"))
            add(raw, source, offs[i])
            i = j
        else:
            i += 1
    return out
