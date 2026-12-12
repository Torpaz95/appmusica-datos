"""
Lista de discos para el buscador de la app (D33 y D35).

Sale de Wikidata, con las mismas reglas que la discografía de la app:
- de un tipo de disco (álbum, de estudio, en directo, recopilatorio, EP, banda sonora…), sin vídeos;
- con algún intérprete (P175) que esté en la lista de artistas (datos/artistas.tsv.gz);
- con 1 o 2 intérpretes como mucho (fuera los recopilatorios de muchos artistas);
- con artículo en la Wikipedia de alguno de los 6 idiomas de la app (las redirecciones no cuentan:
  enlaces con la insignia «sitelink to redirect», caso LP Underground XIV).

Salida:
  datos/discos.tsv.gz      una línea por disco (ver CABECERA)
  datos/meta_discos.json   fecha y cifras
  datos/informe_discos.md  informe con cifras y ejemplos

Uso: python generar_discos.py [--prueba]
"""

import gzip
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from generar import SALIDA, qid, sparql

IDIOMAS = ["en", "es", "de", "fr", "it", "pt"]
WIKIS = {f"https://{l}.wikipedia.org/": l for l in IDIOMAS}

STUDIO, LIVE, EP, SOUNDTRACK, VIDEO = "Q208569", "Q209939", "Q169930", "Q4176708", "Q10590726"
COMPILATIONS = {"Q222910", "Q1366112", "Q2635894"}
# Igual que ALBUM_TYPES de AlbumRepository.kt.
TIPOS = ["Q482994", STUDIO, LIVE, "Q222910", "Q1366112", "Q2635894", EP, SOUNDTRACK, "Q217199",
         "Q1754581", "Q24672043", "Q55850593"]
CABECERA = ["id", "fama", "artistas", "anio", "tipo", "titulos"]
LOTE_ARTISTAS = 300
LOTE_DISCOS = 400


def tipo_letra(tipos):
    if LIVE in tipos:
        return "L"
    if tipos & COMPILATIONS:
        return "C"
    if EP in tipos:
        return "E"
    if SOUNDTRACK in tipos:
        return "B"
    if STUDIO in tipos:
        return "S"
    return ""


ACLARACION = re.compile(r"(?i)\b(album|álbum|albo|albumul|disco|soundtrack|banda sonora|bande originale|"
                        r"video|vídeo|box set|ep|mixtape|cd|lp)\b")


def titulo_limpio(t, artistas):
    """Como cleanTitle de la app: «Meteora (album)», «Los ángeles (álbum de Rosalía)» → sin paréntesis."""
    m = re.search(r"\s*\(([^()]*)\)\s*$", t)
    if not m:
        return t.strip()
    dentro = m.group(1)
    if re.search(r"(?i)\b(album|álbum|albo|albumul|disco|soundtrack|banda sonora|video|vídeo|box set)\b", dentro) \
            or any(a and a.lower() in dentro.lower() for a in artistas):
        return t[:m.start()].strip()
    return t.strip()


def discos_de(artistas):
    """Discos con artículo en alguno de los 6 idiomas de los artistas dados."""
    vals = " ".join("wd:" + a for a in artistas)
    tipos = " ".join("wd:" + t for t in TIPOS)
    wikis = " ".join(f"<{w}>" for w in WIKIS)
    b = sparql(f"""SELECT DISTINCT ?d WHERE {{ VALUES ?p {{ {vals} }} VALUES ?t {{ {tipos} }} VALUES ?w {{ {wikis} }}
        ?d wdt:P175 ?p. {{ ?d wdt:P31 ?t }} UNION {{ ?d wdt:P7937 ?t }}
        ?art schema:about ?d; schema:isPartOf ?w. }}""")
    return {qid(x["d"]["value"]) for x in b}


