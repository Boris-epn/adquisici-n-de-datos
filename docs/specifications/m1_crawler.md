# Especificación de Módulo: M1 — Crawler (Descubrimiento de URLs)

> **Estado del documento:** Especificación funcional y de interfaz para el Issue `#1` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/1`), elaborada conforme a la Sección 4 de `notebooks/05_web_scrapping.ipynb` antes de implementar `src/crawler.py`. El contrato de salida `data/processed/urls.csv` queda congelado para permitir el desarrollo paralelo de M2 (`src/downloader.py`, `Boris-epn`).

## 1. Propósito, entradas, salidas y tipos de datos

- **Propósito:** Descubrir de forma secuencial, determinista y respetuosa todas las URLs únicas de las fichas individuales de libros en [`https://books.toscrape.com/`](https://books.toscrape.com/) recorriendo la paginación principal del catálogo (sin construir URLs artificialmente a partir de IDs consecutivos), resguardar los HTML crudos de cada página de catálogo visitada y emitir el manifiesto congelado `data/processed/urls.csv` junto con un reporte estructurado de estadísticas y errores (`CrawlStats`).
- **Entradas:**
  - `base_url` (`str`, por defecto `"https://books.toscrape.com/"`): URL inicial del catálogo principal.
  - Configuración opcional en `.env` (cargada de forma segura solo si el archivo existe mediante `python-dotenv`, sin fallar ante ausencia de `.env` y con respaldo en `.env.example`) y argumentos CLI (`python -m src.crawler`):
    - `SCRAPER_USER_AGENT` (`str`, por defecto `"books-scraping-ri-student-project/1.0"`).
    - `SCRAPER_DELAY_SECONDS` (`float`, por defecto `1.0`, acotado estrictamente a `>= 1.0`).
    - `SCRAPER_TIMEOUT_SECONDS` (`float`, por defecto `15.0`, debe ser `> 0`).
    - Parámetros de ejecución (`CrawlerConfig`): `output_csv` (`Path`), `raw_dir` (`Path`), `max_retries` (`int >= 0`, por defecto `3`), `backoff_base` (`float > 0`, por defecto `1.0`), `max_pages` (`int | None`, por defecto `None` para recorrer hasta el fin de la paginación).
  - Respuestas HTTP `GET` secuenciales de páginas HTML del catálogo (`Content-Type` HTML, bytes crudos en UTF-8).
- **Salidas:**
  - **Manifiesto congelado para M2 (`data/processed/urls.csv` por defecto):** Archivo CSV estándar en **UTF-8 sin BOM** (`encoding="utf-8"`, `newline=""`), con fila de cabecera obligatoria y exactamente **4 columnas** en orden fijo:
    1. `doc_id` (`str`, no nulo)
    2. `source_url` (`str`, no nulo)
    3. `catalogue_url` (`str`, no nulo)
    4. `discovered_at` (`str`, no nulo)
  - **Respaldo local de páginas de catálogo (`data/raw/catalogue/` por defecto):** Archivos HTML crudos con los **bytes HTTP originales intactos** (`resp.content`, nunca `resp.text` recodificado), nombrados determinísticamente por orden de rastreo sin riesgo de *path traversal* (`page_001.html`, `page_002.html`, ...). Este directorio es estrictamente disjunto de `data/raw/books/` (reservado a M2).
  - **Reporte estructurado de ejecución (`CrawlStats`):** Objeto/diccionario (`to_dict()`) con:
    - `pages_crawled` (`int`): total de páginas de catálogo descargadas y guardadas válidamente.
    - `unique_urls_found` (`int`): total de fichas únicas emitidas en `urls.csv`.
    - `duplicates_discarded` (`int`): total de duplicados descartados (suma de `duplicate_book_urls` + `duplicate_page_urls`).
    - `duplicate_book_urls` (`int`): enlaces a fichas repetidos entre tarjetas o páginas.
    - `duplicate_page_urls` (`int`): enlaces de paginación ya visitados o ya encolados (incluye protección ante ciclos).
    - `errors` (`list[CrawlError]`): lista de incidencias (`url`, `error_type`, `message`, `http_status`).
    - `expected_books` (`int`, por defecto `1000`): referencia anunciada por el catálogo general.
    - `announced_books` (`int | None`): conteo anunciado extraído de la página si está presente.
    - `count_difference` (`int`): `unique_urls_found - expected_books` para auditar y justificar cualquier diferencia frente a los 1.000 libros esperados.
    - `raw_files_saved` (`list[Path]`): rutas de los archivos HTML de catálogo escritos en disco.
    - `output_csv` (`Path`): ruta del manifiesto generado.
