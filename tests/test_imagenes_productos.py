import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import models.imagenes_productos as imagenes


class _ImageResponse:
    headers = {"Content-Type": "image/png"}

    def __init__(self, content, url):
        self.content = content
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def geturl(self):
        return self.url

    def read(self, _limit):
        return self.content


class ImagenesProductosTests(unittest.TestCase):
    def setUp(self):
        with imagenes._api_request_lock:
            imagenes._api_request_times.clear()

    def test_product_lookup_uses_v3_and_prefers_spanish_front_image(self):
        respuesta = {
            "status": "success",
            "product": {
                "selected_images": {
                    "front": {
                        "display": {
                            "en": "https://images.openfoodfacts.org/front_en.jpg",
                            "es": "https://images.openfoodfacts.org/front_es.jpg",
                        }
                    }
                }
            },
        }

        with patch.object(imagenes, "_get_json", return_value=respuesta) as get_json:
            url = imagenes._find_image_url("1234567890123")

        self.assertEqual(url, "https://images.openfoodfacts.org/front_es.jpg")
        requested_url = get_json.call_args.args[0]
        self.assertIn("/api/v3/product/1234567890123?", requested_url)
        self.assertNotIn("search_terms", requested_url)
        self.assertNotIn("product_name", requested_url)

    def test_missing_barcode_does_not_make_an_api_request(self):
        with patch.object(imagenes, "_get_json") as get_json:
            self.assertIsNone(imagenes._find_image_url(""))
        get_json.assert_not_called()

    def test_product_api_rate_limit_is_enforced(self):
        with patch.object(imagenes.time, "monotonic", return_value=100):
            self.assertTrue(
                all(imagenes._permitir_consulta_producto() for _ in range(15))
            )
            self.assertFalse(imagenes._permitir_consulta_producto())

    def test_image_is_downloaded_once_and_reused_from_cache(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (2, 2), color="red").save(image_buffer, format="PNG")
        response = _ImageResponse(
            image_buffer.getvalue(),
            "https://images.openfoodfacts.org/front_es.png",
        )

        with tempfile.TemporaryDirectory() as cache_dir:
            with patch.object(imagenes, "_CACHE_DIR", Path(cache_dir)):
                with patch.object(
                    imagenes,
                    "_find_image_url",
                    return_value="https://images.openfoodfacts.org/front_es.png",
                ) as find_image:
                    with patch.object(imagenes, "urlopen", return_value=response) as download:
                        first_path = imagenes.obtener_imagen_producto(
                            "1234567890123", "Producto"
                        )
                        second_path = imagenes.obtener_imagen_producto(
                            "1234567890123", "Producto"
                        )

            self.assertEqual(first_path, second_path)
            self.assertTrue(first_path.is_file())
            find_image.assert_called_once_with("1234567890123")
            download.assert_called_once()

    def test_rejects_redirects_outside_open_food_facts(self):
        response = _ImageResponse(b"not an image", "https://example.com/image.png")

        with tempfile.TemporaryDirectory() as cache_dir:
            with patch.object(imagenes, "_CACHE_DIR", Path(cache_dir)):
                with patch.object(
                    imagenes,
                    "_find_image_url",
                    return_value="https://images.openfoodfacts.org/front_es.png",
                ):
                    with patch.object(imagenes, "urlopen", return_value=response):
                        self.assertIsNone(
                            imagenes.obtener_imagen_producto(
                                "1234567890123", "Producto"
                            )
                        )

            self.assertEqual(list(Path(cache_dir).iterdir()), [])

    def test_generar_imagen_ia_producto_crea_referencia_visual(self):
        with tempfile.TemporaryDirectory() as cache_dir, tempfile.TemporaryDirectory() as prods_dir:
            with patch.object(imagenes, "_CACHE_DIR", Path(cache_dir)), patch.object(
                imagenes, "_ASSETS_PRODUCTOS_DIR", Path(prods_dir)
            ):
                ruta = imagenes.generar_imagen_ia_producto(
                    "7809999000111",
                    "Café Molido Selección 250g",
                    categoria="Abarrotes",
                    descripcion="Café tostado natural",
                    forzar=True,
                )
                self.assertIsNotNone(ruta)
                self.assertTrue(ruta.is_file())
                with Image.open(ruta) as img:
                    self.assertEqual(img.size, (480, 480))


if __name__ == "__main__":
    unittest.main()
