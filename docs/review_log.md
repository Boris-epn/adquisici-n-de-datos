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
