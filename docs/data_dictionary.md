# Diccionario de Datos y Selectores Descubiertos (`docs/data_dictionary.md`)

> **Estado del documento:** Borrador de la Sección 5 (`notebooks/05_web_scrapping.ipynb`) preparado en la rama `docs/site-exploration` para revisión, validación conjunta de reglas de normalización y aprobación de `Boris-epn` mediante Pull Request.

---

## 1. Esquema objetivo de salida (13 columnas — M3 / M4)

Conforme a la Sección 8 de `notebooks/05_web_scrapping.ipynb`, tanto el extractor clásico (`books_classical.csv`, M3) como el extractor LLM (`books_llm.csv`, M4) comparten el mismo contrato tabular UTF-8 de **13 campos** por cada ficha válida:

| # | Campo | Origen | Tipo lógico | Nullable | Disponibilidad en catálogo (`product_pod`) | Disponibilidad en ficha individual (`/catalogue/.../index.html`) |
|---:|---|---|---|:---:|---|---|
| 1 | `doc_id` | Código (M1) | Cadena (`str`) | No | Derivado determinísticamente en M1 desde `source_url` | Derivado determinísticamente en M1 desde `source_url` |
| 2 | `source_url` | Código (M1) | Cadena (`str`, URL) | No | Enlace `h3 a[href]` resuelto con `urljoin` | URL canónica de la propia ficha (`urls.csv`) |
| 3 | `scraped_at` | Código (M3/M4) | Fecha/hora UTC ISO-8601 | No | No aplica (asignado al procesar) | Asignado por código en M3/M4 (`YYYY-MM-DDTHH:MM:SS+00:00`) |
| 4 | `book_id` | HTML ficha | Cadena (`str`, UPC) | Sí (si falta) | **Ausente** | **Presente** en `table.table.table-striped` (`UPC`) |
| 5 | `title` | HTML ficha | Cadena (`str`) | No | Truncado en texto de `h3 a` (`...`); completo en `h3 a[title]` | **Presente completo** en `div.product_main h1` |
| 6 | `category` | HTML ficha | Cadena (`str`) | Sí (si falta) | **Ausente** en tarjeta (solo implícito al navegar una categoría) | **Presente** en *breadcrumb* (`ul.breadcrumb li a`, índice 2) |
| 7 | `description` | HTML ficha | Cadena (`str`) | **Sí** | **Ausente** | **Presente** en `#product_description + p` (puede estar ausente en algunas fichas) |
| 8 | `price` | HTML ficha | Decimal no negativo (`Decimal` / `str` decimal) | Sí (si falta) | Solo precio único (`p.price_color`) | **Presente** en tabla (`Price (incl. tax)`) y `div.product_main p.price_color` |
| 9 | `currency` | HTML ficha | Cadena ISO 4217 (`str`) | Sí (si falta) | Símbolo `£` en `p.price_color` | Símbolo `£` en `Price (incl. tax)` / `p.price_color` (`GBP`) |
| 10 | `rating` | HTML ficha | Entero `1..5` (`int`) | **Sí** | Presente como clase CSS (`p.star-rating <Word>`) | **Presente** como clase CSS (`div.product_main p.star-rating <Word>`) |
| 11 | `available_stock` | HTML ficha | Entero `>= 0` (`int`) | **Sí** | Solo texto genérico `"In stock"` (sin cantidad) | **Presente** con conteo: `"In stock (N available)"` |
| 12 | `number_of_reviews` | HTML ficha | Entero `>= 0` (`int`) | Sí (si falta) | **Ausente** | **Presente** en tabla (`Number of reviews`) |
| 13 | `image_url` | HTML ficha | Cadena (`str`, URL absoluta) | Sí (si falta) | Miniatura (`div.image_container img[src]`, hash de cache distinto) | **Presente** portada principal en `#product_gallery img[src]` |

---

## 2. Selectores descubiertos, supuestos y fallos probables (fichas individuales)

Todos los selectores siguientes fueron descubiertos e inspeccionados directamente sobre el HTML crudo HTTP (sin JavaScript) y contrastados contra la serialización DOM de Microsoft Edge en las **7 fichas reales** listadas en la Sección 4.

> **Nota de equivalencia CSS ↔ XPath (elementos intermedios y tipos de nodo):**
> - **Descendientes vs. hijos directos:** el combinador descendiente CSS (`A B`) equivale a `A//B` (tolera elementos envoltorios intermedios como `<span>`, `<div>` o `<header>`); el combinador hijo directo CSS (`A > B`) equivale a `A/B` (falla ante envoltorios intermedios).
> - **Hermanos adyacentes vs. generales:** el combinador adyacente CSS (`A + B`) equivale a `A/following-sibling::*[1][self::B]` (falla si existe cualquier elemento intermedio entre `A` y `B`). En cambio, `A/following-sibling::B[1]` equivale al combinador general de hermanos CSS (`A ~ B`, primera coincidencia) y sí salta elementos intermedios.
> - **Selectores por `id` y `class`:** `#mi_id` equivale a `//*[@id='mi_id']` (cualquier etiqueta, no solo `<div>`), y `.clase` equivale a `contains(concat(' ', normalize-space(@class), ' '), ' clase ')` (coincidencia exacta por *token* de clase).

