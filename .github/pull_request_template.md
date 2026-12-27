## Issue y especificación vinculados

- **Issue:** Closes #
- **Especificación:** `docs/specifications/mX_<nombre>.md`

## Resumen de cambios

- 

## Cómo reproducir las pruebas y resultados obtenidos

- Comando ejecutado (offline, sin solicitudes masivas a Internet ni llamadas reales a APIs LLM):
  ```bash
  python -m pytest -v
  ```
- Resultado observado:
  - 

## Limitaciones conocidas

- 

## Uso de IA y verificación independiente

- ¿Se utilizó asistencia de IA? (Sí / No): 
- Resumen de verificación contra HTML reales, casos límite o cálculos manuales (registrado en `docs/review_log.md`):
  - 

## Lista de verificación para el revisor

- [ ] Cumple la especificación en `docs/specifications/` y los contratos de interfaz acordados.
- [ ] Maneja correctamente casos normales y de error sin inventar datos ni silenciar fallos.
- [ ] Incluye pruebas unitarias del desarrollador y casos de prueba independientes aportados por el revisor.
- [ ] Las pruebas pasan de forma offline y reproducible (`pytest -v`).
- [ ] No contiene secretos, credenciales reales ni archivos pesados crudos/procesados fuera de control.
- [ ] Se ha actualizado `docs/review_log.md`.
