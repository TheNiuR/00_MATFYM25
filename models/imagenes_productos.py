import base64
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


_API_BASE_URL = "https://world.openfoodfacts.org/api/v3"
_PRODUCT_QUERY_LIMIT = 15
_API_WINDOW_SECONDS = 60
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_CACHE_DIR = Path(os.getenv("LOCALAPPDATA", Path.home())) / "InacapSupermercado" / "product_images"
if getattr(sys, "frozen", False):
    _EXE_DIR = Path(sys.executable).resolve().parent
    if (_EXE_DIR / "assets" / "imagenes_ia").is_dir():
        _BASE_PROJECT_DIR = _EXE_DIR
    else:
        _BASE_PROJECT_DIR = Path(getattr(sys, "_MEIPASS", _EXE_DIR))
else:
    _BASE_PROJECT_DIR = Path(__file__).resolve().parent.parent
_ASSETS_IA_DIR = _BASE_PROJECT_DIR / "assets" / "imagenes_ia"
_ASSETS_PRODUCTOS_DIR = _ASSETS_IA_DIR / "productos"
_ASSETS_PLANTILLAS_DIR = _ASSETS_IA_DIR / "plantillas"

_api_request_times = deque()
_api_request_lock = threading.Lock()

_MAPA_CATEGORIA_PLANTILLA = {
    "Abarrotes": "abarrotes",
    "Bebidas": "bebidas",
    "Panadería y pastelería": "panaderia_y_pasteleria",
    "Frutas": "frutas",
    "Verduras": "verduras",
    "Carnes y aves": "carnes_y_aves",
    "Pescados y mariscos": "pescados_y_mariscos",
    "Lácteos y huevos": "lacteos_y_huevos",
    "Congelados": "congelados",
    "Snacks y confitería": "snacks_y_confiteria",
    "Aseo del hogar": "aseo_del_hogar",
    "Cuidado personal": "cuidado_personal",
    "Mascotas": "mascotas",
    "Otros": "otros",
}

_REGLAS_PALABRAS_CLAVE_IA = (
    (("aceite", "oliva", "maravilla", "canola"), "aceite"),
    (("agua", "mineral", "cachantun", "vital"), "agua"),
    (("arroz", "tucapel", "miraflores"), "arroz"),
    (("coca", "cola", "pepsi", "fanta", "sprite", "gaseosa", "bebida", "jugo", "néctar", "nectar"), "gaseosa"),
    (("fideo", "spaghetti", "tallarin", "tallarín", "pasta", "carozzi", "lucchetti", "espirales", "corbatas"), "fideos"),
    (("galleta", "triton", "tritón", "mckay", "oreo", "frac", "obleas", "alfajor"), "galletas"),
    (("lavaloza", "quix", "detergente", "omo", "ariel", "cloro", "limpiador", "desinfectante", "jabon liquido"), "lavaloza"),
    (("leche", "colun", "soprole", "loncoleche", "surlat", "yogurt", "yogur"), "leche"),
    (("mantequilla", "margarina"), "mantequilla"),
    (("palta", "aguacate", "hass"), "palta"),
    (("pan ", "pan de molde", "marraqueta", "hallulla", "baguette", "queque", "pastel", "torta"), "pan"),
    (("papa", "chips", "marco polo", "lays", "ramitas", "cheetos", "doritos", "mani", "maní"), "papas_fritas"),
    (("papel higienico", "papel higiénico", "confort", "elite", "servilleta", "toalla nova", "pañuelo"), "papel_higienico"),
    (("pollo", "pechuga", "trutro", "pavo", "carne", "vacuno", "cerdo", "lomo", "posta", "molida"), "pollo"),
    (("queso", "gauda", "gouda", "mantecoso", "chanco", "parmesano", "jamon", "jamón"), "queso"),
    (("salsa", "pomarola", "tomate", "ketchup", "mayonesa", "mostaza"), "salsa_tomate"),
    (("atun", "atún", "jurel", "conserva", "enlatado", "tarro", "durazno", "choclo", "arvejas"), "conservas"),
    (("cafe", "café", "nescafe", "nescafé", "te ", "té ", "cereal", "avena", "miel", "mermelada", "azucar", "azúcar"), "desayuno"),
)


def _user_agent():
    contact_email = os.getenv("OPENFOODFACTS_CONTACT_EMAIL", "").strip()
    if contact_email:
        return f"InacapSupermercado/1.0 ({contact_email})"
    return "InacapSupermercado/1.0 (desktop inventory application)"


