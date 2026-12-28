"""
Genera la lista de artistas musicales de App Música a partir de Wikidata.

Reglas (DECISIONES.md, D14):
  - Solo músicos reales (personas con profesión musical cuya descripción indica que se
    dedican a la música) y grupos o bandas musicales.
  - Solo artistas con al menos un artículo en Wikipedia.
  - Para cada artista se guardan sus nombres (nombre y nombres conocidos / alias en
    español, inglés y multilingüe), que son los únicos textos en los que se busca.

Salida (carpeta datos/):
  - artistas.tsv.gz  una línea por artista (ver CABECERA)
  - meta.json        fecha, número de artistas y tamaño
  - informe.md       informe de calidad, con los casos de prueba de D14

Uso:  python generar.py            (lista completa)
      python generar.py --prueba   (solo unas pocas profesiones, para probar)
"""
import gzip
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

UA = "AppMusica-datos/0.1 (https://github.com/Torpaz95/appmusica-datos)"
ENDPOINT = "https://query.wikidata.org/sparql"
SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")
LOTE = 400  # artistas por consulta de detalles
CABECERA = ["id", "tipo", "fama", "nombre", "alias", "anio", "pais", "papel", "foto", "fallecido"]

# Papel principal que muestra la app («Cantante», «Guitarrista»...). Debe coincidir con
# PERSON_ROLES y GROUP_ROLES de la app (WikidataRepository.kt).
# 1) Se toma la primera profesión musical que nombra la descripción («guitarrista mexicano…»
#    → Guitarrista), porque es la que presenta al artista.
# 2) Si la descripción no nombra ninguna de estas, se usa la primera de PAPELES_PERSONA que
#    tenga entre sus profesiones de Wikidata.
PAPELES_DESCRIPCION = [
    ("Q488205", "cantautor cantautora singer-songwriter"),
    ("Q177220", "cantante cantaor cantaora singer vocalista vocalist soprano tenor baritono "
                "baritone mezzosoprano mezzo-soprano contralto"),
    ("Q2252262", "rapero rapera rapper trapero trapera"),
    ("Q130857", "dj disc-jockey disc_jockey deejay pinchadiscos"),
    ("Q158852", "director_de_orquesta directora_de_orquesta conductor"),
    ("Q753110", "compositor_de_canciones compositora_de_canciones songwriter"),
    ("Q36834", "compositor compositora composer"),
    ("Q486748", "pianista pianist"),
    ("Q855091", "guitarrista guitarist"),
    ("Q584301", "bajista bassist"),
    ("Q386854", "baterista drummer"),
    ("Q1259917", "violinista violinist"),
    ("Q13219637", "violonchelista chelista cellist"),
    ("Q12800682", "saxofonista saxophonist"),
    ("Q12377274", "trompetista trumpeter"),
    ("Q765778", "organista organist"),
    ("Q183945", "productor_musical productora_musical productor_discografico "
                "productora_discografica record_producer music_producer"),
    ("Q806349", "lider_de_banda bandleader"),
    ("Q639669", "musico musica musician multiinstrumentista multi-instrumentalist "
                "instrumentista instrumentalist"),
]
_PALABRA_PAPEL = {}
for _codigo, _palabras in PAPELES_DESCRIPCION:
    for _p in _palabras.split():
        _PALABRA_PAPEL[_p.replace("_", " ")] = _codigo
_RE_PAPEL = re.compile(r"(?<![a-z0-9])(" + "|".join(
    re.escape(p).replace(r"\ ", r"\s+") for p in sorted(_PALABRA_PAPEL, key=len, reverse=True)
) + r")(?![a-z0-9])")
PAPELES_PERSONA = [c for c, _ in PAPELES_DESCRIPCION]
PAPELES_GRUPO = ["Q9212979"]


def papel_por_descripcion(desc):
    if not desc:
        return None
    m = _RE_PAPEL.search(sin_tildes(desc))
    return _PALABRA_PAPEL.get(re.sub(r"\s+", " ", m.group(1))) if m else None


MUJER = {"Q6581072", "Q1052281"}

MUSICO = "Q639669"   # músico
GRUPO = "Q215380"    # grupo musical
HUMANO = "Q5"

# Profesiones que, en la descripción (español o inglés), indican dedicación a la música. Se
# comparan sin tildes y en minúsculas, al principio de una palabra («compos» vale para
# «compositor», «composer», «compositora»...). Las de varias palabras van unidas con «_».
PALABRAS_MUSICA = """
music musico musica cantant cantaor cantaora cantautor singer songwriter vocalist
compos rapper rapero rapera trapero trapera mc dj disc_jockey deejay
guitar bajista bassist drummer baterista percusionista percussionist pianist organist
organista violin viola cellist chelista violonchel saxofon saxophon trumpet trompet
trombon clarinet flaut flute oboe fagot bassoon harpist arpista accordion acordeon
banjo mandolin ukulele sitar keyboardist teclista conductor director_de_orquesta
director_musical musical_director bandleader director_de_banda productor_musical
music_producer record_producer beatmaker opera tenor soprano baritone baritono
mezzosoprano mezzo-soprano contralto countertenor contratenor bass-baritone
jazz rock pop punk metal hip_hop reggae reggaeton folk blues soul funk gospel country
flamenco salsa bachata tango fado k-pop j-pop idol band banda grupo_musical
duo_musical trio choir coro chorister corista lyricist letrista arranger arreglista
instrumentalist instrumentista multi-instrumentalist multiinstrumentista frontman
frontwoman troubadour trovador chansonnier yodel beatbox turntablist
""".split()

