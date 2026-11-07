import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
import psycopg2
from models.conexion import Database
from models.productos import GestorProductos, CATEGORIAS_PRODUCTO
from models.ventas import GestorVentas
from models.inventario import GestorInventario
from models.reportes import GestorReportes

class AplicacionGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Sistema de Gestión POS & Inventario (Supabase)")
        self.root.geometry("950x620")
        self.root.minsize(900, 560)

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background="#f5f7fa")
        style.configure("TLabelframe", background="#f5f7fa")
        style.configure("TLabelframe.Label", background="#f5f7fa")
        style.configure("TButton", padding=(10, 8), font=("Segoe UI", 9))
        style.configure("Treeview", rowheight=28)

        # 1. Conectar BD e inicializar gestores
        self.db = Database()
        self.db.conectar()
        self.prods = GestorProductos(self.db.connection, self.db.cursor)
        self.ventas = GestorVentas(self.db.connection, self.db.cursor, self.prods)
        self.inv = GestorInventario(self.db.connection, self.db.cursor, self.prods)
        self.reps = GestorReportes(self.db.cursor)

        self.carrito = []
        self.total_venta = 0.0

        # Configurar cierre limpio de la conexión
        self.root.protocol("WM_DELETE_WINDOW", self.al_cerrar)

        # 2. Crear Pestañas (Notebook)
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)

        self.tab_pos = ttk.Frame(self.notebook)
        self.tab_prods = ttk.Frame(self.notebook)
        self.tab_inv = ttk.Frame(self.notebook)
        self.tab_reps = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_pos, text="🛒 Punto de Venta")
        self.notebook.add(self.tab_prods, text="📦 Productos")
        self.notebook.add(self.tab_inv, text="🔄 Movimientos / Mermas")
        self.notebook.add(self.tab_reps, text="📊 Reportes")

        self._construir_tab_pos()
        self._construir_tab_productos()
        self._construir_tab_inventario()
        self._construir_tab_reportes()

    # ==========================================
    # PESTAÑA 1: PUNTO DE VENTA
    # ==========================================
    def _construir_tab_pos(self):
        frame_top = ttk.LabelFrame(self.tab_pos, text="Agregar al Carrito", padding=10)
        frame_top.pack(fill='x', padx=10, pady=5)

        ttk.Label(frame_top, text="Código de Barra:").grid(row=0, column=0, padx=5, pady=5)
        self.pos_codigo = ttk.Entry(frame_top, width=20)
        self.pos_codigo.grid(row=0, column=1, padx=5, pady=5)
        self.pos_codigo.bind("<Return>", self._pos_agregar_al_presionar_enter)

        ttk.Label(frame_top, text="Cantidad:").grid(row=0, column=2, padx=5, pady=5)
        self.pos_cantidad = ttk.Entry(frame_top, width=10)
        self.pos_cantidad.insert(0, "1")
        self.pos_cantidad.grid(row=0, column=3, padx=5, pady=5)

        ttk.Button(frame_top, text="Agregar Producto", command=self.pos_agregar_item).grid(row=0, column=4, padx=10, pady=5)
        ttk.Button(frame_top, text="Vaciar Carrito", command=self.pos_limpiar).grid(row=0, column=5, padx=5, pady=5)

        # Tabla Carrito
        cols = ("Código", "Nombre", "Cant", "P. Unitario", "Subtotal")
        self.tree_pos = ttk.Treeview(self.tab_pos, columns=cols, show='headings', height=14)
        for c in cols:
            self.tree_pos.heading(c, text=c)
            self.tree_pos.column(c, width=150, anchor='center')
        self.tree_pos.pack(fill='both', expand=True, padx=10, pady=5)

        # Panel Inferior de Pago
        frame_bot = ttk.Frame(self.tab_pos, padding=10)
        frame_bot.pack(fill='x', padx=10, pady=5)

        self.lbl_total = ttk.Label(frame_bot, text="TOTAL: $0 CLP", font=("Arial", 16, "bold"))
        self.lbl_total.pack(side='left', padx=10)

        ttk.Button(frame_bot, text="Finalizar Venta", command=self.pos_finalizar).pack(side='right', padx=10)
        self.pos_metodo = ttk.Combobox(frame_bot, values=["EFECTIVO", "TARJETA", "TRANSFERENCIA"], state="readonly", width=15)
        self.pos_metodo.set("EFECTIVO")
        self.pos_metodo.pack(side='right', padx=10)
        ttk.Label(frame_bot, text="Método de Pago:").pack(side='right')

    def pos_agregar_item(self):
        codigo = self.pos_codigo.get().strip()
        try:
            cant = int(self.pos_cantidad.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Ingrese una cantidad numérica válida.")
            return

        prod = self.prods.buscar_producto(codigo)
        if not prod:
            messagebox.showwarning(
                "No encontrado",
                "No se encontró un producto único. Ingrese su código de barras o el nombre exacto.",
            )
            return
        codigo = prod['codigo_barra']
        if cant <= 0:
            messagebox.showwarning("Cantidad inválida", "La cantidad debe ser mayor a cero.")
            return

        for item in self.carrito:
            if item['codigo_barra'] == codigo:
                nueva_cantidad = item['cantidad'] + cant
                if nueva_cantidad > prod['stock_actual']:
                    messagebox.showwarning("Stock", f"Stock insuficiente. Disponible: {prod['stock_actual']}")
                    return
                subtotal_nuevo = prod['precio_venta'] * nueva_cantidad
                self.total_venta = self.total_venta - item['subtotal'] + subtotal_nuevo
                item['cantidad'] = nueva_cantidad
                item['subtotal'] = subtotal_nuevo

                for child in self.tree_pos.get_children():
                    values = self.tree_pos.item(child, 'values')
                    if values and values[0] == codigo:
                        self.tree_pos.item(child, values=(codigo, prod['nombre'], nueva_cantidad, f"${prod['precio_venta']:,.0f}", f"${subtotal_nuevo:,.0f}"))
                        break
                self.lbl_total.config(text=f"TOTAL: ${self.total_venta:,.0f} CLP")
                self.pos_codigo.delete(0, 'end')
                return

        if cant > prod['stock_actual']:
            messagebox.showwarning("Stock", f"Stock insuficiente. Disponible: {prod['stock_actual']}")
            return

        subtotal = prod['precio_venta'] * cant
        self.carrito.append({
            'codigo_barra': codigo, 'nombre': prod['nombre'],
            'cantidad': cant, 'precio_unitario': prod['precio_venta'],
            'subtotal': subtotal
        })
        self.total_venta += subtotal
        self.tree_pos.insert("", "end", values=(codigo, prod['nombre'], cant, f"${prod['precio_venta']:,.0f}", f"${subtotal:,.0f}"))
        self.lbl_total.config(text=f"TOTAL: ${self.total_venta:,.0f} CLP")
        self.pos_codigo.delete(0, 'end')

    def _pos_agregar_al_presionar_enter(self, event):
        if event.keysym == "Return":
            self.pos_agregar_item()
            return "break"

    def pos_limpiar(self):
        self.carrito.clear()
        self.total_venta = 0.0
        for item in self.tree_pos.get_children():
            self.tree_pos.delete(item)
        self.lbl_total.config(text="TOTAL: $0 CLP")

    def pos_finalizar(self):
        if not self.carrito:
            messagebox.showwarning("Carrito vacío", "Agregue productos antes de finalizar.")
            return
        exito, res = self.ventas.procesar_venta_db(self.carrito, self.total_venta, self.pos_metodo.get())
        if exito:
            messagebox.showinfo("Venta Exitosa", f"Ticket #{res} registrado.\nTotal pagado: ${self.total_venta:,.0f} CLP")
            self.pos_limpiar()
            self.cargar_tabla_productos()
            self.cargar_movimientos_stock()
        else:
            messagebox.showerror("Error en Venta", res)

    # ==========================================
    # PESTAÑA 2: PRODUCTOS
    # ==========================================
    def _construir_tab_productos(self):
        frame_form = ttk.LabelFrame(self.tab_prods, text="Datos del Producto", padding=10)
        frame_form.pack(fill='x', padx=10, pady=5)

        campos = ["Código", "Nombre", "Descripción", "P. Compra", "P. Venta", "Stock Inicial", "Stock Mín", "Categoría"]
        self.entradas_prod = {}
        for i, campo in enumerate(campos):
            r, c = divmod(i, 4)
            ttk.Label(frame_form, text=campo + ":").grid(row=r, column=c*2, sticky='e', padx=4, pady=4)
            if campo == "Categoría":
                ent = ttk.Combobox(frame_form, width=14, values=CATEGORIAS_PRODUCTO, state="readonly")
                ent.set(CATEGORIAS_PRODUCTO[0])
            else:
                ent = ttk.Entry(frame_form, width=16)
            ent.grid(row=r, column=c*2+1, padx=4, pady=4)
            self.entradas_prod[campo] = ent
        self.entradas_prod["Código"].bind("<Return>", self._enfocar_nombre_producto)

        frame_busqueda = ttk.Frame(self.tab_prods)
        frame_busqueda.pack(fill='x', padx=10, pady=(2, 0))
        ttk.Label(frame_busqueda, text="Buscar por nombre o código:").pack(side='left', padx=5)
        self.prod_busqueda = ttk.Entry(frame_busqueda, width=30)
        self.prod_busqueda.pack(side='left', padx=5)
        self.prod_busqueda.bind("<Return>", self.buscar_productos_desde_entrada)
        ttk.Button(
            frame_busqueda,
            text="Buscar",
            command=lambda: self.cargar_tabla_productos(self.prod_busqueda.get()),
        ).pack(side='left', padx=5)
        ttk.Button(
            frame_busqueda,
            text="Mostrar todos",
            command=lambda: self.limpiar_busqueda_productos(),
        ).pack(side='left', padx=5)

        frame_btns = ttk.Frame(self.tab_prods)
        frame_btns.pack(fill='x', padx=10, pady=5)
        ttk.Button(frame_btns, text="Guardar Nuevo", command=self.gui_agregar_prod).pack(side='left', padx=5)
        ttk.Button(frame_btns, text="Eliminar Seleccionado", command=self.gui_eliminar_prod).pack(side='left', padx=5)
        ttk.Button(frame_btns, text="Refrescar Lista", command=self.cargar_tabla_productos).pack(side='left', padx=5)

        cols = ("Código", "Nombre", "Precio Venta", "Stock", "Categoría")
        self.tree_prods = ttk.Treeview(self.tab_prods, columns=cols, show='headings', height=14)
        for col in cols:
            self.tree_prods.heading(col, text=col)
            self.tree_prods.column(col, width=150, anchor='center')
        self.tree_prods.pack(fill='both', expand=True, padx=10, pady=5)
        self.cargar_tabla_productos()

    def cargar_tabla_productos(self, termino=""):
        for item in self.tree_prods.get_children():
            self.tree_prods.delete(item)
        productos = (
            self.prods.buscar_productos_db(termino)
            if termino.strip()
            else self.prods.obtener_productos_db()
        )
        for r in productos:
            self.tree_prods.insert("", "end", values=(r[0], r[1], f"${float(r[2]):,.0f}", r[3], r[4]))

    def limpiar_busqueda_productos(self):
        self.prod_busqueda.delete(0, 'end')
        self.cargar_tabla_productos()

    def _enfocar_nombre_producto(self, event):
        if event.keysym == "Return":
            self.entradas_prod["Nombre"].focus_set()
            return "break"

    def buscar_productos_desde_entrada(self, event):
        if event.keysym == "Return":
            self.cargar_tabla_productos(self.prod_busqueda.get())
            return "break"

    def gui_agregar_prod(self):
        try:
            e = self.entradas_prod
            exito, msg = self.prods.crear_producto_db(
                e["Código"].get().strip(), e["Nombre"].get().strip(), e["Descripción"].get().strip(),
                float(e["P. Compra"].get()), float(e["P. Venta"].get()),
                int(e["Stock Inicial"].get()), int(e["Stock Mín"].get()), e["Categoría"].get().strip()
            )
            if exito:
                messagebox.showinfo("Éxito", msg)
                for campo, entry in e.items():
                    if campo == "Categoría":
                        entry.set(CATEGORIAS_PRODUCTO[0])
                    else:
                        entry.delete(0, 'end')
                self.cargar_tabla_productos()
                self.cargar_movimientos_stock()
            else:
                messagebox.showerror("Error", msg)
        except ValueError:
            messagebox.showerror("Error", "Verifique que los precios y stocks sean números válidos.")

    def gui_eliminar_prod(self):
        sel = self.tree_prods.selection()
        if not sel:
            messagebox.showwarning("Selección", "Seleccione un producto de la tabla.")
            return
        codigo = str(self.tree_prods.item(sel[0])['values'][0])
        if messagebox.askyesno("Confirmar", f"¿Dar de baja el producto {codigo}?"):
            exito, msg = self.prods.eliminar_producto_db(codigo)
            if exito:
                self.cargar_tabla_productos()
            else:
                messagebox.showerror("Error", msg)

    # ==========================================
    # PESTAÑA 3: MOVIMIENTOS Y MERMAS
    # ==========================================
    def _construir_tab_inventario(self):
        frame = ttk.LabelFrame(self.tab_inv, text="Registrar Movimiento de Stock", padding=20)
        frame.pack(padx=20, pady=20, fill='x')

        ttk.Label(frame, text="Tipo de Operación:").grid(row=0, column=0, sticky='e', pady=5, padx=5)
        self.inv_tipo = ttk.Combobox(frame, values=["ENTRADA", "SALIDA", "MERMA"], state="readonly", width=25)
        self.inv_tipo.set("ENTRADA")
        self.inv_tipo.grid(row=0, column=1, pady=5, padx=5, sticky='w')

        ttk.Label(frame, text="Código o nombre exacto:").grid(row=1, column=0, sticky='e', pady=5, padx=5)
        self.inv_cod = ttk.Entry(frame, width=28)
        self.inv_cod.grid(row=1, column=1, pady=5, padx=5, sticky='w')
        self.inv_cod.bind("<Return>", self._enfocar_cantidad)

        ttk.Label(frame, text="Cantidad:").grid(row=2, column=0, sticky='e', pady=5, padx=5)
        self.inv_cant = ttk.Entry(frame, width=28)
        self.inv_cant.grid(row=2, column=1, pady=5, padx=5, sticky='w')

        ttk.Label(frame, text="Motivo / Observación:").grid(row=3, column=0, sticky='e', pady=5, padx=5)
        self.inv_motivo = ttk.Entry(frame, width=40)
        self.inv_motivo.grid(row=3, column=1, pady=5, padx=5, sticky='w')

        ttk.Button(frame, text="Ejecutar Movimiento", command=self.gui_registrar_movimiento).grid(row=4, column=1, pady=15, sticky='w')

        columnas = ("Fecha", "Código", "Producto", "Tipo", "Cantidad", "Usuario", "Observación")
        self.tree_movimientos = ttk.Treeview(self.tab_inv, columns=columnas, show='headings', height=7)
        for columna in columnas:
            self.tree_movimientos.heading(columna, text=columna)
            self.tree_movimientos.column(columna, width=130, anchor='center')
        self.tree_movimientos.pack(fill='both', expand=True, padx=10, pady=(0, 10))
        scrollbar = ttk.Scrollbar(self.tab_inv, orient='horizontal', command=self.tree_movimientos.xview)
        scrollbar.pack(fill='x', padx=10, pady=(0, 8))
        self.tree_movimientos.configure(xscrollcommand=scrollbar.set)
        self.cargar_movimientos_stock()

    def cargar_movimientos_stock(self, fecha_inicio=None, fecha_fin=None):
        try:
            datos = self.reps.obtener_movimientos_stock_db(fecha_inicio, fecha_fin)
        except (ValueError, psycopg2.Error) as error:
            messagebox.showerror("Error", f"No se pudieron cargar los movimientos de stock:\n{error}")
            return
        for item in self.tree_movimientos.get_children():
            self.tree_movimientos.delete(item)
        for fila in datos:
            self.tree_movimientos.insert("", "end", values=[str(valor) for valor in fila])

    def _enfocar_cantidad(self, event):
        if event.keysym == "Return":
            self.inv_cant.focus_set()
            return "break"

    def gui_registrar_movimiento(self):
        tipo = self.inv_tipo.get()
        cod = self.inv_cod.get().strip()
        motivo = self.inv_motivo.get().strip() or "Registro GUI"
        try:
            cant = int(self.inv_cant.get().strip())
        except ValueError:
            messagebox.showerror("Error", "La cantidad debe ser un número entero.")
            return

        if cant <= 0:
            messagebox.showerror("Error", "La cantidad debe ser mayor a cero.")
            return

        producto = self.prods.buscar_producto(cod)
        if not producto:
            messagebox.showwarning(
                "Producto no encontrado",
                "Ingrese un código de barras o el nombre exacto de un único producto.",
            )
            return
        cod = producto['codigo_barra']

        if tipo == "ENTRADA":
            exito, msg = self.inv.registrar_entrada_db(cod, cant, motivo)
        elif tipo == "SALIDA":
            exito, msg = self.inv.registrar_salida_db(cod, cant, motivo)
        else:
            exito, msg = self.inv.registrar_merma_db(cod, cant, motivo, motivo)

        if exito:
            messagebox.showinfo("Éxito", msg)
            self.inv_cod.delete(0, 'end')
            self.inv_cant.delete(0, 'end')
            self.inv_motivo.delete(0, 'end')
            self.cargar_tabla_productos()
            self.cargar_movimientos_stock()
        else:
            messagebox.showerror("Error", msg)

    # ==========================================
    # PESTAÑA 4: REPORTES
    # ==========================================
    def _construir_tab_reportes(self):
        frame_top = ttk.Frame(self.tab_reps, padding=10)
        frame_top.pack(fill='x')

        ttk.Button(frame_top, text="Ventas Diarias", command=lambda: self.gui_mostrar_reporte("diarias")).pack(side='left', padx=5)
        ttk.Button(frame_top, text="Top 10 Más Vendidos", command=lambda: self.gui_mostrar_reporte("top")).pack(side='left', padx=5)
        ttk.Button(frame_top, text="Alerta Bajo Stock", command=lambda: self.gui_mostrar_reporte("stock")).pack(side='left', padx=5)
        ttk.Button(frame_top, text="Registro de Mermas", command=lambda: self.gui_mostrar_reporte("mermas")).pack(side='left', padx=5)
        ttk.Button(
            frame_top,
            text="Movimientos de Stock",
            command=self.gui_mostrar_movimientos_stock,
        ).pack(side='left', padx=5)

        frame_fechas = ttk.Frame(self.tab_reps, padding=(10, 0, 10, 5))
        frame_fechas.pack(fill='x')

        hoy = datetime.now().strftime('%d/%m/%Y')
        ttk.Label(frame_fechas, text="Desde:").pack(side='left', padx=(5, 2))
        self.rep_fi = ttk.Entry(frame_fechas, width=11)
        self.rep_fi.insert(0, hoy)
        self.rep_fi.pack(side='left')

        ttk.Label(frame_fechas, text="Hasta:").pack(side='left', padx=2)
        self.rep_ff = ttk.Entry(frame_fechas, width=11)
        self.rep_ff.insert(0, hoy)
        self.rep_ff.pack(side='left')

        ttk.Button(
            frame_fechas,
            text="Calcular Balance",
            command=self.gui_calcular_balance,
        ).pack(side='left', padx=5)

        self.tree_reps = ttk.Treeview(self.tab_reps, show='headings', height=16)
        self.tree_reps.pack(fill='both', expand=True, padx=10, pady=(10, 0))
        scrollbar_x = ttk.Scrollbar(self.tab_reps, orient='horizontal', command=self.tree_reps.xview)
        scrollbar_x.pack(fill='x', padx=10, pady=(0, 10))
        self.tree_reps.configure(xscrollcommand=scrollbar_x.set)

    def gui_mostrar_reporte(self, tipo):
        if tipo == "diarias":
            cols = ("Fecha", "N° Ventas", "Total Ingresos")
            datos = self.reps.obtener_ventas_diarias_db()
        elif tipo == "top":
            cols = ("Código", "Producto", "Total Vendido", "Ingresos Generados")
            datos = self.reps.obtener_mas_vendidos_db()
        elif tipo == "mermas":
            cols = ("Fecha", "Código", "Producto", "Cantidad", "Motivo", "Pérdida", "Detalle")
            datos = self.reps.obtener_mermas_db()
        else:
            cols = ("Código", "Producto", "Stock Actual", "Stock Mínimo", "Faltante")
            datos = self.reps.obtener_bajo_stock_db()

        self.tree_reps.config(columns=cols)
        for c in cols:
            self.tree_reps.heading(c, text=c)
            self.tree_reps.column(c, width=180 if c == "Detalle" else 150, anchor='center')

        for item in self.tree_reps.get_children():
            self.tree_reps.delete(item)
        for fila in datos:
            self.tree_reps.insert("", "end", values=[str(v) for v in fila])

    def gui_calcular_balance(self):
        try:
            g, p, n = self.reps.obtener_balance_db(self.rep_fi.get().strip(), self.rep_ff.get().strip())
            self.gui_mostrar_movimientos_stock()
            messagebox.showinfo("Balance del Período", f"Ganancias Ventas: ${g:,.0f}\nPérdidas Mermas: ${p:,.0f}\n\nBALANCE NETO: ${n:,.0f}")
        except Exception as e:
            messagebox.showerror("Error", f"Formato de fecha inválido (Use DD/MM/YYYY):\n{e}")

    def gui_mostrar_movimientos_stock(self):
        self.tree_reps.config(columns=("Fecha", "Código", "Producto", "Tipo", "Cantidad", "Usuario", "Observación"))
        for columna in self.tree_reps["columns"]:
            self.tree_reps.heading(columna, text=columna)
            self.tree_reps.column(columna, width=130, anchor='center')
        for item in self.tree_reps.get_children():
            self.tree_reps.delete(item)
        try:
            datos = self.reps.obtener_movimientos_stock_db(
                self.rep_fi.get().strip(),
                self.rep_ff.get().strip(),
            )
        except (ValueError, psycopg2.Error) as error:
            messagebox.showerror("Error", f"No se pudieron consultar los movimientos:\n{error}")
            return
        for fila in datos:
            self.tree_reps.insert("", "end", values=[str(valor) for valor in fila])

    def al_cerrar(self):
        self.db.desconectar()
        self.root.destroy()

if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = AplicacionGUI(root)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror("Error de inicio", f"No se pudo iniciar la aplicación:\n{exc}")