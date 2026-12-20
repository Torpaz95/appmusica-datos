"""
Traduce con DeepL, por adelantado, las curiosidades del día y las citas que se muestran
traducidas (D32). Así el móvil recibe el texto ya traducido con buena calidad, en lugar de
traducirlo él con el traductor del móvil (decisión del propietario, 14/12/2026).

- Solo los próximos DIAS_ADELANTE días (lo que de verdad se va a ver), para no gastar de más:
  el plan Developer de DeepL (gratuito) da 1.000.000 de caracteres en total, sin renovarse, y
  cada día gasta unos 1.000 (da para unos 2 años y medio). Al acabarse, la app vuelve a usar el
  traductor del móvil.
- Lo ya traducido se guarda en datos/traducciones.json y no se vuelve a pedir.
- Los nombres y títulos que no se traducen (cuarto elemento de cada curiosidad y el artista)
  se marcan para que DeepL los deje tal cual.
- El resultado se mete en datos/diario.json.gz: cada curiosidad o cita traducida lleva al final
  un diccionario {idioma: texto}.

Necesita la clave de DeepL en la variable de entorno DEEPL_KEY (secreto del repositorio).
Uso: python traducir_diario.py
"""

import gzip
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

SALIDA = "datos"
DIARIO = os.path.join(SALIDA, "diario.json.gz")
CACHE = os.path.join(SALIDA, "traducciones.json")
IDIOMAS = {"es": "ES", "de": "DE", "fr": "FR", "it": "IT", "pt": "PT-BR"}
MIN_CITAS = 200          # igual que MIN_QUOTES de DailyContent.kt
DIAS_ADELANTE = 120
RESERVA = 20_000         # caracteres que se dejan sin gastar del mes


BASE = None


def api(path, datos=None):
    global BASE
    clave = os.environ["DEEPL_KEY"].strip()
    if BASE is None:
        # Las claves gratuitas antiguas («:fx») van a api-free; las demás (Developer, Growth) a
        # api.deepl.com. Si una no responde con esa clave, se prueba la otra.
        orden = ["https://api-free.deepl.com", "https://api.deepl.com"]
        if not clave.endswith(":fx"):
            orden.reverse()
        for b in orden:
            try:
                urllib.request.urlopen(urllib.request.Request(b + "/v2/usage", headers={"Authorization": "DeepL-Auth-Key " + clave}), timeout=30)
                BASE = b
                break
            except urllib.error.HTTPError:
                continue
        if BASE is None:
            raise SystemExit("DeepL no acepta la clave en ningún servidor.")
    base = BASE
    cuerpo = urllib.parse.urlencode(datos, doseq=True).encode() if datos is not None else None
    req = urllib.request.Request(base + path, data=cuerpo, headers={"Authorization": "DeepL-Auth-Key " + clave})
    for intento in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and intento < 4:
                time.sleep(10 * (intento + 1))
                continue
            raise


def marcar(texto, conservar):
    """Texto en XML para DeepL: lo que no se traduce va dentro de <x>…</x>."""
    t = html.escape(texto, quote=False)
    for n in sorted({c for c in conservar if len(c) >= 2}, key=len, reverse=True):
        e = html.escape(n, quote=False)
        t = re.sub(r"(?<![\w>])" + re.escape(e) + r"(?![\w<])", lambda m: "<x>" + m.group(0) + "</x>", t)
    return t


def desmarcar(t):
    return html.unescape(re.sub(r"</?x>", "", t))


# Misma entrada para todas las curiosidades de un idioma (DeepL alterna «Wussten Sie» y
# «Wusstest du», «Lo sapevate» y «Sapevate»).
INICIOS = {"de": [(r"^Wussten Sie,", "Wusstest du,")], "it": [(r"^Lo sapevate che", "Sapevate che")]}


def igualar(t, l):
    for a, b in INICIOS.get(l, []):
        t = re.sub(a, b, t)
    return t


def main():
    if not os.environ.get("DEEPL_KEY"):
        print("Falta DEEPL_KEY: no se traduce nada.")
        return
    d = json.load(gzip.open(DIARIO, "rt", encoding="utf-8"))
    cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}

    uso = api("/v2/usage")
    disponible = uso["character_limit"] - uso["character_count"] - RESERVA
    print(f"DeepL: {uso['character_count']:,} de {uso['character_limit']:,} caracteres usados este mes", flush=True)

    hoy = date.today().toordinal() - date(1970, 1, 1).toordinal()  # mismo «día» que la app (epochDay)
    facts = d["curiosidades"]
    en = d["citas"].get("en", [])
    # Qué hace falta: (lista, índice, idioma de destino), por orden de día.
    pendientes = []
    for dia in range(hoy - 1, hoy + DIAS_ADELANTE):
        if facts:
            i = dia % len(facts)
            for l in IDIOMAS:
                pendientes.append(("curiosidades", i, l))
        if en:
            j = dia % len(en)
            for l in IDIOMAS:
                if len(d["citas"].get(l, [])) < MIN_CITAS:
                    pendientes.append(("citas", j, l))

    hechas = gastados = 0
    for lista, i, l in pendientes:
        item = facts[i] if lista == "curiosidades" else en[i]
        texto = item[1]
        if cache.get(texto, {}).get(l):
            continue
        conservar = list(item[3]) if lista == "curiosidades" and len(item) > 3 and isinstance(item[3], list) else []
        conservar.append(re.sub(r"\s*\(.*\)$", "", item[2]))
        coste = len(texto)
        if gastados + coste > disponible:
            print("Se acaba el cupo del mes; sigue el mes que viene.")
            break
        r = api("/v2/translate", {
            "text": marcar(texto, conservar), "source_lang": "EN", "target_lang": IDIOMAS[l],
            "tag_handling": "xml", "ignore_tags": "x", "preserve_formatting": "1",
        })
        cache.setdefault(texto, {})[l] = igualar(desmarcar(r["translations"][0]["text"]), l)
        gastados += coste
        hechas += 1

    for tr in cache.values():
        for l in list(tr):
            tr[l] = igualar(tr[l], l)

    # Meter las traducciones en el archivo del día (al final de cada elemento).
    def poner(item, es_fact):
        tr = cache.get(item[1])
        base = 4 if es_fact else 3
        del item[base:]
        if es_fact and len(item) < 4:
            item.append([])
        if tr:
            item.append(tr)
    for f in facts:
        poner(f, True)
    for q in en:
        poner(q, False)

    json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    with gzip.open(DIARIO, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Traducidos {hechas} textos ({gastados:,} caracteres). En caché: {len(cache)} textos.")
    # Muestras para revisar.
    with open(os.path.join("qa", "traducciones.md"), "w", encoding="utf-8") as m:
        m.write("# Traducciones DeepL — muestras de los próximos días\n\n")
        for dia in range(hoy, hoy + 7):
            f = facts[dia % len(facts)]
            m.write(f"## Día {date.fromordinal(dia + date(1970, 1, 1).toordinal())}\n\n- **en:** {f[1]}\n")
            for l in IDIOMAS:
                m.write(f"- **{l}:** {cache.get(f[1], {}).get(l, '—')}\n")
            m.write("\n")


if __name__ == "__main__":
    sys.exit(main())
