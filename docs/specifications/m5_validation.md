# Especificación de Módulo: M5 — Validación de calidad y robustez

> **Estado del documento:** Especificación funcional y experimental para el Issue `#5` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/5`), elaborada conforme a `docs/specifications/TEMPLATE.md` y las Secciones 4 y 11 de `notebooks/05_web_scrapping.ipynb` antes de implementar `src/validation.py`.

## 1. Propósito, entradas, salidas y tipos de datos

- **Propósito:** Evaluar de manera reproducible y trazable la calidad de extracción de los métodos congelados **M3 (extractor clásico)** y **M4 (extractor LLM)** frente al estándar de referencia manual (`gold_extraction.csv`) sobre las 50 fichas seleccionadas en `sample_50.csv` (**500 comparaciones por método**), medir su latencia, costo (cuando sea medible) y alcance temporal, ejecutar el experimento emparejado de robustez ante perturbaciones estructurales locales del HTML (10 fichas originales frente a 10 copias modificadas) y emitir los entregables analíticos y visuales requeridos en la Sección 11 de `notebooks/05_web_scrapping.ipynb`.
- **Entradas:**
  - **Muestra fija (`data/gold_standard/sample_50.csv`):** CSV UTF-8 con 50 `doc_id` (`seed=42`, ordenados ascendentemente por `doc_id`) y sus `source_url`. Define el universo estricto de evaluación (`50` documentos).
  - **Gold standard (`data/gold_standard/gold_extraction.csv`):** CSV UTF-8 sin BOM con 50 filas alineadas con `sample_50.csv` y 11 columnas (`doc_id` + los 10 campos bibliográficos evaluados; 0 celdas nulas).
  - **Salida congelada de M3 (`data/processed/books_classical.csv`):** CSV UTF-8 sin BOM de 13 columnas generado por `src/classical_scraper.py` (incluye 50/50 `doc_id` de `sample_50.csv`).
  - **Salidas congeladas de M4 (`data/processed/books_llm.csv` y `data/processed/llm_evidence.jsonl`):** CSV UTF-8 de 13 columnas (50/50 `doc_id`, con marcas `scraped_at`) y JSONL de 50 registros con `doc_id`, `estado_extraccion` y diccionario `evidencias` (10 claves por documento).
  - **HTML locales originales (`data/raw/books/<doc_id>.html`):** archivos UTF-8 descargados por M2, empleados en solo lectura para medir la latencia de M3 en proceso sobre las 50 fichas y como base para generar en otro directorio las 10 copias HTML perturbadas del experimento de robustez.
  - **Configuración (`ValidationConfig`) y CLI (`python -m src.validation`):** rutas configurables para todos los artefactos anteriores y salidas de reporte (`docs/reports/` y `data/processed/m5_robustness_html/`).
- **Salidas:**
  - **Informe analítico (`docs/reports/m5_validation_report.md`):** documento Markdown UTF-8 con tablas por campo (reportando tanto modo estricto como modo normalizado para `description`), tabla comparativa global de la Sección 11, análisis de latencia/costo/alcance temporal, análisis de al menos **5 errores concretos con evidencia literal del HTML**, documentación de las 10 transformaciones de robustez con verificación de validez del gold standard y comparación $\Delta Accuracy$.
  - **Métricas estructuradas (`docs/reports/m5_validation_metrics.json`):** JSON UTF-8 con resultados completos por campo y globales para ambos métodos (en modos `strict` y `normalized`), desglose de partición de celdas, tasas sin evidencia, latencias (`mean`, `median`, `min`, `max`), alcance temporal, casos de error con fragmentos HTML y métricas del experimento emparejado de robustez (10 originales vs. 10 variantes + estado de disponibilidad de M4).
  - **Gráfico comparativo (`docs/reports/m5_accuracy_latency.png`):** figura PNG generada con `matplotlib` (backend no interactivo `Agg`, etiquetas en UTF-8) con paneles para exactitud por campo y global (M3 vs. M4 estricto y normalizado), comparación de latencia (M3 medida en proceso vs. M4 derivada de `scraped_at` claramente anotada) y $\Delta Accuracy$ en robustez.
  - **Copias HTML perturbadas (`data/processed/m5_robustness_html/<doc_id>.html`, ignorado por Git):** 10 archivos HTML locales modificados para evaluar la robustez sin alterar `data/raw/books/`.
- **Tipos de datos, reglas de comparación y hallazgos empíricos de M4:**
  - **Campos evaluados (`EVALUATED_FIELDS`):** exactamente los 10 atributos literales de la Sección 9:
    `("book_id", "title", "category", "description", "price", "currency", "rating", "available_stock", "number_of_reviews", "image_url")`.
  - **Normalización de nulos:** `None` o cadena vacía / solo espacios (`not v.strip()`) se normaliza a `None`. Los valores reales cero (`"0"` o `0`) se preservan como valores válidos no nulos.
  - **Reglas de igualdad por campo (`compare_field_values(field, gold_val, pred_val, *, description_mode="strict"|"normalized")`):**
    - Si ambos valores son `None` → `True` (`correct_null`). Si exactamente uno es `None` → `False`.
    - **`price` (comparación numérica con `Decimal`):** se parsean ambos valores con `Decimal(str(v).strip())` rechazando valores no finitos (`NaN`, `Inf`) o `InvalidOperation`; son iguales sii `g_dec == p_dec`.
      - *Justificación empírica (hallazgo real de M4):* al contrastar `books_llm.csv` contra `gold_extraction.csv` (50/50 `doc_id`, cero mojibake), **3 libros** difieren literalmente únicamente por ceros decimales finales (`020cedda5d517ae3`: `'36.5'` vs. `'36.50'`; `391b72647ba9c224`: `'22.6'` vs. `'22.60'`; `aa07941a11c98aed`: `'30.8'` vs. `'30.80'`). Con comparación `Decimal`, `price` alcanza `50/50` (`100.0 %`).
    - **`description` (reporte dual: estricto y normalizado):**
      - *Modo `strict`:* igualdad literal exacta `str(gold_val) == str(pred_val)`.
      - *Modo `normalized`:* igualdad tras colapsar todo espacio en blanco Unicode (incluyendo `\xa0` / `&nbsp;`, `\t`, `\n` y espacios múltiples) mediante `" ".join(str(v).split())`.
      - *Justificación empírica (hallazgo real de M4):* en `books_llm.csv` vs. `gold_extraction.csv` (cero mojibake), **8 libros** difieren literalmente en `description`:
        - **6 libros** (`020cedda5d517ae3`, `391b72647ba9c224`, `3e45aaa34d2e97b8`, `aa07941a11c98aed`, `af63835f850f5d82`, `c988bf4d4a0d8d97`) difieren **exclusivamente** por espacios duros `\xa0` preservados por el LLM frente a espacio regular en el gold standard (fallan en modo `strict`, coinciden en modo `normalized`).
        - **2 libros** difieren por entidades HTML literales derivadas de la instrucción del prompt de M4 (`"Para description utiliza el texto literal del HTML, no el texto renderizado"`): `40dc5861540bf750` (24 ocurrencias de `&quot;`) y `ea32e8dddc267297` (18 `&quot;`, 7 `&#39;` y 1 `\xa0`). Así, M4 obtiene `42/50` (`84.0 %`) en modo estricto y `48/50` (`96.0 %`) en modo normalizado, con 0 alucinaciones ni omisiones. Reportar ambos modos evita ocultar los artefactos literales y evita penalizar indistintamente `\xa0` como error semántico.
    - **`rating`, `available_stock`, `number_of_reviews`:** validación estricta de entero (`re.fullmatch(r"-?[0-9]+", str(v).strip())`, rechazando booleanos y flotantes) e igualdad entera.
    - **`book_id`, `currency`, `image_url`:** igualdad exacta tras `.strip()` (preservando ceros iniciales en `book_id` como cadena).
    - **`title`, `category`:** igualdad normalizada de espacios `" ".join(str(v).split())`.
  - **Partición exhaustiva por celda `(doc_id, field)` y fórmulas de métricas:**
    - Cada una de las `50 × 10 = 500` celdas por método (alineadas por `doc_id` de `sample_50.csv`, **sin excluir fallos del denominador**) cae en exactamente una categoría:
      - `correct_null`: `gold is None and pred is None`
      - `correct_present`: `gold is not None and pred is not None and equal`
      - `omitted`: `gold is not None and pred is None` (incluye filas faltantes o documentos fallidos)
      - `erroneous`: `gold is not None and pred is not None and not equal`
      - `invented`: `gold is None and pred is not None`
    - Invariante: `correct_null + correct_present + omitted + erroneous + invented == total_evaluated` (`500`).
    - `accuracy = (correct_null + correct_present) / total_evaluated`
    - `accuracy_on_present = correct_present / gold_present` (donde `gold_present = correct_present + omitted + erroneous`; `None` si `gold_present == 0`)
    - `completeness_on_present = (correct_present + erroneous) / gold_present` (`None` si `gold_present == 0`)
    - **Tasa de valores sin evidencia (`unsupported_rate`, diferenciada de campo ausente):** cuando se dispone de mapa de evidencias (M4), una celda cuenta en `unsupported_predictions` sii `pred is not None` y su evidencia asociada es `None` o vacía/espacios (`not str(evidence_text).strip()`). Se reporta `unsupported_rate = unsupported_predictions / non_null_predictions` (donde `non_null_predictions = correct_present + erroneous + invented`). Las celdas con `pred is None` (ausencia legítima u omisión) **nunca** se contabilizan como predicciones sin evidencia.
    - **Errores de ejecución (`execution_errors`):** conteo de `doc_id` de la muestra faltantes en la salida, marcados con `estado_extraccion != "ok"`, fallidos al leer/parsear o con los 10 campos en `None`.
    - **Latencia, costo y alcance temporal medido:**
      - *M3:* latencia media, mediana, mínima, máxima y alcance temporal total medidos en proceso ejecutando `extract_book_from_html` sobre las 50 fichas HTML locales de `sample_50.csv` (además de registrar el span de `scraped_at` en `books_classical.csv`: `22.0 s` en 1.000 fichas).
      - *M4:* alcance temporal medido a partir de las marcas `scraped_at` de `books_llm.csv` (`2026-12-31T00:45:42+00:00` a `2026-12-31T00:50:08+00:00`, `266.0 s` en 50 fichas = `5.32 s/doc` amortizados; deltas inter-fila `n=49`: `min=2.0 s`, `median=4.0 s`, `mean=5.43 s`, `max=37.0 s`), etiquetado explícitamente como aproximación derivada de `scraped_at` debido a que los entregables congelados de M4 no persistieron latencias por petición ni conteo de tokens; costo por documento reportado como `N/A` al no ser medible sin log de uso/facturación.

