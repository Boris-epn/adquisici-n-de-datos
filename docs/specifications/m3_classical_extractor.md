# Especificación de Módulo: M3 — Extractor clásico mediante selectores

> **Estado del documento:** Especificación funcional y de interfaz para el Issue `#3` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/3`), elaborada conforme a `docs/specifications/TEMPLATE.md` y la Sección 4 de `notebooks/05_web_scrapping.ipynb` antes de implementar `src/classical_scraper.py`. El contrato de salida `data/processed/books_classical.csv` queda congelado para su consumo aguas abajo en M5 (`src/validation.py`) y M6 (`src/corpus.py`).

## 1. Propósito, entradas, salidas y tipos de datos

- **Propósito:** Extraer de manera **100 % offline, determinista y reproducible** los 10 atributos bibliográficos de cada ficha individual de libro almacenada localmente por M2 en `data/raw/books/<doc_id>.html`, utilizando `BeautifulSoup` con parser `lxml` y selectores CSS resilientes documentados en `docs/data_dictionary.md`, incorporando los campos de procedencia del manifiesto de M1 (`doc_id`, `source_url`) y la marca temporal UTC (`scraped_at`) para generar `data/processed/books_classical.csv` junto con un reporte estructurado de errores por campo, errores de documento y duplicados de UPC (`ExtractionStats`).
- **Entradas:**
  - **Manifiesto de M1 (`data/processed/urls.csv` por defecto):** CSV leído con tolerancia a BOM (`encoding="utf-8-sig"`, `newline=""`) con las columnas requeridas `doc_id` y `source_url` (además de `catalogue_url` y `discovered_at` del contrato M1 -> M2). Provee la identidad única `doc_id` y la URL canónica `source_url` necesaria para procedencia y resolución de `image_url`.
  - **Archivos HTML locales de M2 (`data/raw/books/<doc_id>.html` por defecto):** bytes crudos de cada ficha individual adquiridos previamente por M2. M3 procesa exclusivamente los `doc_id` listados en `urls.csv` (ignorando archivos `.html` huérfanos en `raw_dir`) y **nunca** realiza peticiones HTTP ni descarga imágenes.
  - **Registro de adquisición opcional de M2 (`data/processed/crawl_log.csv` por defecto, opcional):** si existe en disco, puede leerse con `encoding="utf-8-sig"` y consultarse por `doc_id` (tomando el registro más reciente) para trazabilidad diagnóstica de fichas marcadas como `failed` en M2; su ausencia, archivo vacío (0 bytes), cabecera incompatible o error de lectura/formato solo emite una advertencia (`logging.warning`) y no bloquea la ejecución de M3 cuando `urls.csv` y `data/raw/books/` están disponibles.
  - **Configuración (`ClassicalScraperConfig`) y CLI (`python -m src.classical_scraper`):**
    - `manifest_csv` (`Path`, por defecto `Path("data/processed/urls.csv")`).
    - `raw_dir` (`Path`, por defecto `Path("data/raw/books")`).
    - `output_csv` (`Path`, por defecto `Path("data/processed/books_classical.csv")`).
    - `crawl_log_csv` (`Path | None`, por defecto `Path("data/processed/crawl_log.csv")`).
    - `report_json` (`Path | None`, por defecto `None`; ruta opcional para persistir el reporte JSON de ejecución).
    - `parser` (`str`, por defecto `"lxml"`; validado estrictamente en `__post_init__` dentro de `{"lxml", "html.parser"}`, lanzando `ValueError` ante otro valor).
- **Salidas:**
  - **Tabla de extracción clásica (`data/processed/books_classical.csv` por defecto):** CSV estándar RFC 4180 en **UTF-8 sin BOM** (`encoding="utf-8"`, `newline=""`), con fila de cabecera obligatoria y exactamente **13 columnas** en el orden canónico de la Sección 8 de `notebooks/05_web_scrapping.ipynb`:
    1. `doc_id` (`str`, no nulo)
    2. `book_id` (`str | None`, UPC preservado como cadena, nullable)
    3. `title` (`str | None`, título completo, nullable ante HTML corrupto/parcial)
    4. `category` (`str | None`, categoría específica, nullable)
    5. `description` (`str | None`, texto literal normalizado, nullable)
    6. `price` (`Decimal | None`, decimal no negativo con 2 decimales, precio con impuestos, nullable)
    7. `currency` (`str | None`, código ISO 4217 p. ej. `"GBP"`, nullable)
    8. `rating` (`int | None`, entero `1..5`, nullable)
    9. `available_stock` (`int | None`, entero `>= 0`, nullable)
    10. `number_of_reviews` (`int | None`, entero `>= 0`, nullable)
    11. `image_url` (`str | None`, URL absoluta resuelta sin descargar la imagen, nullable)
    12. `source_url` (`str`, URL del manifiesto, no nulo)
    13. `scraped_at` (`str`, fecha/hora UTC del procesamiento, no nulo)
  - **Reconciliación de orden de columnas (`docs/data_dictionary.md` vs. `05_web_scrapping.ipynb` Sec. 8):** ambos documentos definen exactamente los mismos 13 campos; `docs/data_dictionary.md` §1 agrupó los 3 campos de código (`doc_id`, `source_url`, `scraped_at`) al inicio por claridad expositiva, mientras que la Sección 8 del notebook define el orden posicional del archivo `books_classical.csv`. M3 congela el orden de la Sección 8 como esquema canónico del CSV (`doc_id, book_id, title, category, description, price, currency, rating, available_stock, number_of_reviews, image_url, source_url, scraped_at`), y los consumidores aguas abajo leerán por nombre de cabecera.
  - **Reporte estructurado de ejecución (`ExtractionStats`, retornada por código, impresa por CLI y opcionalmente guardada en `report_json`):**
    - `total_manifest_entries` (`int`): entradas válidas únicas en el manifiesto.
    - `manifest_duplicates` (`int`): filas duplicadas exactas `(doc_id, source_url)` omitidas al leer el manifiesto.
    - `manifest_invalid` (`int`): filas inválidas del manifiesto omitidas.
    - `records_extracted` (`int`): filas emitidas en `books_classical.csv` (incluidos registros parciales).
    - `complete_records` (`int`) y `partial_records` (`int`): conteo de fichas completas frente a fichas con al menos un campo nulo.
    - `failed_documents` (`int`): documentos que no pudieron leerse/decodificarse o estaban vacíos.
    - `field_errors` (`list[FieldError]`): errores por campo (`doc_id`, `field`, `error_type`, `message`, `raw_value`).
    - `document_errors` (`list[DocumentError]`): errores de archivo/manifiesto (`doc_id`, `html_path`, `error_type`, `message`).
    - `duplicate_upcs` (`dict[str, list[str]]`): diccionario `{book_id: [doc_id_1, doc_id_2, ...]}` con todos los UPC no nulos compartidos por 2 o más documentos (sin borrar ninguna fila del CSV).
    - `null_counts` (`dict[str, int]`): conteo de valores ausentes por columna.
    - `output_csv` (`Path`).
  - **Artefacto paralelo preparado para anotación humana (`data/gold_standard/gold_extraction.csv`):** archivo CSV vacío (solo cabecera, 0 filas de datos) en UTF-8 sin BOM con `doc_id` y los 10 campos de anotación manual de la Sección 9:
    `doc_id,book_id,title,category,description,price,currency,rating,available_stock,number_of_reviews,image_url`.
    Nunca debe rellenarse automáticamente con la salida de M3 ni de un LLM.
- **Tipos de datos, selectores y reglas de normalización (Contrato M3):**
  - **Decodificación UTF-8 explícita:** leer bytes crudos (`Path.read_bytes()`) y decodificar estrictamente mediante `raw_bytes.decode("utf-8")`, evitando la suposición `ISO-8859-1` que corrompe `£` en `Â£`.
  - **Parser HTML (`BeautifulSoup` + `lxml`):** se emplea `BeautifulSoup(html, "lxml")` como parser principal; `"html.parser"` queda permitido solo como parámetro explícito opcional o respaldo configurable si `lxml` no estuviera disponible en un entorno mínimo.
  - **Representación explícita de nulos frente a cero (`0`):**
    - Python en memoria (`BookRecord`): `None` para ausente vs. `0` para cero real (`price` como `Decimal | None`).
    - JSON (`BookRecord.to_dict()` / `report_json`): `null` para ausente vs. `0` para cero real; `price` se serializa como cadena decimal (`str(self.price)`, p. ej. `"26.08"`) o `None` → `null` para garantizar compatibilidad directa con `json.dumps` sin `TypeError`.
    - CSV (`books_classical.csv`, escrito con `encoding="utf-8"` sin BOM): cadena vacía `""` para ausente vs. `"0"` para cero real.
  - **Reglas por campo:**
    1. `doc_id`: validado con `^[a-zA-Z0-9_-]{1,128}$` (compatible con el hash de 16 hex de M1 y fixtures legibles) para prevenir *path traversal*; único en toda la salida.
    2. `book_id` (UPC): selector `table.table.table-striped tr` (sin depender de `> tbody > tr`), fila con `th` normalizado igual a `"UPC"` → texto de `td` normalizado (`strip()`). Siempre cadena (`str`), preservando ceros iniciales y dígitos hexadecimales. Si falta o solo contiene espacios en blanco → `None` + `FieldError` (nunca `""`).
    3. `title`: selector `div.product_main h1`, texto normalizado con `" ".join(text.split())`. Si falta o solo contiene espacios en blanco → `None` + `FieldError` (nunca `""`).
    4. `category`: selector `ul.breadcrumb li a`; si existen `>= 3` enlaces, tomar el índice `2` (`[Home, Books, <Categoría>]`) con espacios normalizados (si hay `< 3` o el texto resultante es vacío/espacios, devolver `None` + `FieldError` para no devolver `"Books"` ni `""`).
    5. `description`: a partir de `#product_description`, recorrer `find_next_siblings()` deteniéndose ante `.sub-header` o cualquier límite estructural (`h1`–`h6`, `table`, `section`, `article`, `footer`, `ul.pager`, o cualquier hermano que posea otro atributo `id`), tomando el primer `<p>` con texto no vacío antes de ese límite (cubre tanto `#product_description + p` como elementos intermedios inocuos como `<hr>` o `<div class="notice">`). Eliminar etiquetas HTML preservando texto literal completo (sin resumir ni editar frases repetidas del sitio origen) y normalizar espacios con `" ".join(text.split())`. Si `#product_description` no existe en la ficha, devolver `None` sin registrar error de extracción (campo legítimamente nullable); si `#product_description` existe pero no hay ningún `<p>` no vacío antes del límite estructural, devolver `None` y registrar `FieldError`.
    6. `price` y `currency`: selector primario en `table.table.table-striped tr` con `th` == `"Price (incl. tax)"` → `td`; si esa fila falta o su `<td>` está vacío/no es interpretable en alguno de los dos componentes, usar como respaldo `div.product_main p.price_color`. `parse_price_and_currency` evalúa moneda y monto de forma independiente retornando `(Decimal | None, str | None)`: mapea símbolos `£` → `"GBP"`, `$` → `"USD"`, `€` → `"EUR"` (permitiendo espacios entre símbolo y monto, p. ej. `"£ 26.08"`), acepta separadores de miles estilo inglés (`^\d{1,3}(?:,\d{3})+(?:\.\d+)?$` eliminando `,`) y rechaza comas decimales ambiguas (p. ej. `"£26,08"` → monto `None` + `FieldError`), exige `amount.is_finite()` y `amount >= 0` cuantizado con `.quantize(Decimal("0.01"))`. Así, `"26.08"` produce `(Decimal("26.08"), None)` y `"£abc"` o `"£-5.00"` produce `(None, "GBP")`, registrando `FieldError` por el componente faltante/inválido.
    7. `rating`: selector `div.product_main p.star-rating`, inspeccionando todos los *tokens* CSS frente a `{"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}`. Debe haber exactamente una clase coincidente (`len(matched) == 1`); si falta o aparecen `>= 2` clases contradictorias (p. ej. `"star-rating One Two"`), devolver `None` + `FieldError`.
    8. `available_stock`: selector primario `table.table.table-striped tr` con `th` == `"Availability"` → `td`; si la fila falta o no produce un entero válido, usar como respaldo `div.product_main p.instock.availability`. Regla determinista de precedencia: buscar dígitos ASCII con `re.search(r"\(\s*([0-9]+)\s+available\s*\)", text, re.IGNORECASE)`; si el texto contiene `"out of stock"` (insensible a mayúsculas) y además reporta un conteo `> 0`, considerarlo contradictorio (`None` + `FieldError`); si coincide el conteo `>= 0` (incluidos `"In stock (0 available)"` y `"Out of stock (0 available)"`), devolver `int(count)`; si indica `"out of stock"` sin conteo positivo, devolver `0`; si solo dice `"In stock"` sin cifra, está vacío o no es interpretable, devolver `None` + `FieldError`.
    9. `number_of_reviews`: selector `table.table.table-striped tr` con `th` == `"Number of reviews"` → `td`. Validar dígitos ASCII estrictos mediante `re.fullmatch(r"[0-9]+", raw.strip())` → `int` (`>= 0`, distinguiendo `"0"` → `0` de fila ausente o formato inválido → `None` + `FieldError`).
    10. `image_url`: recorrer los `<img>` dentro de `#product_gallery` en orden del documento y seleccionar el primer `<img>` cuyo `@src` (con `.strip()`) no sea vacío ni puramente ancla (`"#"`); resolver con `urllib.parse.urljoin(source_url, src)` y validar mediante `urlsplit` que la URL resultante tenga `scheme in {"http", "https"}` y `netloc` no vacío (rechazando `javascript:`, `data:` o salidas relativas). Si falta `#product_gallery`, no hay `<img>` con `src` válido o falla la validación HTTP/HTTPS, devolver `None` + `FieldError`.
    11. `source_url`: asignado por código desde `urls.csv`.
    12. `scraped_at`: asignado por código en UTC ISO-8601 con segundos (`YYYY-MM-DDTHH:MM:SS+00:00`).

