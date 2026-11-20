from datetime import datetime, timedelta
import psycopg2
from tabulate import tabulate


def _normalizar_periodo(fecha_inicio_str, fecha_fin_str):
    fecha_inicio = datetime.strptime(str(fecha_inicio_str).strip(), '%d/%m/%Y').date()
    fecha_fin = datetime.strptime(str(fecha_fin_str).strip(), '%d/%m/%Y').date()
    if fecha_inicio > fecha_fin:
        raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")
    return fecha_inicio, fecha_fin


class GestorReportes:
    def __init__(self, cursor, connection=None):
        self.cursor = cursor
        self.connection = connection if connection is not None else getattr(cursor, "connection", None)

    def _rollback(self):
        if self.connection is not None:
            try:
                self.connection.rollback()
            except Exception:
                pass

    # --- MÉTODOS DE DATOS (Usados por GUI y Consola) ---
    def obtener_balance_db(self, fecha_inicio_str, fecha_fin_str):
        d_i, d_f = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        try:
            self.cursor.execute("SELECT fn_calcular_ganancias(%s, %s)", (d_i, d_f))
            ganancia = float(self.cursor.fetchone()[0] or 0)

            self.cursor.execute("SELECT fn_calcular_perdidas_mermas(%s, %s)", (d_i, d_f))
            perdida = float(self.cursor.fetchone()[0] or 0)

            return ganancia, perdida, (ganancia - perdida)
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_resumen_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        fecha_fin_exclusiva = fecha_fin + timedelta(days=1)
        try:
            self.cursor.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM((
                        SELECT SUM(d.cantidad)
                        FROM detalle_ventas AS d
                        WHERE d.id_venta = v.id_venta
                    )), 0),
                    COALESCE(SUM(v.total_venta), 0)
                FROM ventas AS v
                WHERE v.fecha_hora >= %s AND v.fecha_hora < %s
                """,
                (fecha_inicio, fecha_fin_exclusiva),
            )
            ventas, productos, recaudado = self.cursor.fetchone()
            self.cursor.execute("SELECT COUNT(*) FROM v_productos_bajo_stock")
            stock_bajo = self.cursor.fetchone()[0]
            return int(ventas), int(productos), float(recaudado), int(stock_bajo)
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_ventas_diarias_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        try:
            self.cursor.execute(
                """
                SELECT TO_CHAR(fecha, 'DD/MM/YYYY'), num_ventas, total_ingresos
                FROM v_ventas_diarias
                WHERE fecha >= %s AND fecha < %s
                ORDER BY fecha
                """,
                (fecha_inicio, fecha_fin + timedelta(days=1)),
            )
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_ventas_diarias_db(self):
        try:
            sql = "SELECT TO_CHAR(fecha, 'DD/MM/YYYY'), num_ventas, total_ingresos FROM v_ventas_diarias LIMIT 10"
            self.cursor.execute(sql)
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_mas_vendidos_db(self):
        try:
            self.cursor.execute("SELECT * FROM v_productos_mas_vendidos")
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_mas_vendidos_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        try:
            self.cursor.execute(
                """
                SELECT
                    p.codigo_barra,
                    p.nombre,
                    SUM(dv.cantidad) AS total_vendido,
                    SUM(dv.subtotal) AS ingresos_generados
                FROM ventas AS v
                JOIN detalle_ventas AS dv ON dv.id_venta = v.id_venta
                JOIN productos AS p ON p.codigo_barra = dv.codigo_barra
                WHERE v.fecha_hora >= %s AND v.fecha_hora < %s
                GROUP BY p.codigo_barra, p.nombre
                ORDER BY total_vendido DESC, p.nombre
                """,
                (fecha_inicio, fecha_fin + timedelta(days=1)),
            )
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_bajo_stock_db(self):
        try:
            self.cursor.execute("SELECT * FROM v_productos_bajo_stock")
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_mermas_db(self, fecha_inicio_str=None, fecha_fin_str=None):
        filtros = []
        parametros = []
        if fecha_inicio_str or fecha_fin_str:
            if not fecha_inicio_str or not fecha_fin_str:
                raise ValueError("Indique ambas fechas para filtrar las mermas.")
            fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
            filtros.append("m.fecha_registro >= %s AND m.fecha_registro < %s")
            parametros.extend((fecha_inicio, fecha_fin + timedelta(days=1)))
        where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        sql = f"""
        SELECT
            TO_CHAR(m.fecha_registro, 'DD/MM/YYYY HH24:MI'),
            m.codigo_barra,
            p.nombre,
            m.cantidad,
            m.motivo,
            m.valor_perdida,
            COALESCE(m.detalle_merma, '')
        FROM mermas_perdidas AS m
        JOIN productos AS p ON p.codigo_barra = m.codigo_barra
        {where}
        ORDER BY m.fecha_registro DESC, m.id_merma DESC
        """
        try:
            self.cursor.execute(sql, tuple(parametros))
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_movimientos_stock_db(self, fecha_inicio_str=None, fecha_fin_str=None):
        filtros = []
        parametros = []
        if fecha_inicio_str or fecha_fin_str:
            if not fecha_inicio_str or not fecha_fin_str:
                raise ValueError("Indique ambas fechas para filtrar los movimientos.")
            fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
            filtros.append("m.fecha_hora >= %s AND m.fecha_hora < %s")
            parametros.extend((fecha_inicio, fecha_fin + timedelta(days=1)))

        where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        sql = f"""
        SELECT
            TO_CHAR(m.fecha_hora, 'DD/MM/YYYY HH24:MI'),
            m.codigo_barra,
            COALESCE(p.nombre, 'Producto eliminado'),
            m.tipo_movimiento,
            m.cantidad,
            m.usuario,
            COALESCE(m.observaciones, '')
        FROM movimientos_stock AS m
        LEFT JOIN productos AS p ON p.codigo_barra = m.codigo_barra
        {where}
        ORDER BY m.fecha_hora DESC NULLS LAST, m.id_movimiento DESC
        LIMIT 500
        """
        try:
            self.cursor.execute(sql, tuple(parametros))
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_historial_ventas_db(self, fecha_inicio_str=None, fecha_fin_str=None):
        filtros = []
        parametros = []
        if fecha_inicio_str or fecha_fin_str:
            if not fecha_inicio_str or not fecha_fin_str:
                raise ValueError("Indique ambas fechas para filtrar el historial de ventas.")
            fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
            filtros.append("v.fecha_hora >= %s AND v.fecha_hora < %s")
            parametros.extend((fecha_inicio, fecha_fin + timedelta(days=1)))

        where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        sql = f"""
        SELECT
            v.id_venta,
            TO_CHAR(v.fecha_hora, 'DD/MM/YYYY HH24:MI'),
            v.metodo_pago,
            COALESCE(SUM(dv.cantidad), 0) AS total_unidades,
            COALESCE(
                STRING_AGG(
                    COALESCE(p.nombre, dv.codigo_barra) || ' (x' || dv.cantidad || ')',
                    ', '
                    ORDER BY COALESCE(p.nombre, dv.codigo_barra)
                ),
                ''
            ) AS resumen_productos,
            v.total_venta
        FROM ventas AS v
        LEFT JOIN detalle_ventas AS dv ON dv.id_venta = v.id_venta
        LEFT JOIN productos AS p ON p.codigo_barra = dv.codigo_barra
        {where}
        GROUP BY v.id_venta, v.fecha_hora, v.metodo_pago, v.total_venta
        ORDER BY v.fecha_hora DESC NULLS LAST, v.id_venta DESC
        LIMIT 500
        """
        try:
            self.cursor.execute(sql, tuple(parametros))
            return self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

    def obtener_detalle_venta_db(self, id_venta):
        try:
            id_venta_int = int(str(id_venta).strip().lstrip("#"))
        except (TypeError, ValueError):
            raise ValueError("El identificador de la venta no es válido.")

        try:
            self.cursor.execute(
                """
                SELECT
                    id_venta,
                    TO_CHAR(fecha_hora, 'DD/MM/YYYY HH24:MI:SS'),
                    metodo_pago,
                    total_venta
                FROM ventas
                WHERE id_venta = %s
                """,
                (id_venta_int,),
            )
            venta = self.cursor.fetchone()
            if not venta:
                return None, []

            self.cursor.execute(
                """
                SELECT
                    dv.codigo_barra,
                    COALESCE(p.nombre, 'Producto eliminado'),
                    dv.cantidad,
                    dv.precio_unitario,
                    dv.subtotal
                FROM detalle_ventas AS dv
                LEFT JOIN productos AS p ON p.codigo_barra = dv.codigo_barra
                WHERE dv.id_venta = %s
                ORDER BY COALESCE(p.nombre, dv.codigo_barra)
                """,
                (id_venta_int,),
            )
            filas_detalle = self.cursor.fetchall()
        except psycopg2.Error:
            self._rollback()
            raise

        encabezado = {
            "id_venta": int(venta[0]),
            "fecha_hora": str(venta[1] or ""),
            "metodo_pago": str(venta[2] or ""),
            "total_venta": float(venta[3] or 0),
        }
        items = [
            {
                "codigo_barra": str(fila[0] or ""),
                "nombre": str(fila[1] or ""),
                "cantidad": int(fila[2] or 0),
                "precio_unitario": float(fila[3] or 0),
                "subtotal": float(fila[4] or 0),
            }
            for fila in filas_detalle
        ]
        return encabezado, items

    # --- MÉTODOS DE CONSOLA ---
    def calcular_ganancias(self):
        fi = input("Fecha inicio (DD/MM/YYYY): ").strip()
        ff = input("Fecha fin (DD/MM/YYYY): ").strip()
        try:
            ganancia, perdida, neto = self.obtener_balance_db(fi, ff)
            print(f"\nGanancias: ${ganancia:,.0f}")
            print(f"Pérdidas:  ${perdida:,.0f}")
            print(f"NETO:      ${neto:,.0f}")
        except Exception as e:
            print(f"✗ Error (Verifique formato DD/MM/YYYY): {e}")

    def reporte_generico(self, data, headers, titulo):
        if data:
            print(f"\n--- {titulo} ---")
            print(tabulate(data, headers=headers, tablefmt="grid"))
        else:
            print("\nNo hay datos para mostrar")

    def ventas_diarias(self):
        try:
            self.reporte_generico(self.obtener_ventas_diarias_db(), ["Fecha", "N.Ventas", "Ingresos"], "VENTAS DIARIAS")
        except psycopg2.Error as e:
            print(f"✗ Error al consultar ventas diarias: {e}")

    def mas_vendidos(self):
        try:
            self.reporte_generico(self.obtener_mas_vendidos_db(), ["Cod", "Prod", "Cant", "Total"], "TOP PRODUCTOS")
        except psycopg2.Error as e:
            print(f"✗ Error al consultar productos más vendidos: {e}")

    def bajo_stock(self):
        try:
            self.reporte_generico(self.obtener_bajo_stock_db(), ["Cod", "Prod", "Actual", "Min", "Falta"], "ALERTA STOCK")
        except psycopg2.Error as e:
            print(f"✗ Error al consultar stock bajo: {e}")

    def mermas(self):
        try:
            self.reporte_generico(
                self.obtener_mermas_db(),
                ["Fecha", "Código", "Producto", "Cantidad", "Motivo", "Pérdida", "Detalle"],
                "REGISTRO DE MERMAS",
            )
        except psycopg2.Error as e:
            print(f"✗ Error al consultar mermas: {e}")

    def movimientos_stock(self):
        try:
            self.reporte_generico(
                self.obtener_movimientos_stock_db(),
                ["Fecha", "Código", "Producto", "Tipo", "Cantidad", "Usuario", "Observación"],
                "MOVIMIENTOS DE STOCK",
            )
        except psycopg2.Error as e:
            print(f"✗ Error al consultar movimientos de stock: {e}")

    def historial_ventas(self):
        from models.ventas import generar_texto_boleta
        try:
            ventas = self.obtener_historial_ventas_db()
            self.reporte_generico(
                ventas,
                ["N° Boleta", "Fecha", "Pago", "Unid.", "Productos", "Total"],
                "HISTORIAL DE VENTAS",
            )
            if not ventas:
                return
            id_input = input("\nIngrese N° de Boleta para ver su detalle (o Enter para volver): ").strip()
            if not id_input:
                return
            encabezado, items = self.obtener_detalle_venta_db(id_input)
            if not encabezado:
                print("✗ No se encontró la boleta indicada.")
                return
            print(
                "\n"
                + generar_texto_boleta(
                    encabezado["id_venta"],
                    items,
                    encabezado["total_venta"],
                    encabezado["metodo_pago"],
                    fecha_hora=encabezado["fecha_hora"],
                )
                + "\n"
            )
        except (ValueError, psycopg2.Error) as e:
            print(f"✗ Error al consultar historial de ventas: {e}")