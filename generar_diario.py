"""Prepara datos/diario.json.gz: cita del día (Wikiquote) y curiosidad del día (Wikipedia) (D27).

- Citas: páginas de Wikiquote (6 idiomas) de los músicos de datos/artistas.tsv.gz. Solo frases
  con fuente de entrevista, prensa, discurso, libro o web; nunca letras de canciones (D1).
- Curiosidades: «Did you know…?» de la Wikipedia en inglés (archivo desde 2004) cuyo protagonista
  (el enlace en negrita) es un artista de la lista.
Todo se baraja con una semilla fija: mismo orden en todos los móviles; cada día sale el siguiente.
"""
import gzip, json, random, re, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from citas import extract
from dyk import hooks, clean, protected

UA = "AppMusicaDatos/1.0 (https://github.com/Torpaz95/appmusica-datos)"
LANGS = ["en", "es", "de", "fr", "it", "pt"]
MAX_PER_ARTIST = 8          # para que no salga siempre el mismo músico
MIN_FAME_QUOTE = 5          # citas solo de músicos con artículo en al menos 5 Wikipedias
CACHE = {}                  # url -> texto (en pruebas se rellena con respuestas ya descargadas)

def get(url):
    if url in CACHE: return CACHE[url]
    for t in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8")
        except Exception as e:
            code = getattr(e, "code", None)
            if code == 404: return None
            time.sleep(min(120, 4 * (t + 1) * (4 if code == 429 else 1)))
    return None

def get_all(urls):
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(urls, ex.map(get, urls)))

def parse_url(host, page):
    return f"https://{host}/w/api.php?action=parse&format=json&prop=wikitext&redirects=1&page=" + urllib.parse.quote(page, safe="")

def sparql_wikiquote(lang):
    q = f'SELECT ?item ?page WHERE {{ ?s schema:about ?item; schema:isPartOf <https://{lang}.wikiquote.org/>; schema:name ?page . }}'
    return "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)

def wikitext(body):
    if not body: return None
    j = json.loads(body)
    return j.get("parse", {}).get("wikitext", {}).get("*")