## 2. Precondiciones, restricciones y comportamiento ante errores

- **Precondiciones:**
  - Especificaciones aguas arriba congeladas (`docs/architecture.md`, `docs/data_dictionary.md`, `docs/specifications/m1_crawler.md`, `docs/specifications/m2_downloader.md`).
  - Manifiesto `data/processed/urls.csv` y HTMLs locales en `data/raw/books/<doc_id>.html` disponibles (o fixtures equivalentes en pruebas).
  - Entorno `.venv` con `beautifulsoup4` y `lxml` instalados desde `requirements.txt`.
- **Restricciones operativas:**
  - **Cero red y cero descargas:** prohibido importar o invocar clientes HTTP o descargar imágenes; todo el procesamiento opera sobre archivos locales.
  - **Independencia de `> tbody > tr`:** los selectores de tabla no deben depender de `<tbody>` implícito, ya que el HTML crudo HTTP de `books.toscrape.com` omite `<tbody>`.
  - **Preservación de filas y trazabilidad de duplicados:** no eliminar registros parciales ni registros con `book_id` (UPC) duplicado; nunca emitir `doc_id` duplicado.
  - **Pruebas 100 % offline:** `tests/test_classical_scraper.py` solo leerá fixtures locales en `tests/fixtures/m3/` y directorios temporales `tmp_path`.
  - **Separación del Gold Standard:** `data/gold_standard/gold_extraction.csv` se crea vacío (solo cabecera) y nunca se llena con la salida de M3.
