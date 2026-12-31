import os
import csv
import json
import re
import html
import time
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from dotenv import load_dotenv
from openai import OpenAI

project_root = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=project_root / ".env")
api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("LLM_API_KEY")
if not api_key:
    raise RuntimeError(
        "Falta OPENROUTER_API_KEY o LLM_API_KEY en las variables de entorno o en el archivo .env."
    )
client = OpenAI(
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    api_key=api_key,
)
"""
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=api_key,
)
"""
csv_path = project_root / "data" / "gold_standard" / "sample_50.csv"
books_dir = project_root / "data" / "raw" / "books"
system_prompt = """Eres un extractor de datos. Extrae del HTML los campos book_id, title,
category, description, price, currency, rating, available_stock, number_of_reviews e image_url.
Devuelve únicamente JSON válido con la estructura:
{"campos":{"book_id":null,"title":null,"category":null,"description":null,"price":null,
"currency":null,"rating":null,"available_stock":null,"number_of_reviews":null,"image_url":null,"main_theme":null,"secondary_themes":null,"keywords":null,"target_audience":null,"language":null,"publication_date":null,"publisher":null},
"evidencias":{"book_id":null,"title":null,"category":null,"description":null,"price":null,
"currency":null,"rating":null,"available_stock":null,"number_of_reviews":null,"image_url":null}}
Cada evidencia debe ser un fragmento literal del HTML. Usa null si no hay evidencia suficiente.
Los campos numéricos deben ser números, no texto. currency es un código de moneda ISO 4217
de tres letras mayúsculas (por ejemplo, GBP); no devuelvas el símbolo monetario como valor.
Para currency, la evidencia debe ser el símbolo o texto monetario literal del HTML. 
Para description utiliza el texto literal del HTML, no el texto renderizado. No devuelvas ningún otro texto fuera del JSON.
Para los campos main_theme, secondary_themes, keywords, target_audience, utiliza el contexto del libro y rellénalos"""
resultados_limpios = {}
llm_evidence = {}
books_enriched = {}
cantidad = 0
invalidos = []
elementos_duplicados =0
CLAVES_TOP = {"campos","evidencias"}
CLAVES_INTERNAS = {
    "book_id",
    "title",
    "category",
    "description",
    "price",
    "currency",
    "rating",
    "available_stock",
    "number_of_reviews",
    "image_url"
}
MAX_REINTENTOS = 10
log_errores = []

def normalizar_texto(texto: str) -> str:
    return re.sub(r"[\W_]+", " ", html.unescape(str(texto)).lower()).strip()


def texto_busqueda_evidencia(evidencia: str) -> str:
    soup = BeautifulSoup(html.unescape(evidencia), "html.parser")
    atributos = " ".join(str(valor) for tag in soup.find_all(True) for valor in tag.attrs.values())
    return f"{soup.get_text(' ', strip=True)} {atributos}".strip()


def contiene_texto(texto: str, valor: str) -> bool:
    texto = normalizar_texto(texto)
    valor = normalizar_texto(valor)
    return bool(valor) and re.search(rf"(?<!\w){re.escape(valor)}(?!\w)", texto) is not None


def obtener_fuentes_campos(html_content: str) -> dict[str, str]:
    soup = BeautifulSoup(html_content, "html.parser")
    filas = {}
    for row in soup.select("table tr"):
        th = row.find("th")
        td = row.find("td")
        if th is not None and td is not None:
            filas[th.get_text(" ", strip=True)] = td.get_text(" ", strip=True)
    description = soup.select_one("#product_description")
    description = description.find_next("p") if description else None
    category_links = soup.select("ul.breadcrumb li a")
    rating = soup.select_one("div.product_main p.star-rating")
    price = filas.get("Price (incl. tax)", "") or (soup.select_one("p.price_color").get_text(" ", strip=True) if soup.select_one("p.price_color") else "")
    stock = filas.get("Availability", "") or (soup.select_one("p.instock.availability").get_text(" ", strip=True) if soup.select_one("p.instock.availability") else "")
    image = soup.select_one("#product_gallery img[src]")
    return {
        "book_id": filas.get("UPC", ""),
        "title": soup.select_one("div.product_main h1").get_text(" ", strip=True) if soup.select_one("div.product_main h1") else "",
        "category": category_links[2].get_text(" ", strip=True) if len(category_links) >= 3 else "",
        "description": description.get_text(" ", strip=True) if description else "",
        "price": price, "currency": price,
        "rating": " ".join(rating.get("class", [])) if rating else "",
        "available_stock": stock,
        "number_of_reviews": filas.get("Number of reviews", ""),
        "image_url": image.get("src", "") if image else "",
    }