def main(out_path="datos/diario.json.gz"):
    names, fame = {}, {}
    for line in gzip.open("datos/artistas.tsv.gz", "rt", encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if not f[0].startswith("Q"): continue
        names[f[0]] = f[3]
        fame[f[0]] = int(f[2]) if f[2].isdigit() else 0
    print("artistas", len(names), flush=True)
    # Títulos de discos de cada artista (lista de discos, D35), para descartar letras (citas.extract).
    works = {}
    try:
        f = gzip.open("datos/discos.tsv.gz", "rt", encoding="utf-8")
        cab = f.readline().rstrip("\n").split("\t")
        for line in f:
            c = dict(zip(cab, line.rstrip("\n").split("\t")))
            tits = [t.split("=", 1)[1] for t in c.get("titulos", "").split("|") if "=" in t]
            for a in c.get("artistas", "").split("|"):
                works.setdefault(a, set()).update(tits)
    except FileNotFoundError:
        pass
    print("artistas con discos", len(works), flush=True)

    # ---- Citas ----
    citas, informe = {}, {}
    for lang in LANGS:
        body = get(sparql_wikiquote(lang))
        pages = {r["item"]["value"].rsplit("/", 1)[1]: r["page"]["value"] for r in json.loads(body)["results"]["bindings"]}
        pages = {q: p for q, p in pages.items() if q in names and fame[q] >= MIN_FAME_QUOTE}
        bodies = get_all([parse_url(f"{lang}.wikiquote.org", p) for p in pages.values()])
        pool = []
        for qid, page in pages.items():
            w = wikitext(bodies.get(parse_url(f"{lang}.wikiquote.org", page)))
            if not w: continue
            found = extract(lang, w, names[qid], works.get(qid, ()))
            seen = set()
            for c in found[:MAX_PER_ARTIST]:
                if c["q"] in seen: continue
                seen.add(c["q"])
                pool.append([qid, c["q"], page, c["src"], c["sec"]])
        random.Random(f"citas-{lang}").shuffle(pool)
        citas[lang] = pool
        informe[lang] = {"paginas": len(pages), "citas": len(pool), "artistas": len({c[0] for c in pool})}
        print(lang, informe[lang], flush=True)

    # ---- Curiosidades ----
    months = "January February March April May June July August September October November December".split()
    urls = [parse_url("en.wikipedia.org", f"Wikipedia:Recent additions/{y}/{m}") for y in range(2004, 2100) for m in months
            if (y, months.index(m)) <= (time.gmtime().tm_year, time.gmtime().tm_mon - 1)]
    arch = get_all(urls)
    raw_hooks, titles = [], set()
    for u in urls:
        w = wikitext(arch.get(u))
        if not w: continue
        for raw, bold in hooks(w):
            raw_hooks.append((raw, bold)); titles.update(bold)
    print("ganchos", len(raw_hooks), "títulos", len(titles), flush=True)
    # Título del artículo -> elemento de Wikidata (siguiendo redirecciones).
    title_q = {}
    tl = sorted(titles)
    qurls = ["https://en.wikipedia.org/w/api.php?action=query&format=json&prop=pageprops&ppprop=wikibase_item&redirects=1&titles="
             + urllib.parse.quote("|".join(tl[i:i + 50]), safe="") for i in range(0, len(tl), 50)]
    for body in get_all(qurls).values():
        if not body: continue
        j = json.loads(body).get("query", {})
        back = {}
        for k in ("normalized", "redirects"):
            for r in j.get(k, []): back.setdefault(r["to"], []).append(r["from"])
        for p in j.get("pages", {}).values():
            q = p.get("pageprops", {}).get("wikibase_item")
            if not q: continue
            todo = [p["title"]]
            while todo:
                t = todo.pop(); title_q[t] = q; todo += back.get(t, [])
    facts, seen = [], set()
    for raw, bold in raw_hooks:
        subj = [title_q.get(b) or title_q.get(b[:1].upper() + b[1:]) for b in bold]
        subj = [q for q in subj if q in names]
        if not subj: continue
        text = clean(raw)
        if not text.endswith("?") or not (40 <= len(text) <= 300): continue
        key = text.lower()
        if key in seen: continue
        seen.add(key)
        facts.append([subj[0], "Did you know that " + text, next(b for b in bold if title_q.get(b) == subj[0] or title_q.get(b[:1].upper() + b[1:]) == subj[0]),
                      [t for t in protected(raw) if t in text]])
    random.Random("curiosidades").shuffle(facts)
    informe["curiosidades"] = {"total": len(facts), "artistas": len({f[0] for f in facts})}
    print(informe["curiosidades"], flush=True)

    # Informe para revisar a mano (muestras de cada lista).
    rnd = random.Random(0)
    with open("qa/diario.md", "w", encoding="utf-8") as f:
        f.write("# Cita y curiosidad del día: informe\n\n```\n" + json.dumps(informe, ensure_ascii=False, indent=1) + "\n```\n")
        for lang, pool in citas.items():
            f.write(f"\n## Citas ({lang}): 40 al azar\n\n")
            for c in rnd.sample(pool, min(40, len(pool))):
                f.write(f"- **{names[c[0]]}**: {c[1]}  \n  _Fuente:_ {c[3]} · _Sección:_ {c[4]}\n")
        f.write("\n## Curiosidades: 60 al azar\n\n")
        for c in rnd.sample(facts, min(60, len(facts))):
            f.write(f"- **{names[c[0]]}** ({c[2]}): {c[1]}\n")

    data = {"fecha": time.strftime("%Y-%m-%d"),
            "citas": {l: [[c[0], c[1], c[2]] for c in v] for l, v in citas.items()},
            "curiosidades": facts}
    with gzip.open(out_path, "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    return citas, facts, informe

if __name__ == "__main__":
    main()
