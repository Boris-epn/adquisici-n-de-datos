# Especificación de M4 — Extracción y enriquecimiento mediante LLM

## 1. Información general

| Elemento | Detalle |
|---|---|
| Issue | #4 |
| Desarrollador | Boris Garcés (`Boris-epn`) |
| Revisor previsto | Brandon Freire (`BrandonFreire`) |
| Rama observada | `feature/m4-llm-extractor` |
| Estado | Borrador basado en la versión local. Pendiente de revisión y acuerdo con el compañero. |
| Dependencias | M1 y M2 proporcionan identificadores y HTML locales. La extracción clásica M3 comparte el esquema de salida. |

Este documento distingue el comportamiento observado del programa y los requisitos pendientes de la actividad. No certifica que el módulo esté terminado.

## 2. Objetivo

Procesar las mismas 50 fichas locales seleccionadas para producir una extracción literal con evidencia por campo y un enriquecimiento semántico separado. Los resultados literales serán comparables con M3 y evaluables frente al gold standard.

## 3. Entradas y precondiciones

- `data/gold_standard/sample_50.csv`: fuente de `doc_id` y `source_url` de las 50 fichas.
- `data/raw/books/<doc_id>.html`: ficha original en UTF-8 para cada identificador.
- Configuración del proveedor mediante variables de entorno o archivo local `.env`; no registrar credenciales en Git.
- El programa asigna `doc_id`, `source_url` y `scraped_at`; no se pide al modelo que los invente.
- `gold_extraction.csv` se reserva para la evaluación. No se envía al modelo.
- La actividad requiere congelar la muestra y gold standard antes de la medición final y desarrollar o ajustar con fichas fuera de la muestra. La posible contaminación metodológica descrita en la sección 10 debe resolverse con el equipo y el profesor.

### 3.1. Modelo y configuración observados

La versión local utiliza el cliente Python `openai`, el endpoint configurado `https://generativelanguage.googleapis.com/v1beta/openai/` y la cadena de modelo `gemini-3.5-flash-lite`. Lee `OPENROUTER_API_KEY` o `LLM_API_KEY`, por lo que los nombres de variables y el proveedor efectivo deben alinearse. El endpoint y el nombre de modelo son valores de código observados, sin verificación de disponibilidad o versión.

El prompt se encuentra en `system_prompt` de `src/llm_scraper.py`. Se envía el HTML completo como mensaje de usuario. El ciclo permite hasta tres intentos por ficha y espera 3,5 segundos entre intentos. Una ejecución remota puede consumir cuota o generar cargos según el servicio y la cuenta.

## 4. Extracción literal y contrato de datos

El modelo recibe HTML local y propone un objeto JSON con `campos` y `evidencias`. Cada sección debe contener las diez claves:

| Campo | Tipo esperado | Regla |
|---|---|---|
| `book_id` | cadena o nulo | UPC como texto, conserva ceros iniciales. |
| `title` | cadena o nulo | Título completo de la ficha. |
| `category` | cadena o nulo | Categoría específica del breadcrumb. |
| `description` | cadena o nulo | Texto literal, sin resumir ni inventar. |
| `price` | número no negativo o nulo | Precio con impuestos. |
| `currency` | cadena o nulo | Código de moneda, por ejemplo GBP si la evidencia respalda £. |
| `rating` | entero 1–5 o nulo | Corresponde a la clase de valoración. |
| `available_stock` | entero no negativo o nulo | Cantidad disponible cuando conste. |
| `number_of_reviews` | entero no negativo o nulo | Cero se conserva como dato válido. |
| `image_url` | cadena o nulo | El entregable requiere URL absoluta; la implementación actual no la resuelve. |

Cada evidencia debe ser texto o nulo. Los nulos se representan como `null` en JSON, `None` en Python y campo vacío en CSV. El contrato de salida definitivo para M3/M4 debe usar estas 13 columnas y orden:

```text
doc_id,book_id,title,category,description,price,currency,rating,available_stock,number_of_reviews,image_url,source_url,scraped_at
```

## 5. Enriquecimiento semántico

La actividad solicita temática principal, temáticas secundarias, palabras clave y público objetivo probable, basados en título y descripción, con evidencias y estado. Se deben conservar por separado las inferencias y los datos literales.

**Estado actual:** el prompt solicita esos campos y también incluye `language`, `publication_date` y `publisher`, pero `validar_y_limpiar_json` conserva solamente los diez atributos literales. No se observó generación de `books_enriched.jsonl`. El tratamiento y la persistencia de inferencias siguen pendientes; la decisión de Boris es no agregar validaciones adicionales a ellas por ahora. Debe contrastarse con el requisito de la actividad de evidencias y estado para el enriquecimiento.

## 6. Validación y manejo de errores observados

