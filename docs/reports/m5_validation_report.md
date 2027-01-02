# M5 — Reporte de Validación de Calidad y Robustez (Issue #5)

## 1. Resumen Ejecutivo (Tabla Sección 11)

- **Muestra evaluada:** 50 fichas (`sample_50.csv`) × 10 campos = **500 comparaciones por método**.
- **Reglas clave de comparación:** `price` comparado numéricamente con `Decimal`; `description` reportado en modo **estricto** (literal) y **normalizado** (`' '.join(text.split())`, colapsando `\xa0`); enteros estrictos para `rating`, `available_stock`, `number_of_reviews`; `book_id` preservando ceros a la izquierda.
- **Nota técnica de M4 (observación menor no bloqueante):** `src/llm_scraper.py::obtener_fuentes_campos()` detiene `description` ante `h1`–`h6`, pero no ante `<section>`, `<footer>` o `<table>`; se documenta sin modificar el código ni los entregables congelados de M4.

| Métrica | M3 (Clásico) | M4 (LLM — desc. estricta) | M4 (LLM — desc. normalizada) |
|---|---:|---:|---:|
| Exactitud global | 100.00% (500/500) | 98.40% (492/500) | 99.60% (498/500) |
| Exactitud sobre campos presentes | 100.00% | 98.40% | 99.60% |
| Completitud sobre campos presentes | 100.00% | 100.00% | 100.00% |
| Campos omitidos (`omitted`) | 0 | 0 | 0 |
| Valores erróneos (`erroneous`) | 0 | 8 | 2 |
| Valores inventados (`invented`) | 0 | 0 | 0 |
| Tasa de valores sin evidencia | N/A | 0.00% (0/500) | 0.00% (0/500) |
| Errores de ejecución (docs) | 0 | 0 | 0 |
| Latencia media (s/doc) | 0.00644 s (medido en proceso) | 5.43 s* (proxy Δt `scraped_at`) | 5.43 s* (proxy Δt `scraped_at`) |
| Latencia mediana (s/doc) | 0.00475 s (medido en proceso) | 4.00 s* (proxy Δt `scraped_at`) | 4.00 s* (proxy Δt `scraped_at`) |
| Alcance temporal medido | 0.322 s (50 fichas) / 22.0 s (1000 en CSV) | 266.0 s (50 fichas, 5.32 s/doc amort.) | 266.0 s (50 fichas, 5.32 s/doc amort.) |
| Costo API por documento | $0.00 (ejecución local CPU) | N/A (no medido en artefactos congelados de M4) | N/A (no medido en artefactos congelados de M4) |

*Nota sobre latencia M4:* `src/llm_scraper.py` registró `scraped_at` al inicio de cada iteración (resolución 1 s) sin loguear duración de cada llamada ni consumo de tokens; los valores de latencia de M4 son proxies derivados de `scraped_at`.

## 2. Tablas Detalladas por Campo

### 2.1 M3 — Extractor Clásico (`books_classical.csv`)

| Campo | Evaluados | Correctos | Omitted | Erroneous | Invented | Exactitud | Exactitud (presentes) | Completitud (presentes) | Tasa sin evidencia |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `book_id` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `title` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `category` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `description` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `price` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `currency` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `rating` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `available_stock` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `number_of_reviews` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| `image_url` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | N/A |
| **GLOBAL** | **500** | **500** | **0** | **0** | **0** | **100.00%** | **100.00%** | **100.00%** | **N/A** |

### 2.2 M4 — Extractor LLM (`books_llm.csv`, modo estricto en `description`)

| Campo | Evaluados | Correctos | Omitted | Erroneous | Invented | Exactitud | Exactitud (presentes) | Completitud (presentes) | Tasa sin evidencia |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `book_id` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `title` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `category` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `description` | 50 | 42 | 0 | 8 | 0 | 84.00% | 84.00% | 100.00% | 0.00% |
| `price` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `currency` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `rating` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `available_stock` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `number_of_reviews` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `image_url` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| **GLOBAL** | **500** | **492** | **0** | **8** | **0** | **98.40%** | **98.40%** | **100.00%** | **0.00%** |

### 2.3 M4 — Extractor LLM (`books_llm.csv`, `description` con espacios normalizados)

| Campo | Evaluados | Correctos | Omitted | Erroneous | Invented | Exactitud | Exactitud (presentes) | Completitud (presentes) | Tasa sin evidencia |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `book_id` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `title` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `category` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `description` | 50 | 48 | 0 | 2 | 0 | 96.00% | 96.00% | 100.00% | 0.00% |
| `price` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `currency` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `rating` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `available_stock` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `number_of_reviews` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| `image_url` | 50 | 50 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% | 0.00% |
| **GLOBAL** | **500** | **498** | **0** | **2** | **0** | **99.60%** | **99.60%** | **100.00%** | **0.00%** |

