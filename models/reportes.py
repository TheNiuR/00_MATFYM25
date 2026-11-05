from datetime import datetime
from tabulate import tabulate

class GestorReportes:
    def __init__(self, cursor):
        self.cursor = cursor

    # --- MÉTODOS DE DATOS (Usados por GUI y Consola) ---
    def obtener_balance_db(self, fecha_inicio_str, fecha_fin_str):
        d_i = datetime.strptime(fecha_inicio_str, '%d/%m/%Y').date()
        d_f = datetime.strptime(fecha_fin_str, '%d/%m/%Y').date()
        
        self.cursor.execute("SELECT fn_calcular_ganancias(%s, %s)", (d_i, d_f))
        ganancia = float(self.cursor.fetchone()[0] or 0)
        
        self.cursor.execute("SELECT fn_calcular_perdidas_mermas(%s, %s)", (d_i, d_f))
        perdida = float(self.cursor.fetchone()[0] or 0)
        
        return ganancia, perdida, (ganancia - perdida)

    def obtener_ventas_diarias_db(self):
        sql = "SELECT TO_CHAR(fecha, 'DD/MM/YYYY'), num_ventas, total_ingresos FROM v_ventas_diarias LIMIT 10"
        self.cursor.execute(sql)
        return self.cursor.fetchall()

    def obtener_mas_vendidos_db(self):
        self.cursor.execute("SELECT * FROM v_productos_mas_vendidos")
        return self.cursor.fetchall()

    def obtener_bajo_stock_db(self):
        self.cursor.execute("SELECT * FROM v_productos_bajo_stock")
        return self.cursor.fetchall()

    def obtener_mermas_db(self):
        sql = """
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
        ORDER BY m.fecha_registro DESC, m.id_merma DESC
        """
        self.cursor.execute(sql)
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