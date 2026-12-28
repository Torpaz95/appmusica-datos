"""
Revisa las fotos de los GRUPOS de la lista de artistas (datos/artistas.tsv.gz): si la foto es el
retrato de un solo miembro (una única cara, grande), no representa al grupo y se quita, para que
la miniatura del buscador muestre la silueta de grupo en vez de a una sola persona (caso
DJ Jazzy Jeff & The Fresh Prince, 28/12/2026). Es la misma regla que usa la ficha en el móvil
(WikidataRepository.bestPhoto).

- Las caras las busca OpenCV (detector YuNet) en una versión pequeña de cada foto (320 px).
- Lo medido se guarda en datos/caras_fotos.json ({archivo: [alto de cada cara / alto de la foto]})
  y no se repite; cada ejecución mide como mucho MAX_NUEVAS fotos nuevas.
- generar.py aplica la misma regla con ese archivo al escribir la lista.

Uso: python fotos_grupos.py   (necesita yunet.onnx en la carpeta; lo baja el workflow)
"""

import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

SALIDA = "datos"
CACHE = os.path.join(SALIDA, "caras_fotos.json")
LISTA = os.path.join(SALIDA, "artistas.tsv.gz")
UA = "AppMusica-datos/0.1 (https://github.com/Torpaz95/appmusica-datos)"
MAX_NUEVAS = 9000
RETRATO = 0.15   # una cara que ocupa al menos este alto de la foto es un retrato de cerca


def es_retrato_de_uno(caras):
    """Misma regla que la app: una sola cara nítida (≥ 6 % del alto) y grande (≥ 15 %)."""
    if caras is None:
        return False
    nitidas = [c for c in caras if c >= 0.06]
    return len(nitidas) == 1 and nitidas[0] >= RETRATO


def cargar_cache():
    try:
        return json.load(open(CACHE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def medir(archivo, detector_factory):
    import cv2
    import numpy as np
    url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(archivo) + "?width=320"
    for intento in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                datos = r.read()
            img = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            h, w = img.shape[:2]
            det = detector_factory((w, h))
            _, caras = det.detect(img)
            return [round(float(c[3]) / h, 3) for c in (caras if caras is not None else [])]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(5 * (intento + 1))
        except Exception:
            time.sleep(5 * (intento + 1))
    return "fallo"


def main():
    import cv2
    cache = cargar_cache()
    filas = [l.rstrip("\n").split("\t") for l in gzip.open(LISTA, "rt", encoding="utf-8")]
    cab, filas = filas[0], filas[1:]
    i_tipo, i_foto = cab.index("tipo"), cab.index("foto")
    fotos = sorted({f[i_foto] for f in filas if f[i_tipo] == "g" and f[i_foto]})
    nuevas = [x for x in fotos if x not in cache][:MAX_NUEVAS]
    print(f"Fotos de grupos: {len(fotos)}; ya medidas: {len(fotos) - len([x for x in fotos if x not in cache])}; ahora: {len(nuevas)}", flush=True)

    def factory(size):
        return cv2.FaceDetectorYN.create("yunet.onnx", "", size, 0.7)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=6) as ex:
        for n, (archivo, res) in enumerate(zip(nuevas, ex.map(lambda a: medir(a, factory), nuevas)), 1):
            if res != "fallo":
                cache[archivo] = res
            if n % 500 == 0:
                print(f"  {n}/{len(nuevas)} ({(time.time() - t0) / 60:.0f} min)", flush=True)
                json.dump(cache, open(CACHE, "w", encoding="utf-8"), separators=(",", ":"))
    json.dump(cache, open(CACHE, "w", encoding="utf-8"), separators=(",", ":"))

    # Aplicar a la lista.
    quitadas = 0
    for f in filas:
        if f[i_tipo] == "g" and f[i_foto] and es_retrato_de_uno(cache.get(f[i_foto])):
            f[i_foto] = ""
            quitadas += 1
    print(f"Fotos de grupo quitadas (retrato de un solo miembro): {quitadas}", flush=True)
    if quitadas:
        with gzip.open(LISTA, "wt", encoding="utf-8", compresslevel=9) as out:
            out.write("\t".join(cab) + "\n")
            for f in filas:
                out.write("\t".join(f) + "\n")
        meta_ruta = os.path.join(SALIDA, "meta.json")
        meta = json.load(open(meta_ruta, encoding="utf-8"))
        meta["fecha"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        meta["bytes"] = os.path.getsize(LISTA)
        json.dump(meta, open(meta_ruta, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    sys.exit(main())