def detalles(ids):
    vals = " ".join("wd:" + i for i in ids)
    d = {i: dict(titulos={}, wp=0, tipos=set(), interpretes=set(), anio=None) for i in ids}
    for x in sparql(f"""SELECT ?i ?w ?t WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?a schema:about ?i; schema:isPartOf ?w; schema:name ?t }}"""):
        w = x["w"]["value"]
        if w.endswith(".wikipedia.org/"):
            e = d[qid(x["i"]["value"])]
            e["wp"] += 1
            if w in WIKIS:
                e["titulos"][WIKIS[w]] = x["t"]["value"]
    # Enlaces que son redirecciones (insignia «sitelink to redirect»): no son artículo propio.
    for x in sparql(f"""SELECT ?i ?w WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?a schema:about ?i; schema:isPartOf ?w; wikibase:badge ?b. VALUES ?b {{ wd:Q70893996 wd:Q70894304 }} }}"""):
        e = d[qid(x["i"]["value"])]
        w = x["w"]["value"]
        if w.endswith(".wikipedia.org/"):
            e["wp"] = max(0, e["wp"] - 1)
            if w in WIKIS:
                e["titulos"].pop(WIKIS[w], None)
    for x in sparql(f"""SELECT ?i ?t WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        {{ ?i wdt:P31 ?t }} UNION {{ ?i wdt:P7937 ?t }} }}"""):
        d[qid(x["i"]["value"])]["tipos"].add(qid(x["t"]["value"]))
    for x in sparql(f"""SELECT ?i ?p WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P175 ?p }}"""):
        if x["p"]["type"] == "uri":
            d[qid(x["i"]["value"])]["interpretes"].add(qid(x["p"]["value"]))
    for x in sparql(f"""SELECT ?i (MIN(YEAR(?f)) AS ?a) WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P577 ?f }} GROUP BY ?i"""):
        try:
            d[qid(x["i"]["value"])]["anio"] = int(x["a"]["value"])
        except (KeyError, ValueError):
            pass
    return d


def con_reintento(f, lote):
    for i in range(3):
        try:
            return f(lote)
        except Exception as e:  # noqa: BLE001
            print(f"  fallo ({e}); reintento {i + 1}", flush=True)
            time.sleep(30)
    if len(lote) > 20:  # si sigue fallando, por mitades
        m = len(lote) // 2
        r1, r2 = con_reintento(f, lote[:m]), con_reintento(f, lote[m:])
        if isinstance(r1, set):
            return r1 | r2
        r1.update(r2)
        return r1
    return set() if f is discos_de else {}