- **Tipos de datos y reglas de normalización (Contrato Congelado M1 -> M2):**
  - `doc_id`: exactamente **16 caracteres hexadecimales en minúsculas** (`^[0-9a-f]{16}$`), calculados de forma determinista e independiente del extractor exclusivamente a partir del `source_url` canónico:
    ```python
    hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]
    ```
  - `source_url`: URL completa y canonicalizada de la ficha individual del libro, resuelta contra la URL de la página de catálogo donde fue descubierta mediante `urllib.parse.urljoin(page_url, href.strip())` (ej. `https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html`). Sin duplicados en todo el archivo y conservando el orden de primer descubrimiento.
  - `catalogue_url`: URL canonicalizada de la página de catálogo donde el libro fue descubierto **por primera vez** (ej. `https://books.toscrape.com/` o `https://books.toscrape.com/catalogue/page-2.html`).
  - `discovered_at`: marca temporal en **UTC ISO-8601** con precisión de segundos y desplazamiento explícito `+00:00`, con formato exacto `YYYY-MM-DDTHH:MM:SS+00:00` (p. ej. `datetime.now(timezone.utc).replace(microsecond=0).isoformat()`).
  - **Reglas de canonicalización (`canonicalize_url`):**
    - Normalizar esquema (`scheme`) y autoridad (`netloc`) a minúsculas usando `urllib.parse.urlsplit` / `urlunsplit`.
    - Eliminar el fragmento (`#...`), manteniendo intactos `path` y `query` sin alterar ni reordenar parámetros significativos.
    - Si `path == ""` en una URL HTTP/HTTPS, normalizar a `"/"`.
    - Para URLs de paginación del catálogo (`normalize_catalogue_root=True`): mapear `/index.html` y `/catalogue/page-1.html` a `"/"` en el mismo host para detectar inmediatamente retornos a la portada y evitar ciclos. Para URLs de fichas (`normalize_catalogue_root=False`), conservar `/catalogue/<slug>_<id>/index.html` literalmente.
  - **Regla de alcance (`is_in_scope`):** solo se aceptan URLs `http` o `https` cuyo `hostname` (en minúsculas) coincida exactamente con el host objetivo (`books.toscrape.com`), excluyendo dominios externos, esquemas no HTTP (`mailto:`, `javascript:`, `data:`) y archivos de imagen/multimedia (`.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`).
  - **Codificación:** decodificación explícita de respuestas HTTP como `UTF-8` (`resp.content.decode("utf-8")`), nunca `resp.text` (el servidor omite `charset` en `Content-Type: text/html` y `requests` usaría `ISO-8859-1`, corrompiendo `£` y caracteres acentuados).

## 2. Precondiciones, restricciones y comportamiento ante errores

- **Precondiciones:**
  - Exploración del sitio completada y aprobada en `docs/architecture.md` y `docs/data_dictionary.md`.
  - Selectores CSS verificados para M1:
    - Enlaces a fichas: `article.product_pod h3 a` (`@href`).
    - Enlace a página siguiente: `ul.pager li.next a` (`@href`).
  - Entorno Python 3.12+ con `requests` disponible (`beautifulsoup4` + `lxml`/`html.parser` en producción/CI, con respaldo estándar `html.parser.HTMLParser` para resiliencia en entornos mínimos).