def limpiar_numero(valor, tipo=float):
    if isinstance(valor, bool):
        raise ValueError("No se permite booleano como número")
    if tipo is int:
        if type(valor) is not int:
            raise ValueError("se requiere un entero JSON; no se convierten ni reparan otros tipos")
        return valor
    if type(valor) not in (int, float):
        raise ValueError("se requiere un número JSON; no se convierten ni reparan otros tipos")
    if not Decimal(str(valor)).is_finite():
        raise ValueError("el número debe ser finito")
    return tipo(valor)


def contiene_numero_exacto(texto: str, valor: int | float) -> bool:
    try:
        esperado = Decimal(str(valor))
    except InvalidOperation:
        return False
    candidatos = re.findall(
        r"(?<![\d.,])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.,])",
        texto,
    )
    for candidato in candidatos:
        try:
            if Decimal(candidato.replace(",", "")) == esperado:
                return True
        except InvalidOperation:
            continue
    return False


def validar_y_limpiar_json(respuesta_raw: str, html_content: str):
    errores = []
    limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", respuesta_raw.strip(), flags=re.IGNORECASE)
    try:
        datos = json.loads(limpio)
    except json.JSONDecodeError as e:
        return False, [f"JSON inválido: {e}"], None

    if not isinstance(datos, dict):
        return False, ["La raíz del JSON no es un objeto/diccionario"], None

    faltan_top = CLAVES_TOP - datos.keys()
    if faltan_top:
        return False, [f"Faltan claves principales: {sorted(faltan_top)}"], None

    for seccion in CLAVES_TOP:
        if not isinstance(datos[seccion], dict):
            return False, [f"'{seccion}' debe ser un diccionario"], None
        faltantes = CLAVES_INTERNAS - datos[seccion].keys()
        if faltantes:
            errores.append(f"En '{seccion}' faltan claves: {sorted(faltantes)}")

    if errores:
        return False, errores, None

    campos_raw = datos["campos"]
    evidencias_raw = datos["evidencias"]
    campos_limpios = {}
    evidencias_limpias = {}

    reglas_str = ["book_id", "title", "category", "description", "currency", "image_url"]
    for k in reglas_str:
        val = campos_raw[k]
        if val is None:
            campos_limpios[k] = None
        elif isinstance(val, str):
            campos_limpios[k] = val.strip() or None
        else:
            errores.append(f"'{k}' debe ser string o null, se recibió {type(val).__name__}")

    reglas_num = {
        "price": float,
        "rating": int,
        "available_stock": int,
        "number_of_reviews": int,
    }
    for k, tipo in reglas_num.items():
        val = campos_raw[k]
        if val is None:
            campos_limpios[k] = None
        else:
            try:
                campos_limpios[k] = limpiar_numero(val, tipo)
            except ValueError as e:
                errores.append(f"Tipo inválido en '{k}': {e}")

    currency = campos_limpios.get("currency")
    if currency is not None and not re.fullmatch(r"[A-Z]{3}", currency):
        errores.append("'currency' debe ser un código ISO 4217 de tres letras mayúsculas")

    for k in CLAVES_INTERNAS:
        ev = evidencias_raw[k]
        if ev is None:
            evidencias_limpias[k] = None
        elif isinstance(ev, str):
            evidencias_limpias[k] = ev.strip() or None
        else:
            errores.append(f"Evidencia de '{k}' debe ser string o null")

    rating = campos_limpios.get("rating")
    if rating is not None and not (1 <= rating <= 5):
        errores.append(f"'rating' fuera de rango (1-5): {rating}")

    for k in ["price", "available_stock", "number_of_reviews"]:
        val = campos_limpios.get(k)
        if val is not None and val < 0:
            errores.append(f"'{k}' no puede ser negativo: {val}")

    fuentes_campos = obtener_fuentes_campos(html_content)

    ratings_texto = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}

    for k in CLAVES_INTERNAS:
        valor = campos_limpios.get(k)
        evidencia = evidencias_limpias.get(k)

        if valor is not None and not evidencia:
            errores.append(f"'{k}' tiene valor '{valor}' pero no tiene evidencia")
            continue

        fuente = fuentes_campos[k]
        if valor is None:
            if fuente.strip():
                errores.append(f"'{k}' es null, pero el HTML contiene un valor para ese campo")
            continue

        if not evidencia:
            continue

        evidencia_busqueda = texto_busqueda_evidencia(evidencia)
        evidencia_en_fuente = (
            evidencia in fuente
            if k == "currency" and not normalizar_texto(evidencia_busqueda)
            else contiene_texto(fuente, evidencia_busqueda)
        )
        if not evidencia_en_fuente:
            errores.append(
                f"La evidencia de '{k}' no aparece dentro del fragmento HTML de ese campo: "
                f"'{evidencia[:60]}'"
            )
            continue

        if k == "currency":
            currency_evidence = {
                "GBP": ("£", "gbp", "pound sterling"),
                "USD": ("$", "usd", "us dollar"),
                "EUR": ("€", "eur", "euro"),
                "JPY": ("¥", "jpy", "yen"),
            }
            respalda = any(
                indicador in evidencia_busqueda
                if not normalizar_texto(indicador)
                else contiene_texto(evidencia_busqueda, indicador)
                for indicador in currency_evidence.get(valor, ())
            )
        elif k in {"price", "available_stock", "number_of_reviews"}:
            respalda = contiene_numero_exacto(evidencia_busqueda, valor)
        elif k == "rating":
            palabra = ratings_texto.get(valor, "")
            respalda = contiene_numero_exacto(evidencia_busqueda, valor) or contiene_texto(evidencia_busqueda, palabra)
        else:
            respalda = contiene_texto(evidencia_busqueda, valor)

        if not respalda:
            errores.append(f"La evidencia de '{k}' no respalda exactamente el valor '{valor}'")

    if errores:
        return False, errores, None

    campos_enriquecidos = dict(campos_raw)
    campos_enriquecidos.update(campos_limpios)
    return True, [], {"campos": campos_enriquecidos, "evidencias": evidencias_limpias}


