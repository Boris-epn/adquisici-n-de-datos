# Arquitectura y Exploración Inicial del Sitio (`docs/architecture.md`)

> **Estado del documento:** Borrador de la Sección 5 (`notebooks/05_web_scrapping.ipynb`) preparado en la rama `docs/site-exploration` para revisión, validación conjunta y aprobación de `Boris-epn` mediante Pull Request.

---

## 1. Alcance e inventario verificable de inspección

Se inspeccionó en vivo únicamente el sitio objetivo [`https://books.toscrape.com/`](https://books.toscrape.com/) mediante solicitudes secuenciales con una pausa mínima configurada de **`1.2 s`** entre cada petición HTTP y cada invocación de renderizado DOM (`User-Agent: books-scraping-ri-student-project/1.0`, `timeout=15 s`), el **2026-12-27 (UTC)**. *(Nota: en la tabla siguiente, los deltas entre marcas de tiempo de finalización de respuestas HTTP consecutivas sin captura DOM oscilan entre `1.09 s` y `1.26 s` —todos estrictamente `>= 1.0 s`—, y aumentan a `~9.2–9.7 s` cuando se intercaló la captura DOM de Edge; una versión previa de la descripción del PR indicó por error `>= 1.25 s` en lugar de `1.2 s`.)*

### 1.1 Páginas inspeccionadas y códigos HTTP observados

| Tipo de página | Etiqueta / Alcance | URL exacta | HTTP | DOM Edge | Captura UTC (HTTP) |
|---|---|---|---:|:---:|---|
| Política de acceso | `robots.txt` | `https://books.toscrape.com/robots.txt` | `404` | — | `2026-12-27T20:12:53Z` |
| Portada (catálogo p. 1) | `All products` (20 libros) | `https://books.toscrape.com/` | `200` | Sí | `2026-12-27T20:12:54.972058+00:00` |
| Catálogo paginado | `Page 2 of 50` (20 libros) | `https://books.toscrape.com/catalogue/page-2.html` | `200` | Sí | `2026-12-27T20:14:52.051997+00:00` |
| Catálogo paginado | `Page 3 of 50` (20 libros) | `https://books.toscrape.com/catalogue/page-3.html` | `200` | Sí | `2026-12-27T20:15:01.623819+00:00` |
| Categoría multipágina | `Mystery` p. 1 (`Page 1 of 2`, 20 libros) | `https://books.toscrape.com/catalogue/category/books/mystery_3/index.html` | `200` | Sí | `2026-12-27T20:15:11.327974+00:00` |
| Categoría página final | `Mystery` p. 2 (`Page 2 of 2`, 12 libros, sin `next`) | `https://books.toscrape.com/catalogue/category/books/mystery_3/page-2.html` | `200` | Sí | `2026-12-27T20:15:21.017951+00:00` |
| Categoría 1 página | `Travel` (11 libros, sin paginador) | `https://books.toscrape.com/catalogue/category/books/travel_2/index.html` | `200` | — | `2026-12-27T20:15:30.368686+00:00` |
| Categoría multipágina | `Historical Fiction` p. 1 (`Page 1 of 2`) | `https://books.toscrape.com/catalogue/category/books/historical-fiction_4/index.html` | `200` | — | `2026-12-27T20:15:31.629906+00:00` |
| Categoría 1 página | `Science` (14 libros, sin paginador) | `https://books.toscrape.com/catalogue/category/books/science_22/index.html` | `200` | — | `2026-12-27T20:15:32.795632+00:00` |
| Categoría 1 página | `Poetry` (19 libros, sin paginador) | `https://books.toscrape.com/catalogue/category/books/poetry_23/index.html` | `200` | — | `2026-12-27T20:15:33.958143+00:00` |
| Categoría multipágina | `Food and Drink` p. 1 (`Page 1 of 2`) | `https://books.toscrape.com/catalogue/category/books/food-and-drink_33/index.html` | `200` | — | `2026-12-27T20:15:35.152836+00:00` |
| Categoría multipágina | `Default` p. 1 (`Page 1 of 8`) | `https://books.toscrape.com/catalogue/category/books/default_15/index.html` | `200` | — | `2026-12-27T20:15:36.344649+00:00` |
| Ficha 1 (`Travel`) | `1,000 Places to See Before You Die` | `https://books.toscrape.com/catalogue/1000-places-to-see-before-you-die_1/index.html` | `200` | Sí | `2026-12-27T20:15:37.432415+00:00` |
| Ficha 2 (`Mystery`) | `Sharp Objects` | `https://books.toscrape.com/catalogue/sharp-objects_997/index.html` | `200` | Sí | `2026-12-27T20:15:46.992331+00:00` |
| Ficha 3 (`Historical Fiction`) | `Forever and Forever: The Courtship of Henry Longfellow and Fanny Appleton` | `https://books.toscrape.com/catalogue/forever-and-forever-the-courtship-of-henry-longfellow-and-fanny-appleton_894/index.html` | `200` | Sí | `2026-12-27T20:15:56.154368+00:00` |
| Ficha 4 (`Science`) | `Peak: Secrets from the New Science of Expertise` | `https://books.toscrape.com/catalogue/peak-secrets-from-the-new-science-of-expertise_389/index.html` | `200` | Sí | `2026-12-27T20:16:05.829817+00:00` |
| Ficha 5 (`Poetry`) | `The Black Maria` | `https://books.toscrape.com/catalogue/the-black-maria_991/index.html` | `200` | Sí | `2026-12-27T20:16:15.241086+00:00` |
| Ficha 6 (`Food and Drink`) | `Foolproof Preserving: A Guide to Small Batch Jams, Jellies, Pickles, Condiments, and More: A Foolproof Guide to Making Small Batch Jams, Jellies, Pickles, Condiments, and More` | `https://books.toscrape.com/catalogue/foolproof-preserving-a-guide-to-small-batch-jams-jellies-pickles-condiments-and-more-a-foolproof-guide-to-making-small-batch-jams-jellies-pickles-condiments-and-more_978/index.html` | `200` | Sí | `2026-12-27T20:16:24.597886+00:00` |
| Ficha 7 (`Default`) | `The Coming Woman: A Novel Based on the Life of the Infamous Feminist, Victoria Woodhull` | `https://books.toscrape.com/catalogue/the-coming-woman-a-novel-based-on-the-life-of-the-infamous-feminist-victoria-woodhull_993/index.html` | `200` | Sí | `2026-12-27T20:16:28.166472+00:00` |

---

## 2. Verificación de `robots.txt` y política de acceso acordada (borrador)

### 2.1 Resultado real de `robots.txt`

- **URL consultada:** `https://books.toscrape.com/robots.txt`
- **Estado HTTP real:** `404 Not Found`
- **Cabeceras relevantes observadas:** `Content-Type: text/html`, `Content-Encoding: br`, `Strict-Transport-Security: max-age=0; includeSubDomains; preload`
- **Tamaño y cuerpo exacto (153 bytes):** respuesta estándar de `nginx/1.21.6` con `404 Not Found` (no existe archivo `robots.txt` publicado en el dominio).

### 2.2 Política de solicitudes para M1 y M2 (propuesta alineada con Sec. 1 y 7 y `.env.example`)

Aunque no existe `robots.txt`, el proyecto adopta una política conservadora para evitar carga innecesaria al servidor de demostración:

1. **Solicitudes estrictamente secuenciales:** prohibido el scraping concurrente/paralelo contra `books.toscrape.com`; una sola petición en vuelo a la vez hacia el mismo host.
2. **Pausa inicial mínima:** `>= 1.0 s` entre solicitudes consecutivas al mismo host (`SCRAPER_DELAY_SECONDS=1.0` en `.env.example`; en la exploración se aplicó `1.2 s`).
3. **Timeout y reintentos acotados con *backoff* exponencial:** timeout por solicitud de `15 s` (`SCRAPER_TIMEOUT_SECONDS=15`) y un número máximo acotado de reintentos (p. ej., `3`) con espera exponencial únicamente ante errores transitorios de red o códigos `5xx` / `429`.
4. **Respeto de `Retry-After` y señales de limitación:** si el servidor responde `429 Too Many Requests` o `503 Service Unavailable`, respetar estrictamente la cabecera `Retry-After` cuando esté presente; si persisten señales de limitación o bloqueo, reducir la tasa o detener la ejecución sin intentar eludir restricciones.
5. **Sin automatización de navegador en producción:** M1 y M2 usarán únicamente cliente HTTP en Python (`requests`), nunca Playwright/Selenium ni navegadores headless.
6. **Sin descarga de imágenes:** nunca solicitar ni guardar archivos `.jpg`; extraer únicamente la URL absoluta resuelta (`image_url`).
7. **Captura única local y reanudación:** descargar las fichas una sola vez en `data/raw/` (M2, con reanudación por `crawl_log.csv`) y ejecutar M3–M8 íntegramente sobre el respaldo local.

---

## 3. Comparación entre HTML crudo HTTP (sin JavaScript) y DOM del navegador

### 3.1 Metodología de inspección

Para verificar empíricamente si el sitio depende de JavaScript:

- **HTML crudo HTTP (sin JS):** descargado directamente con `requests.Session.get(...)` y decodificado estrictamente desde bytes crudos como `UTF-8`.
- **DOM del navegador:** serializado mediante el binario local de Microsoft Edge (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`) ejecutado con `--headless=new --dump-dom --disable-gpu --virtual-time-budget=3000` (decodificando `stdout` en UTF-8).
- **Nota de honestidad metodológica:** la inspección de navegador en esta rama se realizó mediante `--headless=new --dump-dom` de Edge (Chromium) al no contar con una sesión interactiva gráfica; queda abierta la comprobación visual opcional en DevTools por parte de `Boris-epn` durante la revisión del PR.

### 3.2 Hallazgos empíricos de equivalencia y diferencias

En las **5 páginas de catálogo** y las **7 fichas individuales** capturadas en ambas modalidades, **el 100% de los elementos estructurales de M1 y de los 10 atributos bibliográficos de M3 son idénticos entre el HTML crudo HTTP y el DOM renderizado (`HTTP == DOM: True`)**. No se requiere JavaScript para acceder a ningún contenido de catálogo ni de ficha.

No obstante, la comparación directa detectó **5 diferencias técnicas** relevantes para el diseño del parser en M1 y M3:

1. **Inserción implícita de `<tbody>` en el DOM:** en el HTML crudo HTTP de las fichas (p. ej., `1000-places-to-see-before-you-die_1`, `19.999` bytes HTTP vs. `20.573` bytes DOM), `<table class="table table-striped">` contiene hijos `<tr>` directos sin etiqueta `<tbody>` (`has_raw_tbody=False`). El parser HTML5 de Chromium inserta `<tbody>` automáticamente en el DOM (`has_raw_tbody=True`).
   - *Impacto en selectores:* un selector con combinador hijo directo `table.table.table-striped > tbody > tr` **fallaría** sobre HTML crudo analizado con parsers sin normalización implícita de `<tbody>`. Se debe usar el selector descendiente `table.table.table-striped tr`.
2. **Cabecera `Content-Type: text/html` sin parámetro `charset`:** aunque las páginas incluyen `<meta http-equiv="content-type" content="text/html; charset=UTF-8" />` y están codificadas en UTF-8 (con el símbolo literal `£` en UTF-8, `0xC2 0xA3`), el servidor `nginx` responde `Content-Type: text/html` sin `; charset=utf-8`. Por RFC HTTP, `requests` asigna `resp.encoding = "ISO-8859-1"` por defecto (mientras `apparent_encoding` detecta `"utf-8"`).
   - *Impacto en M2/M3:* usar `resp.text` directamente sin forzar UTF-8 produce mojibake (`Â£26.08`). M2 debe guardar `resp.content` (bytes originales intactos) y M3 debe parsear desde bytes o decodificar explícitamente como UTF-8.
3. **Normalización de etiquetas vacías y comentarios condicionales en DOM:** el DOM serializado elimina la barra de autocierre XHTML (`<meta ... />` → `<meta ...>`, `<img ... />` → `<img ...>`, `<hr/>` → `<hr>`) y colapsa los comentarios condicionales de Internet Explorer (`<!--[if lt IE 7]>...`).
4. **Decodificación de entidades HTML en atributos en DOM:** en el HTML crudo aparecen entidades como `title="Shakespeare&#39;s Sonnets"`, mientras que `--dump-dom` las serializa decodificadas (`title="Shakespeare's Sonnets"`).
5. **Fallback de jQuery sobre contenido mixto HTTP/HTTPS:** la plantilla incluye `<script src="http://ajax.googleapis.com/ajax/libs/jquery/1.9.1/jquery.min.js">` seguido de `window.jQuery || document.write('<script src="...jquery-1.9.1.min.js">...')`. En Edge sobre `https://`, la carga externa por `http://` se bloquea/falla y el fallback inyecta una segunda etiqueta `<script>` local en el DOM, sin efecto alguno sobre los datos de los libros.

---

## 4. Estructura de navegación, paginación, enlaces relativos y catálogo vs. ficha

### 4.1 Mecanismo de paginación y páginas finales

- La página principal anuncia `1000` resultados (`1` a `20` en página 1) y un paginador `<ul class="pager">`:
  - `<li class="current">Page 1 of 50</li>`
  - `<li class="next"><a href="catalogue/page-2.html">next</a></li>`
  - No existe `<li class="previous">` en la página 1.
- En páginas intermedias del catálogo general (`catalogue/page-2.html`, `catalogue/page-3.html`) aparecen simultáneamente `<li class="previous">` y `<li class="next">`.
- En categorías con más de 20 libros (p. ej., `Mystery`, 32 libros), la página 1 muestra `Page 1 of 2` con `next="page-2.html"` y 20 tarjetas; la página 2 (`page-2.html`) muestra `Page 2 of 2`, 12 tarjetas, `previous="page-1.html"` y **omite `<li class="next">`**, señalando el final de la paginación.
- En categorías de `<= 20` libros (`Travel` con 11, `Science` con 14, `Poetry` con 19), el bloque `<ul class="pager">` **no se renderiza en absoluto**.

### 4.2 Resolución de enlaces relativos (`urllib.parse.urljoin`)

Los enlaces del sitio son relativos a la profundidad de la página actual, por lo que **todas** las URLs de navegación e imágenes deben resolverse mediante `urllib.parse.urljoin(base_page_url, raw_url)`:

| Página origen (`base_page_url`) | Enlace libro (`h3 a[href]`) | Enlace paginación (`next` / `prev`) | Imagen (`img[src]`) |
|---|---|---|---|
| `/` | `catalogue/a-light-in-the-attic_1000/index.html` | `next`: `catalogue/page-2.html` | `media/cache/2c/da/...jpg` |
| `/catalogue/page-2.html` | `in-her-wake_980/index.html` | `prev`: `page-1.html` / `next`: `page-3.html` | `../media/cache/5d/72/...jpg` |
| `/catalogue/category/books/mystery_3/index.html` | `../../../sharp-objects_997/index.html` | `next`: `page-2.html` | `../../../../media/cache/32/51/...jpg` |
| `/catalogue/1000-places-to-see-before-you-die_1/index.html` | — | — | `../../media/cache/9e/10/...jpg` |

**Observación importante de canonicalización en M1:** en `/catalogue/page-2.html`, el enlace `previous` apunta a `page-1.html` (`https://books.toscrape.com/catalogue/page-1.html`), una URL distinta de la portada `https://books.toscrape.com/` aunque representa la misma página 1. Para evitar revisitar la página 1, M1 debe seguir únicamente los enlaces `next` desde `https://books.toscrape.com/` (manteniendo igualmente el conjunto `visited` para detectar cualquier ciclo o duplicado) o canonicalizar `catalogue/page-1.html` ↔ `/`.

### 4.3 Diferencias entre tarjetas del catálogo y fichas individuales

| Aspecto / Campo | Tarjeta de catálogo (`article.product_pod`) | Ficha individual (`/catalogue/.../index.html`) |
|---|---|---|
| Título (`title`) | Texto visible de `h3 a` truncado con `...` en títulos largos (ej.: `"A Light in the ..."`, `"Foolproof Preserving: A Guide ..."`); atributo `title="..."` conserva el título completo | `div.product_main h1` contiene siempre el título completo |
| `book_id` (UPC) | Ausente | Presente en `table.table.table-striped` (`<th>UPC</th>`) |
| `category` | Ausente en la tarjeta (solo implícita si se navega una URL de categoría) | Presente en el *breadcrumb* (`ul.breadcrumb li a` índice 2, entre `Books` y el título activo) |
| `description` | Ausente | Presente bajo `#product_description + p` (puede faltar si un libro no tiene descripción) |
| `price` e impuestos | Solo precio único en `p.price_color` | Desglose explícito en tabla (`Price (excl. tax)`, `Price (incl. tax)`, `Tax`) además de `div.product_main p.price_color` |
| `available_stock` | Solo estado genérico `"In stock"` (sin cantidad numérica) | Incluye cantidad entera entre paréntesis: `"In stock (1 available)"`, `"In stock (19 available)"` |
| `number_of_reviews` | Ausente | Presente en tabla (`<th>Number of reviews</th>`) |
| `rating` | Presente (`p.star-rating <Word>`) | Presente (`div.product_main p.star-rating <Word>`) |
| `image_url` | Miniatura en `div.image_container img` (p. ej. `media/cache/9f/59/9f59...jpg` para Book 6) | Portada principal en `#product_gallery img` con ruta/hash distinto de mayor detalle (`media/cache/9f/58/9f58...jpg` para Book 6) |

**Conclusión de diseño:** el catálogo sirve únicamente para el descubrimiento de URLs en M1; toda extracción de los 10 atributos bibliográficos en M3/M4 debe realizarse sobre las fichas individuales.

---

## 5. Selectores de descubrimiento para M1 (Crawler)

Los siguientes selectores se verificaron directamente sobre las capturas HTTP y DOM de portada, `catalogue/page-2.html`, `catalogue/page-3.html` y páginas de categoría:

| Elemento M1 | Selector CSS verificado | XPath equivalente (resiliente a elementos intermedios) | Supuestos | Ejemplo concreto de fallo probable ante cambio HTML |
|---|---|---|---|---|
| Enlace a ficha de libro en tarjeta | `article.product_pod h3 a` (`@href`) | `.//article[contains(concat(' ', normalize-space(@class), ' '), ' product_pod ')]//h3//a/@href` | Cada libro del listado reside en `<article class="product_pod">` con el enlace principal como descendiente de `<h3>` (se usa `//a` para igualar el combinador descendiente CSS `h3 a`). | Si el diseño reemplaza `<article class="product_pod">` por `<div class="book-card">` o cambia `<h3>` a `<h2>`, devolvería 0 URLs descubiertas. |
| Enlace a página siguiente (`next`) | `ul.pager li.next a` (`@href`) | `.//ul[contains(concat(' ', normalize-space(@class), ' '), ' pager ')]//li[contains(concat(' ', normalize-space(@class), ' '), ' next ')]//a/@href` | La paginación usa Bootstrap `<ul class="pager">` con `<li class="next">` y un `<a>` descendiente; su ausencia indica la última página. | Si el paginador migra a `<nav aria-label="pagination"><a rel="next">` sin `ul.pager`, el crawler se detendría tras la página 1 (solo 20 libros). |
| Enlace a página anterior (`previous`) | `ul.pager li.previous a` (`@href`) | `.//ul[contains(concat(' ', normalize-space(@class), ' '), ' pager ')]//li[contains(concat(' ', normalize-space(@class), ' '), ' previous ')]//a/@href` | Solo aparece a partir de la página 2 dentro de `li.previous` con un `<a>` descendiente. | Si cambia la clase a `li.prev`, no se detectaría el enlace previo (en M1 solo se requiere si se audita navegación inversa; no se usa para avanzar). |
| Indicador de página actual | `ul.pager li.current` | `.//ul[contains(concat(' ', normalize-space(@class), ' '), ' pager ')]//li[contains(concat(' ', normalize-space(@class), ' '), ' current ')]` | Contiene texto tipo `"Page X of Y"` con espacios y saltos de línea alrededor. | Si se elimina `<li class="current">` o cambia el formato textual a `"1 / 50"`, fallaría la validación informativa de total de páginas. |
| Enlaces de categorías laterales | `div.side_categories ul.nav-list ul li a` (`@href`) | `.//div[contains(concat(' ', normalize-space(@class), ' '), ' side_categories ')]//ul[contains(concat(' ', normalize-space(@class), ' '), ' nav-list ')]//ul//li//a/@href` | Las 50 categorías específicas cuelgan de un `<ul>` anidado bajo la raíz `"Books"` (evita capturar el enlace padre `Books`). | Si se aplana la lista eliminando el `<ul>` anidado, el selector devolvería vacío mientras que `ul.nav-list li a` incluiría el nodo genérico `"Books"`. |

> **Nota de equivalencia CSS ↔ XPath (elementos intermedios y coincidencia de clase):**
> - El combinador descendiente de CSS (`A B`) equivale al eje XPath `//` (`A//B`), por lo que ambos toleran nodos intermedios (p. ej., `<h3><span><a>...</a></span></h3>`). En contraste, un paso XPath con barra simple (`A/B`) equivale al combinador hijo directo de CSS (`A > B`) y falla si se inserta un envoltorio intermedio.
> - Se usa `contains(concat(' ', normalize-space(@class), ' '), ' clase ')` en lugar de `contains(@class, 'clase')` para replicar el emparejamiento por *token* de clase de CSS y evitar falsos positivos con subcadenas (p. ej., `next-page` vs. `next`).

> **Alcance de M1:** conforme a la Sección 6 de `05_web_scrapping.ipynb`, M1 recorre la paginación principal desde `https://books.toscrape.com/` siguiendo `ul.pager li.next a` (sin recorrer innecesariamente los 50 subárboles de categorías ni URLs externas ni imágenes), verificando al final si alcanza los 1.000 libros únicos anunciados.

---

## 6. Decisiones arquitectónicas orientativas para M1, M2 y M3 (borrador para `Boris-epn`)

1. **Separación estricta de responsabilidades (`M1 -> M2 -> M3`):**
   - **M1 (`src/crawler.py`, responsable `BrandonFreire` / revisor `Boris-epn`):** descubre URLs únicas de fichas recorriendo la paginación principal, mantiene `visited` + cola FIFO/BFS con protección ante ciclos y límite de dominio (`books.toscrape.com`), resuelve URLs con `urljoin`, y genera `urls.csv` (`doc_id`, `source_url`, `catalogue_url`, `discovered_at`) más copias locales de las páginas de catálogo.
     - *Contrato propuesto para `doc_id`:* identificador determinista e independiente del extractor derivado de la URL canónica normalizada (`source_url`), por ejemplo `sha256(source_url)[:16]` (a congelar conjuntamente con `Boris-epn` en `docs/specifications/m1_crawler.md`).
   - **M2 (`src/downloader.py`, responsable `Boris-epn` / revisor `BrandonFreire`):** lee `urls.csv`, descarga secuencialmente cada ficha (`>= 1.0 s`, timeout `15 s`, reintentos acotados con backoff y `Retry-After`), verifica HTTP `200` y `Content-Type` HTML, escribe los **bytes originales (`resp.content`)** en `data/raw/books/<doc_id>.html` sin recodificar ni alterar el HTML, y registra estado/SHA-256 en `crawl_log.csv` con soporte reanudable.
   - **M3 (`src/classical_scraper.py`, responsable `BrandonFreire` / revisor `Boris-epn`):** procesa únicamente los HTML locales de `data/raw/books/` leyendo bytes como UTF-8 explícito (evitando el defecto de `ISO-8859-1` detectado en `requests`), aplica selectores CSS/XPath resilientes (sin depender de `<tbody>` implícito) para extraer los 10 atributos bibliográficos y añade `doc_id`, `source_url` y `scraped_at` (UTC) en `books_classical.csv`, preservando nulos como cadena vacía y reportando duplicados de UPC sin borrarlos.
2. **Pruebas automatizadas 100% offline:** las suites de M1, M2 y M3 en `tests/` usarán fixtures HTML locales capturados/simplificados y mocks HTTP; ninguna prueba de CI ejecutará solicitudes reales contra `books.toscrape.com`.