## 3. Gráfico de Exactitud, Latencia y Robustez

![Exactitud, Latencia y Robustez M5](m5_accuracy_latency.png)

## 4. Experimento de Robustez ante Cambios de HTML (10 Fichas Emparejadas)

- **Selección determinista:** 10 fichas cubriendo 10 categorías distintas.
- **Validez del Gold Standard tras perturbación:** 10/10 variantes HTML verificadas al 100% válidas mediante `verify_gold_validity_in_html()` (`missing_gold_facts == []` en todas).
- **HTML originales y sitio remoto:** intactos (`data/raw/books/*.html` sin modificar; variantes guardadas únicamente en `data/processed/m5_robustness_html/`).

### 4.1 Transformaciones Aplicadas y Validez del Gold Standard

| Variante | `doc_id` | Categoría | Transformación aplicada | Gold válido | Fallos M3 |
|---|---|---|---|---|---|
| `T01` | `708be534816b2433` | Add a comment | Renombrar div.product_main a div.book_header preservando <h1>, precio, stock y estrellas. | Sí (`[]`) | title (omitted), rating (omitted) |
| `T02` | `5bc44c3d743230d2` | Autobiography | Renombrar table.table.table-striped a table.table.book_specs manteniendo filas <th>/<td>. | Sí (`[]`) | book_id (omitted), number_of_reviews (omitted) |
| `T03` | `c387a143c1a9fec4` | Biography | Insertar <div class='promo-notice'> y envolver <p> de descripción en <div class='desc-wrapper'>. | Sí (`[]`) | description (omitted) |
| `T04` | `345d7e3627488b52` | Childrens | Insertar <a href='#'>Catalog</a> en ul.breadcrumb desplazando la categoría real al índice 3. | Sí (`[]`) | category (erroneous) |
| `T05` | `c3dee3644cdeda8a` | Classics | Renombrar id='product_gallery' a id='cover_showcase' manteniendo <img src>. | Sí (`[]`) | image_url (omitted) |
| `T06` | `0632d1e07710538a` | Default | Cambio estructural benigno: añadir <tbody> explícito en tabla y envolver <h1> en <span class='title-wrap'>. | Sí (`[]`) | Ninguno (10/10) |
| `T07` | `07248e69e77192fa` | Fantasy | Reemplazar p.star-rating <Word> por <p class='rating-stars' data-rating='<Word>'>Rating: <Word> stars</p>. | Sí (`[]`) | rating (omitted) |
| `T08` | `07af396b68794f30` | Fiction | Reemplazar #product_description por <section class='description-section'><h2>Product Description</h2><p>...</p></section>. | Sí (`[]`) | description (omitted) |
| `T09` | `79c3fa1b0fa5647b` | Food and Drink | Cambio benigno: añadir <aside class='promo-noise'> y <footer>, y reordenar filas <tr> en tabla. | Sí (`[]`) | Ninguno (10/10) |
| `T10` | `fbaa75b4ed233e5a` | Historical Fiction | Reorganización parcial: envolver product_main en <section class='overview'> y renombrar a book-summary. | Sí (`[]`) | title (omitted), rating (omitted) |

### 4.2 Resultados Emparejados de Robustez ($\Delta Accuracy = Accuracy_{modificado} - Accuracy_{original}$)

| Método | Original (10 fichas) | Modificado (10 variantes) | $\Delta Accuracy$ | Estado |
|---|---:|---:|---:|---|
| M3 (Clásico congelado) | 100.00% (100/100) | 89.00% (89/100) | -11.00 pp | Ejecutado en proceso |
| M4 (LLM congelado, desc. norm.) | 100.00% | 30.00% | -70.00 pp | Ejecutado en vivo |

