"""Prueba de calidad de los miembros de bandas (Wikidata + Wikipedia es/en) sobre una muestra.
Escribe qa/miembros.md. Se ejecuta en GitHub (qa.yml)."""
import json, os, time, urllib.parse, urllib.request
import generar as g
from miembros import merge

UA = g.UA
muestra = json.load(open("qa_muestra.json"))
ids = list(muestra)


def wikitexts(lang, titles):
    out = {}
    for k in range(0, len(titles), 20):
        part = titles[k:k + 20]
        q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                                    "format": "json", "formatversion": "2", "redirects": "1", "titles": "|".join(part)})
        for i in range(5):
            try:
                req = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{q}", headers={"User-Agent": UA})
                d = json.load(urllib.request.urlopen(req, timeout=60))
                break
            except Exception:
                time.sleep(10 * (i + 1))
        else:
            continue
        red = {r["from"]: r["to"] for r in d["query"].get("redirects", [])}
        pages = {p["title"]: p for p in d["query"]["pages"]}
        for t in part:
            p = pages.get(red.get(t, t))
            if p and "revisions" in p:
                out[t] = p["revisions"][0]["slots"]["main"]["content"]
        time.sleep(1)
    return out


texts = {l: wikitexts(l, [v["titles"][l] for v in muestra.values() if l in v["titles"]]) for l in ("es", "en")}

vals = " ".join("wd:" + i for i in ids)
wd = {i: {} for i in ids}
for x in g.sparql(f"""SELECT ?b ?m ?l ?fin ?r ?rl WHERE {{ VALUES ?b {{ {vals} }} hint:Query hint:optimizer "None".
    ?b p:P527 ?st. ?st ps:P527 ?m.
    OPTIONAL {{ ?m rdfs:label ?l FILTER(LANG(?l) IN ("es","mul","en")) }}
    OPTIONAL {{ ?st pq:P582 ?fin }}
    OPTIONAL {{ ?st pq:P2868|pq:P3831 ?r. ?r rdfs:label ?rl FILTER(LANG(?rl) = "es") }} }}"""):
    b, m = g.qid(x["b"]["value"]), g.qid(x["m"]["value"])
    e = wd[b].setdefault(m, dict(name=None, former=False, roles=set()))
    if "l" in x and (e["name"] is None or x["l"].get("xml:lang") == "es"):
        e["name"] = x["l"]["value"]
    if "fin" in x:
        e["former"] = True
    if "rl" in x:
        e["roles"].add(x["rl"]["value"])

filas, tot = [], dict(bandas=0, con_miembros_wd=0, con_miembros=0, miembros_wd=0, miembros=0, con_papel=0,
                      antiguos_wd=0, antiguos=0)
for i in ids:
    v = muestra[i]
    wdm = [(m, e["name"] or m, sorted(e["roles"]), e["former"]) for m, e in wd[i].items()]
    es = texts["es"].get(v["titles"].get("es", ""))
    en = texts["en"].get(v["titles"].get("en", ""))
    res = merge(wdm, es, en)
    tot["bandas"] += 1
    tot["con_miembros_wd"] += bool(wdm)
    tot["con_miembros"] += bool(res)
    tot["miembros_wd"] += len(wdm)
    tot["miembros"] += len(res)
    tot["con_papel"] += sum(1 for e in res if e["roles"])
    tot["antiguos_wd"] += sum(1 for m in wdm if m[3])
    tot["antiguos"] += sum(1 for e in res if e["former"])
    filas.append((v["name"], len(wdm), res))

pct = lambda a, b: f"{100 * a / max(b, 1):.0f} %"
L = ["# Prueba de calidad: miembros de bandas", "",
     f"- Bandas de la muestra: {tot['bandas']}",
     f"- Con miembros: solo Wikidata {pct(tot['con_miembros_wd'], tot['bandas'])} → combinado {pct(tot['con_miembros'], tot['bandas'])}",
     f"- Miembros en total: solo Wikidata {tot['miembros_wd']} → combinado {tot['miembros']}",
     f"- Antiguos miembros: solo Wikidata {tot['antiguos_wd']} → combinado {tot['antiguos']}",
     f"- Miembros con papel: {pct(tot['con_papel'], tot['miembros'])}", "", "## Detalle", ""]
for name, n_wd, res in filas:
    L.append(f"### {name} (Wikidata: {n_wd})")
    for e in res:
        L.append(f"- {'(antiguo) ' if e['former'] else ''}{e['name']}: {', '.join(e['roles']) or '—'} "
                 f"[{'+'.join(sorted(e['src']))}]")
    L.append("")
os.makedirs("qa", exist_ok=True)
open("qa/miembros.md", "w").write("\n".join(L))
print("\n".join(L[:8]))
