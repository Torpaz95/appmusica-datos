# Informe de calidad — 2026-12-28 01:21 UTC

- Artistas en la lista: **333.298** (244.511 personas, 88.787 grupos)
- Tamaño del archivo: **8,1 MB**
- Sin año: 47.755 (14.3 %)
- Sin país: 28.860 (8.7 %)
- Con foto: 117.521 (35.3 %)
- Fallecidos: 88.540 (26.6 %)
- Con su nombre artístico en vez del real: 547
- Tiempo de generación: 226 min

## Descartados

- persona sin descripción: 37.436
- descripción no musical: 36.844
- sin nombre en español, inglés ni multilingüe: 21.541
- sin artículo en Wikipedia: 8.482
- (entran por tener discos propios con artículo): 2.071

## Casos de prueba de las reglas de búsqueda (D14)

| Búsqueda | Resultado | Fallos | Primeros resultados |
|---|---|---|---|
| cyrus | ✅ |  | Miley Cyrus, Billy Ray Cyrus, Noah Cyrus, Cyrus Chestnut, Trace Cyrus |
| brown | ✅ |  | James Brown, Brown Eyed Girls, Chris Brown, Les Brown, Mel B |
| moz | ✅ |  | Wolfgang Amadeus Mozart, Leopold Mozart, Mozart Camargo Guarnieri, Maria Anna Mozart, Constanze Mozart |
| beeth | ✅ |  | Ludwig van Beethoven, Johann van Beethoven, Beethova Obas |
| beatles | ✅ |  | The Beatles |
| rolling | ✅ |  | The Rolling Stones, Rolling Quartz, Rolling Blackouts Coastal Fever |
| stones | ✅ |  | The Rolling Stones, 12 Stones, The Stones, Stonesilk, Age of Stones |
| rosal | ✅ |  | Rosalía, Arisa, Rosalyn Tureck |
| bring me | ✅ |  | Bring Me the Horizon |
| metal | ✅ |  | Metallica, MF DOOM, Metal Church, Eagles of Death Metal, Metalium |
| los del r | ✅ |  | Los del Río |
| camaron | ✅ |  | Camarón de la Isla, Cam, Manuel Blanco Camarón |
| bad bun | ✅ |  | Bad Bunny |
| br | ✅ |  | Brigitte Bardot, Britney Spears, Bruce Willis, Bruno Mars, Bruce Springsteen |
| depp | ❌ | aparece «Johnny Depp» | Johnny Depp, Ludwig Deppe, Buddy Deppenschmidt, Gay for Johnny Depp, Depp Jones |
| scarlett | ❌ | aparece «Scarlett Johansson» | Scarlett Johansson, Debrah Scarlett, Scarlett la Queen, Scarlett Santana, Scarlett Stevens |
| hannah mont | ✅ |  |  |
| woodkid | ✅ |  | Woodkid |
| yoann lemoine | ✅ |  | Woodkid |
| matthew sanders | ❌ | «M. Shadows» no aparece |  |

**17 de 20 casos correctos.**