### 2.1 `book_id` (UPC)
- **Selector CSS:** `table.table.table-striped tr` (buscando fila cuyo `th` hijo directo tenga texto exacto `"UPC"` y tomando el texto de su `td` hijo directo).
- **XPath equivalente:** `.//table[contains(concat(' ', normalize-space(@class), ' '), ' table ') and contains(concat(' ', normalize-space(@class), ' '), ' table-striped ')]//tr[normalize-space(th)='UPC']/td`
- **Supuestos:**
  1. La tabla de metadatos mantiene ambas clases (`table` y `table-striped`) y filas `<tr><th>Clave</th><td>Valor</td></tr>`.
  2. El selector **no** usa `> tbody > tr`, porque en el HTML crudo HTTP `<tr>` es hijo directo de `<table>` (solo el navegador inserta `<tbody>` implícito en el DOM).
  3. El valor de UPC se conserva como cadena (no entero) para preservar ceros a la izquierda o dígitos hexadecimales (`e00eb4fd7b871a48`).
- **Ejemplo de fallo probable:** si la etiqueta de cabecera cambia a `"Product Code"` o se traduce a `"Código UPC"`, o si un parser estricto usa `table.table.table-striped > tbody > tr` sobre HTML crudo sin normalización de `<tbody>`, devolvería ausente (`None` en Python / `null` en JSON / `""` en CSV).

### 2.2 `title`
- **Selector CSS:** `div.product_main h1`
- **XPath equivalente:** `.//div[contains(concat(' ', normalize-space(@class), ' '), ' product_main ')]//h1`
- **Supuestos:**
  1. Existe un único `<h1>` descendiente dentro del contenedor `div.product_main` con el título completo sin truncar (se usa `//h1` para coincidir con el combinador descendiente CSS incluso si aparece un envoltorio intermedio como `<header>`).
  2. En la ficha individual, el elemento activo del *breadcrumb* (`ul.breadcrumb li.active`) también repite el título, por lo que `div.product_main h1` es la fuente primaria.
- **Ejemplo de fallo probable:** si `div.product_main` pasa a llamarse `section.book-header` o el título pasa a `<h2>`, el selector no encontrará coincidencias; si hubiera un subtítulo en otro `<h1>` dentro de `product_main`, tomar solo el primero truncaría parte del título.

### 2.3 `category`
- **Selector CSS:** `ul.breadcrumb li a` (tercera coincidencia, índice `2` en Python: `[Home, Books, <Categoría>]`)
- **XPath equivalente:** `(.//ul[contains(concat(' ', normalize-space(@class), ' '), ' breadcrumb ')]//li//a)[3]`
- **Supuestos:**
  1. El rastro de navegación siempre tiene la jerarquía fija `Home` (1.er enlace) → `Books` (2.º enlace) → `<Categoría específica>` (3.er enlace) → `<Título>` (`li.active`, sin `<a>`).
  2. Las categorías pueden contener múltiples palabras (ej. `Historical Fiction`, `Food and Drink`) o valores literales del sitio como `Default`.
  3. Usar `//li//a` con posición global `[3]` replica exactamente `ul.breadcrumb li a` incluso si se inserta un `<li>` intermedio sin enlace (p. ej., separador `<li>/</li>`) o un `<span>` envolviendo al `<a>` (a diferencia de `/li[3]/a`, que fallaría en ambos casos).
- **Ejemplo de fallo probable:** si el sitio introduce subcategorías de segundo nivel (`Home > Books > Fiction > Historical Fiction`), la posición 3 (`índice 2`) capturaría la categoría padre (`Fiction`) en lugar de la categoría específica (`ul.breadcrumb li a` último enlace sería más resiliente ante profundidad variable, siempre que no se elimine el *breadcrumb*).

### 2.4 `description`
- **Selector CSS estricto (hermano adyacente):** `#product_description + p`
- **XPath equivalente estricto (`+ p`):** `.//*[@id='product_description']/following-sibling::*[1][self::p]`
- **Alternativa resiliente a hermanos intermedios (opcional a acordar con `Boris-epn`):** CSS `#product_description ~ p` (primera coincidencia) ↔ XPath `.//*[@id='product_description']/following-sibling::p[1]`.
- **Supuestos:**
  1. En las fichas observadas, la descripción aparece inmediatamente como el hermano `<p>` adyacente tras `<div id="product_description" class="sub-header"><h2>Product Description</h2></div>`.
  2. Si un libro carece de descripción, el nodo `#product_description` está ausente (el resultado debe ser `None` en Python / `null` en JSON / `""` en CSV, nunca un texto inventado).
  3. El texto de la descripción debe tomarse literalmente tal como aparece en la página (algunas fichas en el sitio original contienen frases repetidas al inicio heredadas de los datos de origen; no deben resumirse ni alterarse sustantivamente).