## 2. Precondiciones, restricciones y comportamiento ante errores

- **Precondiciones:**
  - `sample_50.csv`, `gold_extraction.csv`, `books_classical.csv`, `books_llm.csv`, `llm_evidence.jsonl` y `data/raw/books/*.html` disponibles y alineados en `50/50` `doc_id`.
  - M3 (`src/classical_scraper.py`) y M4 (`src/llm_scraper.py`, `data/processed/books_llm.csv`, `llm_evidence.jsonl`, `books_enriched.jsonl`) permanecen **congelados** e intactos.
  - Entorno `.venv` con `beautifulsoup4`, `lxml`, `matplotlib` y `pytest`.
- **Observación técnica menor de M4 (sin modificar `src/llm_scraper.py`):**
  - En `src/llm_scraper.py::obtener_fuentes_campos()`, la identificación de la fuente HTML para `description` detiene la búsqueda ante encabezados `h1`–`h6` (`description.find_next_sibling(["p", "h1", "h2", "h3", "h4", "h5", "h6"])`), pero **no** ante límites estructurales como `<section>`, `<footer>` o `<table>` (a diferencia de `_is_description_boundary()` en M3). Este hallazgo se documenta únicamente como observación menor de mejora sin alterar `src/llm_scraper.py` ni los entregables congelados de M4.