- **Restricciones operativas:**
  - **Navegación estrictamente secuencial** desde `https://books.toscrape.com/` siguiendo `ul.pager li.next a` y extrayendo `article.product_pod h3 a`. Prohibido el crawling concurrente/paralelo contra el host.
  - **Alcance acotado:** no recorrer los 50 subárboles de categorías laterales, no seguir enlaces externos, no descargar imágenes (`.jpg`) ni fichas individuales (responsabilidad exclusiva de M2) y no usar automatización de navegador (Selenium/Playwright).
  - **Limitación de tasa y tiempos:** pausa mínima obligatoria `>= 1.0 s` entre solicitudes consecutivas al mismo host (`delay_seconds = max(float(delay), 1.0)`), `timeout=15 s` por defecto y máximo de reintentos acotado (`max_retries=3` por defecto).
  - **Protección contra ciclos y duplicados:** uso obligatorio de un conjunto `visited: set[str]` y una cola FIFO (`collections.deque[str]`), verificando pertenencia antes de encolar y antes de solicitar cualquier página.
  - **Pruebas 100 % offline:** las suites en `pytest` no deben realizar ninguna solicitud de red en vivo contra `books.toscrape.com`; toda prueba automatizada usará fixtures HTML locales y dobles/mocks de sesión HTTP, reloj y espera.
  - **Seguridad y secretos:** no incluir ni registrar secretos o credenciales; `.env` es opcional y nunca se versiona.
- **Comportamiento ante errores:**
  - **Redirecciones HTTP fuera de alcance:** validar explícitamente la URL final tras redirecciones (`resp.url`); si redirige a un host externo o esquema fuera de `http`/`https`, rechazar la respuesta, registrar `CrawlError` y no guardar el cuerpo ni extraer enlaces.
  - **Reintentos acotados con *backoff* exponencial:** ante `requests.Timeout`, `requests.ConnectionError`, `requests.ChunkedEncodingError` (u otra excepción transitoria de `RequestException`), HTTP `429` o HTTP `5xx` (`500..599`), reintentar hasta `max_retries` veces con espera `max(backoff_base * (2 ** intento), retry_after, delay_seconds)`.
  - **Manejo estricto de `Retry-After`:** en respuestas `429` o `503` con cabecera `Retry-After`, soportar tanto segundos numéricos enteros/decimales (p. ej. `"5"`) como fechas HTTP-date (`RFC 7231` / `RFC 9110` vía `email.utils.parsedate_to_datetime` convertida a UTC), acotando deltas negativos a `0.0` e ignorando sin excepción valores malformados.
  - **Errores HTTP `4xx` no recuperables (p. ej. `404`, `403`, `400`):** fallar inmediatamente en el primer intento (sin reintentar), registrar `CrawlError` con `http_status` y no guardar el cuerpo de error en `data/raw/catalogue/`.
  - **Contenido no HTML o codificación inválida:** si una respuesta `2xx` declara un `Content-Type` distinto de `text/html` o `application/xhtml+xml` (p. ej. `application/json`, `image/jpeg`), o si `resp.content.decode("utf-8")` lanza `UnicodeDecodeError`, registrar `CrawlError` sin escribir el archivo en disco ni corromper el CSV.
  - **Fallos de escritura en disco (`OSError`):** capturar explícitamente errores al crear directorios o escribir HTML crudo / `urls.csv`, registrar `CrawlError` (en escritura de página) o propagar/reportar fallo controlado con código de salida distinto de cero en CLI (`main() -> 1`) sin dejar archivos corruptos a medias.
  - **Configuración inválida:** valores no numéricos o `timeout_seconds <= 0` / `max_retries < 0` / `backoff_base <= 0` deben lanzar `ValueError` de forma explícita.

## 3. Interfaces con otros módulos y ejemplos de entrada/salida

- **Dependencias aguas arriba:**
  - `docs/architecture.md` (política de acceso secuencial, `robots.txt` `404`, diferencia entre tarjetas del catálogo y fichas, selectores de paginación y resolución de rutas relativas con `urljoin`).
  - `docs/data_dictionary.md` (reglas de codificación UTF-8 explícita y trazabilidad del `doc_id` hacia M3/M4).
  - `.env.example` (nombres estándar de variables `SCRAPER_USER_AGENT`, `SCRAPER_DELAY_SECONDS`, `SCRAPER_TIMEOUT_SECONDS`).