- **Ejemplo de fallo probable:**
  - *Elemento hermano intermedio* (p. ej. `<div class="notice">...</div>` o `<hr>` entre `#product_description` y `<p>`): tanto `#product_description + p` como `following-sibling::*[1][self::p]` **dejan de coincidir** (en contraste, `#product_description ~ p` y `following-sibling::p[1]` sí lo saltan y encuentran el primer `<p>`).
  - *Envoltorio padre nuevo* (p. ej. `<div class="description-body"><p>...</p></div>` tras `#product_description`): tanto `+ p` como `~ p` y sus equivalentes XPath dejarán de coincidir porque `<p>` ya no es hermano directo de `#product_description`.

### 2.5 `price` (precio con impuestos) y `currency`
- **Selector CSS primario (tabla):** `table.table.table-striped tr` (fila con `th` exacto `"Price (incl. tax)"` → `td`)
- **XPath equivalente primario:** `.//table[contains(concat(' ', normalize-space(@class), ' '), ' table ') and contains(concat(' ', normalize-space(@class), ' '), ' table-striped ')]//tr[normalize-space(th)='Price (incl. tax)']/td`
- **Selector CSS secundario (cabecera ficha):** `div.product_main p.price_color`
- **XPath equivalente secundario:** `.//div[contains(concat(' ', normalize-space(@class), ' '), ' product_main ')]//p[contains(concat(' ', normalize-space(@class), ' '), ' price_color ')]`
- **Supuestos:**
  1. Conforme a la Sección 8 de `05_web_scrapping.ipynb`, `price` corresponde al **precio con impuestos** (`Price (incl. tax)`). En las 7 fichas inspeccionadas `Tax` es `£0.00`, por lo que `Price (excl. tax)`, `Price (incl. tax)` y `div.product_main p.price_color` coinciden numéricamente, pero la regla prioriza `Price (incl. tax)` por contrato explícito.
  2. Los bytes HTTP están en UTF-8 y el carácter monetario es `£` (`U+00A3`), que se mapea a `currency = "GBP"`.
- **Ejemplo de fallo probable:** si se decodifica la respuesta HTTP con `ISO-8859-1` (valor por defecto de `requests` ante `Content-Type: text/html` sin `charset`), `£` se corrompe en `Â£`; además, si cambia la moneda a `$` o `€` o el formato decimal usa coma europea (`26,08`), un parser rígido que asuma `£` + punto fallará o asignará mal `currency`.

### 2.6 `rating`
- **Selector CSS:** `div.product_main p.star-rating` (atributo `@class`)
- **XPath equivalente:** `.//div[contains(concat(' ', normalize-space(@class), ' '), ' product_main ')]//p[contains(concat(' ', normalize-space(@class), ' '), ' star-rating ')]/@class`
- **Supuestos:**
  1. La valoración se codifica exclusivamente en la segunda clase CSS de `<p class="star-rating <Word>">`, donde `<Word>` pertenece al conjunto `{"One", "Two", "Three", "Four", "Five"}` (las etiquetas `<i>` internas no distinguen estrellas activas/inactivas en el HTML, solo visualmente por CSS).
- **Ejemplo de fallo probable:** si las clases pasan a representarse como `data-rating="4"` o `star-rating-4` en lugar de palabras en inglés (`One`..`Five`), la búsqueda en el diccionario de clases devolverá valor ausente (`None` en Python / `null` en JSON / `""` en CSV).

### 2.7 `available_stock`
- **Selector CSS primario (tabla):** `table.table.table-striped tr` (fila con `th` exacto `"Availability"` → `td`)
- **XPath equivalente primario:** `.//table[contains(concat(' ', normalize-space(@class), ' '), ' table ') and contains(concat(' ', normalize-space(@class), ' '), ' table-striped ')]//tr[normalize-space(th)='Availability']/td`
- **Selector CSS secundario:** `div.product_main p.instock.availability`
- **XPath equivalente secundario:** `.//div[contains(concat(' ', normalize-space(@class), ' '), ' product_main ')]//p[contains(concat(' ', normalize-space(@class), ' '), ' instock ') and contains(concat(' ', normalize-space(@class), ' '), ' availability ')]`
- **Supuestos:**
  1. El texto sigue el patrón `"In stock (N available)"` (ej. `"In stock (1 available)"`, `"In stock (20 available)"`), de donde se extrae el entero `N >= 0`.
  2. Debe distinguirse `0` (ej. `"Out of stock"` o `"(0 available)"`) de desconocido (`None` en Python / `null` en JSON / `""` en CSV cuando no consta cifra ni estado interpretable).