# Extrae y valida las respuestas del modelo para cada doc_id del CSV.
with csv_path.open(mode="r", encoding="utf-8") as f:
    reader = csv.DictReader(f)

    for fila in reader:
        doc_id = fila["doc_id"].strip()
        html_path = books_dir / f"{doc_id}.html"

        if not html_path.exists():
            log_errores.append({"doc_id": doc_id, "intento": 0, "errores": ["Archivo HTML no encontrado"]})
            continue

        html_content = html_path.read_text(encoding="utf-8")
        mensajes = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": html_content},
        ]

        exito = False
        for intento in range(1, MAX_REINTENTOS + 1):
            try:
                completion = client.chat.completions.create(
                    model="gemini-3.5-flash-lite",
                    messages=mensajes,
                )
                respuesta = completion.choices[0].message.content

                es_valido, errores, datos_limpios = validar_y_limpiar_json(respuesta, html_content)

                if es_valido:
                    datos_limpios["campos"].update({
                        "doc_id": doc_id,
                        "source_url": fila["source_url"].strip(),
                        "scraped_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                    })
                    resultados_limpios[doc_id] = {
                        campo: datos_limpios["campos"][campo]
                        for campo in datos_limpios["campos"]
                        if campo in CLAVES_INTERNAS
                    }
                    llm_evidence[doc_id] = datos_limpios["evidencias"]
                    books_enriched[doc_id] = datos_limpios["campos"]

                    print(f"[OK] {doc_id} (intento {intento})")
                    exito = True
                    break

                log_errores.append({"doc_id": doc_id, "intento": intento, "errores": errores})
                print(f"[!] {doc_id} fallo intento {intento}: {errores}")

                mensajes.append({"role": "assistant", "content": respuesta or ""})
                mensajes.append({
                    "role": "user",
                    "content": f"Tu JSON anterior tuvo estos errores: {'; '.join(errores)}. Corrígelo y devuelve solo el JSON válido."
                })

            except Exception as e:
                log_errores.append({"doc_id": doc_id, "intento": intento, "errores": [str(e)]})
                print(f"[!] Error de API en {doc_id} (intento {intento}): {e}")

            if intento < MAX_REINTENTOS:
                time.sleep(3.5)

        if not exito:
            print(f"[X] {doc_id} agotó los {MAX_REINTENTOS} intentos.")

for nombre_archivo, datos in (
    ("resultados_limpios.json", resultados_limpios),
    ("llm_evidence.json", llm_evidence),
    ("books_enriched.json", books_enriched),
):
    with (project_root / nombre_archivo).open("w", encoding="utf-8") as out:
        json.dump(datos, out, ensure_ascii=False, indent=4)

with (project_root / "errores_log.json").open("w", encoding="utf-8") as err_out:
    json.dump(log_errores, err_out, ensure_ascii=False, indent=4)