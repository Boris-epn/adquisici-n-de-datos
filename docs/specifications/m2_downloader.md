# Especificación del módulo M2 — Downloader

## 1. Información general

| Elemento | Descripción |
|---|---|
| Módulo | M2 — Adquisición y almacenamiento del HTML |
| Issue | #2 |
| Desarrollador | Boris Garcés |
| Revisor | Brandon Freire |
| Estado | Revisada por `BrandonFreire` en PR `#12` (correcciones verificadas; lista para merge) |
| Módulo anterior | M1 — Crawler |
| Módulos posteriores | M3 — Extractor clásico y M4 — Extractor LLM |

## 2. Propósito

Implementar un módulo que lea el manifiesto de URLs generado por M1, descargue las fichas individuales de los libros y conserve el HTML original de cada una en el sistema de archivos.

El módulo deberá registrar el resultado de cada descarga, permitir la reanudación del proceso y reportar la cobertura de adquisición.

La descarga y la extracción de atributos serán procesos separados. M2 almacenará el HTML para que los módulos posteriores lo procesen.

## 3. Entradas

### 3.1. Manifiesto de URLs

La entrada principal será `data/processed/urls.csv`, generado por M1 con estas columnas.

| Campo | Tipo | Descripción |
|---|---|---|
| `doc_id` | Cadena | Identificador estable de la ficha. |
| `source_url` | Cadena | URL de la ficha individual del libro. |
| `catalogue_url` | Cadena | URL de la página del catálogo donde se encontró la ficha. |
| `discovered_at` | Cadena | Fecha y hora del descubrimiento en UTC. |

Ejemplo ilustrativo:

```csv
doc_id,source_url,catalogue_url,discovered_at
abc123,https://books.toscrape.com/catalogue/libro-a/index.html,https://books.toscrape.com/,2026-12-28T18:35:00+00:00
```

El `doc_id` del ejemplo es ilustrativo. En los datos reales se conservará el identificador recibido de M1.

### 3.2. Parámetros de configuración

| Parámetro | Descripción | Valor inicial propuesto |
|---|---|---|
| Ruta del manifiesto | Ubicación de `urls.csv`. | `data/processed/urls.csv` |
| Directorio de salida | Ubicación de los HTML de fichas. | `data/raw/books/` |
| Ruta del registro | Ubicación de `crawl_log.csv`. | `data/processed/crawl_log.csv` |
| Pausa entre solicitudes | Espera mínima entre solicitudes al mismo host. | 1 segundo |
| Timeout | Tiempo máximo de espera por solicitud. | 15 segundos |
| Reintentos | Número limitado de reintentos ante errores transitorios. | 3 |
| Modo de actualización | Indica si se descargan nuevamente fichas válidas. | Desactivado |

Las rutas, el timeout y los reintentos indicados son los acordados. Se aplicará cualquier límite más restrictivo indicado por el sitio o el profesor.

## 4. Salidas

### 4.1. Archivos HTML originales

Cada ficha válida se almacenará en `data/raw/books/<doc_id>.html`. Por ejemplo, `data/raw/books/abc123.html`.

El módulo deberá conservar los bytes originales de la respuesta HTTP. La extracción de información se realizará posteriormente en M3 y M4.

### 4.2. Registro de adquisición

El módulo generará un archivo `crawl_log.csv` con los campos solicitados en la actividad.

| Campo | Descripción |
|---|---|
| `doc_id` | Identificador del documento. |
| `source_url` | URL recibida desde M1. |
| `final_url` | URL final después de las redirecciones permitidas. |
| `status` | Estado de la operación. |
| `http_status` | Código HTTP recibido, cuando esté disponible. |
| `fetched_at` | Fecha y hora de la operación en UTC. |
| `elapsed_ms` | Tiempo transcurrido de la operación en milisegundos. |
| `bytes` | Tamaño de la respuesta o del archivo, según el criterio acordado. |
| `html_path` | Ruta del archivo HTML guardado, si corresponde. |
| `sha256` | Resumen SHA-256 de los bytes almacenados. |
| `error` | Descripción del error, si ocurrió. |

Se conservará el registro de los fallos.

Se agrega una fila por ficha procesada y ejecución, con el resultado final de la operación, conservando las ejecuciones anteriores. Los estados son `downloaded`, `reused` y `failed`. El significado de cada campo se detalla en la sección 13.

### 4.3. Reporte de cobertura

Al finalizar, el módulo deberá reportar:

- Cantidad de URLs únicas recibidas.
- Cantidad de fichas válidas disponibles.
- Cantidad de descargas fallidas.
- Cantidad de archivos válidos reutilizados durante una reanudación.
- Cobertura de adquisición.

La cobertura se calculará como:

```text
cobertura = fichas válidas adquiridas / URLs únicas descubiertas
```

Se podrá expresar como porcentaje multiplicando el resultado por 100.

Las fichas reutilizadas verificadas cuentan como válidas. Si el manifiesto válido está vacío, la cobertura es no calculable y el proceso termina con código 0.

## 5. Funcionamiento esperado