- **Ejemplo de fallo probable:** si el sitio cambia el texto a `"Available"` sin paréntesis numéricos (como ocurre en las tarjetas del catálogo `"In stock"`), el patrón `\((\d+)\s+available\)` no encontrará cantidad y deberá devolver valor ausente (`None` en Python / `null` en JSON / `""` en CSV) en lugar de inventar `1` o `0`.

### 2.8 `number_of_reviews`
- **Selector CSS:** `table.table.table-striped tr` (fila con `th` exacto `"Number of reviews"` → `td`)
- **XPath equivalente:** `.//table[contains(concat(' ', normalize-space(@class), ' '), ' table ') and contains(concat(' ', normalize-space(@class), ' '), ' table-striped ')]//tr[normalize-space(th)='Number of reviews']/td`
- **Supuestos:**
  1. La fila `Number of reviews` contiene un entero no negativo (`"0"`, `"1"`, etc.).
- **Ejemplo de fallo probable:** si la tabla omite la fila cuando hay cero reseñas o cambia el texto a `"Reviews (0)"`, el empate exacto `th == "Number of reviews"` fallará y el parser debe registrar valor ausente (`None` en Python / `null` en JSON / `""` en CSV; no asumir `0` sin evidencia si la fila falta).

### 2.9 `image_url`
- **Selector CSS:** `#product_gallery img` (atributo `@src`, resuelto con `urllib.parse.urljoin(source_url, src)`)
- **XPath equivalente:** `.//*[@id='product_gallery']//img/@src`
- **Supuestos:**
  1. La portada principal de la ficha está dentro de un elemento con `id="product_gallery"` (actualmente `<div>`, pero se usa `//*[@id=...]` en XPath para igualar `#product_gallery` en CSS independientemente de la etiqueta) con ruta relativa `../../media/cache/...jpg` que resuelve contra `source_url` hacia `https://books.toscrape.com/media/cache/...jpg`.
  2. **No** se reutiliza la URL de miniatura del catálogo (`article.product_pod div.image_container img`), ya que en la inspección real se comprobó que apunta a un archivo de caché distinto (ej. Book 6: `9f/59/9f59...jpg` en catálogo vs. `9f/58/9f58...jpg` en ficha).
- **Ejemplo de fallo probable:** si `#product_gallery` incorpora múltiples imágenes en el carrusel o cambia el atributo a carga diferida `data-src`, tomar `src` sin verificar devolvería un *placeholder* o una imagen secundaria.

---

## 3. Reglas de normalización propuestas (pendientes de validación con `Boris-epn`)

> **Propuesta de contrato M3/M4/M5:** las siguientes reglas deben congelarse conjuntamente con `Boris-epn` antes de implementar M3 y antes de anotar el *Gold Standard* (Sec. 9), para que M3, M4 y `gold_extraction.csv` compartan exactamente la misma normalización.

1. **Decodificación UTF-8 explícita:** leer bytes crudos (`resp.content` / archivos en `data/raw/books/`) y decodificar estrictamente en `UTF-8` (nunca confiar en `requests.Response.text` cuando falte `charset` en `Content-Type`).
2. **Normalización de espacios en blanco (`title`, `category`, `description`):** colapsar secuencias de espacios, tabuladores y saltos de línea mediante `" ".join(text.split())` después de eliminar etiquetas HTML (sin HTML residual). En `description`, conservar intacta la puntuación, comillas tipográficas, guiones largos (`—`) y contenido textual completo (sin resumir ni editar repeticiones del sitio origen).
3. **Representación de valores nulos por formato:** distinguir explícitamente entre el valor ausente en cada capa y el número real `0` (en `available_stock` y `number_of_reviews`):
   | Capa / Formato | Representación de valor ausente | Valor numérico cero |
   |---|---|---|
   | **Python** (en memoria) | `None` | `0` |
   | **JSON / JSONL** (serialización) | `null` | `0` |
   | **CSV** (UTF-8) | cadena vacía `""` | `"0"` |
4. **Identificador `book_id` (UPC):** conservar siempre como cadena (`str`) con `strip()`, evitando cualquier conversión numérica que elimine ceros iniciales o falle en UPCs hexadecimales.
5. **Precio y moneda (`price`, `currency`):**
   - Extraer `Price (incl. tax)` (respaldo `div.product_main p.price_color` si coincide).
   - Mapear `£` → `"GBP"` (y validar explícitamente otros símbolos ISO 4217 si aparecieran, devolviendo ausente —`None` en Python / `null` en JSON / `""` en CSV— si no hay símbolo reconocible).
   - Normalizar `price` como decimal no negativo con punto decimal y dos decimales (`"26.08"`, `Decimal` / `float >= 0`).