La función `validar_y_limpiar_json` comprueba JSON interpretable, objetos `campos` y `evidencias`, claves requeridas, tipos de texto, números enteros para rating/stock/reseñas, número finito para precio, rangos básicos, forma de moneda y evidencia en el fragmento asociado a cada campo. También rechaza nulos cuando encuentra texto en la fuente identificada.

Estas comprobaciones emplean BeautifulSoup y coincidencia textual. Deben verificarse de forma independiente en casos ambiguos, HTML con estructura inesperada, evidencia literal y correspondencia campo–valor. La presencia de un fragmento no demuestra por sí sola que respalde el valor. La detección de la fuente y el rechazo de nulos pueden producir rechazos si el fragmento seleccionado no corresponde al dato solicitado.

Las respuestas inválidas se incluyen en `errores_log.json`, y el programa solicita al modelo una corrección en los intentos siguientes. Las excepciones también se registran. No se ha identificado configuración explícita de timeout, ni una fila final para cada ficha con fallo agotado o HTML ausente.

## 7. Salidas y requisitos pendientes

| Archivo | Estado en el código observado |
|---|---|
| `resultados_limpios.json` | Se escribe en la raíz con resultados que pasaron la validación. |
| `errores_log.json` | Se escribe en la raíz con errores por documento e intento. |
| `books_llm.csv` | Requerido por la actividad; no observado. |
| `llm_evidence.jsonl` | Requerido por la actividad; no observado. |
| `books_enriched.jsonl` | Requerido por la actividad; no observado. |
| Registro de modelo, versión, configuración, tokens, latencia y costo | Debe añadirse o completarse según disponibilidad. |

Los dos JSON actuales se abren con modo `w`, por lo que una ejecución los sobrescribe. Si se agotan los intentos o falta el HTML, no se agrega una fila al diccionario de resultados. Debe implementarse la conservación de un registro por ficha fallida.

## 8. Pruebas y criterios de aceptación

Las pruebas deben utilizar respuestas del modelo simuladas y no depender de red ni de credenciales.

- [ ] JSON inválido y esquema incompleto.
- [ ] Tipos incorrectos, booleanos, decimales no enteros y rangos inválidos.
- [ ] Evidencia ausente, inventada, parcial, fuera del contexto y no correspondiente al campo.
- [ ] Nulos con campo realmente ausente y con fuente ambigua.
- [ ] Resolución y validación de `image_url` absoluta.
- [ ] Timeout, reintentos acotados y registro de error final.
- [ ] Contenido HTML que contiene instrucciones dirigido al modelo.
- [ ] Una fila por ficha, aun cuando la extracción falle.
- [ ] CSV y JSONL con contratos acordados y evidencias trazables.
- [ ] Registro de versión, parámetros, latencia y datos de uso disponibles.
- [ ] Enriquecimiento separado con evidencias y estado según la consigna.
- [ ] Casos independientes y revisión por Brandon.

La prueba propuesta `tests/test_llm_scraper.py` aísla las funciones de validación mediante AST para evitar que la importación ejecute el lote. También ejecuta el flujo sobre archivos temporales con un cliente simulado. En una copia aislada del estado actual produjo **18 pruebas aprobadas y 6 fallos esperados (xfail)**. Estos fallos documentan requisitos pendientes, no son pruebas aprobadas. No se verificó una conexión con el proveedor ni la ejecución real completa.

Los seis fallos esperados cubren URL absoluta, límite estructural de la descripción, conservación de ficha sin HTML, conservación de ficha con reintentos agotados, archivos finales requeridos e instrucción explícita para tratar el HTML como datos. El último verifica solamente el texto del prompt, no demuestra por sí mismo que el modelo resista una instrucción maliciosa. La suite completa en la copia aislada obtuvo 214 pruebas aprobadas y seis fallos esperados.

## 9. Uso provisional

Desde la raíz del proyecto y con el entorno configurado, la ejecución actual puede iniciarse con `python -m src.llm_scraper`. También puede ejecutarse desde PyCharm con el intérprete del proyecto.

**Antes de ejecutar:** verificar la muestra y configuración, preservar una copia de los JSON anteriores y confirmar que se desea realizar llamadas al servicio. El script actual ejecuta trabajo también al importarse; no debe importarse desde pruebas que requieran aislamiento sin antes corregir esa estructura.

## 10. Integridad experimental y trazabilidad

Durante el ajuste de una propuesta anterior de validación, el asistente contrastó resultados y HTML de las 50 fichas reservadas. Esa observación debe registrarse, porque la consigna reserva fichas distintas para desarrollo y ajuste. No se modificó la muestra ni el gold standard durante dicha comprobación. Antes de presentar una evaluación final independiente, consultar con Brandon y el profesor cómo proceder. Evitar atribuir independencia a una evaluación afectada por ese ajuste.

El resultado actual de ejecución debe fecharse y registrarse una vez finalice. No atribuir al modelo una versión, costo o cobertura que no se haya medido.