- **Restricciones operativas y protocolo de robustez (10 fichas × 10 variantes HTML locales):**
  - **Sin filtrado de denominador y validación estricta de `sample` / `gold`:** un documento faltante o fallido mantiene sus 10 celdas en el denominador (`500` total; `50` por campo) y suma `execution_errors += 1` y `omitted += 1` por cada campo real presente. Antes de puntuar, se valida que existan las columnas requeridas (`doc_id` + 10 campos en `gold_extraction.csv`; `doc_id` y `source_url` en `sample_50.csv`), que no haya `doc_id` duplicados ni vacíos, y que **cada `doc_id` de la muestra tenga exactamente una fila en el gold standard** (en caso contrario se lanza `ValueError` para impedir que una ausencia simultánea de gold y predicción se cuente como 10 `correct_null`).
  - **Tratamiento de filas fallidas (`estado_extraccion != "ok"`):** si una fila registra estado fallido pero conserva valores residuales en sus campos, se contabiliza como `execution_errors += 1` y se **descartan esos valores residuales al puntuar** (`effective_pred_row = None`, contando los campos presentes en gold como `omitted` y los ausentes como `correct_null`, nunca `correct_present` ni `invented`).
  - **Registro por ficha e intento en robustez de M4:** cada intento (`1..MAX_REINTENTOS`) registra `doc_id`, `attempt`, `error_type` (`ok`, `api_error` o `validator_rejection`), lista exacta de errores y duración (`attempt_logs`), junto con `api_error_docs` y `validator_rejected_docs`. Si todos fallan por API se reporta `status="unavailable"`; si existen fallos parciales de API se reporta **`status="partial_error"`** explicando su impacto (nunca ocultándolos bajo `"ok"`); si solo hay rechazos del validador (`0` errores de API) se reporta `status="ok"` junto con el diagnóstico explícito en `reason`/`impact`.
  - **Selección determinista de 10 fichas (`select_robustness_sample`):** se eligen 10 `doc_id` de `sample_50.csv` cubriendo 10 categorías distintas (primer `doc_id` ordenado ascendentemente por cada categoría ordenada; respaldo determinista con `doc_id` ordenados restantes si existieran `< 10` categorías).
  - **10 transformaciones HTML locales documentadas (sin tocar `data/raw/books/` ni el sitio remoto):** escritas únicamente en `data/processed/m5_robustness_html/<doc_id>.html`, preservando intactos todos los hechos y datos semánticos (incluida la valoración):
    1. Renombrar `div.product_main` → `div.book_header`.
    2. Renombrar `table.table.table-striped` → `table.table.book_specs`.
    3. Envolver `<p>` de descripción en `<div class="desc-wrapper"><p>...</p></div>` con `<div class="promo-notice">` hermano tras `#product_description`.
    4. Insertar enlace adicional `<li><a href="#">Catalog</a></li>` al inicio de `ul.breadcrumb` desplazando la categoría del índice `2` al `3`.
    5. Renombrar `#product_gallery` → `#cover_showcase`.
    6. Cambio estructural benigno: insertar `<tbody>` explícito en `table.table.table-striped` y envolver `<h1>` en `<span class="title-wrap">`.
    7. Reemplazar `<p class="star-rating <Word>">` por `<p class="rating-stars" data-rating="<Word>">Rating: <Word> stars</p>` (conservando la valoración semántica intacta).
    8. Reemplazar `<div id="product_description">` por `<section class="description-section"><h2>Product Description</h2><p>...</p></section>`.
    9. Añadir ruido benigno (`<aside class="promo-noise">` y `<footer>`) y reordenar filas `<tr>` dentro de `table.table.table-striped`.
    10. Reorganización parcial combinada: envolver `product_main` en `<section class="overview">` con `class="book-summary"` manteniendo intactos tabla, breadcrumb, `#product_description` y `#product_gallery`.
  - **Validación del gold standard en variantes (`verify_gold_validity_in_html`):** verificación programática en las 10 variantes de que los 10 valores factuales del gold standard (UPC, título, categoría, texto de descripción, monto de precio, moneda `£`, palabra de rating, stock, reseñas y ruta de imagen) siguen presentes en el HTML perturbado.
  - **Ejecución congelada en robustez ($\Delta Accuracy = Accuracy_{modificado} - Accuracy_{original}$):**
    - M3 se ejecuta en proceso con `extract_book_from_html` congelado sobre las 10 fichas originales y sus 10 variantes.
    - Para M4, se comprueban credenciales/endpoint (`LLM_API_KEY` o `OPENROUTER_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`) en el entorno / `.env`. Si están configurados y accesibles, se ejecuta mediante `openai.OpenAI` reutilizando en proceso `src.llm_scraper.system_prompt` y `src.llm_scraper.validar_y_limpiar_json`, resolviendo `image_url` con `urllib.parse.urljoin(source_url, campos["image_url"])` (sin invocar nunca `src.llm_scraper.main()`, que sobrescribiría `data/processed/books_llm.csv` y `llm_evidence.jsonl`).
  - **Pruebas 100 % offline:** ninguna prueba en `tests/` debe realizar peticiones HTTP reales ni llamadas a APIs LLM.
