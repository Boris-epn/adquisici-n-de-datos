# Books to Scrape — Extracción y Recuperación de Información

Proyecto grupal desarrollado bajo **GitHub Flow** y **Spec-Driven Development** a partir de la guía definida en `notebooks/05_web_scrapping.ipynb`.

## Descripción general

El objetivo del proyecto es construir una colección de hasta **1.000 libros** a partir de páginas HTML, comparar un extractor determinista basado en selectores (M3) frente a un extractor y enriquecedor semántico basado en LLM (M4) sobre una muestra de **50 fichas** (más una prueba de robustez sobre 10 copias HTML perturbadas), y evaluar cómo distintas representaciones documentales afectan el ranking en **BM25** y **Dense Retrieval**.

## Corpus y restricciones operativas

- **Sitio fuente único:** [Books to Scrape](https://books.toscrape.com/) (50 páginas de catálogo × 20 libros = hasta 1.000 fichas individuales).
- **Muestras de trabajo:**
  - Catálogo completo (hasta 1.000 libros) para M1, M2, M3, Corpus A/B (M6) y experimento complementario en M7.
  - Muestra fija de **50 fichas** (`sample_50.csv`, congelada antes de M4) para Gold Standard, M4, M5, Corpus A50/B50/C50 (M6), M7 y M8.
  - **10 fichas perturbadas localmente** para evaluación de robustez en M5.
- **Restricciones obligatorias:**
  - Lenguaje **Python**.
  - Respetar `robots.txt` y reglas de acceso del sitio; solicitudes **secuenciales**, pausa inicial `>= 1 s` entre solicitudes al mismo host, backoff exponencial y respeto de `Retry-After`.
  - **No** usar automatización de navegador, **no** hacer scraping de otros sitios y **no** requerir APIs de pago.
  - **No** descargar imágenes (extraer únicamente la URL absoluta en `image_url`).
  - Almacenar los HTML crudos locales una sola vez (M2) y ejecutar todos los experimentos posteriores (M3–M8) sobre copias locales.
  - El enriquecimiento semántico con LLM es obligatorio sobre la muestra de 50 fichas (`books_enriched.jsonl`).

## Delegación en parejas y tareas conjuntas

| Rol | Usuario GitHub | Módulos que desarrolla | Módulos que revisa y prueba de forma independiente |
|---|---|---|---|
| **Integrante A** | `BrandonFreire` | **M1, M3, M5, M7** | **M2, M4, M6, M8** |
| **Integrante B** | `Boris-epn` | **M2, M4, M6, M8** | **M1, M3, M5, M7** |

> **Nota sobre M4 (Extractor LLM):** `Boris-epn` decidirá el proveedor o enfoque LLM (modelo local como Ollama o servicio remoto autorizado) al momento de implementar M4.

### Tareas conjuntas (`BrandonFreire` y `Boris-epn`)

1. **Exploración inicial (Sec. 5):** Inspeccionar portada, paginación y ≥5 fichas de distintas categorías; comparar HTML HTTP vs DOM y revisar `robots.txt`; documentar hallazgos en `docs/architecture.md` y `docs/data_dictionary.md`.
2. **Especificaciones y contratos (Sec. 3–4):** Redactar conjuntamente `docs/specifications/mX_*.md` y congelar esquemas CSV/JSONL y `doc_id` antes de codificar cada módulo.
3. **Gold Standard de extracción (Sec. 9):** Seleccionar de forma reproducible `sample_50.csv`, anotar manualmente 25 libros cada uno sobre HTML crudo y verificar cruzadamente los 25 del compañero (10 campos) en `gold_extraction.csv`.
4. **Consultas y Qrels de RI (Sec. 14):** Formular ≥5 necesidades de información en inglés (`queries.csv`) tras ver temáticas disponibles pero antes de ver rankings, y juzgar conjuntamente los 50 libros con relevancia graduada `0/1/2` en `qrels_50.csv`.
5. **Integración y conclusiones finales (Sec. 16):** Ejecutar `notebooks/experiments.ipynb` invocando los módulos de `src/`, documentar análisis de errores y verificación de IA en `docs/review_log.md`, y responder las 5 preguntas de conclusión.

## Orden de dependencias

```text
M1 -> M2 -> M3 / M4 -> M5 / M6 -> M7 -> M8
```

- `M3`/`M4` y `M5`/`M6` pueden ejecutarse en paralelo únicamente después de acordar y congelar los contratos de interfaz aguas arriba junto con pequeños archivos de prueba (*fixtures* / *mocks*).

## Estructura del repositorio

```text
adquisici-n-de-datos/
├── README.md
├── requirements.txt
├── .gitignore
├── .env.example
├── docs/
│   ├── specifications/
│   │   └── TEMPLATE.md             # Plantilla de especificación (Sec. 4)
│   └── review_log.md               # Registro de revisiones, pruebas y uso de IA
├── src/                            # Módulos M1–M8 (se crean en sus PRs respectivos)
├── tests/
│   └── fixtures/                   # HTML y datos locales simulados para pruebas offline
├── data/
│   ├── raw/                        # HTML crudos (ignorados en Git, salvo .gitkeep)
│   ├── processed/                  # Salidas intermedias (ignoradas en Git, salvo .gitkeep)
│   └── gold_standard/              # sample_50.csv, gold_extraction.csv, queries.csv, qrels_50.csv
├── notebooks/
│   ├── 05_web_scrapping.ipynb      # Guía oficial del proyecto (no modificar)
│   └── (experiments.ipynb)         # Integración y análisis final (se crea al cierre)
└── .github/
    ├── pull_request_template.md
    └── workflows/
        └── ci.yml                  # Ejecuta pytest offline en cada PR y push a main
```

## Configuración inicial e instalación

1. **Crear y activar entorno virtual (Python 3.12):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(En Linux/macOS: `python3 -m venv .venv && source .venv/bin/activate`)*

2. **Instalar dependencias:**
   ```powershell
   pip install -r requirements.txt
   ```
   > **Nota sobre versiones fijadas:** `requirements.txt` parte con cotas compatibles (`>=`) y marcadores neutros para el cliente LLM de M4. Una vez que ambos integrantes inicialicen el entorno compartido y validen todas las librerías (incluida la elección de M4), ejecuten `pip freeze > requirements.txt` para dejar fijadas las versiones exactas del entorno reproducible.

3. **Configurar variables de entorno locales:**
   ```powershell
   Copy-Item .env.example .env
   ```
   *(En Linux/macOS: `cp .env.example .env`)*
   Completa `.env` solo localmente si tu módulo lo necesita. **Nunca** subas `.env` ni credenciales reales al repositorio.

## Ejecución de pruebas (offline)

Todas las pruebas automatizadas deben ejecutarse sin conexión a `books.toscrape.com` ni llamadas a APIs LLM reales, usando fixtures y mocks locales:

```powershell
python -m pytest -v
```

## Flujo de trabajo: GitHub Flow y Spec-Driven Development

1. **Especificación primero:** Co-redactar `docs/specifications/mX_<nombre>.md` usando `docs/specifications/TEMPLATE.md` y crear/vincular el Issue correspondiente.
2. **Rama corta desde `main`:** `git checkout main && git pull origin main && git checkout -b feature/mX-<slug>`.
3. **Implementación y verificación local:** Desarrollar el módulo y sus pruebas unitarias offline; si se usa asistencia de IA, contrastar salidas con HTML reales o cálculos manuales (*The Plausibility Trap*) y registrar prompts/verificación en `docs/review_log.md`.
4. **Pull Request:** Abrir PR hacia `main` usando `.github/pull_request_template.md`, vincular `Closes #<issue>`, e incluir comandos y salidas reproducibles.
5. **Revisión cruzada y pruebas independientes:** El revisor designado verifica el diff frente a la especificación, ejecuta la suite, aporta pruebas independientes de casos límite y emite `Approve` o `Request changes` con evidencia verificable (prohibido autoaprobar o mezclar sin revisión).
6. **Integración:** Hacer merge solo tras aprobación del par, CI en verde (`test`) y conversaciones resueltas; eliminar rama, cerrar Issue y actualizar `docs/review_log.md`.