- **Consumidores aguas abajo:**
  - **M2 (`src/downloader.py`, desarrollado en paralelo por `Boris-epn`):** lee `data/processed/urls.csv`, utiliza `doc_id` y `source_url` para descargar cada ficha individual y almacena los bytes HTML originales en `data/raw/books/<doc_id>.html` (directorio disjunto de `data/raw/catalogue/`).
  - **Interfaz programática y CLI de `src/crawler.py`:**
    - Funciones/clases públicas: `CrawlerConfig`, `UrlRecord`, `CrawlError`, `CrawlStats`, `load_crawler_config(...)`, `compute_doc_id(source_url)`, `canonicalize_url(...)`, `is_in_scope(...)`, `parse_retry_after(...)`, `parse_catalogue_page(...)`, `crawl_catalogue(...)`, `build_arg_parser()`, `main(argv=None)`.
    - Ejecución CLI: `python -m src.crawler [--base-url URL] [--output-csv PATH] [--raw-dir PATH] [--delay SEC] [--timeout SEC] [--max-retries N] [--max-pages N]`. Retorna código `0` si `pages_crawled > 0` y `len(errors) == 0`; en caso contrario retorna `1`.
- **Ejemplo de entrada (fragmento mínimo de catálogo en `https://books.toscrape.com/` y `https://books.toscrape.com/catalogue/page-2.html`):**
  ```html
  <!-- Página 1: https://books.toscrape.com/ -->
  <ol class="row">
    <li>
      <article class="product_pod">
        <h3><a href="catalogue/a-light-in-the-attic_1000/index.html" title="A Light in the Attic">A Light in the ...</a></h3>
      </article>
    </li>
    <li>
      <article class="product_pod">
        <h3><a href="catalogue/1000-places-to-see-before-you-die_1/index.html" title="1,000 Places to See Before You Die">1,000 Places to See ...</a></h3>
      </article>
    </li>
  </ol>
  <ul class="pager">
    <li class="current">Page 1 of 50</li>
    <li class="next"><a href="catalogue/page-2.html">next</a></li>
  </ul>

  <!-- Página 2: https://books.toscrape.com/catalogue/page-2.html -->
  <ol class="row">
    <li>
      <article class="product_pod">
        <h3><a href="sharp-objects_997/index.html" title="Sharp Objects">Sharp Objects</a></h3>
      </article>
    </li>
  </ol>
  <ul class="pager">
    <li class="previous"><a href="page-1.html">previous</a></li>
    <li class="current">Page 2 of 2</li>
  </ul>
  ```
- **Ejemplo de salida esperada (`data/processed/urls.csv` en UTF-8 sin BOM):**
  ```csv
  doc_id,source_url,catalogue_url,discovered_at
  8496bf8dba16cd78,https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html,https://books.toscrape.com/,2026-12-28T18:35:00+00:00
  18b6414684db1763,https://books.toscrape.com/catalogue/1000-places-to-see-before-you-die_1/index.html,https://books.toscrape.com/,2026-12-28T18:35:00+00:00
  e4d2875a79dec790,https://books.toscrape.com/catalogue/sharp-objects_997/index.html,https://books.toscrape.com/catalogue/page-2.html,2026-12-28T18:35:01+00:00
  ```
  *Además se crean `data/raw/catalogue/page_001.html` y `data/raw/catalogue/page_002.html` con los bytes crudos de cada página.*

## 4. Criterios de aceptación verificables y casos de prueba previstos

- **Criterios de aceptación (alineados con `notebooks/05_web_scrapping.ipynb`, Sección 6):**
  - [ ] Recorre secuencialmente la paginación del catálogo desde la URL inicial (`https://books.toscrape.com/`) siguiendo `ul.pager li.next a` hasta alcanzar una página sin enlace siguiente.
  - [ ] Resuelve correctamente enlaces relativos de fichas y de paginación en distintas profundidades de ruta mediante `urllib.parse.urljoin`.
  - [ ] Respeta estrictamente el alcance de dominio (`books.toscrape.com`), ignorando enlaces externos, esquemas no HTTP, páginas de categorías y archivos de imagen.
  - [ ] Mantiene `visited` + cola FIFO (`deque`) y finaliza de forma limpia ante ciclos de paginación (p. ej., `page-2 -> page-1`, `page-2 -> /` o auto-ciclos `page-2 -> page-2`), eliminando fragmentos `#...` al canonicalizar.
  - [ ] Descarta enlaces duplicados de libros preservando el orden y el `catalogue_url` del primer descubrimiento, reportando el conteo exacto en `duplicates_discarded`.
  - [ ] Emite `data/processed/urls.csv` en UTF-8 sin BOM con exactamente las 4 columnas `doc_id,source_url,catalogue_url,discovered_at`, `doc_id` determinista (`sha256(source_url)[:16]`, 16 hex minúsculas) y fecha UTC `YYYY-MM-DDTHH:MM:SS+00:00`.
  - [ ] Guarda los bytes HTML crudos (`resp.content`) de cada página de catálogo en `data/raw/catalogue/` y decodifica explícitamente en UTF-8 sin mojibake (ej. `£26.08`).
  - [ ] Aplica tasa `>= 1.0 s`, `timeout=15 s`, reintentos acotados con backoff exponencial en `429`/`5xx`/errores de red transitorios, respeto estricto de `Retry-After` (segundos y fecha HTTP), fallo inmediato sin reintento en `404` y rechazo de respuestas no HTML o redirecciones fuera de dominio.
  - [ ] Reporta páginas recorridas, URLs únicas encontradas, duplicados descartados, errores y diferencia frente a los 1.000 libros esperados (`count_difference`).
  - [ ] La suite completa `python -m pytest -v` corre 100 % offline y pasa sin requerir archivo `.env`.