def main():
    prueba = "--prueba" in sys.argv
    t0 = time.time()
    nombres = {}
    with gzip.open(os.path.join(SALIDA, "artistas.tsv.gz"), "rt", encoding="utf-8") as f:
        cab = f.readline().rstrip("\n").split("\t")
        for linea in f:
            c = dict(zip(cab, linea.rstrip("\n").split("\t")))
            nombres[c["id"]] = c["nombre"]
    artistas = list(nombres)  # ya vienen de más a menos famosos
    if prueba:
        artistas = artistas[:3000]
    print(f"{len(artistas)} artistas", flush=True)

    ids = set()
    lotes = [artistas[i:i + LOTE_ARTISTAS] for i in range(0, len(artistas), LOTE_ARTISTAS)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, r in enumerate(ex.map(lambda l: con_reintento(discos_de, l), lotes), 1):
            ids |= r
            if n % 50 == 0 or n == len(lotes):
                print(f"  búsqueda: lote {n}/{len(lotes)}, {len(ids)} discos ({(time.time() - t0) / 60:.0f} min)", flush=True)

    ids = sorted(ids, key=lambda x: int(x[1:]))
    info = {}
    lotes = [ids[i:i + LOTE_DISCOS] for i in range(0, len(ids), LOTE_DISCOS)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, r in enumerate(ex.map(lambda l: con_reintento(detalles, l), lotes), 1):
            info.update(r)
            if n % 50 == 0 or n == len(lotes):
                print(f"  detalles: lote {n}/{len(lotes)} ({(time.time() - t0) / 60:.0f} min)", flush=True)

    motivos = Counter()
    discos = []
    for i in ids:
        e = info.get(i)
        if e is None:
            motivos["Wikidata no respondió"] += 1
            continue
        if VIDEO in e["tipos"]:
            motivos["vídeo"] += 1
            continue
        if not set(TIPOS) & e["tipos"]:
            motivos["ya no figura como disco"] += 1
            continue
        if len(e["interpretes"]) > 2:
            motivos["más de 2 intérpretes"] += 1
            continue
        suyos = [a for a in sorted(e["interpretes"]) if a in nombres]
        if not suyos:
            motivos["intérprete fuera de la lista de artistas"] += 1
            continue
        if not e["titulos"]:
            motivos["sin artículo en los 6 idiomas"] += 1
            continue
        if any(re.search(r"(?i)\bdiscograph|discograf|diskograf", t) for t in e["titulos"].values()):
            motivos["artículo de discografía"] += 1
            continue
        nom = [nombres[a] for a in suyos]
        titulos = {l: titulo_limpio(t, nom) for l, t in e["titulos"].items()}
        discos.append(dict(id=i, fama=e["wp"], artistas=suyos, anio=e["anio"], tipo=tipo_letra(e["tipos"]),
                           titulos=titulos))

    # El mismo disco dos veces (dos elementos de Wikidata, mismo artista y título): uno solo.
    mejor = {}
    for d in discos:
        clave = (d["artistas"][0], (d["titulos"].get("en") or next(iter(d["titulos"].values()))).lower())
        if clave not in mejor or (d["fama"], d["anio"] is not None) > (mejor[clave]["fama"], mejor[clave]["anio"] is not None):
            if clave in mejor:
                motivos["repetido"] += 1
            mejor[clave] = d
        else:
            motivos["repetido"] += 1
    discos = sorted(mejor.values(), key=lambda d: (-d["fama"], d["id"]))

    os.makedirs(SALIDA, exist_ok=True)
    ruta = os.path.join(SALIDA, "discos.tsv.gz")
    limpio = lambda s: s.replace("\t", " ").replace("\n", " ").replace("|", "/")
    with gzip.open(ruta, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write("\t".join(CABECERA) + "\n")
        for d in discos:
            # Títulos «en=…|es=…»: el inglés primero (si hay) y los demás solo si son distintos;
            # un idioma que no aparece usa el primero.
            orden = sorted(d["titulos"], key=lambda l: IDIOMAS.index(l))
            base = d["titulos"][orden[0]]
            tit = [f"{orden[0]}={limpio(base)}"] + [f"{l}={limpio(d['titulos'][l])}" for l in orden[1:] if d["titulos"][l] != base]
            f.write("\t".join([d["id"], str(d["fama"]), "|".join(d["artistas"]), str(d["anio"] or ""),
                               d["tipo"], "|".join(tit)]) + "\n")
    tam = os.path.getsize(ruta)
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    json.dump(dict(fecha=fecha, discos=len(discos), bytes=tam, prueba=prueba),
              open(os.path.join(SALIDA, "meta_discos.json"), "w"), ensure_ascii=False, indent=1)

    num = lambda n: f"{n:,}".replace(",", ".")
    tipos = Counter(d["tipo"] or "sin tipo en Wikidata" for d in discos)
    L = [f"# Informe de discos — {fecha}", ""]
    if prueba:
        L += ["**Ejecución de prueba (solo los 3.000 artistas más conocidos).**", ""]
    L += [f"- Discos: **{num(len(discos))}**", f"- Tamaño: **{tam / 1e6:.1f} MB**".replace(".", ","),
          f"- Con año: {num(sum(d['anio'] is not None for d in discos))}",
          f"- Con artículo en inglés: {num(sum('en' in d['titulos'] for d in discos))}",
          f"- Tiempo: {(time.time() - t0) / 60:.0f} min", "", "## Tipos (según Wikidata)", ""]
    L += [f"- {t}: {num(n)}" for t, n in tipos.most_common()]
    L += ["", "## Descartados", ""] + [f"- {m}: {num(n)}" for m, n in motivos.most_common()]
    L += ["", "## Los 40 más conocidos", ""]
    for d in discos[:40]:
        L.append(f"- {d['titulos'].get('es') or d['titulos'].get('en') or next(iter(d['titulos'].values()))} — "
                 f"{', '.join(nombres[a] for a in d['artistas'])} ({d['anio'] or '¿?'}) · {d['fama']} Wikipedias")
    por_nombre = {v: k for k, v in reversed(list(nombres.items()))}
    for n in ["Linkin Park", "The Beatles", "Rosalía", "Bring Me the Horizon", "Ludwig van Beethoven"]:
        a = por_nombre.get(n)
        suyos = sorted((d for d in discos if a in d["artistas"]), key=lambda d: d["anio"] or 9999)
        L += ["", f"## {n} ({len(suyos)})", ""]
        L += [f"- {d['anio'] or '¿?'} · {d['titulos'].get('es') or d['titulos'].get('en') or next(iter(d['titulos'].values()))} [{d['tipo']}]"
              for d in suyos]
    open(os.path.join(SALIDA, "informe_discos.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:30]))


if __name__ == "__main__":
    main()