> **Diagnóstico del `30.00%` en M4 (variantes):** de las 10 variantes ejecutadas en vivo, **3/10 (`T02`, `T06`, `T09`) obtuvieron `30/30` (`100%`)** y **7/10 (`T01`, `T03`, `T04`, `T05`, `T07`, `T08`, `T10`) terminaron como `execution_errors`** (`70` campos `omitted` en el denominador de `100`, `0` `erroneous`, `0` `invented`). En la verificación offline de `src/llm_scraper.py::obtener_fuentes_campos()` sobre las 10 variantes locales, las únicas 3 variantes con fuentes intactas fueron `T02`, `T06` y `T09`, mientras que las otras 7 rompieron selectores rígidos (`div.product_main h1`, `#product_description`, `ul.breadcrumb li a[2]`, `div.product_main p.star-rating`, `#product_gallery img[src]`; en `T02`, `obtener_fuentes_campos()` usa `table tr`, por lo que M4 pasó mientras M3 falló; en `T04` desplazó `category` a `'Books'`). *Nota de trazabilidad:* la corrida en vivo guardada en `m5_validation_metrics.json` se ejecutó antes de incorporar el registro granular `attempt_logs` (`api_error` vs. `validator_rejection`) y no se repitió la llamada para evitar consumo adicional de cuota; a partir de esta revisión, `src/validation.py` registra por ficha e intento ambos tipos de error y marca `status="partial_error"` si ocurre cualquier fallo parcial de API.

## 5. Análisis de Errores Concretos con Evidencia HTML

