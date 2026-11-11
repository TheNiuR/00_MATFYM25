from datetime import datetime, timedelta
from tabulate import tabulate


def _normalizar_periodo(fecha_inicio_str, fecha_fin_str):
    fecha_inicio = datetime.strptime(fecha_inicio_str, '%d/%m/%Y').date()
    fecha_fin = datetime.strptime(fecha_fin_str, '%d/%m/%Y').date()
    if fecha_inicio > fecha_fin:
        raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")
    return fecha_inicio, fecha_fin


class GestorReportes:
    def __init__(self, cursor):
        self.cursor = cursor

    # --- MÉTODOS DE DATOS (Usados por GUI y Consola) ---
    def obtener_balance_db(self, fecha_inicio_str, fecha_fin_str):
        d_i, d_f = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        
        self.cursor.execute("SELECT fn_calcular_ganancias(%s, %s)", (d_i, d_f))
        ganancia = float(self.cursor.fetchone()[0] or 0)
        
        self.cursor.execute("SELECT fn_calcular_perdidas_mermas(%s, %s)", (d_i, d_f))
        perdida = float(self.cursor.fetchone()[0] or 0)
        
        return ganancia, perdida, (ganancia - perdida)

    def obtener_resumen_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
        fecha_fin_exclusiva = fecha_fin + timedelta(days=1)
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

    def obtener_ventas_diarias_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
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

    def obtener_ventas_diarias_db(self):
        sql = "SELECT TO_CHAR(fecha, 'DD/MM/YYYY'), num_ventas, total_ingresos FROM v_ventas_diarias LIMIT 10"
        self.cursor.execute(sql)
        return self.cursor.fetchall()

    def obtener_mas_vendidos_db(self):
        self.cursor.execute("SELECT * FROM v_productos_mas_vendidos")
        return self.cursor.fetchall()

    def obtener_mas_vendidos_periodo_db(self, fecha_inicio_str, fecha_fin_str):
        fecha_inicio, fecha_fin = _normalizar_periodo(fecha_inicio_str, fecha_fin_str)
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

    def obtener_bajo_stock_db(self):
        self.cursor.execute("SELECT * FROM v_productos_bajo_stock")
        return self.cursor.fetchall()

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
        self.cursor.execute(sql, tuple(parametros))
        return self.cursor.fetchall()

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
        self.cursor.execute(sql, tuple(parametros))
        return self.cursor.fetchall()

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
        self.reporte_generico(self.obtener_ventas_diarias_db(), ["Fecha", "N.Ventas", "Ingresos"], "VENTAS DIARIAS")

    def mas_vendidos(self):
        self.reporte_generico(self.obtener_mas_vendidos_db(), ["Cod", "Prod", "Cant", "Total"], "TOP PRODUCTOS")

    def bajo_stock(self):
        self.reporte_generico(self.obtener_bajo_stock_db(), ["Cod", "Prod", "Actual", "Min", "Falta"], "ALERTA STOCK")

    def mermas(self):
        self.reporte_generico(
            self.obtener_mermas_db(),
            ["Fecha", "Código", "Producto", "Cantidad", "Motivo", "Pérdida", "Detalle"],
            "REGISTRO DE MERMAS",
        )