- **Comportamiento ante errores:**
  - **Manifiesto inválido, ausente o conflictivo:** si `urls.csv` no existe, carece de columnas requeridas (`doc_id`, `source_url`), contiene decodificación UTF-8 inválida o presenta simetría rota (`doc_id` asociado a distintas `source_url` **o** `source_url` asociada a distintos `doc_id`), detener la ejecución lanzando `FileNotFoundError` / `ValueError` (código `1` en CLI) sin sobrescribir `output_csv`.
  - **Directorio `raw_dir` ausente o fallo total del lote:** si `total_manifest_entries > 0` y `raw_dir` no existe o no es un directorio, fallar inmediatamente con `FileNotFoundError` / `NotADirectoryError` (código `1` en CLI) antes de tocar `output_csv`. Asimismo, si `total_manifest_entries > 0` y `records_extracted == 0` (todos los HTML fallaron), **no sobrescribir** ningún `output_csv` preexistente con un CSV de 0 filas y devolver código `1` en CLI. (Si el manifiesto es válido y está vacío con `total_manifest_entries == 0`, se escribe `output_csv` con solo cabecera y se retorna `0`.)
  - **Filas inválidas o pares duplicados en manifiesto:** filas sin `doc_id` válido o sin `source_url` válida (`http`/`https` con `netloc`) se registran en `document_errors` (`manifest_invalid += 1`) y se omiten; pares exactos `(doc_id, source_url)` repetidos se procesan una sola vez (`manifest_duplicates += 1`). Archivos `.html` huérfanos presentes en `raw_dir` que no figuren en `urls.csv` se ignoran.
  - **HTML faltante, vacío, ilegible o no UTF-8:** si `data/raw/books/<doc_id>.html` no existe, lanza `OSError`, está vacío/solo espacios o lanza `UnicodeDecodeError`, registrar `DocumentError` en `ExtractionStats`, omitir esa fila corrupta/inexistente y **continuar** procesando las demás fichas válidas sin abortar el lote.
  - **`crawl_log.csv` opcional corrupto o ausente:** si `crawl_log.csv` no existe, tiene 0 bytes, carece de columnas esperadas o falla su lectura CSV/UTF-8, registrar `logging.warning` y continuar normalmente.
  - **Registros parciales y errores por campo:** si una ficha HTML válida carece de uno o más campos esperados (o tiene formato inválido en un atributo), conservar la fila parcial en `books_classical.csv` asignando `None` (`""` en CSV) en los campos fallidos y registrar el `FieldError` correspondiente.
  - **UPC duplicados:** detectar cualquier `book_id` no nulo compartido por `>= 2` `doc_id`, registrarlo en `duplicate_upcs` y emitir advertencia por `logging.warning`, sin borrar ninguna fila.
  - **Escritura atómica:** escribir `books_classical.csv` (y `report_json` si aplica) con `encoding="utf-8"` (sin BOM) mediante archivo temporal en el directorio destino + `os.replace`, capturando `OSError` en CLI con código de salida `1`.