6. **Valoración (`rating`):** mapear la clase de estrella mediante `{"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}` → entero `1..5`; si falta o no pertenece al mapa, `None` en Python / `null` en JSON / `""` en CSV.
7. **Stock disponible (`available_stock`):** aplicar regex `r"\((\d+)\s+available\)"` (insensible a mayúsculas) sobre el campo de disponibilidad de la ficha → `int(match.group(1))`; si indica explícitamente sin existencias (`out of stock` sin cifra), consensuar si se mapea a `0` o ausente (`None` / `null` / `""`), y si solo dice `"In stock"` sin número devolver ausente (`None` en Python / `null` en JSON / `""` en CSV).
8. **Reseñas (`number_of_reviews`):** validar dígitos enteros `>= 0` (`int`); si no es numérico entero no negativo, devolver ausente (`None` en Python / `null` en JSON / `""` en CSV).
9. **URL de portada (`image_url`):** resolver `urllib.parse.urljoin(source_url, raw_src.strip())` para obtener URL `https://` absoluta sin parámetros de seguimiento y **sin descargar la imagen**.

---

## 4. Ejemplos reales extraídos de 7 fichas de distintas categorías

Los siguientes 7 libros fueron descubiertos siguiendo enlaces reales del sitio e inspeccionados tanto por HTTP crudo (sin JS) como por DOM de navegador Edge (`HTTP == DOM: True` en los 7 casos).

### 4.1 Tabla resumen de valores normalizados (10 atributos extraídos + `source_url`)

| # | `category` | `book_id` (UPC) | `title` | `price` | `currency` | `rating` | `available_stock` | `number_of_reviews` | `image_url` | `source_url` |
|---:|---|---|---|---:|:---:|---:|---:|---:|---|---|
| 1 | `Travel` | `228ba5e7577e1d49` | `1,000 Places to See Before You Die` | `26.08` | `GBP` | `5` | `1` | `0` | `https://books.toscrape.com/media/cache/9e/10/9e106f81f65b293e488718a4f54a6a3f.jpg` | `https://books.toscrape.com/catalogue/1000-places-to-see-before-you-die_1/index.html` |
| 2 | `Mystery` | `e00eb4fd7b871a48` | `Sharp Objects` | `47.82` | `GBP` | `4` | `20` | `0` | `https://books.toscrape.com/media/cache/c0/59/c05972805aa7201171b8fc71a5b00292.jpg` | `https://books.toscrape.com/catalogue/sharp-objects_997/index.html` |
| 3 | `Historical Fiction` | `9beb96a2300109d7` | `Forever and Forever: The Courtship of Henry Longfellow and Fanny Appleton` | `29.69` | `GBP` | `3` | `16` | `0` | `https://books.toscrape.com/media/cache/f9/9e/f99e760b894d10c6e5ed578618918367.jpg` | `https://books.toscrape.com/catalogue/forever-and-forever-the-courtship-of-henry-longfellow-and-fanny-appleton_894/index.html` |
| 4 | `Science` | `6036239d2ab349b7` | `Peak: Secrets from the New Science of Expertise` | `16.28` | `GBP` | `2` | `5` | `0` | `https://books.toscrape.com/media/cache/7c/04/7c04c7a92b5ba83361eba81fa364a2ca.jpg` | `https://books.toscrape.com/catalogue/peak-secrets-from-the-new-science-of-expertise_389/index.html` |
| 5 | `Poetry` | `1dfe412b8ac00530` | `The Black Maria` | `52.15` | `GBP` | `1` | `19` | `0` | `https://books.toscrape.com/media/cache/d1/7a/d17a3e313e52e1be5651719e4fba1d16.jpg` | `https://books.toscrape.com/catalogue/the-black-maria_991/index.html` |
| 6 | `Food and Drink` | `5674a18a29a43ced` | `Foolproof Preserving: A Guide to Small Batch Jams, Jellies, Pickles, Condiments, and More: A Foolproof Guide to Making Small Batch Jams, Jellies, Pickles, Condiments, and More` | `30.52` | `GBP` | `3` | `19` | `0` | `https://books.toscrape.com/media/cache/9f/58/9f58d3ff6d58589eaf325b1a33c303a0.jpg` | `https://books.toscrape.com/catalogue/foolproof-preserving-a-guide-to-small-batch-jams-jellies-pickles-condiments-and-more-a-foolproof-guide-to-making-small-batch-jams-jellies-pickles-condiments-and-more_978/index.html` |
| 7 | `Default` | `e72a5dfc7e9267b2` | `The Coming Woman: A Novel Based on the Life of the Infamous Feminist, Victoria Woodhull` | `17.93` | `GBP` | `3` | `19` | `0` | `https://books.toscrape.com/media/cache/97/36/9736132a43b8e6e3989932218ef309ed.jpg` | `https://books.toscrape.com/catalogue/the-coming-woman-a-novel-based-on-the-life-of-the-infamous-feminist-victoria-woodhull_993/index.html` |