# Profesiones no musicales. Si una de ellas aparece en la descripción ANTES que cualquier
# profesión musical («actriz, cantante y modelo»), se entiende que la persona no se dedica
# principalmente a la música (D14: «Cantante…» sí, «Actriz…» no).
PALABRAS_OTRAS = """
actor actriz actress modelo model presentador presentadora presenter host tv_host
television_personality personalidad_de_television youtuber influencer streamer tiktoker
comedian comediante humorista escritor escritora writer novelist novelista poet poeta
poetisa playwright dramaturgo dramaturga painter pintor pintora sculptor escultor
escultora photographer fotografo fotografa politician politico politica journalist
periodista film_director director_de_cine filmmaker cineasta screenwriter guionista
dancer bailarin bailarina choreographer coreografo coreografa athlete atleta
footballer futbolista wrestler luchador boxer boxeador businessman empresario
empresaria entrepreneur emprendedor socialite philosopher filosofo filosofa scientist
cientifico cientifica physician medico medica lawyer abogado abogada priest sacerdote
monk monje theologian teologo nun monja king rey queen reina prince principe
princess princesa emperor emperador soldier soldado military militar architect
arquitecto arquitecta voice_actor voice_actress actor_de_voz actriz_de_voz
pornographic_actress actriz_pornografica
""".split()