## 3. Interfaces con otros módulos y ejemplos de entrada/salida

- **Dependencias aguas arriba:**
  - **M1 (`src/crawler.py`):** provee `data/processed/urls.csv` (`doc_id`, `source_url`, `catalogue_url`, `discovered_at`).
  - **M2 (`src/downloader.py`):** provee `data/raw/books/<doc_id>.html` (bytes originales) y opcionalmente `data/processed/crawl_log.csv`.
- **Consumidores aguas abajo:**
  - **M5 (`src/validation.py`, `BrandonFreire`):** compara `books_classical.csv` contra `gold_extraction.csv` alineando por `doc_id` sobre la muestra de 50 fichas y las 10 variantes HTML perturbadas.
  - **M6 (`src/corpus.py`, `Boris-epn`):** lee `doc_id`, `title`, `category` y `description` de `books_classical.csv` para construir el Corpus B (y B50).
- **Interfaz programática y CLI de `src/classical_scraper.py`:**
  - Clases y funciones públicas: `ClassicalScraperConfig`, `ManifestEntry`, `FieldError`, `DocumentError`, `BookRecord`, `ExtractionStats`, `load_manifest`, `load_crawl_log_status`, `decode_html_bytes`, `normalize_whitespace`, `parse_price_and_currency`, `parse_rating`, `parse_available_stock`, `parse_number_of_reviews`, `extract_book_from_html`, `extract_books`, `build_arg_parser`, `main`.
  - Ejecución CLI: `python -m src.classical_scraper [--manifest PATH] [--raw-dir PATH] [--output-csv PATH] [--crawl-log PATH] [--report-json PATH] [--parser lxml|html.parser]`.