### 5.1 `M4-DESC-ENTITY-40dc5861540bf750` — M4 (LLM) (`description`, Base (50 fichas))
- **Tipo:** Entidades HTML sin decodificar desde <meta description>
- **Gold:** `Never trust your heart to the New York Times bestselling master of suspense, Stephen King. Especially with an anthology that features the classic stories "Children of the Corn," "T`
- **Predicción:** `Never trust your heart to the New York Times bestselling master of suspense, Stephen King. Especially with an anthology that features the classic stories &quot;Children of the Corn`
- **Evidencia HTML:**
```html
META: <meta name="description" content="
    Never trust your heart to the New York Times bestselling master of suspense, Stephen King. Especially with an anthology that features the classic stories &quot;Children of the Corn,&quot; &quot;The Lawnmower Man,&quot; &q
BODY <p>: <div id="product_description" class="sub-header">
            <h2>Product Description</h2>
        </div>
        <p>Never trust your heart to the New York Times bestselling master of suspense, Stephen King. Especially with an anthology that features the class
```
- **Diagnóstico:** El LLM copió el texto escapado de <meta name='description'> (&quot;/&#39;) siguiendo la instrucción 'texto literal del HTML' del system_prompt; la validación de M4 lo aceptó porque html.unescape() normalizó ambas cadenas.

### 5.2 `M4-DESC-ENTITY-ea32e8dddc267297` — M4 (LLM) (`description`, Base (50 fichas))
- **Tipo:** Entidades HTML sin decodificar desde <meta description>
- **Gold:** `Thomas Jefferson is often portrayed as a hopelessly enigmatic figure—a riddle—a man so riven with contradictions that he is almost impossible to know. Lauded as the most articulate`
- **Predicción:** `Thomas Jefferson is often portrayed as a hopelessly enigmatic figure—a riddle—a man so riven with contradictions that he is almost impossible to know. Lauded as the most articulate`
- **Evidencia HTML:**
```html
META: <meta name="description" content="
    Thomas Jefferson is often portrayed as a hopelessly enigmatic figure—a riddle—a man so riven with contradictions that he is almost impossible to know. Lauded as the most articulate voice of American freedom and equality, 
BODY <p>: <div id="product_description" class="sub-header">
            <h2>Product Description</h2>
        </div>
        <p>Thomas Jefferson is often portrayed as a hopelessly enigmatic figure—a riddle—a man so riven with contradictions that he is almost impossible t
```
- **Diagnóstico:** El LLM copió el texto escapado de <meta name='description'> (&quot;/&#39;) siguiendo la instrucción 'texto literal del HTML' del system_prompt; la validación de M4 lo aceptó porque html.unescape() normalizó ambas cadenas.

### 5.3 `M4-DESC-NBSP-020cedda5d517ae3` — M4 (LLM) (`description`, Base (50 fichas))
- **Tipo:** Espacio no separable (U+00A0 / \xa0) literal vs. espacio ASCII
- **Gold:** `' their place in the story. Also featured are sketches and an introduction by the director and writer of The Dark Knight '`
- **Predicción:** `' their place in the story.\xa0 Also featured are sketches and an introduction by the director and writer of The Dark Knight'`
- **Evidencia HTML:**
```html
'ies, which are presented fully colored and restored to their place in the story.\xa0 Also featured are sketches and an introduction by the director and writer of The Dark Knight Rises, Christopher Nolan '
```
- **Diagnóstico:** El HTML original contiene U+00A0 literal en el párrafo de descripción. M3 y el gold standard colapsan espacios con split(), mientras M4 preserva \xa0; falla bajo modo estricto pero coincide al 100% tras normalizar espacios.

### 5.4 `M3-ROB-T01-708be534816b2433` — M3 (Clásico) (`title`, Robustez (T01: rename_product_main_class))
- **Tipo:** Fallo de selector CSS (omitted)
- **Gold:** `The Complete Poems`
- **Predicción:** `None`
- **Evidencia HTML:**
```html
ANTES: <div class="col-sm-6 product_main">
<h1>The Complete Poems</h1>
<p class="price_color">£41.32</p>
<p class="instock availability">
<i class="icon-ok"></i>
    
        In stock (3 available)
    
</p>
<p class="star-rati
DESPUÉS: <div class="col-sm-6 book_header">
<h1>The Complete Poems</h1>
<p class="price_color">£41.32</p>
<p class="instock availability">
<i class="icon-ok"></i>
    
        In stock (3 available)
    
</p>
<p class="star-ratin
```
- **Diagnóstico:** Perturbación T01 (Renombrar div.product_main a div.book_header preservando <h1>, precio, stock y estrellas.): todos los hechos permanecen válidos en el HTML, pero el selector CSS rígido de M3 deja de coincidir.

### 5.5 `M3-ROB-T02-5bc44c3d743230d2` — M3 (Clásico) (`book_id`, Robustez (T02: rename_product_table_class))
- **Tipo:** Fallo de selector CSS (omitted)
- **Gold:** `c53d9fefcda371e9`
- **Predicción:** `None`
- **Evidencia HTML:**
```html
ANTES: <table class="table table-striped">
<tr>
<th>UPC</th><td>c53d9fefcda371e9</td>
</tr>
<tr>
<th>Product Type</th><td>Books</td>
</tr>
<tr>
<th>Price (excl. tax)</th><td>£59.04</td>
</tr>
<tr>
<th>Price (incl. tax)</th><td>
DESPUÉS: <table class="table book_specs">
<tr>
<th>UPC</th><td>c53d9fefcda371e9</td>
</tr>
<tr>
<th>Product Type</th><td>Books</td>
</tr>
<tr>
<th>Price (excl. tax)</th><td>£59.04</td>
</tr>
<tr>
<th>Price (incl. tax)</th><td>£59
```
- **Diagnóstico:** Perturbación T02 (Renombrar table.table.table-striped a table.table.book_specs manteniendo filas <th>/<td>.): todos los hechos permanecen válidos en el HTML, pero el selector CSS rígido de M3 deja de coincidir.

### 5.6 `M3-ROB-T03-c387a143c1a9fec4` — M3 (Clásico) (`description`, Robustez (T03: wrap_description_paragraph))
- **Tipo:** Fallo de selector CSS (omitted)
- **Gold:** `Selected by the Modern Library as one of the 100 best nonfiction books of all timeDescribed by the Chicago Tribune as "a classic," The Rise `
- **Predicción:** `None`
- **Evidencia HTML:**
```html
ANTES: <div class="sub-header" id="product_description">
<h2>Product Description</h2>
</div>
<p>Selected by the Modern Library as one of the 100 best nonfiction books of all timeDescribed by the Chicago Tribune as "a classic," 
DESPUÉS: <div class="sub-header" id="product_description">
<h2>Product Description</h2>
</div>
<div class="promo-notice">Editorial note: verified catalog entry.</div>
<div class="desc-wrapper"><p>Selected by the Modern Library as
```
- **Diagnóstico:** Perturbación T03 (Insertar <div class='promo-notice'> y envolver <p> de descripción en <div class='desc-wrapper'>.): todos los hechos permanecen válidos en el HTML, pero el selector CSS rígido de M3 deja de coincidir.

### 5.7 `M3-ROB-T04-345d7e3627488b52` — M3 (Clásico) (`category`, Robustez (T04: shift_breadcrumb_category))
- **Tipo:** Fallo de selector CSS (erroneous)
- **Gold:** `Childrens`
- **Predicción:** `'Books'`
- **Evidencia HTML:**
```html
ANTES: <ul class="breadcrumb">
<li>
<a href="../../index.html">Home</a>
</li>
<li>
<a href="../category/books_1/index.html">Books</a>
</li>
<li>
<a href="../category/books/childrens_11/index.html">Childrens</a>
</li>
<li class=
DESPUÉS: <ul class="breadcrumb">
<li>
<a href="../../index.html">Home</a>
</li><li><a href="#">Catalog</a></li>
<li>
<a href="../category/books_1/index.html">Books</a>
</li>
<li>
<a href="../category/books/childrens_11/index.html
```
- **Diagnóstico:** Perturbación T04 (Insertar <a href='#'>Catalog</a> en ul.breadcrumb desplazando la categoría real al índice 3.): todos los hechos permanecen válidos en el HTML, pero el selector CSS rígido de M3 deja de coincidir.
