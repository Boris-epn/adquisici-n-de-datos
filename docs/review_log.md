# Registro de Revisión Cruzada y Uso de IA (`review_log.md`)

Este archivo registra la trazabilidad de especificaciones, Pull Requests, revisiones cruzadas, pruebas independientes y uso verificado de herramientas de IA para los módulos **M1–M8**, conforme a las secciones 4 y 15 de `05_web_scrapping.ipynb`.

## Instrucciones de registro

1. **Por cada módulo (M1–M8):** Actualizar la tabla de seguimiento con el enlace al Issue, Pull Request, enlace o resumen de la revisión, pruebas ejecutadas (propias + independientes del revisor), hash del commit integrado y responsables.
2. **Sobre revisión cruzada (Sec. 15):** El revisor debe comprobar el cumplimiento de la especificación, casos normales/error, pruebas independientes, reproducibilidad y manejo seguro de secretos; argumentar `Approve` o `Request changes` citando criterios y evidencias.
3. **Sobre uso de IA (*The Plausibility Trap*, Sec. 4):** Si se utilizan asistentes de IA, registrar abajo los prompts relevantes, sugerencias aceptadas o rechazadas, defectos detectados y la **evidencia de verificación independiente** (HTML reales, casos límite o cálculos manuales). **No incluir secretos, claves API ni volcados completos innecesarios.**

---

## Tabla de seguimiento por módulo (M1–M8)