- **Comportamiento ante errores:**
  - **Indisponibilidad o fallo de API LLM en robustez:** si faltan credenciales o la API falla/rechaza la conexión, `src/validation.py` **no** inventa ni copia resultados previos; registra explícitamente `status="unavailable"` (o fallo) junto con el motivo verificable y su impacto en el JSON y en el informe Markdown, completando igualmente toda la evaluación M3 vs. M4 (50 fichas) y M3 de robustez (10 vs. 10).
  - **Entradas faltantes o corruptas:** si falta algún archivo obligatorio (`sample_50.csv`, `gold_extraction.csv`, `books_classical.csv`, `books_llm.csv`) o hay desajuste crítico de columnas, lanzar excepción explícita (`FileNotFoundError` / `ValueError`) y retornar código distinto de cero en CLI sin emitir reportes parciales engañosos.
  - **Valores malformados en celdas predicción:** `Decimal("NaN")`, `Inf`, booleanos o flotantes en campos enteros nunca deben provocar `Unhandled Exception`; se clasifican limpiamente como `erroneous` y se contabilizan en métricas.

## 3. Interfaces con otros módulos y ejemplos de entrada/salida

- **Dependencias aguas arriba:**
  - **M1 (`src/crawler.py`):** identidad `doc_id` y `source_url` reflejados en `sample_50.csv`.
  - **M2 (`src/downloader.py`):** HTML crudos locales en `data/raw/books/<doc_id>.html`.
  - **M3 (`src/classical_scraper.py`):** salida congelada `books_classical.csv` e interfaz en memoria `extract_book_from_html`, `decode_html_bytes`, `BookRecord`.
  - **M4 (`src/llm_scraper.py`):** salidas congeladas `books_llm.csv` y `llm_evidence.jsonl`, más `system_prompt` y `validar_y_limpiar_json` (solo lectura/importación segura sin ejecutar `main()`).
  - **Gold Standard:** `data/gold_standard/sample_50.csv` y `data/gold_standard/gold_extraction.csv`.
