import hashlib
import io
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from PIL import Image


_USER_AGENT = "InacapSupermercado/1.0 (desktop inventory application)"
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_CACHE_DIR = Path(os.getenv("LOCALAPPDATA", Path.home())) / "InacapSupermercado" / "product_images"


def _cache_path(identifier):
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    return _CACHE_DIR / f"{digest}.jpg"


def _get_json(url):
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    with urlopen(request, timeout=6) as response:
        return json.loads(response.read(2_000_000).decode("utf-8"))


def _find_image_url(barcode, product_name):
    if barcode:
        url = (
            "https://world.openfoodfacts.org/api/v2/product/"
            f"{quote(barcode, safe='')}.json?fields=product_name,image_front_url,image_url"
        )
        try:
            data = _get_json(url)
            if data.get("status") == 1:
                product = data.get("product", {})
                image_url = product.get("image_front_url") or product.get("image_url")
                if image_url:
                    return image_url
        except (HTTPError, URLError, TimeoutError, ValueError, OSError):
            pass

    if product_name:
        query = urlencode({
            "search_terms": product_name,
            "search_simple": 1,
            "action": "process",
            "json": 1,
            "page_size": 1,
            "fields": "product_name,image_front_url,image_url",
        })
        try:
            results = _get_json(f"https://world.openfoodfacts.org/cgi/search.pl?{query}")
            products = results.get("products", [])
            if products:
                product = products[0]
                return product.get("image_front_url") or product.get("image_url")
        except (HTTPError, URLError, TimeoutError, ValueError, OSError):
            return None
    return None


def obtener_imagen_producto(codigo_barra, nombre):
    cache_id = str(codigo_barra or nombre or "").strip().lower()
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

    image_url = _find_image_url(str(codigo_barra or "").strip(), str(nombre or "").strip())
    if not image_url:
        return None
    image_host = urlsplit(image_url)
    if image_host.scheme != "https" or not (
        image_host.hostname == "openfoodfacts.org"
        or (image_host.hostname and image_host.hostname.endswith(".openfoodfacts.org"))
    ):
        return None

    request = Request(image_url, headers={"User-Agent": _USER_AGENT})
    try:
        with urlopen(request, timeout=8) as response:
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
