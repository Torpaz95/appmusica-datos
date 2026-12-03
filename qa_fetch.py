"""Descarga una lista de direcciones (qa/urls.txt) de Wikidata y Wikipedia y guarda las respuestas
(qa_respuestas.jsonl.gz, como artefacto). Sirve para comprobar reglas de la app con datos reales."""
import gzip, json, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "AppMusicaDatos/1.0 (https://github.com/Torpaz95/appmusica-datos)"
urls = [u.strip() for u in open("qa/urls.txt", encoding="utf-8") if u.strip()]
print(len(urls), "direcciones", flush=True)

def get(url):
    real = url
    if url.startswith("ENTITY:"):
        real = f"https://www.wikidata.org/wiki/Special:EntityData/{url[7:]}.json"
    for t in range(8):
        try:
            req = urllib.request.Request(real, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return url, r.read().decode("utf-8")
        except Exception as e:
            code = getattr(e, "code", None)
            if code == 404:
                return url, None
            time.sleep(min(120, 4 * (t + 1) * (4 if code == 429 else 1)))
    return url, None

done = 0
with gzip.open("qa_respuestas.jsonl.gz", "wt", encoding="utf-8") as f, ThreadPoolExecutor(4) as ex:
    for url, body in ex.map(get, urls):
        f.write(json.dumps({"url": url, "body": body}, ensure_ascii=False) + "\n")
        done += 1
        if done % 500 == 0:
            print(done, flush=True)
print("FIN", flush=True)
