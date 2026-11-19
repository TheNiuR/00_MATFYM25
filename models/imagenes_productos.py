import hashlib
import io
import json
import os
import threading
import time
from collections import deque
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from PIL import Image


_API_BASE_URL = "https://world.openfoodfacts.org/api/v3"
_PRODUCT_QUERY_LIMIT = 15
_API_WINDOW_SECONDS = 60
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_CACHE_DIR = Path(os.getenv("LOCALAPPDATA", Path.home())) / "InacapSupermercado" / "product_images"
_api_request_times = deque()
_api_request_lock = threading.Lock()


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


def obtener_imagen_producto(codigo_barra, nombre):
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
