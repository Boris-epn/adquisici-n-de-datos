"""Pruebas offline de validación literal de M4, sin importar el script ejecutable."""
import ast
import copy
import html
import json
import re
import runpy
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup

SCRIPT = Path(__file__).resolve().parents[1] / "src" / "llm_scraper.py"
CAMPOS = {
    "book_id", "title", "category", "description", "price",
    "currency", "rating", "available_stock", "number_of_reviews", "image_url",
}
FUNCIONES = {
    "normalizar_texto", "texto_busqueda_evidencia", "contiene_texto",
    "obtener_fuentes_campos", "limpiar_numero", "contiene_numero_exacto",
    "validar_y_limpiar_json",
}
HTML = """
<ul class="breadcrumb">
  <li><a>Home</a></li><li><a>Books</a></li><li><a>Science</a></li>
</ul>
<div class="product_main">
  <h1>Concatenate</h1><p class="star-rating Four"></p>
</div>
<div id="product_description"></div><p>A book.</p>
<div id="product_gallery"><img src="../../media/a.jpg"></div>
<table class="table table-striped">
  <tr><th>UPC</th><td>001</td></tr>
  <tr><th>Price (incl. tax)</th><td>£112.50</td></tr>
  <tr><th>Availability</th><td>In stock (12 available)</td></tr>
  <tr><th>Number of reviews</th><td>0</td></tr>
</table>
"""
BASE = {
    "campos": {
        "book_id": "001", "title": "Concatenate", "category": "Science",
        "description": "A book.", "price": 112.50, "currency": "GBP",
        "rating": 4, "available_stock": 12, "number_of_reviews": 0,
        "image_url": "../../media/a.jpg",
    },
    "evidencias": {
        "book_id": "001", "title": "Concatenate", "category": "Science",
        "description": "A book.", "price": "112.50", "currency": "£",
        "rating": "Four", "available_stock": "12", "number_of_reviews": "0",
        "image_url": "../../media/a.jpg",
    },
}


@pytest.fixture(scope="module")
def validar():
    # Importar llm_scraper.py ejecutaría el lote y podría llamar a la API.
    # Se compilan solo las funciones puras, sin ejecutar el módulo completo.
    arbol = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    funciones = [n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name in FUNCIONES]
    assert {n.name for n in funciones} == FUNCIONES
    entorno = {
        "re": re, "html": html, "json": json, "Decimal": Decimal,
        "InvalidOperation": InvalidOperation, "BeautifulSoup": BeautifulSoup,
        "CLAVES_TOP": {"campos", "evidencias"}, "CLAVES_INTERNAS": CAMPOS,
    }
    exec(compile(ast.Module(body=funciones, type_ignores=[]), str(SCRIPT), "exec"), entorno)
    return entorno["validar_y_limpiar_json"]


def verificar(validar, datos, pagina=HTML):
    return validar(json.dumps(datos, ensure_ascii=False), pagina)


def test_json_correcto_preserva_ceros_y_tipos(validar):
    ok, errores, resultado = verificar(validar, copy.deepcopy(BASE))
    assert ok and not errores
    assert resultado["campos"]["book_id"] == "001"
    assert resultado["campos"]["rating"] == 4
    assert type(resultado["campos"]["rating"]) is int
    assert resultado["campos"]["number_of_reviews"] == 0


def test_json_malformado_rechazado(validar):
    ok, errores, resultado = validar("{no es json", HTML)
    assert not ok and errores and resultado is None


@pytest.mark.parametrize("seccion", ["campos", "evidencias"])
def test_falta_clave_obligatoria(validar, seccion):
    entrada = copy.deepcopy(BASE)
    del entrada[seccion]["title"]
    assert not verificar(validar, entrada)[0]


@pytest.mark.parametrize("campo,valor", [
    ("rating", 4.7), ("rating", 0), ("rating", 6),
    ("available_stock", "12abc"), ("available_stock", -1),
    ("number_of_reviews", True), ("price", "abc112.50"),
    ("price", -0.01),
])
def test_rechaza_tipos_y_rangos_invalidos(validar, campo, valor):
    entrada = copy.deepcopy(BASE)
    entrada["campos"][campo] = valor
    assert not verificar(validar, entrada)[0]


@pytest.mark.parametrize("campo,valor,evidencia", [
    ("title", "cat", "cat"),
    ("price", 12.50, "12.50"),
])
def test_no_acepta_coincidencias_parciales(validar, campo, valor, evidencia):
    entrada = copy.deepcopy(BASE)
    entrada["campos"][campo] = valor
    entrada["evidencias"][campo] = evidencia
    assert not verificar(validar, entrada)[0]


def test_rechaza_evidencia_de_otro_contexto(validar):
    entrada = copy.deepcopy(BASE)
    pagina = HTML.replace("<h1>Concatenate</h1>", "<h1>Otro título</h1>")
    pagina += "<footer>Concatenate</footer>"
    assert not verificar(validar, entrada, pagina)[0]


def test_rechaza_valor_sin_evidencia(validar):
    entrada = copy.deepcopy(BASE)
    entrada["evidencias"]["book_id"] = None
    assert not verificar(validar, entrada)[0]