def _permitir_consulta_producto():
    ahora = time.monotonic()
    with _api_request_lock:
        while _api_request_times and ahora - _api_request_times[0] >= _API_WINDOW_SECONDS:
            _api_request_times.popleft()
        if len(_api_request_times) >= _PRODUCT_QUERY_LIMIT:
            return False
        _api_request_times.append(ahora)
        return True


def _cache_path(identifier):
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    return _CACHE_DIR / f"{digest}.jpg"


def _get_json(url):
    request = Request(url, headers={"User-Agent": _user_agent()})
    with urlopen(request, timeout=6) as response:
        datos = json.loads(response.read(2_000_000).decode("utf-8"))
    if not isinstance(datos, dict):
        raise ValueError("La respuesta de Open Food Facts no tiene el formato esperado.")
    return datos


def _find_image_url(barcode):
    barcode = str(barcode or "").strip()
    if not barcode or not _permitir_consulta_producto():
        return None

    query = urlencode({"fields": "code,selected_images"})
    url = f"{_API_BASE_URL}/product/{quote(barcode, safe='')}?{query}"
    try:
        data = _get_json(url)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        return None

    product = data.get("product")
    if data.get("status") != "success" or not isinstance(product, dict):
        return None
    selected_images = product.get("selected_images")
    if not isinstance(selected_images, dict):
        return None
    front = selected_images.get("front")
    if not isinstance(front, dict):
        return None
    display = front.get("display")
    if not isinstance(display, dict):
        return None

    for language in ("es", "en"):
        image_url = display.get(language)
        if isinstance(image_url, str) and image_url:
            return image_url
    return next(
        (image_url for image_url in display.values() if isinstance(image_url, str) and image_url),
        None,
    )


