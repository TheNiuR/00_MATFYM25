import unittest
from decimal import Decimal
from models.ventas import (
    GestorVentas,
    calcular_desglose_iva,
    generar_texto_boleta,
    generar_html_boleta,
)


class _MockConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _MockCursor:
    def __init__(self, stocks_por_codigo, id_venta=42):
        self.stocks_por_codigo = stocks_por_codigo
        self.id_venta = id_venta
        self.executed = []
        self._last_result = None

    def execute(self, sql, params=None):
        self.executed.append((sql.strip(), params))
        if "SELECT stock_actual FROM productos" in sql:
            codigo = params[0]
            stock = self.stocks_por_codigo.get(codigo)
            self._last_result = (stock,) if stock is not None else None
        elif "INSERT INTO ventas" in sql:
            self._last_result = (self.id_venta,)
        else:
            self._last_result = None

    def fetchone(self):
        res = self._last_result
        self._last_result = None
        return res


class VentasTests(unittest.TestCase):
    def test_procesar_venta_exitosa_bloquea_en_orden_y_confirma(self):
        conn = _MockConnection()
        cur = _MockCursor({"B200": 10, "A100": 5}, id_venta=101)
        gestor = GestorVentas(conn, cur, None)

        carrito = [
            {"codigo_barra": "B200", "nombre": "Prod B", "cantidad": 2, "precio_unitario": 1000, "subtotal": 2000},
            {"codigo_barra": "A100", "nombre": "Prod A", "cantidad": 1, "precio_unitario": 1500, "subtotal": 1500},
        ]

        exito, resultado = gestor.procesar_venta_db(carrito, Decimal("3500"), "EFECTIVO")

        self.assertTrue(exito)
        self.assertEqual(resultado, 101)
        self.assertEqual(conn.commits, 1)
        self.assertEqual(conn.rollbacks, 0)
        # Verificar bloqueo FOR UPDATE en orden alfabético (A100 antes que B200)
        codigos_bloqueados = [
            params[0]
            for sql, params in cur.executed
            if "FOR UPDATE" in sql
        ]
        self.assertEqual(codigos_bloqueados, ["A100", "B200"])

    def test_procesar_venta_acumula_duplicados_y_detecta_falta_de_stock(self):
        conn = _MockConnection()
        cur = _MockCursor({"A100": 3})
        gestor = GestorVentas(conn, cur, None)

        carrito = [
            {"codigo_barra": "A100", "cantidad": 2, "precio_unitario": 1000, "subtotal": 2000},
            {"codigo_barra": "A100", "cantidad": 2, "precio_unitario": 1000, "subtotal": 2000},
        ]

        exito, msg = gestor.procesar_venta_db(carrito, 4000, "TARJETA")

        self.assertFalse(exito)
        self.assertIn("Stock insuficiente", msg)
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)

    def test_procesar_venta_rechaza_metodo_pago_invalido(self):
        conn = _MockConnection()
        cur = _MockCursor({"A100": 10})
        gestor = GestorVentas(conn, cur, None)
        carrito = [{"codigo_barra": "A100", "cantidad": 1, "precio_unitario": 1000, "subtotal": 1000}]

        exito, msg = gestor.procesar_venta_db(carrito, 1000, "CHEQUE")

        self.assertFalse(exito)
        self.assertIn("método de pago", msg.lower())
        self.assertEqual(conn.rollbacks, 1)

    def test_procesar_venta_rechaza_desajuste_de_total(self):
        conn = _MockConnection()
        cur = _MockCursor({"A100": 10})
        gestor = GestorVentas(conn, cur, None)
        carrito = [{"codigo_barra": "A100", "cantidad": 2, "precio_unitario": 1000, "subtotal": 2000}]

        exito, msg = gestor.procesar_venta_db(carrito, 1900, "EFECTIVO")

        self.assertFalse(exito)
        self.assertIn("total no coincide", msg.lower())
        self.assertEqual(conn.rollbacks, 1)

    def test_generar_boleta_texto_y_html_incluye_desglose_y_productos(self):
        neto, iva, total = calcular_desglose_iva(11900)
        self.assertEqual(neto, 10000)
        self.assertEqual(iva, 1900)
        self.assertEqual(total, 11900)

        items = [
            {
                "codigo_barra": "780100",
                "nombre": "Café Molido",
                "cantidad": 2,
                "precio_unitario": 5950,
                "subtotal": 11900,
            }
        ]
        texto = generar_texto_boleta(
            id_venta=77,
            carrito=items,
            total=11900,
            metodo_pago="EFECTIVO",
            fecha_hora="19/11/2026 14:55:00",
            cliente="12.345.678-9",
            monto_recibido=15000,
            vuelto=3100,
        )
        self.assertIn("#000077", texto)
        self.assertIn("Café Molido", texto)
        self.assertIn("12.345.678-9", texto)
        self.assertIn("$10.000 CLP", texto)
        self.assertIn("$1.900 CLP", texto)
        self.assertIn("$11.900 CLP", texto)
        self.assertIn("$3.100 CLP", texto)

        html_doc = generar_html_boleta(
            id_venta=77,
            carrito=items,
            total=11900,
            metodo_pago="EFECTIVO",
            fecha_hora="19/11/2026 14:55:00",
            cliente="12.345.678-9",
            monto_recibido=15000,
            vuelto=3100,
            auto_print=True,
        )
        self.assertIn("window.print()", html_doc)
        self.assertIn("Café Molido", html_doc)
        self.assertIn("#000077", html_doc)


if __name__ == "__main__":
    unittest.main()
