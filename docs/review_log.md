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
| **M1. Crawler** | `BrandonFreire` | `Boris-epn` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M2. Downloader** | `Boris-epn` | `BrandonFreire` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M3. Extractor clásico** | `BrandonFreire` | `Boris-epn` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M4. Extractor LLM** | `Boris-epn` | `BrandonFreire` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
| **M5. Validación** | `BrandonFreire` | `Boris-epn` | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Por iniciar |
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