### 4.2 Valores crudos observados y texto literal de `description`

1. **`228ba5e7577e1d49` — `1,000 Places to See Before You Die` (`Travel`):**
   - *Crudos:* `Price (incl. tax)="£26.08"`, `Tax="£0.00"`, `Availability="In stock (1 available)"`, `star-rating Five`, `img src="../../media/cache/9e/10/9e106f81f65b293e488718a4f54a6a3f.jpg"`.
   - *`description` literal:* `Around the World, continent by continent, here is the best the world has to offer: 1,000 places guaranteed to give travelers the shivers. Sacred ruins, grand hotels, wildlife preserves, hilltop villages, snack shacks, castles, festivals, reefs, restaurants, cathedrals, hidden islands, opera houses, museums, and more. Each entry tells exactly why it's essential to visit. Th Around the World, continent by continent, here is the best the world has to offer: 1,000 places guaranteed to give travelers the shivers. Sacred ruins, grand hotels, wildlife preserves, hilltop villages, snack shacks, castles, festivals, reefs, restaurants, cathedrals, hidden islands, opera houses, museums, and more. Each entry tells exactly why it's essential to visit. Then come the nuts and bolts: addresses, websites, phone and fax numbers, best times to visit. Stop dreaming and get going.This hefty volume reminds vacationers that hot tourist spots are small percentage of what's worth seeing out there. A quick sampling: Venice's Cipriani Hotel; California's Monterey Peninsula; the Lewis and Clark Trail in Oregon; the Great Wall of China; Robert Louis Stevenson's home in Western Samoa; and the Alhambra in Andalusia, Spain. Veteran travel guide writer Schultz divides the book geographically, presenting a little less than a page on each location. Each entry lists exactly where to find the spot (e.g. Moorea is located "12 miles/19 km northwest of Tahiti; 10 minutes by air, 1 hour by boat") and when to go (e.g., if you want to check out The Complete Fly Fisher hotel in Montana, "May and Sept.-Oct. offer productive angling in a solitary setting"). This is an excellent resource for the intrepid traveler.Copyright 2003 Reed Business Information, Inc. ...more`

2. **`e00eb4fd7b871a48` — `Sharp Objects` (`Mystery`):**
   - *Crudos:* `Price (incl. tax)="£47.82"`, `Tax="£0.00"`, `Availability="In stock (20 available)"`, `star-rating Four`, `img src="../../media/cache/c0/59/c05972805aa7201171b8fc71a5b00292.jpg"`.
   - *`description` literal:* `WICKED above her hipbone, GIRL across her heart Words are like a road map to reporter Camille Preaker’s troubled past. Fresh from a brief stay at a psych hospital, Camille’s first assignment from the second-rate daily paper where she works brings her reluctantly back to her hometown to cover the murders of two preteen girls. NASTY on her kneecap, BABYDOLL on her leg Since WICKED above her hipbone, GIRL across her heart Words are like a road map to reporter Camille Preaker’s troubled past. Fresh from a brief stay at a psych hospital, Camille’s first assignment from the second-rate daily paper where she works brings her reluctantly back to her hometown to cover the murders of two preteen girls. NASTY on her kneecap, BABYDOLL on her leg Since she left town eight years ago, Camille has hardly spoken to her neurotic, hypochondriac mother or to the half-sister she barely knows: a beautiful thirteen-year-old with an eerie grip on the town. Now, installed again in her family’s Victorian mansion, Camille is haunted by the childhood tragedy she has spent her whole life trying to cut from her memory. HARMFUL on her wrist, WHORE on her ankle As Camille works to uncover the truth about these violent crimes, she finds herself identifying with the young victims—a bit too strongly. Clues keep leading to dead ends, forcing Camille to unravel the psychological puzzle of her own past to get at the story. Dogged by her own demons, Camille will have to confront what happened to her years before if she wants to survive this homecoming.With its taut, crafted writing, Sharp Objects is addictive, haunting, and unforgettable. ...more`

