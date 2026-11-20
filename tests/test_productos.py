import unittest
import psycopg2
from models.productos import GestorProductos, CATEGORIAS_PRODUCTO


class _MockConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _MockCursor:
    def __init__(self):
        self.executed = []
        self.fetchone_queue = []
        self.fetchall_queue = []
        self.rowcount = 1
        self.raise_on_execute = None

    def execute(self, sql, params=None):
        if self.raise_on_execute:
            raise self.raise_on_execute
        self.executed.append((sql.strip(), params))

    def fetchone(self):
        if self.fetchone_queue:
            return self.fetchone_queue.pop(0)
        return None

    def fetchall(self):
        if self.fetchall_queue:
            return self.fetchall_queue.pop(0)
        return []


class ProductosTests(unittest.TestCase):
    def setUp(self):
        self.conn = _MockConnection()
        self.cur = _MockCursor()
        self.gestor = GestorProductos(self.conn, self.cur)

    def test_crear_producto_con_stock_inicial_registra_movimiento(self):
        exito, msg = self.gestor.crear_producto_db(
            "7801234567890",
            "Arroz Grado 1",
            "1 kg",
            1000,
            1500,
            20,
            5,
            CATEGORIAS_PRODUCTO[0],
        )
        self.assertTrue(exito)
        self.assertIn("Arroz Grado 1", msg)
        self.assertEqual(len(self.cur.executed), 2)
        self.assertIn("INSERT INTO productos", self.cur.executed[0][0])
        self.assertIn("INSERT INTO movimientos_stock", self.cur.executed[1][0])
        self.assertEqual(self.conn.commits, 1)

    def test_crear_producto_rechaza_precio_venta_menor_a_compra(self):
        exito, msg = self.gestor.crear_producto_db(
            "7801234567890",
            "Arroz",
            "",
            1500,
            1200,
            10,
            2,
            CATEGORIAS_PRODUCTO[0],
        )
        self.assertFalse(exito)
        self.assertIn("menor que el precio de compra", msg)
        self.assertEqual(self.conn.commits, 0)

    def test_crear_producto_rechaza_categoria_invalida(self):
        exito, msg = self.gestor.crear_producto_db(
            "7801234567890",
            "Arroz",
            "",
            1000,
            1500,
            10,
            2,
            "Categoría Inexistente",
        )
        self.assertFalse(exito)
        self.assertIn("categoría válida", msg)

    def test_buscar_producto_por_nombre_exacto_unico(self):
        self.cur.fetchone_queue = [None]
        self.cur.fetchall_queue = [
            [("780111", "Leche Entera", "1L", 800, 1200, 15, 3, "Lácteos y huevos")]
        ]
        prod = self.gestor.buscar_producto("Leche Entera")
        self.assertIsNotNone(prod)
        self.assertEqual(prod["codigo_barra"], "780111")
        self.assertEqual(prod["stock_actual"], 15)

    def test_actualizar_producto_incluye_stock_minimo_y_categoria(self):
        self.cur.rowcount = 1
        exito, _ = self.gestor.actualizar_producto_db(
            "780111",
            "Leche Descremada",
            "1L Sin Lactosa",
            900,
            1350,
            stock_minimo=6,
            categoria="Lácteos y huevos",
        )
        self.assertTrue(exito)
        self.assertEqual(self.conn.commits, 1)
        sql, params = self.cur.executed[-1]
        self.assertIn("stock_minimo=%s", sql)
        self.assertIn("categoria=%s", sql)
        self.assertEqual(params, ("Leche Descremada", "1L Sin Lactosa", 900.0, 1350.0, 6, "Lácteos y huevos", "780111"))

    def test_eliminar_producto_inexistente_hace_rollback(self):
        self.cur.rowcount = 0
        exito, msg = self.gestor.eliminar_producto_db("NO_EXISTE")
        self.assertFalse(exito)
        self.assertIn("no existe", msg)
        self.assertEqual(self.conn.rollbacks, 1)
        self.assertEqual(self.conn.commits, 0)

    def test_error_base_datos_hace_rollback(self):
        self.cur.raise_on_execute = psycopg2.OperationalError("Fallo de red")
        exito, _ = self.gestor.eliminar_producto_db("780111")
        self.assertFalse(exito)
        self.assertEqual(self.conn.rollbacks, 1)


if __name__ == "__main__":
    unittest.main()