1. Leer y validar el manifiesto `urls.csv`.
2. Identificar los documentos pendientes de adquisición.
3. Para cada URL pendiente:
   1. Realizar la solicitud HTTP de forma secuencial.
   2. Comprobar el código HTTP y el tipo de contenido.
   3. Guardar los bytes originales si la respuesta es válida.
   4. Calcular el SHA-256 del archivo almacenado.
   5. Registrar el resultado en `crawl_log.csv`.
4. Conservar los registros de descargas fallidas.
5. Calcular y mostrar la cobertura de adquisición.

## 6. Restricciones de acceso

- Las solicitudes serán secuenciales.
- Se respetará una pausa inicial de al menos un segundo entre solicitudes del equipo al mismo host.
- Se respetarán límites más restrictivos establecidos por el sitio o el profesor.
- Se configurará un timeout para cada solicitud.
- Los reintentos serán limitados y emplearán una espera creciente ante errores transitorios.
- Se respetará la cabecera `Retry-After` cuando corresponda.
- Si aparecen señales de limitación, se reducirá o detendrá la adquisición.
- No se intentará eludir bloqueos.
- Se coordinará la adquisición con el equipo o se reutilizará una captura común para evitar descargas simultáneas innecesarias.
- No se descargarán imágenes.

## 7. Validación de respuestas y manejo de errores

El módulo deberá comprobar el código HTTP, que el tipo de contenido corresponda a HTML, que el archivo se haya escrito correctamente y que las redirecciones cumplan el alcance acordado.

Las páginas de error y las respuestas que no sean HTML no se almacenarán como fichas válidas.

Se registrarán los errores, incluyendo al menos:

- Timeout y error de conexión.
- HTTP 404 y HTTP 429.
- Respuesta con contenido no HTML.
- Error al escribir el archivo.
- Error al leer o validar el manifiesto.

La política de reintentos, detención y registro se detalla en la sección 13.

## 8. Reanudación

Si el proceso se interrumpe, una nueva ejecución deberá evitar la descarga de archivos válidos que ya se encuentren registrados, excepto cuando se solicite una actualización explícita.

Propuesta para reconocer una ficha reutilizable:

1. Existe un registro previo de descarga exitosa.
2. El archivo HTML indicado existe.
3. El SHA-256 calculado para el archivo coincide con el registrado.

Si falta el archivo, el registro o el hash, o el hash no coincide, se vuelve a descargar la ficha y se registra el resultado.

## 9. Interfaces con otros módulos

### 9.1. Interfaz con M1

M2 leerá `urls.csv` y conservará el `doc_id` y la `source_url` que entregue M1. M2 no generará nuevos identificadores para las fichas.

### 9.2. Interfaz con M3 y M4

M2 entregará los archivos HTML originales en `data/raw/books/`. El nombre de cada archivo permitirá relacionarlo con el `doc_id` del manifiesto y del registro de adquisición.

## 10. Criterios de aceptación

- [ ] Leer el manifiesto generado por M1 y validar las columnas requeridas.
- [ ] Descargar las fichas de forma secuencial respetando la política acordada.
- [ ] Guardar los bytes originales de las respuestas HTML válidas.
- [ ] Asociar cada archivo guardado con su `doc_id`.
- [ ] No registrar páginas de error ni contenido no HTML como fichas válidas.
- [ ] Aplicar timeout, reintentos limitados y espera creciente para errores transitorios.
- [ ] Respetar `Retry-After` cuando corresponda.
- [ ] Registrar éxitos y fallos con los campos requeridos en `crawl_log.csv`.
- [ ] Permitir reanudar el proceso sin descargar nuevamente archivos válidos, salvo actualización explícita.
- [ ] Reportar la cobertura de adquisición.
- [ ] Incluir pruebas automatizadas sin solicitudes masivas a Internet.
- [ ] Documentar cómo ejecutar el módulo y sus pruebas.

## 11. Casos de prueba previstos

Las pruebas automatizadas utilizarán respuestas simuladas y archivos temporales.

| Caso | Resultado esperado |
|---|---|
| Respuesta HTML válida | Se guardan los bytes originales y se registra el éxito. |
| Timeout | Se aplican los reintentos acordados y se registra el resultado final. |
| HTTP 404 | No se guarda una ficha válida y se registra el fallo. |
| HTTP 429 simulado | Se respeta `Retry-After` cuando esté presente y se aplica la política acordada. |
| Contenido no HTML | No se guarda como ficha válida y se registra el fallo. |
| Reanudación con archivo válido | Se reutiliza el archivo sin descargarlo nuevamente. |
| Fallo de escritura | Se registra el error y no se informa una descarga válida. |
| Archivo previo con hash diferente | Se aplica la política de recuperación acordada. |
| Manifiesto vacío o inválido | Se informa el resultado o error según la política acordada. |

## 12. Revisión y evidencia

El Pull Request deberá vincular el Issue #2 e incluir resumen de cambios, instrucciones para ejecutar el módulo y las pruebas, resultados observados, limitaciones conocidas y uso de IA con evidencia de verificación.