3. **`9beb96a2300109d7` — `Forever and Forever: The Courtship of Henry Longfellow and Fanny Appleton` (`Historical Fiction`):**
   - *Crudos:* `Price (incl. tax)="£29.69"`, `Tax="£0.00"`, `Availability="In stock (16 available)"`, `star-rating Three`, `img src="../../media/cache/f9/9e/f99e760b894d10c6e5ed578618918367.jpg"`.
   - *`description` literal:* `A Proper Historical Romance seriesThe first book in a new series which will focus on the lives of real historical figures who have intriguing stories of courtship that are recreated in fictionalized accounts based on real biographical and social history research."A well-researched, emotionally charged tale. A love story...fit for the ages." -Publishers Weekly.It's 1836, an A Proper Historical Romance seriesThe first book in a new series which will focus on the lives of real historical figures who have intriguing stories of courtship that are recreated in fictionalized accounts based on real biographical and social history research."A well-researched, emotionally charged tale. A love story...fit for the ages." -Publishers Weekly.It's 1836, and nineteen-year-old Fanny Appleton, a privileged daughter of a wealthy, upper-class Boston industrialist, is touring Europe with her family. Like many girls of her day, she enjoys the fine clothes, food, and company of the elite social circles. But unlike her peers, Fanny is also drawn to education, literature, and more intellectual pursuits.Published author and poet Henry Wadsworth Longfellow is also touring Europe, but under much different circumstances. Widowed while on tour, he has stayed in order to gather credentials that he hopes will secure his professorship at Harvard College. When Henry meets Fanny, he sees in her a kindred spirit, a lover of language and literature and high ideals. He is in love. Fanny, however, is uncertain. He is ten years older than she is, and from a much lower social class. How could such a relationship ever thrive?Could a book of Henry’s poetry, personally delivered, persuade Fanny to believe in a love that lasts forever and forever? ...more`

4. **`6036239d2ab349b7` — `Peak: Secrets from the New Science of Expertise` (`Science`):**
   - *Crudos:* `Price (incl. tax)="£16.28"`, `Tax="£0.00"`, `Availability="In stock (5 available)"`, `star-rating Two`, `img src="../../media/cache/7c/04/7c04c7a92b5ba83361eba81fa364a2ca.jpg"`.
   - *`description` literal:* `A survey of the psychology of expertise, providing techniques for developing mastery of any skill, drawn from the authors' extensive, pathfinding research`

5. **`1dfe412b8ac00530` — `The Black Maria` (`Poetry`):**
   - *Crudos:* `Price (incl. tax)="£52.15"`, `Tax="£0.00"`, `Availability="In stock (19 available)"`, `star-rating One`, `img src="../../media/cache/d1/7a/d17a3e313e52e1be5651719e4fba1d16.jpg"`.
   - *`description` literal:* `Praise for Aracelis Girmay:"[Girmay's] every loss—she calls them estrangements—is a yearning for connection across time and place; her every fragment is a bulwark against ruin." — O, The Oprah Magazine "In Aracelis Girmay we have a poet who collects, polishes, and shares stories with such brilliant invention, tenderness, and intellectual liveliness that it is understandabl Praise for Aracelis Girmay:"[Girmay's] every loss—she calls them estrangements—is a yearning for connection across time and place; her every fragment is a bulwark against ruin." — O, The Oprah Magazine "In Aracelis Girmay we have a poet who collects, polishes, and shares stories with such brilliant invention, tenderness, and intellectual liveliness that it is understandable that we think of her as the blessed curator of our collective histories. There is in her art the vulnerability of one who lives inside of the stories that she gathers in this remarkable collection. Her poems set off alarms even as they transform the world she inhabits, showing us, in the process, exactly what she asks of Romare Bearden’s art: ‘…how not to // assign all blackness near the sea / a captivity.’ This is one of the many sweet contradictions in the black maria, which ‘is a black flag / wounding the pastoral.’ I am deeply thankful that we have a poet of her unique and singular talent writing today." —Kwame DawesTaking its name from the moon's dark plains, misidentified as seas by early astronomers, the black maria investigates African diasporic histories, the consequences of racism within American culture, and the question of human identity. Central to this project is a desire to recognize the lives of Eritrean refugees who have been made invisible by years of immigration crisis, refugee status, exile, and resulting statelessness. The recipient of a 2015 Whiting Award for Poetry, Girmay's newest collection elegizes and celebrates life, while wrestling with the humanistic notion of seeing beyond: seeing violence, seeing grace, and seeing each other better."to the sea"great storage house, historyon which we rode, we touchedthe brief pulse of your flutteringpages, spelled with salt & life,your rage, your indifferenceyour gentleness washing our feet,all of you going onwhether or not we live,to you we bring our carnationsyellow & pink, how they floatlike bright sentences atopyour memory's dark hairAracelis Girmay is the author of three poetry collections, the black maria; Kingdom Animalia, which won the Isabella Gardner Award and was a finalist for the NBCC Award; and Teeth. The recipient of a 2015 Whiting Award, she has received grants and fellowships from the Jerome, Cave Canem, and Watson foundations, as well as Civitella Ranieri and the NEA. She currently teaches at Hampshire College's School for Interdisciplinary Arts and in Drew University's low residency MFA program. Originally from Santa Ana, California, she splits her time between New York and Amherst, Massachusetts. ...more`