- **Consumidores aguas abajo:**
  - `notebooks/experiments.ipynb` e informe final (Sección 16): consumen `docs/reports/m5_validation_metrics.json`, `docs/reports/m5_validation_report.md` y `docs/reports/m5_accuracy_latency.png` para análisis de errores y conclusiones sobre cuándo conviene reglas frente a LLM.
- **Resumen de interfaz pública en `src/validation.py`:**
  - Constantes y modelos: `EVALUATED_FIELDS`, `ValidationConfig`, `CellOutcome`, `FieldMetrics`, `MethodMetrics`, `RobustnessResult`.
  - Funciones principales: `compare_field_values`, `evaluate_extraction`, `measure_classical_runtime`, `select_robustness_sample`, `build_robustness_variants`, `verify_gold_validity_in_html`, `run_validation`, `build_arg_parser`, `main`.
- **Ejemplo mínimo de entrada:**
  ```text
  Gold (doc_1): price="36.50", description="A classic\xa0tale.", available_stock="0", rating="4", image_url="https://example.com/a.jpg"
  Pred (doc_1): price="36.5",  description="A classic tale.",   available_stock="0", rating="4", image_url="https://example.com/a.jpg"
  Evidencia M4 (doc_1): {"price": "£36.50", "description": "A classic tale.", "available_stock": "Out of stock", "rating": "Four", "image_url": null}
  ```
- **Ejemplo mínimo de salida esperada:**
  ```text
  compare_field_values("price", "36.50", "36.5") -> True (igualdad Decimal)
  compare_field_values("description", "A classic\xa0tale.", "A classic tale.", description_mode="strict") -> False (erroneous)
  compare_field_values("description", "A classic\xa0tale.", "A classic tale.", description_mode="normalized") -> True (correct_present)
  available_stock="0" vs "0" -> correct_present (0 != None)
  image_url: pred non-null con evidencia null -> unsupported_predictions += 1 (separado de campo ausente)
  ```