El revisor deberá contrastar la implementación con esta especificación y aportar pruebas independientes.

Se actualizará `docs/review_log.md` con los datos de implementación, revisión y pruebas.

## 13. Decisiones funcionales acordadas

Estas decisiones fueron propuestas por `Boris-epn` y revisadas por `BrandonFreire` durante el PR `#12` (incluyendo las correcciones de `Location` en blanco, cuerpo HTTP `200` vacío y mensaje explícito de columnas faltantes).

### 13.1. Historial y campos del registro

- El log se guarda en `data/processed/crawl_log.csv` en UTF-8. Se agrega una fila por ficha procesada en cada ejecución con el resultado final, incluidos los reintentos. Se conservan filas de ejecuciones anteriores.
- `downloaded` indica descarga y escritura válidas. `reused` indica que se verificó y reutilizó la copia previa. `failed` indica que la operación terminó sin una ficha válida.
- Para `downloaded`, `http_status` contiene el código de la respuesta válida y `fetched_at` la fecha de descarga UTC. Para `reused`, ambos campos quedan vacíos. Para `failed`, se registra el último código HTTP y la fecha del último intento cuando existan.
- `elapsed_ms` mide el tiempo total, incluidas esperas y reintentos, o el tiempo de verificación en `reused`. `bytes` es el tamaño del HTML guardado o reutilizado y queda vacío en fallos.
- `html_path` y `sha256` se completan cuando se descarga o reutiliza una ficha válida. En fallos quedan vacíos. `error` describe el fallo y queda vacío en caso de éxito. Los campos no aplicables quedan vacíos.
- Una fila inválida sin `doc_id` o `source_url` se registra como `failed` con el motivo. Sus campos HTTP y fecha de descarga quedan vacíos. Un fallo posterior no borra los registros anteriores válidos.

### 13.2. Reintentos y limitación

- Se permiten hasta tres reintentos después del intento inicial, es decir, hasta cuatro solicitudes por ficha. Se reintentan timeouts, errores de conexión y HTTP 500, 502, 503 y 504. Sin `Retry-After`, las esperas propuestas son 1, 2 y 4 segundos.
- Se reintentan HTTP 429 y 503 respetando `Retry-After` cuando esté presente. Las esperas por reintento no eliminan la pausa mínima de un segundo entre solicitudes.
- Tras tres respuestas consecutivas HTTP 429 o 503 del mismo host, contando los reintentos, se detiene la adquisición. Una respuesta de otro tipo reinicia el contador. Se registra el fallo, se informa la causa y la espera comunicada por el servidor si existe. Las fichas sin procesar quedan pendientes.
- HTTP 404 y otros errores 4xx salvo 429 no se reintentan automáticamente. Las respuestas no HTML y los fallos de escritura se registran como fallos.

### 13.3. Validación del manifiesto

- La ausencia de una columna requerida detiene la ejecución e informa la columna faltante. Una fila sin `doc_id` o `source_url` se registra como inválida y se omite.
- Un par `doc_id` y `source_url` repetido se procesa una sola vez y se contabiliza como duplicado. Un identificador asociado a distintas URLs, o una URL asociada a distintos identificadores, detiene la ejecución e informa el conflicto.
- Las filas inválidas se reportan y no forman parte del denominador de cobertura. Se valida que `doc_id` sea apto para formar un nombre de archivo dentro del directorio de salida.

### 13.4. Redirecciones

- Se permiten hasta cinco redirecciones y únicamente dentro del host `books.toscrape.com`. Cada petición de redirección respeta la pausa entre solicitudes.
- Una redirección externa, un destino inválido o la superación del límite provocan un fallo registrado. `final_url` es la última URL alcanzada. El `doc_id` y `source_url` originales se conservan.

### 13.5. Escritura y fallos del registro

- La respuesta se valida antes de escribir sus bytes en un archivo temporal en el directorio de salida. Tras comprobar la escritura y calcular SHA-256, se reemplaza atómicamente el archivo definitivo y se registra el éxito.
- Si falla la descarga o escritura se conserva cualquier copia anterior y se intenta eliminar el temporal. Si no se puede escribir el log, se detiene la ejecución e informa el error.

### 13.6. Cobertura y ejecución

- El denominador es el número de `source_url` únicas correspondientes a pares válidos en el manifiesto. El numerador es el número de esas URLs con HTML válido al finalizar, incluyendo descargas y copias reutilizadas verificadas. Se reportan las filas duplicadas e inválidas.
- La ejecución predeterminada será `python -m src.downloader` desde la raíz. Permitirá cambiar las rutas y solicitar expresamente la actualización de archivos.
- El resumen mostrará URLs únicas, descargas, reutilizaciones, fallos, pendientes y cobertura. Si el manifiesto es válido y está vacío, se informa que la cobertura no es calculable y se retorna 0.
- Se retorna 0 si todas las URLs válidas se procesaron sin fallos. Se retorna 1 si hubo fallos, detención por limitación o si no pudo completarse la operación .