6. **`5674a18a29a43ced` — `Foolproof Preserving: A Guide to Small Batch Jams, Jellies, Pickles, Condiments, and More: A Foolproof Guide to Making Small Batch Jams, Jellies, Pickles, Condiments, and More` (`Food and Drink`):**
   - *Crudos:* `Price (incl. tax)="£30.52"`, `Tax="£0.00"`, `Availability="In stock (19 available)"`, `star-rating Three`, `img src="../../media/cache/9f/58/9f58d3ff6d58589eaf325b1a33c303a0.jpg"`. *(En catálogo: `h3 a` mostraba `"Foolproof Preserving: A Guide ..."` y miniatura `../../../../media/cache/9f/59/9f59f01fa916a7bb8f0b28a4012179a4.jpg`.)*
   - *`description` literal:* `Canning perfected the America’s Test Kitchen way. The art of preserving produce by canning and preserving has come full circle from grandmother's kitchen to a whole new generation now eager to learn it. This detailed guide to home preserving is perfect for novice canners and experts alike and offers more than 100 foolproof recipes across a wide range of categories, from sw Canning perfected the America’s Test Kitchen way. The art of preserving produce by canning and preserving has come full circle from grandmother's kitchen to a whole new generation now eager to learn it. This detailed guide to home preserving is perfect for novice canners and experts alike and offers more than 100 foolproof recipes across a wide range of categories, from sweet jams and jellies to savory jams, vegetables, condiments, pickles, whole fruits, and more. Let the experts at America's Test Kitchen show you how to do it right with detailed tutorials, troubleshooting tips, equipment information, and insight into the science behind canning. ...more`

7. **`e72a5dfc7e9267b2` — `The Coming Woman: A Novel Based on the Life of the Infamous Feminist, Victoria Woodhull` (`Default`):**
   - *Crudos:* `Price (incl. tax)="£17.93"`, `Tax="£0.00"`, `Availability="In stock (19 available)"`, `star-rating Three`, `img src="../../media/cache/97/36/9736132a43b8e6e3989932218ef309ed.jpg"`.
   - *`description` literal:* `"If you have a heart, if you have a soul, Karen Hicks' The Coming Woman will make you fall in love with Victoria Woodhull."-Kinky Friedman, author and Governor of the Heart of Texas "What kind of confidence would it take for a woman to buck the old boy's club of politics in 1872? More than 140 years pre-Hillary, there was Victoria Woodhull. This book takes you back with a "If you have a heart, if you have a soul, Karen Hicks' The Coming Woman will make you fall in love with Victoria Woodhull."-Kinky Friedman, author and Governor of the Heart of Texas "What kind of confidence would it take for a woman to buck the old boy's club of politics in 1872? More than 140 years pre-Hillary, there was Victoria Woodhull. This book takes you back with a breathtaking, present-tense bird's eye view into a time when women's liberation was primarily confined to one woman's very capable, independent mind. I couldn't put it down."---Ruth Buzzi, Golden Globe Award winner and Television Hall of Fame inductee"Sadly, too many Americans have never heard of Victoria Woodhull, let alone learned of her story: her revolutionary campaign for the presidency at a time when women weren't even allowed to vote, her support for worker's rights, or her feminist commitment to equality, a century before the official battle over the Equal Rights Amendment. But in The Coming Woman, Karen Hicks brings Woodhull's efforts to life, and reminds us that some of our nation's greatest figures aren't always featured in the history books. It is a riveting account of an amazing woman and her struggle for justice and human dignity, told in an engaging and eminently readable style."-Tim Wise, author, "White Like Me: Reflections on Race from a Privileged Son""The Coming Woman" is a novel based on the life of feminist Victoria Woodhull, the first woman to run for U.S. President, 50 years before women could even vote!Running for President wasn't Victoria's only first as a woman. She was also the first to own a successful Wall Street firm, the first to publish a successful national newspaper, and the first to head the two-million-member Spiritualist Association. She was the first woman to enter the Senate Judiciary Committee chambers to petition for woman's suffrage, her argument changing the entire focus of the suffragist movement by pointing out that the 14th and 15th Amendments already gave women the vote.In her campaign for the Presidency, Victoria Woodhull boldly addressed many of the issues we still face today: equal pay for equal work; freedom in love; corporate greed and political corruption fueled by powerful lobbyists; and the increasing disparity between the rich and the poor, to name only a few. Her outspoken and common-sense ideas may shed a new perspective on the parallel conundrums of today's world.This bold, beautiful, and sexually progressive woman dared to take on society and religion. To make an example of the hypocrisy in what Mark Twain dubbed The Gilded Age, she exposed the extramarital affairs of the most popular religious figure of the day (Henry Ward Beecher). This led to her persecution and imprisonment and the longest, most infamous trial of the 19th century. But it did not stop her fight for equality.Victoria's epic story, set in the late 1800s, comes to life in a modern, fictional style, while staying true to the actual words and views of the many well-known characters. ...more`