## 4. Criterios de aceptación verificables y casos de prueba previstos

- **Criterios de aceptación:**
  - [ ] `src/validation.py` alinea por `doc_id` las 50 fichas de `sample_50.csv` × 10 campos (`500` comparaciones por método) sin excluir documentos fallidos o ausentes del denominador.
  - [ ] Compara `price` numéricamente con `Decimal` y reporta `description` en ambos modos (estricto literal y normalizado colapsando `\xa0`/espacios), reflejando las discrepancias reales de `books_llm.csv` vs. `gold_extraction.csv`.
  - [ ] Calcula por campo y globalmente: exactitud global, exactitud sobre campos presentes, completitud sobre campos presentes, campos omitidos, valores erróneos, valores inventados, tasa de valores sin evidencia (diferenciada de campo ausente), errores de ejecución, latencia media/mediana, costo (cuando aplique) y alcance temporal medido.
  - [ ] Ejecuta el experimento de robustez (10 originales vs. 10 variantes HTML locales en `data/processed/m5_robustness_html/`), verifica la validez íntegra del gold standard en las 10 variantes, calcula $\Delta Accuracy$ para M3 congelado y documenta honestamente el resultado o indisponibilidad de API para M4 sin fabricar cifras.
  - [ ] Genera `docs/reports/m5_validation_report.md`, `docs/reports/m5_validation_metrics.json` y `docs/reports/m5_accuracy_latency.png`, incluyendo análisis de al menos 5 errores concretos con evidencia literal del HTML.
  - [ ] No modifica `notebooks/05_web_scrapping.ipynb`, `src/classical_scraper.py`, `src/llm_scraper.py`, entregables congelados de M4 ni HTML originales en `data/raw/books/`.
  - [ ] Suite `pytest` completa pasando 100 % offline, incluyendo verificación con un ejemplo pequeño calculado manualmente.
- **Casos de prueba del desarrollador (`tests/test_validation.py`):**
  1. *Ejemplo pequeño calculado manualmente (3 documentos × 10 campos = 30 celdas):* verifica contra cifras exactas calculadas a mano todas las métricas por campo y globales (`correct_present`, `correct_null`, `omitted`, `erroneous`, `invented`, `accuracy`, `accuracy_on_present`, `completeness_on_present`, `unsupported_rate` excluyendo `pred is None`, `execution_errors`, conservación de `0` frente a `None`, `Decimal` en `price`, `\xa0` estricto vs. normalizado y fila faltante contando 10 omisiones sin reducir denominador).
  2. *Casos borde de comparación:* `Decimal("NaN")`/texto no numérico clasificado como `erroneous`, ceros iniciales en `book_id` (`"001"` != `"1"`), y rechazo de booleanos/flotantes en campos enteros (`"4.5"` != `4`).
  3. *Robustez y validez del gold standard:* generación de las 10 perturbaciones sobre HTML sintético, `verify_gold_validity_in_html(...) == []` en las 10 variantes, degradación esperada en M3 ante cambios de clases/estructura frente a `100 %` en cambios benignos y cálculo exacto de $\Delta Accuracy$.
  4. *Respaldo honesto ante API M4 no disponible:* simulación de ausencia de `.env`/variables y excepción del cliente `OpenAI`, comprobando que `run_validation` completa sin errores y marca `status="unavailable"` sin fabricar métricas.
  5. *Ejecución end-to-end offline en `tmp_path`:* ejecución de `main([...])` sobre fixtures sintéticos verificando creación de JSON, Markdown y PNG válido (`\x89PNG`), y cumplimiento de `tests/test_setup_config.py`.
- **Casos de prueba independientes del revisor (`Boris-epn`):**
  - Verificación independiente sobre las fórmulas con otro conjunto manual con nulos mayoritarios y empates, revisión de HTMLs perturbados frente al gold standard y comprobación de que M4 no sobrescribe `data/processed/books_llm.csv` ni `llm_evidence.jsonl`.

## 5. Responsable y revisor

- **Desarrollador responsable:** `BrandonFreire`
- **Revisor y diseñador de pruebas independientes:** `Boris-epn`
- **Issue vinculado:** `#5` (`https://github.com/Boris-epn/adquisici-n-de-datos/issues/5`)
- **Rama sugerida:** `feature/m5-validation`