def sin_tildes(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _regex(lista):
    trozos = sorted({re.escape(p).replace("_", r"\s+") for p in lista}, key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(" + "|".join(trozos) + ")")


_RE_MUSICA = _regex(PALABRAS_MUSICA)
_RE_OTRAS = _regex(PALABRAS_OTRAS)


def descripcion_musical(desc):
    """True si la descripción presenta a la persona, en primer lugar, como dedicada a la
    música: aparece una profesión musical y ninguna otra profesión va antes que ella."""
    if not desc:
        return False
    d = sin_tildes(desc)
    m = _RE_MUSICA.search(d)
    if not m:
        return False
    o = _RE_OTRAS.search(d)
    return o is None or m.start() < o.start()


# Tipos de disco (igual que ALBUM_TYPES de AlbumRepository.kt y TIPOS de generar_discos.py).
TIPOS_DISCO = ["Q482994", "Q208569", "Q209939", "Q222910", "Q1366112", "Q2635894", "Q169930", "Q4176708",
               "Q217199", "Q1754581", "Q24672043", "Q55850593"]

# ---------------------------------------------------------------- consultas a Wikidata

def sparql(q, intentos=4):
    datos = urllib.parse.urlencode({"query": q}).encode()
    espera = 5
    for i in range(intentos):
        req = urllib.request.Request(ENDPOINT, data=datos, headers={
            "User-Agent": UA, "Accept": "application/sparql-results+json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < intentos - 1:
                pausa = int(e.headers.get("Retry-After") or espera)
                time.sleep(min(pausa, 120))
                espera *= 2
                continue
            raise
        except (urllib.error.URLError, OSError, http.client.HTTPException, json.JSONDecodeError):
            if i < intentos - 1:
                time.sleep(espera)
                espera *= 2
                continue
            raise


def qid(v):
    return v.rsplit("/", 1)[1]


def subclases(raiz):
    b = sparql(f"SELECT DISTINCT ?x WHERE {{ ?x wdt:P279* wd:{raiz} }}")
    return sorted({qid(x["x"]["value"]) for x in b})


def candidatos(propiedad, valor, extra=""):
    """Entidades con propiedad=valor y al menos un enlace a algún proyecto Wikimedia.
    Si la consulta es demasiado grande, se parte por número de enlaces."""
    base = f"?p wdt:{propiedad} wd:{valor}; wikibase:sitelinks ?s. {extra}"
    try:
        b = sparql(f"SELECT ?p WHERE {{ {base} FILTER(?s > 0) }}", intentos=2)
        return {qid(x["p"]["value"]) for x in b}
    except Exception:
        out = set()
        for lo, hi in [(1, 1), (2, 2), (3, 4), (5, 9), (10, 10**6)]:
            b = sparql(f"SELECT ?p WHERE {{ {base} FILTER(?s >= {lo} && ?s <= {hi}) }}")
            out |= {qid(x["p"]["value"]) for x in b}
        return out


def detalles(ids):
    vals = " ".join("wd:" + i for i in ids)
    d = {i: dict(nombres={}, alias=set(), desc={}, wp=0, tipos=set(), anio=None, pais=None,
                 ocup=set(), titulos={}, foto=None, fallecido=False, seudonimos=set(), nacimiento=set(),
                 oficiales_extra=set())
         for i in ids}

    # Número de Wikipedias con artículo (las webs *.wikipedia.org/ entre sus enlaces).
    # De paso se guarda el título del artículo en español e inglés: es el nombre con el que se
    # conoce al artista (por ejemplo, «Miley Cyrus», aunque en Wikidata figure como «Miley»).
    for x in sparql(f"""SELECT ?i ?w ?t WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?a schema:about ?i; schema:isPartOf ?w; schema:name ?t }}"""):
        w = x["w"]["value"]
        if w.endswith(".wikipedia.org/"):
            e = d[qid(x["i"]["value"])]
            e["wp"] += 1
            if w in ("https://es.wikipedia.org/", "https://en.wikipedia.org/"):
                titulo = re.sub(r"\s*\([^)]*\)\s*$", "", x["t"]["value"]).strip()
                if titulo:
                    e["titulos"][w[8:10]] = titulo

    vivos = [i for i in ids if d[i]["wp"] > 0]
    if not vivos:
        return d
    vals = " ".join("wd:" + i for i in vivos)

    for x in sparql(f"""SELECT ?i ?l ?k WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        {{ ?i rdfs:label ?l BIND("n" AS ?k) }} UNION {{ ?i skos:altLabel ?l BIND("a" AS ?k) }}
        UNION {{ ?i schema:description ?l BIND("d" AS ?k) }}
        FILTER(LANG(?l) IN ("es", "en", "mul")) }}"""):
        e = d[qid(x["i"]["value"])]
        texto, lengua, k = x["l"]["value"], x["l"].get("xml:lang", ""), x["k"]["value"]
        if k == "n":
            e["nombres"][lengua] = texto
        elif k == "a":
            e["alias"].add(texto)
        elif lengua in ("es", "en"):
            e["desc"][lengua] = texto

    for x in sparql(f"""SELECT ?i ?t WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None". ?i wdt:P31 ?t }}"""):
        d[qid(x["i"]["value"])]["tipos"].add(qid(x["t"]["value"]))

    # Profesiones y sexo (para el papel: «Cantante» / «Cantante», «Compositor» / «Compositora»).
    for x in sparql(f"""SELECT ?i ?o WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None". ?i wdt:P106|wdt:P21 ?o }}"""):
        d[qid(x["i"]["value"])]["ocup"].add(qid(x["o"]["value"]))

    for x in sparql(f"""SELECT ?i (MIN(YEAR(?f)) AS ?a) WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P569|wdt:P571|wdt:P2031 ?f }} GROUP BY ?i"""):
        if "a" in x:
            d[qid(x["i"]["value"])]["anio"] = int(x["a"]["value"])

    # Foto (Wikimedia Commons, siempre con licencia libre): el nombre del archivo, para que la
    # app muestre una miniatura en el buscador sin tener que preguntar nada más.
    for x in sparql(f"""SELECT ?i (SAMPLE(?f) AS ?foto) WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P18 ?f }} GROUP BY ?i"""):
        if "foto" in x:
            archivo = urllib.parse.unquote(x["foto"]["value"].rsplit("/", 1)[-1]).replace("_", " ")
            if archivo:
                d[qid(x["i"]["value"])]["foto"] = archivo

    # Otros nombres con los que se le puede buscar: seudónimo o nombre artístico (P742) y nombre de
    # nacimiento (P1477). Así «Woodkid» y «Yoann Lemoine» encuentran al mismo artista. Los apodos
    # (P1449: «The Boss», «El Presidente»…) NO: el buscador es serio, solo nombre real o artístico
    # (petición del propietario, 04/12/2026). Los seudónimos sirven además para mostrarlo con su
    # nombre artístico (ver más abajo).
    for x in sparql(f"""SELECT ?i ?v ?p WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        {{ ?i wdt:P742 ?v BIND("s" AS ?p) }} UNION {{ ?i wdt:P1477 ?v BIND("b" AS ?p) }} }}"""):
        texto = x["v"]["value"].strip()
        lengua = x["v"].get("xml:lang", "")
        # Solo en escritura latina (los de otros alfabetos no se pueden teclear aquí).
        if not texto or not re.fullmatch(r"[\w\s.'’&!?+\-,/()]+", texto) or re.search(r"[^\x00-\u024f\s’]", texto):
            continue
        if lengua and lengua not in ("es", "en", "mul", "fr", "de", "it", "pt"):
            continue
        e = d[qid(x["i"]["value"])]
        if x["p"]["value"] == "s":
            e["seudonimos"].add(texto.lower())
            e["oficiales_extra"].add(texto)
        else:
            e["nacimiento"].add(texto)

    # Fallecidos (fecha de defunción en Wikidata): la app pone «· †» junto a su nombre.
    for x in sparql(f"""SELECT DISTINCT ?i WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P570 ?m }}"""):
        d[qid(x["i"]["value"])]["fallecido"] = True

    # País: de origen (grupos) o nacionalidad (personas). «wdt:» da solo los valores principales
    # (si en Wikidata hay uno marcado como preferido, solo ese).
    paises = {i: set() for i in vivos}
    # Los estados que ya no existen (Unión Soviética, Yugoslavia…) no cuentan; si solo tiene de esos,
    # el país de hoy donde nació (D17; caso Shavo Odadjian: salía «Rusia» por la Unión Soviética).
    desaparecido = set()
    for x in sparql(f"""SELECT ?i ?c ?fin WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P495|wdt:P27 ?pa. ?pa wdt:P297 ?c. OPTIONAL {{ ?pa wdt:P576 ?fin }} }}"""):
        if "fin" in x:
            desaparecido.add(qid(x["i"]["value"]))
        else:
            paises[qid(x["i"]["value"])].add(x["c"]["value"])
    # País actual del lugar de nacimiento (personas) o de formación (grupos). Sirve para elegir
    # entre varias nacionalidades y, si la nacionalidad es un estado histórico sin código
    # actual (Beethoven: Electorado de Colonia), para dar el país de hoy (Alemania).
    nacio = {}
    for x in sparql(f"""SELECT ?i ?c WHERE {{ VALUES ?i {{ {vals} }} hint:Query hint:optimizer "None".
        ?i wdt:P19|wdt:P740 ?lugar. ?lugar wdt:P17 ?pa. ?pa wdt:P297 ?c. FILTER NOT EXISTS {{ ?pa wdt:P576 [] }} }}"""):
        nacio.setdefault(qid(x["i"]["value"]), set()).add(x["c"]["value"])
    gentilicios = gentilicios_paises()
    for i, opciones in paises.items():
        # Personas (05/12/2026): el país donde nacieron, el mismo que la ficha muestra como «Lugar de
        # nacimiento», para que nunca se contradigan (caso Serj Tankian: Beirut → Líbano). Su
        # nacionalidad, si es otra, la muestra la ficha aparte.
        if HUMANO in d[i]["tipos"] and nacio.get(i):
            nacidos = nacio[i]
            d[i]["pais"] = next(iter(nacidos)) if len(nacidos) == 1 else (
                pais_por_descripcion(d[i]["desc"], nacidos, nacidos, gentilicios) or sorted(nacidos)[0])
            continue
        # Si no se sabe dónde nació (y en grupos), el país que dice su descripción, como se le
        # presenta (D17; caso Shavo Odadjian: «Armenian-American bassist» → Armenia, nunca «Rusia»).
        por_descripcion = pais_por_descripcion(d[i]["desc"], opciones | nacio.get(i, set()), nacio.get(i, set()), gentilicios)
        if por_descripcion:
            d[i]["pais"] = por_descripcion
            continue
        if not opciones:
            if len(nacio.get(i, ())) == 1:
                d[i]["pais"] = next(iter(nacio[i]))
            continue
        en_nacimiento = sorted(c for c in opciones if c in nacio.get(i, ()))
        d[i]["pais"] = (en_nacimiento or sorted(opciones))[0]
    return d


_GENTILICIOS = None
def gentilicios_paises():
    """Gentilicios en inglés y español de cada país actual («armenian», «armenio», «armenia»…)."""
    global _GENTILICIOS
    if _GENTILICIOS is None:
        g = {}
        for x in sparql("""SELECT ?c ?d WHERE { ?pa wdt:P297 ?c. FILTER NOT EXISTS { ?pa wdt:P576 [] }
            ?pa wdt:P1549 ?d. FILTER(LANG(?d) = "en" || LANG(?d) = "es") }"""):
            gen = re.sub(r"[^a-z]+", " ", sin_tildes(x["d"]["value"]).lower()).strip()
            if len(gen) < 4:
                continue
            formas = {gen}
            # Femenino en español («mexicano» → «mexicana», «aleman» → «alemana»).
            if x["d"].get("xml:lang") == "es":
                formas.add(gen[:-1] + "a" if gen.endswith("o") else gen + "a" if gen[-1] in "nlsz" else gen)
            g.setdefault(x["c"]["value"], set()).update(formas)
        # Los que faltan en Wikidata (Ucrania, el español de Armenia…), de la tabla gentilicios.py.
        from gentilicios import GENTILICIOS
        for c, extra in GENTILICIOS.items():
            for gen in extra:
                gen = re.sub(r"[^a-z]+", " ", gen).strip()
                g.setdefault(c, set()).update({gen, gen[:-1] + "a" if gen.endswith("o") else gen + "a" if gen[-1] in "nlsz" else gen})
        _GENTILICIOS = g
    return _GENTILICIOS


def pais_por_descripcion(descripciones, candidatos, nacimiento, gentilicios):
    """País según cómo presentan al artista sus descripciones (inglés y español).

    Si nombran el país donde nació, ese (Shavo Odadjian: «Armenian-American», nacido en Ereván →
    Armenia; Carlos Santana: «mexicano nacionalizado estadounidense» → México). Si no, el primero que
    nombran (Freddie Mercury: «British singer» → Reino Unido). Solo cuentan sus nacionalidades y el país
    donde nació: las descripciones a veces están mal (Usher: «Venezuelan singer») y entonces no se usan.
    """
    nombrados = []
    for lengua in ("en", "es"):
        texto = " " + re.sub(r"[^a-z]+", " ", sin_tildes(descripciones.get(lengua) or "").lower()) + " "
        hallados = []
        for c, gens in gentilicios.items():
            for gen in gens:
                pos = texto.find(" " + gen + " ")
                if pos >= 0:
                    hallados.append((pos, -len(gen), c))
        for _, _, c in sorted(hallados):
            if c in candidatos and c not in nombrados:
                nombrados.append(c)
    if not nombrados:
        return None
    for c in nombrados:
        if c in nacimiento:
            return c
    return nombrados[0]


FALLIDOS = []


def detalles_seguro(ids):
    """Como detalles(), pero si Wikidata no responde para un lote, lo parte en dos y lo vuelve a
    intentar. Si aun así falla un artista suelto, se omite esta semana y se anota en el informe."""
    try:
        return detalles(ids)
    except Exception as e:
        if len(ids) == 1:
            FALLIDOS.append((ids[0], str(e)[:80]))
            return {}
        mitad = len(ids) // 2
        return {**detalles_seguro(ids[:mitad]), **detalles_seguro(ids[mitad:])}


# ---------------------------------------------------------------- búsqueda (réplica de D14)

ARTICULOS = {"the", "a", "an", "el", "la", "los", "las", "le", "les", "l", "il", "i", "lo",
             "gli", "o", "os", "as", "die", "der", "das", "de", "het", "en"}


def _simple(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    ps = re.sub(r"[^a-z0-9]+", " ", t).split()
    while len(ps) > 1 and ps[0] in ARTICULOS:
        ps = ps[1:]
    return ps


def es_forma_del_nombre(alias, oficiales, persona):
    """El alias es el mismo nombre escrito de otra forma (no un apodo)."""
    a = _simple(alias)
    if not a:
        return False
    for o in oficiales:
        b = _simple(o)
        if not b:
            continue
        if "".join(a) == "".join(b):  # «Jay Z» / «Jay-Z», «ACDC» / «AC/DC»
            return True
        # Personas: mismo apellido y mismo comienzo del nombre («Oli Sykes» / «Oliver Sykes»,
        # «M Shadows» / «M. Shadows», «Michael Joseph Jackson» / «Michael Jackson»).
        if persona and len(a) >= 2 and len(b) >= 2 and a[-1] == b[-1] and a[0][0] == b[0][0]:
            return True
    return False


def palabras(texto):
    return [w for w in re.split(r"[\W_]+", sin_tildes(texto)) if w]


def coincidencia(consulta, nombres):
    """0 = algún nombre empieza por lo escrito; 1 = lo escrito es el principio de otra
    palabra; None = no coincide. El artículo inicial del nombre se puede omitir."""
    q = palabras(consulta)
    if not q or len("".join(q)) < 2:
        return None
    mejor = None
    for n in nombres:
        w = palabras(n)
        for inicio in range(len(w)):
            trozo = w[inicio:inicio + len(q)]
            if len(trozo) < len(q):
                break
            if all(t == p for t, p in zip(trozo[:-1], q[:-1])) and trozo[-1].startswith(q[-1]):
                nivel = 0 if inicio == 0 or (inicio == 1 and w[0] in ARTICULOS) else 1
                mejor = nivel if mejor is None else min(mejor, nivel)
                if mejor == 0:
                    return 0
    return mejor


# Orden (D14, regla 3, revisada el 26/11/2026): empezar por lo escrito da ventaja (la fama
# cuenta el triple), pero un artista mucho más famoso puede adelantar a uno poco conocido.
VENTAJA_EMPIEZA = 3


def buscar(consulta, artistas, n=10):
    res = []
    for a in artistas:
        c = coincidencia(consulta, [a["nombre"]] + a["alias"])
        if c is not None:
            puntos = a["fama"] * (VENTAJA_EMPIEZA if c == 0 else 1)
            res.append((-puntos, c, a["nombre"], a))
    res.sort(key=lambda r: r[:3])
    return [r[3] for r in res[:n]]


# (texto, deben salir entre los N primeros, no deben salir, N)
CASOS = [
    ("cyrus", ["Miley Cyrus", "Billy Ray Cyrus"], [], 10),
    ("brown", ["Chris Brown"], [], 10),
    ("moz", ["Wolfgang Amadeus Mozart"], [], 5),
    ("beeth", ["Ludwig van Beethoven"], [], 3),
    # Apodos fuera del buscador (04/12/2026): «boss» ya no da Bruce Springsteen.
    ("beatles", ["The Beatles"], [], 1),
    ("rolling", ["The Rolling Stones"], [], 3),
    ("stones", ["The Rolling Stones"], [], 10),
    ("rosal", ["Rosalía"], [], 3),
    ("bring me", ["Bring Me the Horizon"], [], 3),
    ("metal", ["Metallica"], [], 10),
    ("los del r", ["Los del Río"], [], 3),
    ("camaron", ["Camarón de la Isla"], [], 3),
    ("bad bun", ["Bad Bunny"], [], 3),
    ("br", [], ["Cabrera"], 10**9),
    ("depp", [], ["Johnny Depp"], 10**9),
    ("scarlett", [], ["Scarlett Johansson"], 10**9),
    ("hannah mont", [], ["Hannah Montana"], 10**9),
    # Nombre artístico y nombre real (03/12/2026): se muestra el artístico y se encuentra por los dos.
    ("woodkid", ["Woodkid"], [], 3),
    ("yoann lemoine", ["Woodkid"], [], 3),
    ("matthew sanders", ["M. Shadows"], [], 5),
]


def casos_de_prueba(artistas):
    """Comprueba los ejemplos de D14. Un artista cuenta como encontrado si su nombre o alguno
    de sus alias coincide exactamente (sin tildes ni mayúsculas) con el esperado."""
    def es(a, nombre):
        n = sin_tildes(nombre)
        return any(sin_tildes(x) == n for x in [a["nombre"]] + a["alias"])
    filas = []
    for texto, si, no, top in CASOS:
        res = buscar(texto, artistas, n=top if top < 10**6 else len(artistas))
        fallos = []
        for s in si:
            pos = next((k for k, a in enumerate(buscar(texto, artistas, n=len(artistas)), 1)
                        if es(a, s)), None)
            if pos is None or pos > top:
                fallos.append(f"«{s}» " + ("no aparece" if pos is None else f"sale en el puesto {pos}"))
        fallos += [f"aparece «{x}»" for x in no if any(es(a, x) for a in res)]
        primeros = ", ".join(a["nombre"] for a in res[:5])
        filas.append((texto, not fallos, "; ".join(fallos), primeros))
    return filas


# ---------------------------------------------------------------- programa principal

def main():
    prueba = "--prueba" in sys.argv
    t0 = time.time()
    os.makedirs(SALIDA, exist_ok=True)

    profesiones = subclases(MUSICO)
    tipos_grupo = subclases(GRUPO)
    grupo_set = set(tipos_grupo)
    print(f"{len(profesiones)} profesiones musicales, {len(tipos_grupo)} tipos de grupo", flush=True)
    if prueba:
        profesiones = ["Q855091", "Q1075651"]  # guitarrista, cantaor
        tipos_grupo = ["Q5741069"]            # grupo de rock

    personas, grupos = set(), set()
    for i, o in enumerate(profesiones, 1):
        personas |= candidatos("P106", o, f"?p wdt:P31 wd:{HUMANO}.")
        if i % 50 == 0:
            print(f"  profesiones {i}/{len(profesiones)}: {len(personas)} personas", flush=True)
    for t in tipos_grupo:
        grupos |= candidatos("P31", t)
    grupos -= personas
    # Miembros de bandas sin profesión en Wikidata (P106 vacío): p. ej. Andy Cizek, cantante de
    # Monuments, tiene artículo pero ninguna profesión (27/12/2026). Se añaden los miembros de los
    # grupos (P463 «miembro de» o P527 «tiene parte»); luego pasan los mismos filtros (descripción
    # de músico, artículo en Wikipedia…).
    lista_g = sorted(grupos, key=lambda x: int(x[1:]))
    antes = len(personas)

    def miembros(lote):
        vals = " ".join("wd:" + g for g in lote)
        for intento in range(3):
            try:
                b = sparql(f"""SELECT DISTINCT ?p WHERE {{ VALUES ?g {{ {vals} }}
                    {{ ?p wdt:P463 ?g }} UNION {{ ?g wdt:P527 ?p }}
                    ?p wdt:P31 wd:{HUMANO}; wikibase:sitelinks ?s. FILTER(?s > 0) }}""")
                return {qid(x["p"]["value"]) for x in b}
            except Exception:
                time.sleep(20)
        return set()
    with ThreadPoolExecutor(max_workers=3) as ex:
        for parte in ex.map(miembros, [lista_g[i:i + 400] for i in range(0, len(lista_g), 400)]):
            personas |= parte
    print(f"Miembros de bandas añadidos: {len(personas) - antes}", flush=True)
    print(f"Candidatos: {len(personas)} personas, {len(grupos)} grupos", flush=True)

    ids = sorted(personas | grupos, key=lambda x: int(x[1:]))
    # Detalles por lotes, 3 consultas a la vez (Wikidata permite hasta 5 en paralelo).
    info = {}
    lotes = [ids[i:i + LOTE] for i in range(0, len(ids), LOTE)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        for n, parte in enumerate(ex.map(detalles_seguro, lotes), 1):
            info.update(parte)
            if n % 25 == 0 or n == len(lotes):
                print(f"  detalles: lote {n}/{len(lotes)} ({(time.time() - t0) / 60:.0f} min)", flush=True)

    # Quien tiene al menos un disco propio con artículo en Wikipedia también es músico, aunque su
    # descripción empiece por otra cosa («American actor and rapper»: Will Smith, con «Big Willie
    # Style»). Decisión del 27/12/2026. Solo se mira entre las personas que no pasarían por la
    # descripción.
    def pasa_desc(e):
        descs = [x for x in (e["desc"].get("es"), e["desc"].get("en")) if x]
        return bool(descs) and any(descripcion_musical(x) for x in descs)
    dudosos = sorted((i for i in personas if info.get(i) and info[i]["wp"] > 0 and not pasa_desc(info[i])),
                     key=lambda x: int(x[1:]))
    tipos_disco = " ".join("wd:" + t for t in TIPOS_DISCO)

    def con_disco_lote(lote):
        vals = " ".join("wd:" + x for x in lote)
        for intento in range(3):
            try:
                b = sparql(f"""SELECT DISTINCT ?p WHERE {{ VALUES ?p {{ {vals} }} VALUES ?t {{ {tipos_disco} }}
                    ?d wdt:P175 ?p; wdt:P31 ?t. ?art schema:about ?d; schema:isPartOf ?w.
                    ?w wikibase:wikiGroup "wikipedia" }}""")
                return {qid(x["p"]["value"]) for x in b}
            except Exception:
                time.sleep(20)
        return None  # no se sabe: no se guarda
    # Lo ya mirado se guarda (datos/personas_con_disco.json) para no repetir la consulta, que es
    # lenta (75 min el 27/12/2026): cada semana solo se miran las personas nuevas y 1/8 de las
    # demás, por turnos, para notar discos nuevos.
    ruta_cache = os.path.join(SALIDA, "personas_con_disco.json")
    try:
        cache = json.load(open(ruta_cache, encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    semana = int(time.time() // (7 * 86400)) % 8
    mirar = [x for x in dudosos if x not in cache or int(x[1:]) % 8 == semana]
    print(f"Discos propios: {len(mirar)} por mirar de {len(dudosos)}", flush=True)
    with ThreadPoolExecutor(max_workers=3) as ex:
        lotes = [mirar[i:i + 300] for i in range(0, len(mirar), 300)]
        for lote, parte in zip(lotes, ex.map(con_disco_lote, lotes)):
            if parte is None:
                continue
            for x in lote:
                cache[x] = x in parte
    con_disco = {x for x in dudosos if cache.get(x)}
    os.makedirs(SALIDA, exist_ok=True)
    json.dump(cache, open(ruta_cache, "w", encoding="utf-8"), separators=(",", ":"))
    print(f"Personas que entran por tener discos con artículo: {len(con_disco)} de {len(dudosos)}", flush=True)

    motivos = Counter()
    motivos["(entran por tener discos propios con artículo)"] = len(con_disco)
    motivos_nombre = Counter()
    artistas = []
    for i in ids:
        e = info.get(i)
        if e is None:
            motivos["Wikidata no respondió (se reintentará la próxima semana)"] += 1
            continue
        if e["wp"] == 0:
            motivos["sin artículo en Wikipedia"] += 1
            continue
        nombres_posibles = [x for x in (e["titulos"].get("es"), e["nombres"].get("es"), e["titulos"].get("en"),
                                  e["nombres"].get("en"), e["nombres"].get("mul")) if x]
        # Nombre artístico antes que el real: si uno de los nombres es su seudónimo, ese (Woodkid y
        # no Yoann Lemoine). Igual que en la ficha de la app.
        normal = next(iter(nombres_posibles), None)
        # No vale como nombre artístico uno que solo añade nombres al de siempre («Tyler Robert
        # Joseph» en vez de «Tyler Joseph»): eso es el nombre completo, no un seudónimo.
        def solo_amplia(x):
            return normal is not None and len(x.split()) > len(normal.split()) and set(normal.lower().split()) <= set(x.lower().split())
        nombre = next((x for x in nombres_posibles if x.lower() in e["seudonimos"] and not solo_amplia(x)), None) or normal
        if nombre and nombres_posibles and nombre != nombres_posibles[0]:
            motivos_nombre["nombre artístico en vez del real"] += 1
        if not nombre:
            motivos["sin nombre en español, inglés ni multilingüe"] += 1
            continue
        if i in personas:
            if HUMANO not in e["tipos"]:
                motivos["no es una persona real"] += 1
                continue
            desc = e["desc"].get("es") or e["desc"].get("en") or ""
            # D14: debe presentarse primero como músico en su descripción en español o en inglés.
            descs = [x for x in (e["desc"].get("es"), e["desc"].get("en")) if x]
            # Basta con que UNA de las dos lo diga (propietario, 27/12/2026: «que salgan músicos sí o
            # sí»): Wikidata cambió en diciembre de 2026 miles de descripciones en español por otras
            # genéricas («profesora universitaria estadounidense» para la pianista Ursula Oppens).
            if not (i in con_disco or (descs and any(descripcion_musical(x) for x in descs))):
                motivos["persona sin descripción" if not desc else "descripción no musical"] += 1
                continue
            tipo = "f" if e["ocup"] & MUJER else "p"
            # D17: el primer papel concreto de la descripción (es o en); «músico» solo si no hay otro
            # (caso Shavo Odadjian: «músico estadounidense» / «Armenian-American bassist» → Bajista).
            concretos = [x for x in (papel_por_descripcion(e["desc"].get("es")), papel_por_descripcion(e["desc"].get("en")))
                         if x and x != MUSICO]
            papel = (concretos[0] if concretos else None) or next((r for r in PAPELES_PERSONA if r in e["ocup"] and r != MUSICO), None) \
                or (papel_por_descripcion(e["desc"].get("es")) or papel_por_descripcion(e["desc"].get("en"))
                    or next((r for r in PAPELES_PERSONA if r in e["ocup"]), ""))
        else:
            if not (e["tipos"] & grupo_set):
                motivos["ya no figura como grupo musical"] += 1
                continue
            tipo = "g"
            papel = next((r for r in PAPELES_GRUPO if r in e["tipos"]), "")
        # Nombres oficiales: etiquetas, títulos de Wikipedia, seudónimos y nombre de nacimiento.
        # Los seudónimos de Wikidata (P742) a veces son apodos («El Presidente», «Hova», «Weezy»): solo
        # cuentan si son el nombre que se muestra o el mismo nombre escrito de otra forma.
        base = set(e["nombres"].values()) | set(e["titulos"].values()) | e["nacimiento"] | {nombre}
        oficiales = base | {a for a in e["oficiales_extra"] if es_forma_del_nombre(a, base, i in personas)}
        # De los «también conocido como» de Wikidata, solo los que son el mismo nombre escrito de otra
        # forma («Jay Z», «Oli Sykes» de Oliver Sykes, «M Shadows»), no apodos ni motes («King of Pop»,
        # «El Presidente», «The Boss») (petición del propietario, 04/12/2026).
        todos = oficiales | {a for a in e["alias"] if es_forma_del_nombre(a, oficiales, i in personas)}
        # Personas, sin los nombres de en medio: «Matthew Charles Sanders» también como «Matthew Sanders».
        for a in (list(todos) if i in personas else []):
            partes = a.split()
            if len(partes) >= 3 and not any(p.lower() in ("de", "del", "la", "van", "von", "da", "di", "y", "and", "the") for p in partes):
                todos.add(partes[0] + " " + partes[-1])
        alias = sorted({a for a in todos if a != nombre})
        artistas.append(dict(id=i, tipo=tipo, fama=e["wp"], nombre=nombre, alias=alias,
                             anio=e["anio"], pais=e["pais"], papel=papel, foto=e["foto"],
                             fallecido=e["fallecido"] and i in personas))

    # Fotos de grupo que son el retrato de un solo miembro: fuera (fotos_grupos.py las mide).
    from fotos_grupos import cargar_cache, es_retrato_de_uno
    caras = cargar_cache()
    for a in artistas:
        if a["tipo"] == "g" and a["foto"] and es_retrato_de_uno(caras.get(a["foto"])):
            a["foto"] = None

    artistas.sort(key=lambda a: (-a["fama"], a["nombre"]))
    ruta = os.path.join(SALIDA, "artistas.tsv.gz")
    limpio = lambda s: s.replace("\t", " ").replace("\n", " ").replace("|", "/")
    with gzip.open(ruta, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write("\t".join(CABECERA) + "\n")
        for a in artistas:
            f.write("\t".join([a["id"], a["tipo"], str(a["fama"]), limpio(a["nombre"]),
                               "|".join(limpio(x) for x in a["alias"]),
                               str(a["anio"] or ""), a["pais"] or "", a["papel"],
                               limpio(a["foto"] or ""), "1" if a["fallecido"] else ""]) + "\n")
    tam = os.path.getsize(ruta)

    n_p = sum(a["tipo"] != "g" for a in artistas)
    n_g = len(artistas) - n_p
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    json.dump(dict(fecha=fecha, artistas=len(artistas), personas=n_p, grupos=n_g,
                   bytes=tam, prueba=prueba), open(os.path.join(SALIDA, "meta.json"), "w"),
              ensure_ascii=False, indent=1)

    num = lambda n: f"{n:,}".replace(",", ".")
    pct = lambda n: f"{100 * n / max(len(artistas), 1):.1f} %"
    sin_anio = sum(a["anio"] is None for a in artistas)
    sin_pais = sum(a["pais"] is None for a in artistas)
    con_foto = sum(bool(a.get("foto")) for a in artistas)
    fallecidos = sum(bool(a.get("fallecido")) for a in artistas)
    casos = casos_de_prueba(artistas)
    L = [f"# Informe de calidad — {fecha}", ""]
    if prueba:
        L += ["**Ejecución de prueba (solo algunas profesiones). No es la lista real.**", ""]
    L += [f"- Artistas en la lista: **{num(len(artistas))}** ({num(n_p)} personas, {num(n_g)} grupos)",
          f"- Tamaño del archivo: **{tam / 1e6:.1f} MB**".replace(".", ","),
          f"- Sin año: {num(sin_anio)} ({pct(sin_anio)})",
          f"- Sin país: {num(sin_pais)} ({pct(sin_pais)})",
          f"- Con foto: {num(con_foto)} ({pct(con_foto)})",
          f"- Fallecidos: {num(fallecidos)} ({pct(fallecidos)})",
          f"- Con su nombre artístico en vez del real: {num(motivos_nombre['nombre artístico en vez del real'])}",
          f"- Tiempo de generación: {(time.time() - t0) / 60:.0f} min", "",
          "## Descartados", ""]
    L += [f"- {m}: {num(n)}" for m, n in motivos.most_common()]
    L += ["", "## Casos de prueba de las reglas de búsqueda (D14)", "",
          "| Búsqueda | Resultado | Fallos | Primeros resultados |", "|---|---|---|---|"]
    L += [f"| {t} | {'✅' if ok else '❌'} | {fa} | {pr} |" for t, ok, fa, pr in casos]
    ok = sum(c[1] for c in casos)
    L += ["", f"**{ok} de {len(casos)} casos correctos.**", ""]
    open(os.path.join(SALIDA, "informe.md"), "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