- **Ejemplo de entrada (`urls.csv` + `data/raw/books/8496bf8dba16cd78.html`):**
  ```csv
  doc_id,source_url,catalogue_url,discovered_at
  8496bf8dba16cd78,https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html,https://books.toscrape.com/,2026-12-28T18:39:03+00:00
  ```
  ```html
  <ul class="breadcrumb">
    <li><a href="../../index.html">Home</a></li>
    <li><a href="../category/books_1/index.html">Books</a></li>
    <li><a href="../category/books/poetry_23/index.html">Poetry</a></li>
    <li class="active">A Light in the Attic</li>
  </ul>
  <div id="product_gallery"><div class="thumbnail"><img src="../../media/cache/fe/72/fe72f0532301ec28892ae79a629a293c.jpg" alt="A Light in the Attic" /></div></div>
  <div class="col-sm-6 product_main">
    <h1>A Light in the Attic</h1>
    <p class="price_color">£51.77</p>
    <p class="instock availability">In stock (22 available)</p>
    <p class="star-rating Three"></p>
  </div>
  <div id="product_description" class="sub-header"><h2>Product Description</h2></div>
  <p>It's hard to imagine a world without A Light in the Attic.</p>
  <table class="table table-striped">
    <tr><th>UPC</th><td>a897fe39b1053632</td></tr>
    <tr><th>Price (incl. tax)</th><td>£51.77</td></tr>
    <tr><th>Availability</th><td>In stock (22 available)</td></tr>
    <tr><th>Number of reviews</th><td>0</td></tr>
  </table>
  ```
