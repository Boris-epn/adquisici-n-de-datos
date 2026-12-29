# Notas de muestreo y anotación — Gold Standard de extracción (Sección 9)

## 1. Generación reproducible de `sample_50.csv`

- **Fuente:** `data/processed/urls.csv` (`1.000` URLs únicas, `doc_id = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:16]`).
- **Procedimiento:** ordenar las 1.000 filas ascendentemente por `doc_id`, seleccionar 50 con `random.Random(42).sample(rows_sorted, 50)` y ordenar las 50 seleccionadas ascendentemente por `doc_id`.
- **Semilla (`seed`):** `42`
- **SHA-256 de `sample_50.csv`:** `694ee0fcb048dfb00b3593aeb6ae3608ff3d6953d9a15dccede0a49229b5fbfe`
- **Estado:** lista para revisión y congelación conjunta antes de ejecutar/ajustar M4 sobre estas 50 fichas.

> **Nota sobre muestreo:** la selección se realizó únicamente desde `urls.csv` (antes de contar con `data/raw/books/` en local). Una vez ambos abran o descarguen las 50 fichas, conviene confirmar y anotar aquí cuántas categorías distintas y cuántos casos con campos ausentes quedaron representados.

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

## 4. Registro de desacuerdos y resolución

| `doc_id` | Campo | Valor inicial (`Boris-epn` / `BrandonFreire`) | Valor final acordado | Motivo / regla aplicada |
|---|---|---|---|---|
| *(por completar durante la revisión cruzada)* | — | — | — | — |
