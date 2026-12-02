"""Prueba de calidad de «en activo / separación» en TODAS las bandas de la lista.

Para cada grupo de datos/artistas.tsv.gz guarda la separación de Wikidata (P576) y el campo
«años en activo» de la ficha de sus artículos en inglés y español. El resultado
(qa/anios.tsv.gz) se analiza después con la lógica de la app."""
import gzip, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "AppMusicaDatos/1.0 (https://github.com/Torpaz95/appmusica-datos)"
NAMES = ["years_active", "años activo", "años_activo", "años de actividad", "período de actividad", "tiempo"]

bands = []
with gzip.open("datos/artistas.tsv.gz", "rt", encoding="utf-8") as f:
    next(f)
    for line in f:
        p = line.rstrip("\n").split("\t")
        if p[1] == "g":
            bands.append((p[0], p[3]))
print(len(bands), "grupos", flush=True)


def get(url, data=None):
    for t in range(10):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except Exception as e:
            code = getattr(e, "code", None)
            time.sleep(min(180, 5 * (t + 1) * (4 if code == 429 else 1)))
    raise RuntimeError("fallo " + url[:120])


def year(c):
    try:
        return int(c["mainsnak"]["datavalue"]["value"]["time"][1:5])
    except Exception:
        return None


def infobox_field(text):
    """Igual que infoboxField de la app."""
    import re
    clean = re.sub(r"(?s)<!--.*?-->", "", text)
    clean = re.sub(r"(?s)<ref[^>]*/>", "", clean)
    clean = re.sub(r"(?s)<ref[^>]*>.*?</ref>", "", clean)
    m = re.search(r"\|\s*(" + "|".join(re.escape(n) for n in NAMES) + r")\s*=", clean, re.I)
    if not m:
        return None
    out, i, braces, brackets = [], m.end(), 0, 0
    while i < len(clean):
        pair = clean[i:i + 2]
        if pair == "{{":
            braces += 1; out.append(pair); i += 2; continue
        if pair == "}}":
            if braces == 0:
                break
            braces -= 1; out.append(pair); i += 2; continue
        if pair == "[[":
            brackets += 1; out.append(pair); i += 2; continue
        if pair == "]]":
            if brackets > 0:
                brackets -= 1
            out.append(pair); i += 2; continue
        if clean[i] == "|" and braces == 0 and brackets == 0:
            break
        out.append(clean[i]); i += 1
    return "".join(out).strip()


def fields(lang, titles):
    out = {}
    if not titles:
        return out
    params = {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
              "titles": "|".join(titles), "redirects": 1, "format": "json", "formatversion": 2}
    cont = {}
    while True:
        j = get(f"https://{lang}.wikipedia.org/w/api.php", urllib.parse.urlencode({**params, **cont}).encode())
        q = j.get("query", {})
        alias = {}
        for k in ("normalized", "redirects"):
            for n in q.get(k, []):
                alias[n["to"]] = alias.get(n["from"], n["from"])
        for pg in q.get("pages", []):
            if "revisions" not in pg:
                continue
            orig = pg["title"]
            while orig in alias:
                orig = alias[orig]
            out[orig] = infobox_field(pg["revisions"][0]["slots"]["main"]["content"]) or ""
        if "continue" not in j:
            return out
        cont = j["continue"]


def batch(chunk):
    j = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
        "action": "wbgetentities", "ids": "|".join(b[0] for b in chunk), "props": "claims|sitelinks",
        "sitefilter": "enwiki|eswiki", "format": "json"}))
    ents = j.get("entities", {})
    rows = []
    for qid, name in chunk:
        e = ents.get(qid, {})
        sl = e.get("sitelinks", {})
        rows.append({"id": qid, "name": name,
                     "p576": [y for y in (year(c) for c in e.get("claims", {}).get("P576", [])) if y],
                     "en_t": sl.get("enwiki", {}).get("title"), "es_t": sl.get("eswiki", {}).get("title")})
    en = fields("en", [r["en_t"] for r in rows if r["en_t"]])
    es = fields("es", [r["es_t"] for r in rows if r["es_t"]])
    for r in rows:
        r["en"] = en.get(r["en_t"]) if r["en_t"] else None
        r["es"] = es.get(r["es_t"]) if r["es_t"] else None
    return rows


chunks = [bands[i:i + 50] for i in range(0, len(bands), 50)]
os.makedirs("qa", exist_ok=True)
done = 0
with gzip.open("qa/anios.jsonl.gz", "wt", encoding="utf-8") as f, ThreadPoolExecutor(4) as ex:
    for rows in ex.map(batch, chunks):
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        done += 1
        if done % 40 == 0:
            print(done * 50, "de", len(bands), flush=True)
print("FIN", flush=True)