def test_campo_ausente_es_nulo(validar):
    entrada = copy.deepcopy(BASE)
    entrada["campos"]["description"] = None
    entrada["evidencias"]["description"] = None
    pagina = HTML.replace('<div id="product_description"></div><p>A book.</p>', "")
    ok, _, resultado = verificar(validar, entrada, pagina)
    assert ok and resultado["campos"]["description"] is None


@pytest.mark.xfail(strict=True, reason="La implementación actual conserva image_url relativa")
def test_resultado_final_debe_incluir_url_absoluta(validar):
    ok, _, resultado = verificar(validar, copy.deepcopy(BASE))
    assert ok
    url = urlsplit(resultado["campos"]["image_url"])
    assert url.scheme in {"http", "https"} and url.netloc


@pytest.mark.xfail(strict=True, reason="find_next('p') puede cruzar límites estructurales de la descripción")
def test_descripcion_no_cruza_encabezado_siguiente(validar):
    entrada = copy.deepcopy(BASE)
    entrada["campos"]["description"] = None
    entrada["evidencias"]["description"] = None
    pagina = HTML.replace(
        '<div id="product_description"></div><p>A book.</p>',
        '<div id="product_description"></div><h2>Otra sección</h2><p>Texto ajeno.</p>',
    )
    ok, _, resultado = verificar(validar, entrada, pagina)
    assert ok and resultado["campos"]["description"] is None


def preparar_ejecucion_simulada(tmp_path, monkeypatch, respuestas, incluir_html=True):
    """Crea un proyecto temporal y sustituye el cliente externo por un doble."""
    import openai
    import dotenv
    import time

    script = tmp_path / "src" / "llm_scraper.py"
    script.parent.mkdir()
    script.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    sample = tmp_path / "data" / "gold_standard" / "sample_50.csv"
    sample.parent.mkdir(parents=True)
    sample.write_text(
        "doc_id,source_url\nejemplo,https://books.toscrape.com/catalogue/libro/index.html\n",
        encoding="utf-8",
    )
    if incluir_html:
        books = tmp_path / "data" / "raw" / "books"
        books.mkdir(parents=True)
        (books / "ejemplo.html").write_text(HTML, encoding="utf-8")
    llamadas = []
    pendientes = list(respuestas)
    def crear(**kwargs):
        llamadas.append(kwargs)
        resultado = pendientes.pop(0)
        if isinstance(resultado, Exception):
            raise resultado
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=resultado))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=crear)))
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: client)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda **kwargs: None)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "clave-de-prueba-sin-red")
    runpy.run_path(str(script), run_name="__main__")
    return llamadas


def test_ejecucion_reintenta_json_invalido_y_guarda_resultado(tmp_path, monkeypatch):
    llamadas = preparar_ejecucion_simulada(
        tmp_path, monkeypatch, ["{invalido", json.dumps(BASE, ensure_ascii=False)]
    )
    assert len(llamadas) == 2
    resultados = json.loads((tmp_path / "resultados_limpios.json").read_text(encoding="utf-8"))
    errores = json.loads((tmp_path / "errores_log.json").read_text(encoding="utf-8"))
    assert resultados["ejemplo"]["campos"]["doc_id"] == "ejemplo"
    assert errores[0]["intento"] == 1
    assert "JSON inválido" in errores[0]["errores"][0]


@pytest.mark.xfail(strict=True, reason="El script actual no conserva fila cuando no existe el HTML")
def test_ejecucion_conserva_ficha_si_falta_html(tmp_path, monkeypatch):
    llamadas = preparar_ejecucion_simulada(tmp_path, monkeypatch, [], incluir_html=False)
    assert not llamadas
    resultados = json.loads((tmp_path / "resultados_limpios.json").read_text(encoding="utf-8"))
    assert "ejemplo" in resultados


@pytest.mark.xfail(strict=True, reason="El script actual no conserva fila cuando se agotan reintentos")
def test_ejecucion_conserva_ficha_si_agota_reintentos(tmp_path, monkeypatch):
    llamadas = preparar_ejecucion_simulada(tmp_path, monkeypatch, [TimeoutError("timeout")] * 3)
    assert len(llamadas) == 3
    resultados = json.loads((tmp_path / "resultados_limpios.json").read_text(encoding="utf-8"))
    assert "ejemplo" in resultados


@pytest.mark.xfail(strict=True, reason="Todavía no se generan los archivos finales de la actividad")
def test_ejecucion_genera_entregables_requeridos(tmp_path, monkeypatch):
    preparar_ejecucion_simulada(tmp_path, monkeypatch, [json.dumps(BASE, ensure_ascii=False)])
    assert list(tmp_path.rglob("books_llm.csv"))
    assert list(tmp_path.rglob("llm_evidence.jsonl"))
    assert list(tmp_path.rglob("books_enriched.jsonl"))


@pytest.mark.xfail(strict=True, reason="El prompt no indica explícitamente ignorar instrucciones contenidas en el HTML")
def test_prompt_indica_tratar_html_como_datos():
    arbol = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    prompt = next(
        ast.literal_eval(n.value)
        for n in arbol.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "system_prompt" for t in n.targets)
    ).lower()
    assert "instrucciones" in prompt and ("ignora" in prompt or "no sigas" in prompt)
