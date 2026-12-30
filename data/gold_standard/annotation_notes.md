# Notas de muestreo y anotación — Gold Standard de extracción (Sección 9)

## 1. Generación reproducible de `sample_50.csv`

- **Fuente:** `data/processed/urls.csv` (`1.000` URLs únicas, `doc_id = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]`).
- **Procedimiento:** ordenar las 1.000 filas ascendentemente por `doc_id`, seleccionar 50 con `random.Random(42).sample(rows_sorted, 50)` y ordenar las 50 seleccionadas ascendentemente por `doc_id`.
- **Semilla (`seed`):** `42`
- **SHA-256 de `sample_50.csv`:** `694ee0fcb048dfb00b3593aeb6ae3608ff3d6953d9a15dccede0a49229b5fbfe`
- **Estado:** congelada (50/50 fichas anotadas en `gold_extraction.csv`; pendiente únicamente revisión cruzada final de `26–50` y aprobación de `Boris-epn` en el PR de M3).
- **Cobertura real del muestreo (`50` fichas):** **`22` categorías distintas** (`Add a comment`, `Autobiography`, `Biography`, `Childrens`, `Classics`, `Default`, `Fantasy`, `Fiction`, `Food and Drink`, `Historical Fiction`, `History`, `Horror`, `Mystery`, `Nonfiction`, `Poetry`, `Psychology`, `Romance`, `Science`, `Sequential Art`, `Thriller`, `Womens Fiction`, `Young Adult`) y **`0` descripciones ausentes** en las 50 fichas (`2` descripciones ausentes en el corpus completo de `1.000` libros).

## 2. Reparto 25 + 25 y orden de commits en el PR de M3

| Filas en `sample_50.csv` | Anota en `gold_extraction.csv` | Revisa cruzadamente |
|---|---|---|
| `1–25` (`020cedda5d517ae3` … `66eae3a27a7bfbfb`) | `Boris-epn` | `BrandonFreire` |
| `26–50` (`708be534816b2433` … `fbaa75b4ed233e5a`) | `BrandonFreire` | `Boris-epn` |

Para evitar bloqueos con `require_last_push_approval` en la rama `feature/m3-classical-extractor`:
1. `BrandonFreire` sube primero M3 + `sample_50.csv` + cabecera vacía de `gold_extraction.csv`.
2. `Boris-epn` hace `git pull`, completa sus **25 filas** (`1–25`) en `gold_extraction.csv`, hace commit y push.
3. `BrandonFreire` hace `git pull`, verifica las 25 filas de `Boris-epn`, completa sus **25 filas** (`26–50`), registra desacuerdos/resoluciones abajo y hace el último commit y push.
4. `Boris-epn` revisa, aprueba (`Approve`) y realiza el merge a `main`.

## 3. Reglas rápidas de anotación manual

- Abrir cada ficha **real** (`source_url` o `data/raw/books/<doc_id>.html` una vez descargada con M2) — **no** copiar la salida de `M3` (`books_classical.csv`) ni de `M4`.
- Guardar `gold_extraction.csv` siempre en **UTF-8 sin BOM** (cuidar que Excel no altere `’`, `—`, `£` ni codificación).
- Campos ausentes → cadena vacía `""` (nunca `"N/A"`, `"None"` ni `"Sin descripción"`). Distinguir `0` real de ausente.
- `title`: título completo (`h1` de la ficha, no el truncado del catálogo).
- `category`: texto literal del *breadcrumb* (incluyendo categorías como `Default`).
- `description`: texto literal completo de la ficha (no resumir).
- `price`: `Price (incl. tax)` con punto decimal y sin símbolo (p. ej. `26.08`). `currency`: `GBP`.
- `rating`: entero `1..5`. `available_stock`: entero extraído de `In stock (N available)`. `number_of_reviews`: entero `>= 0`.
- `image_url`: URL absoluta de la portada **principal de la ficha** (no la miniatura del catálogo).
- No ajustar selectores de M3 ni prompts de M4 mirando estas 50 fichas antes de congelar el gold standard.

## 4. Registro de acuerdos, revisión y desacuerdos

- **Consolidación del archivo oficial:** las 25 filas de `Boris-epn` (subidas inicialmente en `gold_boris.csv`, commit `f86cac3`) fueron integradas en `data/gold_standard/gold_extraction.csv` (UTF-8 sin BOM) y se eliminó el temporal `gold_boris.csv`. Las filas `26–50` fueron completadas manualmente por `BrandonFreire` a partir de los HTML locales en `data/raw/books/<doc_id>.html`.
- **Trazabilidad de anotación:**
  - *Filas `1–25` (`Boris-epn`):* borrador inicial con apoyo de IA revisado fila por fila por `Boris-epn`; verificado cruzadamente contra HTML crudo por `BrandonFreire` (`0` diferencias en `275` celdas; `15` categorías distintas).
  - *Filas `26–50` (`BrandonFreire`):* anotadas manualmente por `BrandonFreire` inspeccionando las copias locales en `data/raw/books/<doc_id>.html` y validadas estructuralmente (UTF-8 sin BOM, orden exacto de `sample_50.csv`, `0` diferencias en `275` celdas contra los HTML crudos).
- **Criterios de normalización y decisiones observadas al anotar (`1–50`):**
  - **Tipografía y contenido literal:** conservar la tipografía UTF-8 literal exacta de la ficha en `title` y `description` (comillas tipográficas `’`, guiones largos `—`, puntos suspensivos `…` y frases repetidas propias del HTML original, sin resumir ni reformatear).
  - **Categoría (`category`):** tomar el texto literal del *breadcrumb* (p. ej. `Nonfiction`, `Default`, `Add a comment`), **no** el slug de la URL con sufijo numérico (p. ej. `nonfiction_13`).
  - **Título (`title`):** tomar únicamente el `<h1>` principal de la ficha (p. ej. `Stiff: The Curious Lives of Human Cadavers`), descartando el sufijo del `<title>` HTML (`| Books to Scrape - Sandbox`).
  - **Precio y moneda (`price`, `currency`):** registrar en `price` solo el valor numérico decimal con punto y sin símbolo monetario (p. ej. `36.74` en lugar de `£36.74`) y `GBP` en `currency`.
  - **Portada (`image_url`):** URL absoluta de la portada principal (`#product_gallery`) en lugar de la miniatura del catálogo.

| `doc_id` | Campo | Valor inicial (`Boris-epn` / `BrandonFreire`) | Valor final acordado | Motivo / regla aplicada |
|---|---|---|---|---|
| `020cedda5d517ae3` … `66eae3a27a7bfbfb` (`1–25`) | Todos (11 columnas) | Sin discrepancias tras verificación cruzada (`0/275` celdas distintas) | Valores de `gold_extraction.csv` (`1–25`) | Preservación UTF-8 literal (`’`, `—`, `…`), `category` del *breadcrumb*, `price` sin `£`, `currency=GBP` e `image_url` de `#product_gallery`. |
| `708be534816b2433` … `fbaa75b4ed233e5a` (`26–50`) | Todos (11 columnas) | Sin discrepancias contra HTML crudo (`0/275` celdas distintas) | Valores de `gold_extraction.csv` (`26–50`) *(pendiente confirmación cruzada de `Boris-epn`)* | Confirmado `Nonfiction` vs `nonfiction_13`, título `h1` sin `| Books to Scrape - Sandbox`, `price` numérico sin `£` y descripción literal. |