| Módulo | Desarrollador | Revisor | Issue | PR | Revisión / Decisión | Pruebas propias e independientes | Commit integrado | Estado |
|---|---|---|---|---|---|---|---|---|
| **M1. Crawler** | `BrandonFreire` | `Boris-epn` | [#1](https://github.com/Boris-epn/adquisici-n-de-datos/issues/1) | `#11` (`feature/m1-crawler`) | Aprobado y mezclado | Offline pytest (`53 passed, 1 skipped bs4 opcional local`; `29 setup tests`); ejecución local `50 páginas / 1.000 URLs únicas` | `a9493c7` | Integrado |
| **M2. Downloader** | `Boris-epn` | `BrandonFreire` | [#2](https://github.com/Boris-epn/adquisici-n-de-datos/issues/2) | `#12` (`docs/m2-downloader-spec`) | Aprobado y mezclado en `main` | Offline pytest (`108 passed, 1 skipped bs4 opcional local` sobre `feff593`) + sondas independientes y lectura real de `urls.csv` de M1 | `bec1023` | Integrado |
| **M3. Extractor clásico** | `BrandonFreire` | `Boris-epn` | [#3](https://github.com/Boris-epn/adquisici-n-de-datos/issues/3) | `#13` (`feature/m3-classical-extractor`) | Aprobado y mezclado en `main` | Offline pytest en `.venv` (`197 passed, 0 skipped`, incluyendo `tests/test_classical_scraper_review.py` de `Boris-epn` desde `c77fa69`); ejecución real sobre `1.000` HTML locales (`998` completos, `2` sin descripción, `0` fallos, `0` UPC duplicados) y contraste `gold_extraction.csv` (`50/50`, `0` diferencias) | `0068f19` | Integrado |
| **M4. Extractor LLM** | `Boris-epn` | `BrandonFreire` | [#4](https://github.com/Boris-epn/adquisici-n-de-datos/issues/4) | `#14` (`feature/m4-llm-extractor`) | Aprobado y mezclado en `main` tras correcciones (`d0592c9`) | Suite offline en `main`: `220 passed` (6 `xfail` eliminados); entregables `books_llm.csv`, `llm_evidence.jsonl` y `books_enriched.jsonl` en `data/processed/` | `7d30de6` | Integrado |
| **M5. Validación** | `BrandonFreire` | `Boris-epn` | [#5](https://github.com/Boris-epn/adquisici-n-de-datos/issues/5) | `feature/m5-validation (PR pendiente)` | Pendiente revisión de `Boris-epn` | Suite offline completa: `252 passed, 0 failed` (`219` base + `33` nuevas pruebas offline en `tests/test_validation.py`, incluyendo ejemplo calculado manualmente) | Pendiente | Listo para revisión |
| **M6. Construcción del corpus** | `Boris-epn` | `BrandonFreire` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M7. Motor de búsqueda** | `BrandonFreire` | `Boris-epn` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M8. Evaluación RI** | `Boris-epn` | `BrandonFreire` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |

---

## Registro de uso de IA y verificación independiente

> Agregar una subsección por módulo o hito cuando se utilice asistencia de IA. No utilizar la salida de un LLM como implementación y única evidencia de correctitud.

### Plantilla de entrada de verificación de IA

- **Módulo / Tarea:** `MX — <Nombre>`
- **Integrante:** `<BrandonFreire | Boris-epn>`
- **Herramienta utilizada:** `<Nombre / modelo>`
- **Resumen del prompt:** `<Objetivo del prompt entregado a partir de docs/specifications/mX_*.md>`
- **Sugerencias aceptadas:** `<qué se adoptó y por qué>`
- **Sugerencias rechazadas o corregidas:** `<defectos o supuestos incorrectos detectados>`
- **Evidencia de verificación independiente:** `<HTML reales contrastados, cálculos manuales, casos límite en pytest>`

### Sección 5 — Exploración inicial del sitio (`docs/site-exploration`, borrador para revisión de `Boris-epn`)

- **Módulo / Tarea:** `Sección 5 — Exploración inicial del sitio (no implementa M1–M8)`
- **Integrante:** `BrandonFreire` *(borrador en espera de revisión, inspección visual opcional en DevTools y aprobación de `Boris-epn` en el PR)*
- **Herramienta utilizada:** Asistencia de agente de codificación para estructurar scripts temporales de exploración/verificación y redactar `docs/architecture.md` y `docs/data_dictionary.md`.
- **Resumen del prompt:** Inspeccionar en vivo `https://books.toscrape.com/` (sin copiar selectores externos), comparar HTML crudo HTTP sin JavaScript contra DOM renderizado en navegador, verificar `robots.txt` y documentar selectores, supuestos, ejemplos reales de `>= 5` fichas de distintas categorías y reglas de normalización propuestas.
- **Sugerencias aceptadas:** Uso de solicitudes secuenciales (pausa configurada `1.2 s`; deltas observados entre finalización de respuestas HTTP consecutivas `1.09–1.26 s`, todos `>= 1.0 s`), lectura de bytes HTTP decodificados explícitamente como UTF-8, selectores descendientes resilientes (`table.table.table-striped tr`) y extracción de `image_url` desde `#product_gallery img` de la ficha en lugar de la miniatura del catálogo.
- **Sugerencias rechazadas o corregidas:**
  - Se evitó depender de `> tbody > tr` (solo presente tras la normalización HTML5 del navegador, ausente en HTML crudo HTTP) y se descartó `requests.Response.text` por defecto tras verificar que `Content-Type: text/html` omite `charset` y provoca lectura `ISO-8859-1` (`Â£`) si no se fuerza UTF-8.
  - **Correcciones aplicadas tras revisión (`Request changes`) de `Boris-epn` en el PR:**
    1. *Tiempo de espera:* corregida la discrepancia entre la descripción previa del PR (`>= 1.25 s`) y la pausa real configurada (`1.2 s`), precisando en `docs/architecture.md` los deltas observados (`1.09–1.26 s` entre respuestas HTTP consecutivas sin Edge; `~9.2–9.7 s` con captura DOM).
    2. *Representación de nulos:* diferenciado explícitamente en `docs/data_dictionary.md` entre `None` (Python), `null` (JSON/JSONL) y `""` (CSV UTF-8), manteniendo estricta distinción respecto a `0` / `"0"`.
    3. *Equivalencia CSS ↔ XPath ante elementos intermedios:* alineados todos los pares CSS/XPath en `docs/architecture.md` y `docs/data_dictionary.md` (`//` vs `/`, `contains(concat(' ', normalize-space(@class), ' '), ' ... ')`, `//*[@id='...']`, `(.//ul[...]//li//a)[3]` y distinción estricta entre `#product_description + p` ↔ `following-sibling::*[1][self::p]` frente a `#product_description ~ p` ↔ `following-sibling::p[1]`).
- **Evidencia de verificación independiente:**
  - `https://books.toscrape.com/robots.txt` verificado en vivo: HTTP `404` (`nginx/1.21.6`, `153` bytes, `2026-12-27T20:12:53Z`).
  - Inspección secuencial en vivo (`2026-12-27T20:12–20:16Z`) por HTTP crudo (`requests`) y DOM headless de Microsoft Edge (`msedge.exe --headless=new --dump-dom`) sobre portada (`/`), `catalogue/page-2.html`, `catalogue/page-3.html`, categoría `Mystery` (`index.html` y página final `page-2.html` sin enlace `next`), 6 páginas de categoría adicionales y **7 fichas individuales de 7 categorías distintas** (`Travel`, `Mystery`, `Historical Fiction`, `Science`, `Poetry`, `Food and Drink`, `Default`): equivalencia del 100 % en atributos M1/M3 entre HTTP sin JS y DOM.
  - Verificación programática offline de selectores y reglas sobre las capturas reales guardadas y suite offline `python -m pytest -v` (`30/30` en verde).

### M1. Crawler — Descubrimiento de URLs (`feature/m1-crawler`, Issue `#1`)

- **Módulo / Tarea:** `M1 — Crawler (Descubrimiento de URLs)`
- **Integrante:** `BrandonFreire` *(revisado y mezclado en `main` por `Boris-epn` en PR `#11`, commit `a9493c7`)*
- **Herramienta utilizada:** Asistencia de agente de codificación para redactar `docs/specifications/m1_crawler.md`, implementar `src/crawler.py` y construir la suite offline en `tests/test_crawler.py` a partir de `docs/architecture.md` y `notebooks/05_web_scrapping.ipynb` (Secciones 4 y 6).
- **Resumen del prompt:** Diseñar la especificación con contrato congelado `M1 -> M2` (`data/processed/urls.csv` con `doc_id`, `source_url`, `catalogue_url`, `discovered_at`), implementar el crawler secuencial con cola FIFO, conjunto `visited`, limitación de tasa `>= 1.0 s`, `Retry-After`, decodificación UTF-8 explícita y pruebas 100 % offline con fixtures locales y mocks.
- **Sugerencias aceptadas:**
  - Recorrido secuencial estricto mediante `collections.deque` y conjunto `visited` con canonicalización de raíz (`/`, `/index.html`, `/catalogue/page-1.html`) para cortar ciclos.
  - Decodificación explícita desde bytes (`resp.content.decode("utf-8")`) y respaldo intacto de bytes en `data/raw/catalogue/page_XXX.html`.
  - Validación de alcance de redirecciones con `allow_redirects=False` y verificación de host permitido antes de seguir cada salto.
  - Soporte estricto de `Retry-After` tanto en segundos numéricos como en formato HTTP-date RFC junto con backoff exponencial acotado.
  - Parser dual con `beautifulsoup4` (`lxml`/`html.parser`) y respaldo automático en stdlib `html.parser.HTMLParser` para mantener compatibilidad local y en CI.
- **Sugerencias rechazadas o corregidas:**
  - *Error de espacio de nombres de excepciones:* las pruebas offline detectaron referencia incorrecta en `requests` para `InvalidURL` / `URLRequired`; se corrigió a `requests.exceptions.InvalidURL` y `requests.exceptions.URLRequired`.
  - *Validación de flotantes no finitos:* se añadió rechazo explícito (`math.isfinite`) ante valores `NaN` o `Inf` en parámetros de configuración (`delay_seconds`, `timeout_seconds`, `backoff_base`).
  - *Evitación de doble espera en reintentos:* se ajustó el bucle de reintentos para no aplicar doblemente la pausa mínima tras una espera de backoff / `Retry-After`.
  - *Filtrado de `href` solo fragmento (`#...`):* se descartaron enlaces puramente de ancla antes de `urllib.parse.urljoin` para evitar falsos positivos de fichas/paginación.
  - *Corrección de fixture local:* se corrigió un enlace `next_href` relativo en una fixture de prueba para reflejar la profundidad real de `/catalogue/page-2.html`.
  - *Cierre implícito de hermanos `<li>` en HTML5:* las pruebas adversariales detectaron que en `_CatalogueHTMLParser` (respaldo stdlib) un `<li>` sin etiqueta de cierre `</li>` antes de un `<li>` hermano no cerraba implícitamente al elemento previo (p. ej., `<li class="previous">...<li class="next">`); se añadió el cierre implícito conforme a HTML5.
- **Evidencia de verificación independiente:**
  - Suite offline `python -m pytest -v`: `82 passed, 1 skipped` en entorno local sin `bs4` (`53 passed, 1 skipped` de `tests/test_crawler.py` cubriendo paginación, ciclos, duplicados, redirecciones, entidades HTML, cierre implícito de `<li>`, UTF-8 `£`, rate limit `>= 1.0 s`, `Retry-After`, `404`, no-HTML y `OSError`; más `29 passed` de `tests/test_setup_config.py`).
  - Ejecución secuencial única local de `python -m src.crawler` frente a `https://books.toscrape.com/`: `pages_crawled=50`, `unique_urls_found=1000`, `duplicates_discarded=0`, `errors=[]`, `count_difference=0`; verificado `data/processed/urls.csv` en UTF-8 sin BOM con exactamente 4 columnas (`doc_id`, `source_url`, `catalogue_url`, `discovered_at`) y cálculo determinista `hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]`.

### M2. Downloader — Adquisición y almacenamiento del HTML (`docs/m2-downloader-spec`, Issue `#2`, PR `#12`)

- **Módulo / Tarea:** `M2 — Downloader (Adquisición y almacenamiento del HTML)`
- **Integrantes:** `Boris-epn` (implementación y pruebas) / `BrandonFreire` (revisión cruzada, sondas independientes y limpieza documental final).
- **Herramienta utilizada:** ChatGPT/Codex (apoyo para especificación, implementación inicial y ampliación de pruebas de M2) y agente de codificación (apoyo para revisión cruzada, sondas de casos borde y ordenamiento documental).
- **Resumen del prompt:** Elaborar `docs/specifications/m2_downloader.md` e implementar `src/downloader.py` para leer `data/processed/urls.csv` (conservando el `doc_id` de M1), guardar los bytes HTML originales en `data/raw/books/<doc_id>.html`, registrar éxitos y fallos en `data/processed/crawl_log.csv`, soportar reanudación por SHA-256, reintentos acotados con backoff y `Retry-After`, límites ante `429`/`503` y pruebas 100 % offline.
- **Sugerencias aceptadas:**
  - Reanudación con verificación SHA-256 antes de reutilizar un archivo existente (`reused`).
  - Escritura atómica mediante archivo temporal (`tempfile.NamedTemporaryFile` + `fsync` + `os.replace`) conservando bytes crudos (`response.content`) y preservando la copia previa ante fallos con `--update`.
  - Validación de manifiesto (columnas requeridas, conflictos `doc_id ↔ source_url`, duplicados e inválidos) y cabecera incompatible de `crawl_log.csv`.
  - Pruebas offline con respuestas HTTP simuladas, reloj virtual y verificación explícita de esperas en `sleep(...)`.
- **Sugerencias rechazadas o corregidas (tras revisión `Request changes` en PR `#12`):**
  - *Redirección con `Location` en blanco (`"   "`):* anteriormente superaba la comprobación *truthy*, `urljoin(url, "   ")` devolvía la misma URL válida y realizaba una segunda petición innecesaria (`downloaded` en lugar de `failed`). Corregido con `.strip()` y validación explícita de cadena vacía.
  - *Cuerpo HTTP `200 OK` vacío o solo espacios:* anteriormente se guardaba como ficha válida (`bytes=0`). Corregido rechazando `not response.content.strip()`.
  - *Mensaje de columnas faltantes en `load_manifest()`:* ajustado para listar explícitamente las columnas ausentes (`sorted(REQUIRED - set(reader.fieldnames or []))`).
  - *Ordenamiento documental en `docs/review_log.md`:* corregido el pegado accidental de M2 dentro del bloque de M1, eliminando duplicados y corrigiendo rutas erróneas (`data/raw/books/<doc_id>.html` y `data/processed/crawl_log.csv`).
- **Evidencia de verificación independiente:**
  - Suite completa `python -m pytest -v`: `108 passed, 1 skipped` (`109` recolectadas; omitida únicamente `test_parse_catalogue_page_bs4_and_stdlib_parity` por ausencia local de `bs4`). Incluye pruebas de `Location` en blanco, cuerpo vacío/espacios, `Retry-After: 7` en `429` y `503`, backoff exponencial `[1, 2, 4]` en `500`/`502`/`504`, corte en `503` tras 3 respuestas consecutivas (`[1, 2]`), hash alterado, manifiesto vacío, `--update` fallido preservando copia previa, bytes UTF-8 crudos (`£51.77`), redirección relativa y 6.ª redirección rechazada, duplicados/inválidos, CLI `main()` y columnas faltantes nombradas.
  - Verificación de interoperabilidad real M1 → M2 con `load_manifest()` sobre `data/processed/urls.csv` (`1000` válidas, `0` inválidas, `0` duplicadas, conservando `doc_id` de M1) y sondas adversariales offline de casos límite.
  - Alcance pendiente conocido (documentado en PR `#12`): adquisición real completa con M2 aún no ejecutada y argumentos CLI/dotenv para `delay`/`timeout`/`retries` no incluidos en esta versión.

### M3. Extractor clásico — Extracción estructurada offline (`feature/m3-classical-extractor`, Issue `#3`, PR `#13`)

- **Módulo / Tarea:** `M3 — Extractor clásico mediante selectores`
- **Integrante:** `BrandonFreire` *(revisado y mezclado en `main` por `Boris-epn` en PR `#13`, commit `0068f19`, estado `Integrado`)*
- **Herramienta utilizada:** Asistencia de agente de codificación para redactar `docs/specifications/m3_classical_extractor.md`, implementar `src/classical_scraper.py`, preparar `data/gold_standard/gold_extraction.csv` vacío y construir pruebas 100 % offline.
- **Resumen del prompt:** Implementar de forma spec-driven la parte automatizable del Issue `#3` en la rama `feature/m3-classical-extractor`: procesar únicamente HTML locales en `data/raw/books/<doc_id>.html` decodificados en UTF-8 con `BeautifulSoup` + `lxml`, emitir `data/processed/books_classical.csv` (13 columnas, UTF-8 sin BOM) con preservación de nulos vs. `0`, conservación de registros parciales, reporte de UPCs duplicados sin borrado, cero peticiones de red y preparación de `data/gold_standard/gold_extraction.csv` vacío para anotación manual posterior.
- **Sugerencias aceptadas:**
  - Contrato de columnas congelado según el orden posicional de la Sección 8 de `notebooks/05_web_scrapping.ipynb` (`doc_id, book_id, title, category, description, price, currency, rating, available_stock, number_of_reviews, image_url, source_url, scraped_at`), reconciliado con `docs/data_dictionary.md`.
  - Decodificación estricta `raw_bytes.decode("utf-8")` sin respaldo `ISO-8859-1`, escritura atómica en UTF-8 sin BOM (`tempfile.NamedTemporaryFile` + `os.fsync` + `os.replace`) y validación simétrica `doc_id <-> source_url` al leer `urls.csv` (`utf-8-sig`).
  - Selectores `table.table.table-striped tr` sin depender de `> tbody > tr`, respaldos en `div.product_main p.price_color` y `p.instock.availability`, y resolución de `image_url` desde `#product_gallery img` mediante `urljoin` con validación `http`/`https`.
  - Creación de `data/gold_standard/gold_extraction.csv` únicamente con cabecera (0 filas anotadas) para evitar sesgo circular con M3/M4 conforme a la Sección 9 de `notebooks/05_web_scrapping.ipynb`.
- **Sugerencias rechazadas o corregidas:**
  - *Búsqueda de descripción tras `#product_description`:* se descartó buscar `<p>` indefinidamente hasta el final del documento; se impuso detención ante `.sub-header` o cualquier límite estructural (`h1`–`h6`, `table`, `section`, `article`, `footer`, `ul.pager`, o hermano con otro `id`), distinguiendo `#product_description` ausente (nulo legítimo sin `FieldError`) de `#product_description` huérfano sin `<p>` (`None` + `FieldError`).
  - *Validación independiente de precio y moneda:* se evitó asumir símbolo + número acoplados o aceptar comas decimales europeas ambiguas (`"£26,08"` → monto `None`), exigiendo `Decimal` finito `>= 0` cuantizado a 2 decimales y serializado como cadena en JSON para compatibilidad con `json.dumps`.
  - *Precedencia y contradicciones en `available_stock`:* se rechazó convertir `"In stock"` sin cifra en `0` o `1`, y se marcó como contradictorio (`None` + `FieldError`) cualquier texto con `"out of stock"` acompañado de conteo `> 0`.
  - *Protección ante fallo total del lote:* si `total_manifest_entries > 0` y `records_extracted == 0` (o falta `raw_dir`), se evita sobrescribir cualquier `books_classical.csv` previo con un CSV vacío y el CLI retorna código `1`.
- **Evidencia de verificación independiente:**
  - Suite completa en `.venv` (`beautifulsoup4==4.15.0`, `lxml==6.2.1`, `pytest==9.2.0`): **`195 passed, 0 failed, 0 skipped`** (`86` en `tests/test_classical_scraper.py`, `54` en `tests/test_crawler.py` incluyendo paridad `bs4`/`lxml`, `28` en `tests/test_downloader.py`, `27` en `tests/test_setup_config.py`).
  - Auditoría independiente y sondas adversariales empíricas: compatibilidad validada sobre los `1.000` registros reales de `data/processed/urls.csv` de M1 (`0` inválidos, `0` duplicados), lote sintético de `1.000` HTML (`2,063 s`), verificación AST y *monkeypatch* de cero red (`requests`/`urllib.request`), y pruebas de frontera (nulos vs. `0`, UPCs duplicados sin borrado, BOM en manifiesto/log, límites estructurales de `#product_description`, fallo total sin sobrescribir salida previa).
  - Ejecución real local `python -m src.classical_scraper` sobre las `1.000` fichas de `data/raw/books/`: `records_extracted=1000`, `complete_records=998`, `partial_records=2` (sin `description`), `failed_documents=0`, `field_errors=[]`, `duplicate_upcs={}`, `1000` UPCs únicos (`data/processed/books_classical.csv` ignorado por `.gitignore`).
  - Consolidación y verificación de `data/gold_standard/gold_extraction.csv` (`50/50` filas, UTF-8 sin BOM, `22` categorías, `0` descripciones vacías en la muestra): `0/500` diferencias entre `gold_extraction.csv` y `books_classical.csv` en los 10 atributos extraídos (`1–25` revisadas por `Boris-epn`/`BrandonFreire`; `26–50` anotadas manualmente por `BrandonFreire`, pendientes de confirmación cruzada de `Boris-epn`).
  - **Pruebas independientes del revisor (`Boris-epn`, commit `c77fa69`):** renombrado `tests/test1_clasical_scraper.py` → `tests/test_classical_scraper_review.py` (conservando el archivo separado y la autoría para trazabilidad conforme a la Sec. 15, ahora descubierto automáticamente por `pytest` y CI). Suite completa `.venv\Scripts\python.exe -m pytest -q` → **`197 passed in 1.36s`** (`0 failed, 0 skipped`), incluyendo los `2` casos (`html.parser` y `lxml`) que verifican `available_stock=None` frente a `number_of_reviews=0`, preservación de ceros iniciales en `book_id` (`"00001234"`), descripción ausente (`None`) e `image_url` relativa.


### M4. Extractor LLM — Issue `#4` (`feature/m4-llm-extractor`, PR `#14`, commit `7d30de6`, `Integrado`)

- **Desarrollador:** `Boris-epn`. **Revisor:** `BrandonFreire`. *(Aprobado y mezclado en `main` en PR `#14`, commit `7d30de6`, tras correcciones en `d0592c9`.)*
- **Uso de IA:** ChatGPT/Codex colaboró en el esquema, la revisión y los casos de prueba. Copilot se utilizó para corregir y optimizar código.
- **Alcance de la revisión:** las validaciones de campos literales, su contexto HTML, la resolución de URLs absolutas, la conservación de filas fallidas/sin HTML, el manejo de secretos vía `.env` y el flujo con cliente simulado.
- **Correcciones aplicadas tras `Request changes` (`d0592c9`):** salidas definitivas en `data/processed/` (`books_llm.csv`, `llm_evidence.jsonl`, `books_enriched.jsonl`), resolución de `image_url` absolutas mediante `urljoin`, conservación de metadatos y filas fallidas, límite de 3 intentos y timeout configurado, lectura de configuración desde `.env` e instrucción explícita para tratar el HTML como datos. Se eliminaron los 6 `xfail` previos.
- **Estado final de pruebas y entregables en `main` (`7d30de6`):** suite offline completa en `220 passed` (6 `xfail` eliminados). Los entregables congelados `books_llm.csv`, `llm_evidence.jsonl` y `books_enriched.jsonl` en `data/processed/` alinean 50/50 `doc_id` con `sample_50.csv` y `gold_extraction.csv`, con 13 columnas CSV, `estado_extraccion="ok"` y URLs de imagen absolutas.
- **Observación técnica menor (no bloqueante, mejora futura sin modificar M4):** en `src/llm_scraper.py::obtener_fuentes_campos()`, la búsqueda de la fuente de `description` detiene el recorrido de hermanos ante encabezados `h1`–`h6` (`description.find_next_sibling(["p", "h1", "h2", "h3", "h4", "h5", "h6"])`), pero **no** se detiene ante límites estructurales como `<section>`, `<footer>` o `<table>` (a diferencia de `_is_description_boundary()` en M3). Se registra únicamente como observación menor de mejora sin modificar `src/llm_scraper.py` ni los entregables congelados de M4.
- **Limitaciones e integridad experimental:** durante el ajuste de una propuesta previa de validación el asistente comparó resultados y HTML de las 50 fichas reservadas (sin modificar la muestra ni el gold standard). Las pruebas automatizadas usan cliente simulado para garantizar ejecución 100 % offline; `books_llm.csv` no registró latencia ni consumo de tokens por petición en un log separado, por lo que M5 deriva la aproximación temporal desde las marcas `scraped_at`.

### M5. Validación de calidad y robustez — Issue `#5` (`feature/m5-validation (PR pendiente)`, `Listo para revisión`)

- **Módulo / Tarea:** `M5 — Validación de calidad y robustez`
- **Integrante:** `BrandonFreire` *(desarrollador A; estado `Listo para revisión`, pendiente revisión independiente de `Boris-epn`)*
- **PR / Rama:** `feature/m5-validation (PR pendiente)`
- **Estado:** `Listo para revisión`
- **Herramienta utilizada:** Asistencia de agente de codificación para estructurar la especificación `docs/specifications/m5_validation.md`, el módulo de evaluación `src/validation.py` y las pruebas offline en `tests/test_validation.py` a partir de `notebooks/05_web_scrapping.ipynb` (Secciones 4 y 11).
- **Resumen del prompt:** Elaborar la especificación SDD en `docs/specifications/m5_validation.md` y planificar la implementación 100 % offline de `src/validation.py` para comparar M3 y M4 contra `gold_extraction.csv` (50 fichas × 10 campos = 500 comparaciones por método), ejecutar el experimento emparejado de robustez (10 originales vs. 10 variantes HTML locales), calcular métricas por campo y globales (incluyendo ejemplo manual verificable) y generar tablas, gráficos y análisis de errores.
- **Sugerencias aceptadas:**
  - Especificar comparación numérica con `Decimal` para `price` (resolviendo discrepancias puramente de formato `'36.5'` vs. `'36.50'`) y reportar tanto exactitud estricta como con espacios normalizados (`\xa0` / `&nbsp;`) para `description`, con base en las diferencias empíricas verificadas entre `books_llm.csv` y `gold_extraction.csv`.
  - Separar explícitamente la tasa de valores sin evidencia sobre predicciones no nulas respecto de los campos legítimamente ausentes (`pred is None`), sin excluir fallos del denominador (`500`).
  - Documentar honestamente la indisponibilidad de API/credenciales LLM para M4 en las variantes de robustez sin invocar `src.llm_scraper.main()` ni fabricar métricas.
- **Sugerencias rechazadas o corregidas:**
  - Se descartó silenciar diferencias de entidades HTML (`&quot;`, `&#39;`) en `description` mediante `html.unescape()` dentro de la comparación estándar para no ocultar el efecto real del prompt literal de M4 en la evaluación comparativa.
- **Evidencia de verificación independiente:**
  - Contrastado manualmente el alineamiento `50/50` de `doc_id` entre `sample_50.csv`, `gold_extraction.csv`, `books_classical.csv` (`0/500` diferencias literales) y `books_llm.csv` (`11/500` diferencias literales: 3 de formato decimal en `price`, 6 de `\xa0` y 2 de entidades HTML/`\xa0` en `description`, cero mojibake).
  - **Pruebas automatizadas:** `Suite offline completa: 252 passed, 0 failed` (`219` base + `33` nuevas pruebas offline en `tests/test_validation.py`, incluyendo ejemplo calculado manualmente).
  - **Métricas M5 verificadas (`docs/reports/m5_validation_metrics.json`, 50 docs × 10 campos = 500 comparaciones/método):**
    - **M3 (`books_classical.csv`):** `100.00%` (`500/500`) en modo estricto y normalizado; `omitted=0`, `erroneous=0`, `invented=0`, `execution_errors=0`; ejecución en proceso sobre los 50 HTML locales `mean=0.00644 s/doc`, `median=0.00475 s/doc` (`total=0.322 s`); alcance temporal en `scraped_at` congelado (1.000 docs) `22.0 s`; costo `$0.00`.
    - **M4 (`books_llm.csv` + `llm_evidence.jsonl`):** modo estricto `98.40%` (`492/500`; `price` `50/50` vía `Decimal`, `description` `42/50`), modo normalizado `99.60%` (`498/500`; `description` `48/50` al colapsar `\xa0`, permaneciendo 2 discrepancias por entidades HTML `&quot;`/`&#39;` copiadas desde `<meta name="description">`); `omitted=0`, `invented=0`, `unsupported_rate=0.00%` (`0/500`), `execution_errors=0`; alcance temporal medido `266.0 s` (`5.32 s/doc` amortizado; 49 deltas entre filas con `median=4.0 s`, `mean=5.43 s`, `max=37.0 s`); `cost_per_doc=N/A` (sin registro de tokens/costo en los artefactos de M4).
    - **Robustez (`10` categorías distintas `T01`–`T10`, validez gold `10/10` = `100%`):**
      - **M3 congelado:** `100.00%` → `89.00%` ($\Delta Accuracy = -11.00\text{ pp}$, `10` omitidos + `1` erróneo).
      - **M4 congelado (ejecución en vivo con `.env` local no versionado):** `100.00%` → `30.00%` ($\Delta Accuracy = -70.00\text{ pp}$; `30/30` en las 3 variantes aceptadas `T02`, `T06`, `T09` y `7` `execution_errors` = `70` omitidos en `T01`, `T03`, `T04`, `T05`, `T07`, `T08`, `T10`). Causa raíz verificada offline: los selectores CSS rígidos en `src/llm_scraper.py::obtener_fuentes_campos()` dentro de `validar_y_limpiar_json()` rechazan el documento cuando el HTML perturba sus selectores (aunque `T02` pasó por usar `table tr`).
  - **Gráfico (`docs/reports/m5_accuracy_latency.png`):** corregida la etiqueta de la barra de M4 variantes en `src/validation.py` (`"M4 Variantes\n(10 HTML)"` cuando `status == "ok"`, `"M4 Variantes\n(error parcial)"` cuando `status == "partial_error"`, y `"(sin API)"` para `unavailable`) y regenerada la imagen directamente desde `docs/reports/m5_validation_metrics.json` sin volver a invocar la API.
  - **Correcciones aplicadas tras revisión (`Request changes`) de `Boris-epn` sobre `884ffe1`:**
    1. *Validación estricta de `sample_50` y `gold_extraction`:* `_load_csv_rows(..., required_columns=...)`, `_rows_to_doc_map(..., reject_duplicates=True)` y `_validate_sample_and_gold()` impiden columnas ausentes, `doc_id` duplicados/vacíos y filas faltantes en gold (evitando que una ausencia simultánea de gold y predicción se cuente como 10 `correct_null`).
    2. *Registro por ficha e intento en robustez de M4:* `RobustnessResult` añade `attempt_logs`, `api_error_docs` y `validator_rejected_docs` distinguiendo `api_error` vs. `validator_rejection` y duración por intento; si hay fallos parciales de API se reporta `status="partial_error"` con `reason`/`impact` explícitos (y se aclara en `m5_validation_report.md` que la corrida previa en vivo no persistió `attempt_logs` y no se repitió para no gastar cuota).
    3. *Filas con `estado_extraccion != "ok"` y valores residuales:* en `evaluate_extraction()`, cuando `status_failed=True` se fuerza `effective_pred_row=None`, de modo que cuenta como `execution_errors += 1` y `omitted`/`correct_null` sin sumar campos residuales como `correct_present` ni `invented`.
  - **Entregables generados:** `docs/specifications/m5_validation.md`, `src/validation.py`, `docs/reports/m5_validation_report.md`, `docs/reports/m5_validation_metrics.json`, `docs/reports/m5_accuracy_latency.png`, `tests/test_validation.py`, `tests/fixtures/m5/synthetic_book.html` y el directorio ignorado por Git `data/processed/m5_robustness_html/` (`10` variantes HTML locales).