- **Ejemplo de salida esperada (`data/processed/books_classical.csv` en UTF-8 sin BOM):**
  ```csv
  doc_id,book_id,title,category,description,price,currency,rating,available_stock,number_of_reviews,image_url,source_url,scraped_at
  8496bf8dba16cd78,a897fe39b1053632,A Light in the Attic,Poetry,It's hard to imagine a world without A Light in the Attic.,51.77,GBP,3,22,0,https://books.toscrape.com/media/cache/fe/72/fe72f0532301ec28892ae79a629a293c.jpg,https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html,2026-12-29T06:30:00+00:00
  ```

## 4. Criterios de aceptación verificables y casos de prueba previstos

- **Criterios de aceptación:**
  - [ ] Lee únicamente archivos HTML locales de `data/raw/books/<doc_id>.html` decodificados explícitamente como UTF-8, con cero llamadas de red y cero descargas de imágenes.
  - [ ] Utiliza `BeautifulSoup` con `lxml` y selectores resilientes sin dependencia de `> tbody > tr`.
  - [ ] Emite `data/processed/books_classical.csv` en UTF-8 sin BOM con exactamente las 13 columnas canónicas en el orden de la Sección 8 y sin duplicados de `doc_id`.
  - [ ] Preserva nulos explícitamente (`None` en Python, `null` en JSON, `""` en CSV), diferenciando `0` real (`available_stock=0`, `number_of_reviews=0`) de dato ausente.
  - [ ] Conserva `book_id` (UPC) como cadena (`str`) y reporta UPCs duplicados sin borrar filas.
  - [ ] Preserva descripciones sin HTML residual ni resúmenes, gestionando descripciones ausentes como nulos.
  - [ ] Conserva registros parciales en `books_classical.csv` y registra errores por campo (`FieldError`) y por archivo (`DocumentError`) sin abortar ante archivos faltantes, vacíos o no UTF-8.
  - [ ] Prepara `data/gold_standard/gold_extraction.csv` vacío (solo cabecera, 0 filas anotadas) listo para anotación manual.
  - [ ] Toda la suite `pytest` pasa 100 % offline en `.venv` con `beautifulsoup4` y `lxml` instalados.
- **Casos de prueba del desarrollador (`tests/test_classical_scraper.py` con fixtures en `tests/fixtures/m3/`):**
  1. *Extracción completa con UTF-8 (`£`, Unicode, tabla sin `<tbody>`):* verifica las 13 columnas, tipos Python, `BookRecord.to_dict()` / `to_csv_row()`, resolución de `image_url`, `scraped_at` UTC y `0` en `number_of_reviews`.
  2. *Descripción ausente vs. texto con etiquetas inline:* verifica `None` / `""` cuando falta `#product_description`, y eliminación limpia de `<em>`/`<br/>` sin resumir contenido.
  3. *Nulo vs. cero (`available_stock` y `number_of_reviews`):* diferencia `(0 available)` / `"Out of stock"` (`0` → `"0"`) de `"In stock"` sin cifra o fila faltante (`None` → `""`), y `"0"` reseñas de fila faltante.
  4. *UPC como cadena y duplicados de UPC:* preserva ceros iniciales y hexadecimales, mantiene ambas filas en el CSV y verifica `duplicate_upcs` en `ExtractionStats`.
  5. *Unicidad de `doc_id` y validación de manifiesto:* deduplica pares repetidos, rechaza conflictos `doc_id ↔ source_url` con `ValueError`, rechaza columnas faltantes y bloquea *path traversal* en `doc_id`.
  6. *Registros parciales y fallos de archivo:* verifica que HTML faltante, vacío o con bytes no UTF-8 (`0xff`) generan `DocumentError` sin detener ni descartar fichas válidas/parciales adyacentes.
  7. *Cero red / cero descargas y CLI:* verifica `main(...)` con `--report-json`, salida CSV sin BOM y ausencia total de llamadas `requests`.
- **Casos de prueba independientes del revisor (`Boris-epn`):**
  - Fixtures adversariales con cambios locales de etiquetas/clases (p. ej. envoltorio intermedio `<span>` en `h1`, elemento `<hr>` entre `#product_description` y `<p>`, precio solo en `p.price_color`, moneda distinta o formato numérico corrupto, `star-rating` sin clase de palabra, múltiples imágenes en `#product_gallery`, `breadcrumb` truncado a 2 niveles y conflicto UTF-8 vs. mojibake).

## 5. Responsable y revisor

- **Desarrollador responsable:** `BrandonFreire`
- **Revisor y diseñador de pruebas independientes:** `Boris-epn`
- **Issue vinculado:** `#3` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/3`)
- **Rama sugerida:** `feature/m3-classical-extractor`
