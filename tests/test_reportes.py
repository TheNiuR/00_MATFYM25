import unittest
import psycopg2
from models.reportes import GestorReportes, _normalizar_periodo
from gui import _parsear_precio_clp, _formatear_precio_clp


class _MockConnection:
    def __init__(self):
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1


class _MockCursor:
    def __init__(self, connection):
        self.connection = connection
        self.fetchone_queue = []
        self.fetchall_queue = []
        self.raise_error = None

    def execute(self, _sql, _params=None):
        if self.raise_error:
            raise self.raise_error

    def fetchone(self):
        return self.fetchone_queue.pop(0)

    def fetchall(self):
        return self.fetchall_queue.pop(0)


class ReportesYFormatoTests(unittest.TestCase):
    def test_normalizar_periodo_rechaza_rango_invertido(self):
        with self.assertRaises(ValueError):
            _normalizar_periodo("20/11/2026", "10/11/2026")

    def test_obtener_balance_calcula_neto(self):
        conn = _MockConnection()
        cur = _MockCursor(conn)
        cur.fetchone_queue = [(25000,), (5000,)]
        reps = GestorReportes(cur, conn)

        ganancia, perdida, neto = reps.obtener_balance_db("01/11/2026", "19/11/2026")

        self.assertEqual(ganancia, 25000.0)
        self.assertEqual(perdida, 5000.0)
        self.assertEqual(neto, 20000.0)

    def test_error_sql_en_reportes_ejecuta_rollback_automatico(self):
        conn = _MockConnection()
        cur = _MockCursor(conn)
        cur.raise_error = psycopg2.DatabaseError("Error en vista")
        reps = GestorReportes(cur, conn)

        with self.assertRaises(psycopg2.DatabaseError):
            reps.obtener_bajo_stock_db()

        self.assertEqual(conn.rollbacks, 1)

    def test_parsear_y_formatear_precio_clp(self):
        self.assertEqual(_parsear_precio_clp("$1.900 CLP"), 1900)
        self.assertEqual(_parsear_precio_clp("2500"), 2500)
        self.assertEqual(_formatear_precio_clp(1900), "$1.900 CLP")
        with self.assertRaises(ValueError):
            _parsear_precio_clp("0")
        with self.assertRaises(ValueError):
            _parsear_precio_clp("19,50")

    def test_obtener_historial_y_detalle_venta(self):
        conn = _MockConnection()
        cur = _MockCursor(conn)
        cur.fetchall_queue = [
            [(15, "19/11/2026 14:30", "TARJETA", 3, "Arroz (x2), Leche (x1)", 4200.0)]
        ]
        reps = GestorReportes(cur, conn)

        historial = reps.obtener_historial_ventas_db("01/11/2026", "19/11/2026")
        self.assertEqual(len(historial), 1)
        self.assertEqual(historial[0][0], 15)

        cur.fetchone_queue = [(15, "19/11/2026 14:30:00", "TARJETA", 4200.0)]
        cur.fetchall_queue = [
            [
                ("7801", "Arroz", 2, 1500.0, 3000.0),
                ("7802", "Leche", 1, 1200.0, 1200.0),
            ]
        ]
        encabezado, items = reps.obtener_detalle_venta_db("#000015")
        self.assertEqual(encabezado["id_venta"], 15)
        self.assertEqual(encabezado["metodo_pago"], "TARJETA")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["nombre"], "Arroz")
        self.assertEqual(items[0]["subtotal"], 3000.0)


if __name__ == "__main__":
    unittest.main()
