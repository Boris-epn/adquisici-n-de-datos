# M8: evaluacion de recuperacion

## Estado
El motor calcula metricas a partir de CSV; no genera rankings ni juicios humanos. Las pruebas usan datos sinteticos, no resultados del proyecto. En esta rama aun falta conectar la exportacion de M6/M7 y completar la evaluacion real.

## Preparacion
1. Formular conjuntamente al menos cinco consultas en ingles y su intencion antes de ver rankings. Guardar `query_id,query,intent` en queries.csv, con IDs unicos.
2. Usar una muestra comun de 50 documentos con IDs estables. `data/gold_standard/sample_50.csv` contiene una columna `doc_id`; verificar que corresponde al universo evaluado.
3. Juzgar los 50 documentos para cada consulta con relevancia 0, 1 o 2 y resolver discrepancias conjuntamente. Guardar `query_id,doc_id,relevance` en qrels.csv: una fila por pareja, sin duplicados. Los mismos juicios se usan para todos los sistemas.
4. Exportar rankings de cada combinacion corpus/modelo para cada consulta: `query_id,doc_id,rank,score,corpus,model`. El rank empieza en 1 y es consecutivo, sin doc_id repetidos por grupo; score debe ser finito. El orden viene de rank, no de score. Mantener IDs comparables entre corpus.

Los CSV usan UTF-8 con encabezados y comas. Se exigen los 50 juicios por consulta; un documento recuperado sin juicio aporta relevancia 0. Cada sistema y consulta debe tener un ranking explicito: para uno vacio use una unica fila `q1,,,,A50,BM25` (columnas `query_id,doc_id,rank,score,corpus,model`). No se permite combinarla con resultados ni duplicarla; un grupo ausente es error, no un cero silencioso. Si se evalua solo la muestra, interprete el resultado como limitado a ella: no filtre rankings completos y los presente como completos.

## Ejecucion desde la raiz
```powershell
python src/evaluation.py --queries data/gold_standard/queries_m8.csv --sample data/gold_standard/sample_50.csv --qrels data/gold_standard/qrels_m8.csv --rankings data/processed/rankings_m8.csv --output data/processed/metrics_m8.csv
```
Las rutas de consultas, qrels y rankings son ejemplos; deben crearse con datos reales. La salida contiene filas `query` y `macro` por corpus/modelo. P@5 cuenta grados >= 1 y divide entre 5 aun con menos resultados. NDCG@10 usa ganancia 2^rel-1, descuento log2(i+1) e ideal sobre los 50 juicios; si el ideal es cero devuelve 0. La media macro pondera cada consulta por igual.

## Pruebas
```powershell
python -m pytest tests/test_evaluation.py -q
```
Validan calculos, casos sin juicios o rankings, entradas invalidas y recorrido CLI con datos sinteticos. No sustituyen la anotacion ni la comparacion real. La especificacion enlazada en el issue no estaba disponible (404); contrastar el formato final cuando se recupere.

## Borradores para revision

`data/gold_standard/queries_m8_draft.csv` propone cinco consultas; `data/gold_standard/qrels_m8_review.csv` contiene 250 juicios propuestos (50 por consulta) con títulos, descripciones y fuentes.

Se usó 0 para no pertinente, 1 para ajuste parcial y 2 para ajuste directo. Los juicios son una propuesta asistida basada en metadatos, no una lectura completa ni una evaluación independiente o consenso.

Revisar con el equipo y reconciliar los casos dudosos antes de usar como gold definitivo. Si cambian las consultas, rehacer los juicios. Verificar que la muestra y los IDs correspondan a los tres corpus; faltan los rankings reales de M6/M7 y la comparación de las seis combinaciones.

Verificacion local: el loader acepto la muestra de 50 IDs y los 50 juicios de cada consulta del borrador, sin duplicados ni IDs ajenos a sample_50.csv. Esto no valida el contenido ni su correspondencia con los tres corpus. `pytest -q`: 259 pruebas aprobadas. Los documentos sin juicio en el ranking aportan 0; existe una prueba especifica.

Al comparar conjuntos de `doc_id`, sample_50.csv, books_llm.csv y books_enriched.jsonl contienen los mismos 50 IDs unicos. Esta comprobacion de insumos no sustituye verificar los corpus A50/B50/C50 cuando se generen.