def _cargar_fuente(size, bold=False):
    nombres = ("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf", "arial.ttf")
    for nombre in nombres:
        try:
            return ImageFont.truetype(nombre, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _generar_imagen_gemini_api(nombre, categoria, descripcion=""):
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        return None

    detalle_str = f" ({descripcion})" if descripcion else ""
    prompt = (
        f"Professional commercial supermarket studio product photography of {nombre}{detalle_str}, "
        f"category {categoria}, centered on a pure solid white background, soft studio lighting, high detail."
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"imagen-3.0-generate-002:predict?key={quote(api_key, safe='')}"
    )
    payload = json.dumps(
        {
            "instances": [{"prompt": prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": "1:1"},
        }
    ).encode("utf-8")
    req = Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": _user_agent(),
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=12) as resp:
            datos = json.loads(resp.read(10_000_000).decode("utf-8"))
        predicciones = datos.get("predictions") or []
        if not predicciones or not isinstance(predicciones[0], dict):
            return None
        b64_data = predicciones[0].get("bytesBase64Encoded")
        if not b64_data:
            return None
        raw_bytes = base64.b64decode(b64_data)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            return img.convert("RGB").resize((480, 480), Image.Resampling.LANCZOS)
    except Exception:
        return None


def _seleccionar_base_ia(codigo_barra, nombre, categoria="Otros", descripcion=""):
    barcode = re.sub(r"[^A-Za-z0-9_-]", "", str(codigo_barra or "").strip())
    if barcode:
        ruta_especifica = _ASSETS_PRODUCTOS_DIR / f"{barcode}.jpg"
        if ruta_especifica.is_file():
            try:
                with Image.open(ruta_especifica) as img:
                    return img.convert("RGB").copy()
            except OSError:
                pass

    texto_busqueda = f" {nombre or ''} {descripcion or ''} ".lower()
    for palabras, slug_plantilla in _REGLAS_PALABRAS_CLAVE_IA:
        if any(palabra in texto_busqueda for palabra in palabras):
            ruta_kw = _ASSETS_PLANTILLAS_DIR / f"{slug_plantilla}.jpg"
            if ruta_kw.is_file():
                try:
                    with Image.open(ruta_kw) as img:
                        return img.convert("RGB").copy()
                except OSError:
                    pass

    slug_cat = _MAPA_CATEGORIA_PLANTILLA.get(str(categoria or "").strip(), "otros")
    for candidato in (slug_cat, "otros", "abarrotes"):
        ruta_cat = _ASSETS_PLANTILLAS_DIR / f"{candidato}.jpg"
        if ruta_cat.is_file():
            try:
                with Image.open(ruta_cat) as img:
                    return img.convert("RGB").copy()
            except OSError:
                pass

    return None


def _componer_tarjeta_referencia_ia(imagen_base, codigo_barra, nombre, categoria="Otros"):
    lienzo = Image.new("RGB", (480, 480), "#FFFFFF")
    if imagen_base is not None:
        foto = imagen_base.convert("RGB").resize((380, 360), Image.Resampling.LANCZOS)
        lienzo.paste(foto, (50, 38))
    else:
        draw_bg = ImageDraw.Draw(lienzo)
        draw_bg.rounded_rectangle((70, 55, 410, 365), radius=24, fill="#F1F5F9", outline="#CBD5E1", width=2)

    draw = ImageDraw.Draw(lienzo)
    fuente_badge = _cargar_fuente(13, bold=True)
    fuente_titulo = _cargar_fuente(18, bold=True)
    fuente_sub = _cargar_fuente(13, bold=False)

    cat_texto = f"REFERENCIA IA · {str(categoria or 'Otros').upper()}"
    draw.rounded_rectangle((16, 12, 464, 42), radius=10, fill="#17324D")
    draw.text((28, 18), cat_texto[:44], fill="#F4C542", font=fuente_badge)

    draw.rounded_rectangle((14, 396, 466, 468), radius=12, fill="#F8FAFC", outline="#CBD5E1", width=1)
    nombre_limpio = str(nombre or "Producto").strip()
    if len(nombre_limpio) > 36:
        nombre_limpio = nombre_limpio[:34] + "…"
    codigo_limpio = str(codigo_barra or "").strip()
    subtexto = f"Código: {codigo_limpio}" if codigo_limpio else "Referencia visual generada con IA"

    draw.text((28, 406), nombre_limpio, fill="#17324D", font=fuente_titulo)
    draw.text((28, 436), subtexto, fill="#64748B", font=fuente_sub)
    return lienzo


def generar_imagen_ia_producto(codigo_barra, nombre, categoria="Otros", descripcion="", forzar=False):
    barcode = str(codigo_barra or "").strip()
    nombre_str = str(nombre or "").strip()
    cache_id = barcode.lower() or nombre_str.lower()
    if not cache_id:
        return None

    cache_path = _cache_path(cache_id)
    if not forzar and cache_path.is_file():
        try:
            with Image.open(cache_path) as image:
                image.verify()
            return cache_path
        except (OSError, ValueError):
            cache_path.unlink(missing_ok=True)

    imagen_ia = _generar_imagen_gemini_api(nombre_str, categoria, descripcion)
    if imagen_ia is None:
        imagen_ia = _seleccionar_base_ia(barcode, nombre_str, categoria, descripcion)
    if imagen_ia is None:
        imagen_ia = Image.new("RGB", (480, 480), "#FFFFFF")
    else:
        imagen_ia = imagen_ia.convert("RGB").resize((480, 480), Image.Resampling.LANCZOS)

    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        imagen_ia.save(cache_path, format="JPEG", quality=92)
        barcode_safe = re.sub(r"[^A-Za-z0-9_-]", "", barcode)
        if barcode_safe and _ASSETS_PRODUCTOS_DIR.is_dir():
            ruta_prod = _ASSETS_PRODUCTOS_DIR / f"{barcode_safe}.jpg"
            if not ruta_prod.is_file() or forzar:
                imagen_ia.save(ruta_prod, format="JPEG", quality=92)
        return cache_path
    except OSError:
        return None


def obtener_imagen_producto(codigo_barra, nombre, categoria=None, generar_ia=False):
    if generar_ia:
        return generar_imagen_ia_producto(codigo_barra, nombre, categoria or "Otros")

    barcode = str(codigo_barra or "").strip()
    cache_id = barcode.lower() or str(nombre or "").strip().lower()
    if not cache_id:
        return None

    cache_path = _cache_path(cache_id)
    if cache_path.is_file():
        try:
            with Image.open(cache_path) as image:
                image.verify()
            return cache_path
        except (OSError, ValueError):
            cache_path.unlink(missing_ok=True)

    if not barcode:
        return None

    image_url = _find_image_url(barcode)
    if not image_url:
        return None
    image_host = urlsplit(image_url)
    if image_host.scheme != "https" or not (
        image_host.hostname == "openfoodfacts.org"
        or (image_host.hostname and image_host.hostname.endswith(".openfoodfacts.org"))
    ):
        return None

    request = Request(image_url, headers={"User-Agent": _user_agent()})
    try:
        with urlopen(request, timeout=8) as response:
            final_host = urlsplit(response.geturl())
            if final_host.scheme != "https" or not (
                final_host.hostname == "openfoodfacts.org"
                or (final_host.hostname and final_host.hostname.endswith(".openfoodfacts.org"))
            ):
                return None
            content_type = response.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                return None
            image_data = response.read(_MAX_IMAGE_BYTES + 1)
        if len(image_data) > _MAX_IMAGE_BYTES:
            return None
        with Image.open(io.BytesIO(image_data)) as image:
            image.load()
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            image.convert("RGB").save(cache_path, format="JPEG", quality=88)
        return cache_path
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return None