- **Casos de prueba del desarrollador (`tests/test_crawler.py` con fixtures locales y mocks):**
  1. *Paginación multipágina con rutas relativas:* `/` -> `catalogue/page-2.html` -> `page-3.html` sin `next`; verifica `pages_crawled == 3`, esquema exacto de `urls.csv`, valores SHA-256 de `doc_id`, formato regex de `discovered_at` e igualdad exacta de bytes guardados en `raw_dir`.
  2. *Página única / última página sin `next`:* finaliza limpiamente tras 1 página tanto sin `li.next` como sin bloque `ul.pager`.
  3. *Duplicados y fragmentos `#`:* enlaces repetidos entre tarjetas o páginas, o que difieren solo en `#fragment`, generan un único registro con la primera `catalogue_url` e incrementan `duplicates_discarded`.
  4. *Ciclo de paginación:* `page-2` apuntando `next` a `page-1.html`, `/` o `page-2.html` termina sin bucle infinito y sin volver a solicitar `/`.
  5. *Enlaces fuera de alcance:* URLs externas en tarjetas o en `next` (y redirecciones hacia otro host) son descartadas sin salir del dominio ni escribirse en `urls.csv`.
  6. *Decodificación UTF-8 explícita:* fixture con `£26.08` y caracteres acentuados servido con `Content-Type: text/html` (sin `charset`) decodificado sin `Â£` y guardado como bytes originales intactos.
  7. *Limitación de tasa (`>= 1.0 s`):* `load_crawler_config` y `crawl_catalogue` fuerzan `>= 1.0 s` incluso con `SCRAPER_DELAY_SECONDS=0.1` o `--delay 0.0`.
  8. *Reintentos, backoff y `Retry-After`:* `429` con `Retry-After: 5`, `503` con `Retry-After` en formato HTTP-date RFC, y `Timeout` con agotamiento de reintentos y backoff exponencial.
  9. *Errores no reintentables y fallo de escritura:* `404` falla en 1 intento sin guardar archivo HTML; `200` con `Content-Type: application/json` registra `CrawlError` sin guardar HTML; fallo `OSError` al escribir se registra/reporta limpiamente.
  10. *Estadísticas y discrepancia frente a 1.000 libros:* valida `CrawlStats` (`count_difference`, `to_dict()`).
  11. *CLI y ejecución sin `.env`:* `load_crawler_config` y `main([...])` sin `.env` devuelven `0` en ejecución limpia y `1` ante errores.
- **Casos de prueba independientes del revisor (`Boris-epn`):**
  - Fixtures adversariales con enlaces relativos complejos (`../`, `./`, rutas con subdirectorios y cadenas de consulta significativas `?page=2`), entidades HTML codificadas en atributos `href`, redirección HTTP `302` hacia dominio externo, respuestas UTF-8 truncadas o malformadas (`UnicodeDecodeError`), `Retry-After` en el pasado o malformado, validación de contrato estricto de `urls.csv` (sin BOM, orden estable, unicidad de `doc_id` y `source_url`) e interoperabilidad directa con la lectura en M2 (`src/downloader.py`).

## 5. Responsable y revisor

- **Desarrollador responsable:** `BrandonFreire`
- **Revisor y diseñador de pruebas independientes:** `Boris-epn`
- **Issue vinculado:** `#1` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/1`)
- **Rama sugerida:** `feature/m1-crawler`
