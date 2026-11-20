import csv
import tempfile
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import re
import psycopg2
import customtkinter as ctk
from PIL import Image
from models.conexion import Database
from models.productos import GestorProductos, CATEGORIAS_PRODUCTO
from models.imagenes_productos import obtener_imagen_producto, generar_imagen_ia_producto
from models.ventas import (
    GestorVentas,
    calcular_desglose_iva,
    generar_texto_boleta,
    generar_html_boleta,
)
from models.inventario import GestorInventario, MOTIVOS_MERMA
from models.reportes import GestorReportes


def _parsear_precio_clp(valor):
    monto = str(valor or "").strip().upper()
    if monto.endswith("CLP"):
        monto = monto[:-3].strip()
    if monto.startswith("$"):
        monto = monto[1:].strip()
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+)", monto):
        raise ValueError("Ingrese un monto válido en pesos chilenos (ej: 1.900).")
    precio = int(monto.replace(".", ""))
    if precio <= 0:
        raise ValueError("El precio debe ser mayor a cero.")
    return precio


def _formatear_precio_clp(valor):
    return f"${Decimal(str(valor)):,.0f}".replace(",", ".") + " CLP"


class AplicacionGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Market | Gestión de Inventario")
        self.root.geometry("1180x790")
        self.root.minsize(980, 680)
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        self.color_fondo = "#F2F4F7"
        self.color_superficie = "#FFFFFF"
        self.color_navy = "#17324D"
        self.color_texto = self.color_navy
        self.color_secundario = "#64748B"
        self.color_primario = "#F4C542"
        self.color_hover_primario = "#E2B52D"
        self.color_verde = "#198754"
        self.color_rojo = "#C0392B"
        self._image_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="product-image")
        self._image_request_id = 0
        self._product_image = None
        self._image_views = []

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        self.root.configure(fg_color=self.color_fondo)
        style.configure("TFrame", background=self.color_fondo)
        style.configure("TLabelframe", background=self.color_superficie)
        style.configure("TLabelframe.Label", background=self.color_superficie, foreground=self.color_texto)
        style.configure(
            "Treeview",
            background=self.color_superficie,
            fieldbackground=self.color_superficie,
            foreground=self.color_texto,
            rowheight=34,
            borderwidth=0,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Treeview.Heading",
            background=self.color_navy,
            foreground="#FFFFFF",
            font=("Segoe UI Semibold", 10),
            relief="flat",
        )
        style.map(
            "Treeview.Heading",
            background=[("active", "#244664")],
            foreground=[("active", "#FFFFFF")],
        )
        style.map(
            "Treeview",
            background=[("selected", self.color_primario)],
            foreground=[("selected", self.color_navy)],
        )

        # 1. Conectar BD e inicializar gestores
        self.db = Database()
        self.db.conectar()
        self.prods = GestorProductos(self.db.connection, self.db.cursor)
        self.ventas = GestorVentas(self.db.connection, self.db.cursor, self.prods)
        self.inv = GestorInventario(self.db.connection, self.db.cursor, self.prods)
        self.reps = GestorReportes(self.db.cursor, self.db.connection)

        self.carrito = []
        self.total_venta = Decimal("0")

        # Configurar cierre limpio de la conexión
        self.root.protocol("WM_DELETE_WINDOW", self.al_cerrar)

        # 2. Crear Pestañas (Notebook)
        encabezado = ctk.CTkFrame(self.root, fg_color="transparent")
        encabezado.pack(fill="x", padx=24, pady=(20, 6))
        ctk.CTkLabel(
            encabezado,
            text="MARKET",
            font=("Segoe UI", 24, "bold"),
            text_color=self.color_texto,
        ).pack(side="left")
        ctk.CTkLabel(
            encabezado,
            text="Punto de venta  ·  Inventario  ·  Reportes",
            font=("Segoe UI", 12),
            text_color=self.color_secundario,
        ).pack(side="left", padx=18, pady=(8, 0))

        self.notebook = ctk.CTkTabview(
            self.root,
            fg_color=self.color_fondo,
            border_width=1,
            border_color="#CBD5E1",
            segmented_button_fg_color=self.color_superficie,
            segmented_button_selected_color=self.color_primario,
            segmented_button_selected_hover_color=self.color_hover_primario,
            segmented_button_unselected_color=self.color_superficie,
            segmented_button_unselected_hover_color="#E9EEF3",
            segmented_button_font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=self.color_texto,
            corner_radius=14,
        )
        self.notebook.pack(fill="both", expand=True, padx=20, pady=(4, 18))
        self.tab_pos = self.notebook.add("  🛒  Punto de venta  ")
        self.tab_prods = self.notebook.add("  📦  Productos  ")
        self.tab_inv = self.notebook.add("  🔄  Inventario  ")
        self.tab_reps = self.notebook.add("  📊  Reportes  ")
        self.notebook._segmented_button.configure(
            width=880,
            height=56,
            corner_radius=12,
            border_width=0,
            dynamic_resizing=False,
        )

        self._construir_tab_pos()
        self._construir_tab_productos()
        self._construir_tab_inventario()
        self._construir_tab_reportes()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    # ==========================================
    # PESTAÑA 1: PUNTO DE VENTA
    # ==========================================
    def _construir_tab_pos(self):
        frame_top = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        frame_top.pack(fill='x', padx=14, pady=(12, 8))
        ctk.CTkLabel(frame_top, text="Agregar al carrito", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).grid(
            row=0, column=0, columnspan=6, sticky="w", padx=16, pady=(12, 4)
        )

        ctk.CTkLabel(frame_top, text="Producto (nombre o código)", text_color=self.color_secundario).grid(row=1, column=0, padx=8, pady=8)
        self._pos_productos_sugeridos = {}
        self._pos_sugerencias_after = None
        self.pos_codigo = ttk.Combobox(
            frame_top,
            width=36,
            font=("Segoe UI", 10),
            postcommand=self._pos_cargar_sugerencias,
        )
        self.pos_codigo.grid(row=1, column=1, padx=5, pady=8)
        self.pos_codigo.bind("<Return>", self._pos_agregar_al_presionar_enter)
        self.pos_codigo.bind("<KeyRelease>", self._pos_actualizar_sugerencias)

        ctk.CTkLabel(frame_top, text="Cantidad", text_color=self.color_secundario).grid(row=1, column=2, padx=5, pady=8)
        self.pos_cantidad = ctk.CTkEntry(frame_top, width=90)
        self.pos_cantidad.insert(0, "1")
        self.pos_cantidad.grid(row=1, column=3, padx=5, pady=8)

        ctk.CTkButton(
            frame_top, text="Agregar producto", command=self.pos_agregar_item,
            fg_color=self.color_primario, hover_color=self.color_hover_primario,
            text_color=self.color_navy, height=36,
        ).grid(row=1, column=4, padx=10, pady=8)
        ctk.CTkButton(frame_top, text="Vaciar carrito", command=self.pos_limpiar, fg_color="#EEF1F4", text_color=self.color_texto, hover_color="#E1E6EB").grid(row=1, column=5, padx=8, pady=8)

        cols = ("Código", "Nombre", "Cant", "P. Unitario", "Subtotal")
        panel_carrito = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        panel_carrito.pack(fill="both", expand=True, padx=14, pady=8)
        ctk.CTkLabel(panel_carrito, text="Detalle de venta", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=16, pady=(12, 6))
        contenido = ctk.CTkFrame(panel_carrito, fg_color="transparent")
        contenido.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        contenido.grid_columnconfigure(0, weight=1)
        contenido.grid_rowconfigure(0, weight=1)
        self.tree_pos = ttk.Treeview(contenido, columns=cols, show='headings', height=14)
        self._configurar_tabla(self.tree_pos)
        for c in cols:
            self.tree_pos.heading(c, text=c)
            self.tree_pos.column(c, width=150, anchor='center')
        self.tree_pos.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.tree_pos.bind("<<TreeviewSelect>>", self._pos_seleccionado)
        self._crear_vista_imagen(contenido, row=0, column=1)
        controles_carrito = ctk.CTkFrame(contenido, fg_color="transparent")
        controles_carrito.grid(row=1, column=0, sticky="w", pady=(8, 0))
        ctk.CTkButton(
            controles_carrito,
            text="+1 unidad",
            command=self.pos_sumar_unidad,
            fg_color="#EEF1F4",
            text_color=self.color_texto,
            hover_color="#E1E6EB",
            width=110,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            controles_carrito,
            text="-1 unidad",
            command=self.pos_restar_unidad,
            fg_color="#EEF1F4",
            text_color=self.color_texto,
            hover_color="#E1E6EB",
            width=110,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            controles_carrito,
            text="Eliminar producto",
            command=self.pos_eliminar_producto,
            fg_color="#FDECEC",
            text_color=self.color_rojo,
            hover_color="#F8DADA",
        ).pack(side="left")

        frame_bot = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        frame_bot.pack(fill='x', padx=14, pady=(8, 12))

        self.lbl_total = ctk.CTkLabel(frame_bot, text="TOTAL: $0 CLP", font=("Segoe UI", 22, "bold"), text_color=self.color_navy)
        self.lbl_total.pack(side='left', padx=18, pady=12)

        ctk.CTkButton(frame_bot, text="Finalizar venta", command=self.pos_finalizar, fg_color=self.color_verde, hover_color="#0F7A56", height=40).pack(side='right', padx=14, pady=10)
        self.pos_metodo = ctk.CTkComboBox(frame_bot, values=["EFECTIVO", "TARJETA", "TRANSFERENCIA"], state="readonly", width=180)
        self.pos_metodo.set("EFECTIVO")
        self.pos_metodo.pack(side='right', padx=10)
        ctk.CTkLabel(frame_bot, text="Método de pago", text_color=self.color_secundario).pack(side='right')

    def _crear_vista_imagen(self, parent, row=None, column=None, side="right"):
        tarjeta = ctk.CTkFrame(parent, width=220, fg_color=self.color_fondo, corner_radius=12)
        if row is not None and column is not None:
            tarjeta.grid(row=row, column=column, sticky="ns")
        else:
            tarjeta.pack(side=side, fill="y", padx=(10, 0))
        tarjeta.grid_propagate(False)
        ctk.CTkLabel(
            tarjeta,
            text="Referencia visual IA",
            font=("Segoe UI", 13, "bold"),
            text_color=self.color_texto,
        ).pack(pady=(14, 8))
        image_label = ctk.CTkLabel(tarjeta, text="")
        image_label.pack(expand=True, padx=10, pady=5)
        status_label = ctk.CTkLabel(
            tarjeta,
            text="Seleccione un producto para ver su imagen IA",
            font=("Segoe UI", 10),
            text_color=self.color_secundario,
            wraplength=190,
        )
        status_label.pack(fill="x", padx=12, pady=(4, 14))
        self._image_views.append((image_label, status_label))

    def _producto_seleccionado(self, event=None):
        if event is not None and event.widget is not self.tree_prods:
            return
        seleccion = self.tree_prods.selection()
        if not seleccion:
            return
        valores = self.tree_prods.item(seleccion[0], "values")
        if valores:
            categoria = str(valores[4]) if len(valores) > 4 else "Otros"
            self._solicitar_imagen_producto(str(valores[0]), str(valores[1]), categoria)

    def _pos_seleccionado(self, event=None):
        if event is not None and event.widget is not self.tree_pos:
            return
        seleccion = self.tree_pos.selection()
        if not seleccion:
            return
        valores = self.tree_pos.item(seleccion[0], "values")
        if valores:
            codigo = str(valores[0])
            nombre = str(valores[1])
            item = next((p for p in self.carrito if str(p.get("codigo_barra")) == codigo), None)
            categoria = item.get("categoria", "Otros") if item else "Otros"
            self._solicitar_imagen_producto(codigo, nombre, categoria)

    def _solicitar_imagen_producto(self, codigo_barra, nombre, categoria="Otros", forzar_ia=False):
        self._image_request_id += 1
        request_id = self._image_request_id
        try:
            ruta = generar_imagen_ia_producto(
                codigo_barra,
                nombre,
                categoria=categoria,
                forzar=forzar_ia,
            )
        except Exception:
            ruta = None
        self._mostrar_imagen_producto(request_id, ruta, nombre)

    def _mostrar_imagen_producto(self, request_id, ruta, nombre):
        if request_id != self._image_request_id or not self.root.winfo_exists():
            return
        if ruta:
            try:
                with Image.open(Path(ruta)) as imagen:
                    imagen_cargada = imagen.convert("RGB")
                nueva_imagen = ctk.CTkImage(
                    light_image=imagen_cargada,
                    dark_image=imagen_cargada,
                    size=(190, 190),
                )
                for image_label, status_label in self._image_views:
                    image_label.configure(image=nueva_imagen, text="")
                    status_label.configure(text=f"✨ Imagen IA · {nombre}")
                self._product_image = nueva_imagen
            except (OSError, ValueError):
                pass

    def _pos_actualizar_sugerencias(self, event):
        if event.keysym in {"Return", "Escape", "Up", "Down", "Left", "Right", "Tab"}:
            return
        if self._pos_sugerencias_after is not None:
            self.root.after_cancel(self._pos_sugerencias_after)
        self._pos_sugerencias_after = self.root.after(250, self._pos_cargar_sugerencias)

    def _pos_cargar_sugerencias(self):
        self._pos_sugerencias_after = None
        termino = self.pos_codigo.get().strip()
        if termino in self._pos_productos_sugeridos:
            return
        if len(termino) < 2 or termino.isdigit():
            self._pos_productos_sugeridos.clear()
            self.pos_codigo.configure(values=())
            return

        productos = self.prods.buscar_productos_db(termino)
        self._pos_productos_sugeridos = {
            f"{producto[1]} — {producto[0]}": str(producto[0])
            for producto in productos[:20]
        }
        self.pos_codigo.configure(values=tuple(self._pos_productos_sugeridos))

    def _pos_limpiar_producto(self):
        if self._pos_sugerencias_after is not None:
            self.root.after_cancel(self._pos_sugerencias_after)
            self._pos_sugerencias_after = None
        self.pos_codigo.delete(0, "end")
        self._pos_productos_sugeridos.clear()
        self.pos_codigo.configure(values=())

    def _recalcular_total_carrito(self):
        self.total_venta = sum(
            (Decimal(str(item["subtotal"])) for item in self.carrito),
            Decimal("0"),
        )
        self.lbl_total.configure(text=f"TOTAL: {_formatear_precio_clp(self.total_venta)}")

    def pos_agregar_item(self):
        entrada_producto = self.pos_codigo.get().strip()
        codigo = self._pos_productos_sugeridos.get(entrada_producto, entrada_producto)
        try:
            cant = int(self.pos_cantidad.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Ingrese una cantidad numérica válida.")
            return

        prod = self.prods.buscar_producto(codigo)
        if not prod:
            messagebox.showwarning(
                "No encontrado",
                "No se encontró un producto único. Ingrese su código de barras, nombre exacto o selecciónelo de las sugerencias.",
            )
            return
        codigo = prod['codigo_barra']
        if cant <= 0:
            messagebox.showwarning("Cantidad inválida", "La cantidad debe ser mayor a cero.")
            return
        self._solicitar_imagen_producto(codigo, prod["nombre"], prod["categoria"])
        precio_unitario = Decimal(str(prod['precio_venta']))

        for item in self.carrito:
            if item['codigo_barra'] == codigo:
                nueva_cantidad = item['cantidad'] + cant
                if nueva_cantidad > prod['stock_actual']:
                    messagebox.showwarning("Stock", f"Stock insuficiente. Disponible: {prod['stock_actual']}")
                    return
                subtotal_nuevo = precio_unitario * nueva_cantidad
                item['cantidad'] = nueva_cantidad
                item['precio_unitario'] = float(precio_unitario)
                item['subtotal'] = float(subtotal_nuevo)
                item['categoria'] = prod['categoria']

                for child in self.tree_pos.get_children():
                    values = self.tree_pos.item(child, 'values')
                    if values and str(values[0]) == codigo:
                        self.tree_pos.item(
                            child,
                            values=(
                                codigo,
                                prod['nombre'],
                                nueva_cantidad,
                                _formatear_precio_clp(precio_unitario),
                                _formatear_precio_clp(subtotal_nuevo),
                            ),
                        )
                        break
                self._recalcular_total_carrito()
                self._pos_limpiar_producto()
                return

        if cant > prod['stock_actual']:
            messagebox.showwarning("Stock", f"Stock insuficiente. Disponible: {prod['stock_actual']}")
            return

        subtotal = precio_unitario * cant
        self.carrito.append({
            'codigo_barra': codigo,
            'nombre': prod['nombre'],
            'cantidad': cant,
            'precio_unitario': float(precio_unitario),
            'subtotal': float(subtotal),
            'categoria': prod['categoria'],
        })
        self._insertar_fila(
            self.tree_pos,
            (
                codigo,
                prod['nombre'],
                cant,
                _formatear_precio_clp(precio_unitario),
                _formatear_precio_clp(subtotal),
            ),
        )
        self._recalcular_total_carrito()
        self._pos_limpiar_producto()

    def _pos_agregar_al_presionar_enter(self, event):
        if event.keysym == "Return":
            self.pos_agregar_item()
            return "break"

    def pos_limpiar(self):
        self.carrito.clear()
        self.total_venta = Decimal("0")
        for item in self.tree_pos.get_children():
            self.tree_pos.delete(item)
        self.lbl_total.configure(text="TOTAL: $0 CLP")

    def _pos_item_seleccionado(self):
        seleccion = self.tree_pos.selection()
        if not seleccion:
            messagebox.showwarning(
                "Producto no seleccionado",
                "Seleccione un producto del detalle de venta.",
            )
            return None, None

        valores = self.tree_pos.item(seleccion[0], "values")
        if not valores:
            messagebox.showwarning("Producto no encontrado", "No se pudo identificar el producto seleccionado.")
            return None, None

        codigo = str(valores[0])
        item = next(
            (producto for producto in self.carrito if str(producto["codigo_barra"]) == codigo),
            None,
        )
        if item is None:
            messagebox.showwarning("Producto no encontrado", "El producto seleccionado ya no está en el carrito.")
            return None, None
        return seleccion[0], item

    def pos_sumar_unidad(self):
        fila, item = self._pos_item_seleccionado()
        if item is None:
            return
        prod = self.prods.buscar_producto(item["codigo_barra"])
        if not prod:
            messagebox.showwarning("Producto no disponible", "El producto ya no se encuentra activo.")
            return
        nueva_cantidad = item["cantidad"] + 1
        if nueva_cantidad > prod["stock_actual"]:
            messagebox.showwarning("Stock", f"Stock insuficiente. Disponible: {prod['stock_actual']}")
            return
        precio_unitario = Decimal(str(prod["precio_venta"]))
        subtotal = precio_unitario * nueva_cantidad
        item["cantidad"] = nueva_cantidad
        item["precio_unitario"] = float(precio_unitario)
        item["subtotal"] = float(subtotal)
        self.tree_pos.item(
            fila,
            values=(
                item["codigo_barra"],
                item["nombre"],
                item["cantidad"],
                _formatear_precio_clp(precio_unitario),
                _formatear_precio_clp(subtotal),
            ),
        )
        self._recalcular_total_carrito()

    def pos_restar_unidad(self):
        fila, item = self._pos_item_seleccionado()
        if item is None:
            return
        if item["cantidad"] <= 1:
            messagebox.showwarning(
                "Cantidad mínima",
                "El producto ya tiene una unidad. Use 'Eliminar producto' para quitarlo del carrito.",
            )
            return

        item["cantidad"] -= 1
        precio_unitario = Decimal(str(item["precio_unitario"]))
        subtotal = precio_unitario * item["cantidad"]
        item["subtotal"] = float(subtotal)
        self.tree_pos.item(
            fila,
            values=(
                item["codigo_barra"],
                item["nombre"],
                item["cantidad"],
                _formatear_precio_clp(precio_unitario),
                _formatear_precio_clp(subtotal),
            ),
        )
        self._recalcular_total_carrito()

    def pos_eliminar_producto(self):
        fila, item = self._pos_item_seleccionado()
        if item is None:
            return

        self.carrito.remove(item)
        self.tree_pos.delete(fila)
        self._recalcular_total_carrito()

    def pos_finalizar(self):
        if not self.carrito:
            messagebox.showwarning("Carrito vacío", "Agregue productos antes de finalizar.")
            return
        self._abrir_modulo_previo_venta()

    def _abrir_modulo_previo_venta(self):
        ventana = ctk.CTkToplevel(self.root)
        ventana.title("Módulo Previo a la Venta · Confirmación y Emisión de Boleta")
        ventana.geometry("760x660")
        ventana.minsize(700, 600)
        ventana.configure(fg_color=self.color_fondo)
        ventana.transient(self.root)
        ventana.grab_set()

        neto, iva, total_int = calcular_desglose_iva(self.total_venta)
        total_unidades = sum(int(item["cantidad"]) for item in self.carrito)

        encabezado = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        encabezado.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(
            encabezado,
            text="Confirmación Previa de Venta",
            font=("Segoe UI", 18, "bold"),
            text_color=self.color_navy,
        ).pack(anchor="w", padx=16, pady=(12, 2))
        ctk.CTkLabel(
            encabezado,
            text="Revise el detalle de productos, impuestos y datos de pago antes de registrar la venta y emitir la boleta.",
            font=("Segoe UI", 12),
            text_color=self.color_secundario,
        ).pack(anchor="w", padx=16, pady=(0, 12))

        panel_items = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        panel_items.pack(fill="both", expand=True, padx=16, pady=6)
        ctk.CTkLabel(
            panel_items,
            text=f"Productos a facturar ({total_unidades} unidades)",
            font=("Segoe UI", 14, "bold"),
            text_color=self.color_texto,
        ).pack(anchor="w", padx=14, pady=(10, 6))

        cols = ("Código", "Producto", "Cant.", "P. Unitario", "Subtotal")
        tree_previo = ttk.Treeview(panel_items, columns=cols, show="headings", height=7)
        self._configurar_tabla(tree_previo)
        for col in cols:
            tree_previo.heading(col, text=col)
            ancho_col = 220 if col == "Producto" else 110
            tree_previo.column(col, width=ancho_col, anchor="center")
        tree_previo.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        for item in self.carrito:
            self._insertar_fila(
                tree_previo,
                (
                    item["codigo_barra"],
                    item["nombre"],
                    item["cantidad"],
                    _formatear_precio_clp(item["precio_unitario"]),
                    _formatear_precio_clp(item["subtotal"]),
                ),
            )

        panel_datos = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        panel_datos.pack(fill="x", padx=16, pady=6)
        panel_datos.grid_columnconfigure(1, weight=1)
        panel_datos.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(panel_datos, text="Método de pago", text_color=self.color_secundario).grid(
            row=0, column=0, sticky="e", padx=10, pady=(12, 6)
        )
        combo_metodo = ctk.CTkComboBox(
            panel_datos,
            values=["EFECTIVO", "TARJETA", "TRANSFERENCIA"],
            state="readonly",
            width=180,
        )
        combo_metodo.set(self.pos_metodo.get())
        combo_metodo.grid(row=0, column=1, sticky="w", padx=6, pady=(12, 6))

        ctk.CTkLabel(panel_datos, text="Cliente / RUT (opcional)", text_color=self.color_secundario).grid(
            row=0, column=2, sticky="e", padx=10, pady=(12, 6)
        )
        entry_cliente = ctk.CTkEntry(panel_datos, width=210, placeholder_text="Ej: 12.345.678-9 o Consumidor Final")
        entry_cliente.grid(row=0, column=3, sticky="w", padx=6, pady=(12, 6))

        ctk.CTkLabel(panel_datos, text="Monto recibido (CLP)", text_color=self.color_secundario).grid(
            row=1, column=0, sticky="e", padx=10, pady=(6, 12)
        )
        entry_recibido = ctk.CTkEntry(panel_datos, width=180, placeholder_text=f"Ej: {total_int}")
        entry_recibido.insert(0, f"{total_int:,}".replace(",", "."))
        entry_recibido.grid(row=1, column=1, sticky="w", padx=6, pady=(6, 12))

        ctk.CTkLabel(panel_datos, text="Vuelto a entregar", text_color=self.color_secundario).grid(
            row=1, column=2, sticky="e", padx=10, pady=(6, 12)
        )
        lbl_vuelto = ctk.CTkLabel(
            panel_datos,
            text="$0 CLP",
            font=("Segoe UI", 14, "bold"),
            text_color=self.color_verde,
        )
        lbl_vuelto.grid(row=1, column=3, sticky="w", padx=6, pady=(6, 12))

        def actualizar_vuelto(*_):
            if combo_metodo.get() != "EFECTIVO":
                lbl_vuelto.configure(text="No aplica", text_color=self.color_secundario)
                return
            texto = entry_recibido.get().strip()
            if not texto:
                lbl_vuelto.configure(text="$0 CLP", text_color=self.color_secundario)
                return
            try:
                recibido = _parsear_precio_clp(texto)
                diferencia = recibido - total_int
                if diferencia < 0:
                    lbl_vuelto.configure(
                        text=f"Faltan {_formatear_precio_clp(abs(diferencia))}",
                        text_color=self.color_rojo,
                    )
                else:
                    lbl_vuelto.configure(
                        text=_formatear_precio_clp(diferencia),
                        text_color=self.color_verde,
                    )
            except ValueError:
                lbl_vuelto.configure(text="Monto inválido", text_color=self.color_rojo)

        def cambio_metodo(metodo_sel):
            self.pos_metodo.set(metodo_sel)
            if metodo_sel == "EFECTIVO":
                entry_recibido.configure(state="normal")
            else:
                entry_recibido.configure(state="disabled")
            actualizar_vuelto()

        combo_metodo.configure(command=cambio_metodo)
        entry_recibido.bind("<KeyRelease>", actualizar_vuelto)
        cambio_metodo(combo_metodo.get())

        panel_resumen = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        panel_resumen.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(
            panel_resumen,
            text=f"Neto: {_formatear_precio_clp(neto)}   ·   IVA (19%): {_formatear_precio_clp(iva)}",
            font=("Segoe UI", 13),
            text_color=self.color_secundario,
        ).pack(side="left", padx=16, pady=12)
        ctk.CTkLabel(
            panel_resumen,
            text=f"TOTAL A PAGAR: {_formatear_precio_clp(total_int)}",
            font=("Segoe UI", 18, "bold"),
            text_color=self.color_navy,
        ).pack(side="right", padx=16, pady=12)

        panel_acciones = ctk.CTkFrame(ventana, fg_color="transparent")
        panel_acciones.pack(fill="x", padx=16, pady=(6, 14))

        def confirmar_y_registrar():
            metodo_pago = combo_metodo.get()
            cliente_str = entry_cliente.get().strip()
            monto_recibido = None
            vuelto = None
            if metodo_pago == "EFECTIVO":
                texto_recibido = entry_recibido.get().strip()
                if texto_recibido:
                    try:
                        monto_recibido = _parsear_precio_clp(texto_recibido)
                    except ValueError as err:
                        messagebox.showerror("Monto recibido inválido", str(err), parent=ventana)
                        return
                    if monto_recibido < total_int:
                        messagebox.showwarning(
                            "Monto insuficiente",
                            f"El monto recibido ({_formatear_precio_clp(monto_recibido)}) es menor al total a pagar ({_formatear_precio_clp(total_int)}).",
                            parent=ventana,
                        )
                        return
                    vuelto = monto_recibido - total_int

            carrito_snapshot = [dict(item) for item in self.carrito]
            total_snapshot = self.total_venta
            exito, res = self.ventas.procesar_venta_db(carrito_snapshot, total_snapshot, metodo_pago)
            if not exito:
                messagebox.showerror("Error en Venta", str(res), parent=ventana)
                return

            fecha_emision = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            self.pos_limpiar()
            self.pos_cantidad.delete(0, "end")
            self.pos_cantidad.insert(0, "1")
            self.cargar_tabla_productos()
            self.cargar_movimientos_stock()
            self._actualizar_resumen_reportes()
            if self.reporte_activo == "ventas":
                self.gui_mostrar_reporte("ventas", actualizar_resumen=False)
            ventana.destroy()
            self._mostrar_ventana_boleta(
                id_venta=res,
                items=carrito_snapshot,
                total=total_snapshot,
                metodo_pago=metodo_pago,
                fecha_hora=fecha_emision,
                cliente=cliente_str,
                monto_recibido=monto_recibido,
                vuelto=vuelto,
            )
            self.pos_codigo.focus_set()

        ctk.CTkButton(
            panel_acciones,
            text="Volver al carrito",
            fg_color="#EEF1F4",
            hover_color="#E1E6EB",
            text_color=self.color_texto,
            height=40,
            command=ventana.destroy,
        ).pack(side="left")

        ctk.CTkButton(
            panel_acciones,
            text="Confirmar compra y generar boleta",
            fg_color=self.color_verde,
            hover_color="#0F7A56",
            text_color="#FFFFFF",
            height=40,
            command=confirmar_y_registrar,
        ).pack(side="right")

    def _mostrar_ventana_boleta(
        self,
        id_venta,
        items,
        total,
        metodo_pago,
        fecha_hora=None,
        cliente=None,
        monto_recibido=None,
        vuelto=None,
    ):
        ventana = ctk.CTkToplevel(self.root)
        folio_str = f"#{id_venta:06d}" if isinstance(id_venta, int) else f"#{id_venta}"
        ventana.title(f"Detalle de Boleta {folio_str}")
        ventana.geometry("680x660")
        ventana.minsize(620, 560)
        ventana.configure(fg_color=self.color_fondo)
        ventana.transient(self.root)
        ventana.grab_set()

        fecha_str = fecha_hora or datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        boleta_texto = generar_texto_boleta(
            id_venta=id_venta,
            carrito=items,
            total=total,
            metodo_pago=metodo_pago,
            fecha_hora=fecha_str,
            cliente=cliente,
            monto_recibido=monto_recibido,
            vuelto=vuelto,
        )

        encabezado = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        encabezado.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(
            encabezado,
            text=f"🧾 Boleta Electrónica {folio_str}",
            font=("Segoe UI", 18, "bold"),
            text_color=self.color_navy,
        ).pack(anchor="w", padx=16, pady=(12, 2))
        subtitulo = f"Fecha: {fecha_str}   ·   Método de Pago: {metodo_pago}   ·   Total: {_formatear_precio_clp(total)}"
        if cliente:
            subtitulo += f"   ·   Cliente: {cliente}"
        ctk.CTkLabel(
            encabezado,
            text=subtitulo,
            font=("Segoe UI", 12),
            text_color=self.color_secundario,
        ).pack(anchor="w", padx=16, pady=(0, 12))

        cuerpo = ctk.CTkFrame(ventana, fg_color=self.color_superficie, corner_radius=14)
        cuerpo.pack(fill="both", expand=True, padx=16, pady=6)
        ctk.CTkLabel(
            cuerpo,
            text="Vista previa de boleta para impresión",
            font=("Segoe UI", 13, "bold"),
            text_color=self.color_texto,
        ).pack(anchor="w", padx=14, pady=(10, 4))

        visor = ctk.CTkTextbox(
            cuerpo,
            font=("Consolas", 12),
            fg_color="#F8FAFC",
            text_color=self.color_navy,
            corner_radius=10,
        )
        visor.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        visor.insert("1.0", boleta_texto)
        visor.configure(state="disabled")

        acciones = ctk.CTkFrame(ventana, fg_color="transparent")
        acciones.pack(fill="x", padx=16, pady=(6, 14))

        def imprimir():
            self._imprimir_boleta_html(
                id_venta=id_venta,
                items=items,
                total=total,
                metodo_pago=metodo_pago,
                fecha_hora=fecha_str,
                cliente=cliente,
                monto_recibido=monto_recibido,
                vuelto=vuelto,
                parent=ventana,
            )

        def guardar():
            self._guardar_boleta_archivo(
                id_venta=id_venta,
                boleta_texto=boleta_texto,
                items=items,
                total=total,
                metodo_pago=metodo_pago,
                fecha_hora=fecha_str,
                cliente=cliente,
                monto_recibido=monto_recibido,
                vuelto=vuelto,
                parent=ventana,
            )

        def copiar():
            self.root.clipboard_clear()
            self.root.clipboard_append(boleta_texto)
            messagebox.showinfo("Copiado", "El detalle de la boleta se copió al portapapeles.", parent=ventana)

        ctk.CTkButton(
            acciones,
            text="🖨️ Imprimir Boleta",
            fg_color=self.color_primario,
            hover_color=self.color_hover_primario,
            text_color=self.color_navy,
            height=40,
            command=imprimir,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            acciones,
            text="💾 Guardar Boleta",
            fg_color="#EEF1F4",
            hover_color="#E1E6EB",
            text_color=self.color_navy,
            height=40,
            command=guardar,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            acciones,
            text="📋 Copiar texto",
            fg_color="#EEF1F4",
            hover_color="#E1E6EB",
            text_color=self.color_texto,
            height=40,
            command=copiar,
        ).pack(side="left")

        ctk.CTkButton(
            acciones,
            text="Cerrar",
            fg_color=self.color_navy,
            hover_color="#244664",
            text_color="#FFFFFF",
            height=40,
            command=ventana.destroy,
        ).pack(side="right")

    def _imprimir_boleta_html(
        self,
        id_venta,
        items,
        total,
        metodo_pago,
        fecha_hora=None,
        cliente=None,
        monto_recibido=None,
        vuelto=None,
        parent=None,
    ):
        try:
            html_content = generar_html_boleta(
                id_venta=id_venta,
                carrito=items,
                total=total,
                metodo_pago=metodo_pago,
                fecha_hora=fecha_hora,
                cliente=cliente,
                monto_recibido=monto_recibido,
                vuelto=vuelto,
                auto_print=True,
            )
            carpeta_temp = Path(tempfile.gettempdir()) / "InacapSupermercado_Boletas"
            carpeta_temp.mkdir(parents=True, exist_ok=True)
            archivo_html = carpeta_temp / f"boleta_{id_venta}.html"
            archivo_html.write_text(html_content, encoding="utf-8")
            webbrowser.open(archivo_html.as_uri())
        except OSError as error:
            messagebox.showerror(
                "Error de impresión",
                f"No se pudo preparar la boleta para imprimir:\n{error}",
                parent=parent or self.root,
            )

    def _guardar_boleta_archivo(
        self,
        id_venta,
        boleta_texto,
        items,
        total,
        metodo_pago,
        fecha_hora=None,
        cliente=None,
        monto_recibido=None,
        vuelto=None,
        parent=None,
    ):
        ruta = filedialog.asksaveasfilename(
            parent=parent or self.root,
            defaultextension=".html",
            filetypes=[("Boleta HTML imprimible", "*.html"), ("Boleta de texto", "*.txt")],
            initialfile=f"boleta_{id_venta}.html",
            title="Guardar Boleta",
        )
        if not ruta:
            return
        try:
            if ruta.lower().endswith(".html"):
                contenido = generar_html_boleta(
                    id_venta=id_venta,
                    carrito=items,
                    total=total,
                    metodo_pago=metodo_pago,
                    fecha_hora=fecha_hora,
                    cliente=cliente,
                    monto_recibido=monto_recibido,
                    vuelto=vuelto,
                    auto_print=False,
                )
            else:
                contenido = boleta_texto
            Path(ruta).write_text(contenido, encoding="utf-8")
            messagebox.showinfo(
                "Boleta guardada",
                f"La boleta se guardó correctamente en:\n{ruta}",
                parent=parent or self.root,
            )
        except OSError as error:
            messagebox.showerror(
                "Error al guardar",
                f"No se pudo guardar el archivo de la boleta:\n{error}",
                parent=parent or self.root,
            )

    # ==========================================
    # PESTAÑA 2: PRODUCTOS
    # ==========================================
    def _construir_tab_productos(self):
        frame_form = ctk.CTkFrame(self.tab_prods, fg_color=self.color_superficie, corner_radius=14)
        frame_form.pack(fill='x', padx=14, pady=(12, 8))
        ctk.CTkLabel(frame_form, text="Registrar producto", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).grid(
            row=0, column=0, columnspan=6, sticky="w", padx=14, pady=(12, 4)
        )

        campos = ["Código", "Nombre", "Descripción", "P. Compra", "P. Venta", "Stock Inicial", "Stock Mín", "Categoría"]
        self.entradas_prod = {}
        for i, campo in enumerate(campos):
            r, c = divmod(i, 3)
            r += 1
            ctk.CTkLabel(frame_form, text=campo, text_color=self.color_secundario).grid(row=r, column=c*2, sticky='e', padx=6, pady=5)
            if campo == "Categoría":
                ent = ctk.CTkComboBox(frame_form, width=180, values=CATEGORIAS_PRODUCTO, state="readonly")
                ent.set(CATEGORIAS_PRODUCTO[0])
            else:
                placeholder = (
                    "Ej.: 1.900"
                    if campo in {"P. Compra", "P. Venta"}
                    else "Ingrese " + campo.lower()
                )
                ent = ctk.CTkEntry(frame_form, width=180, placeholder_text=placeholder)
            ent.grid(row=r, column=c*2+1, padx=5, pady=5)
            self.entradas_prod[campo] = ent
        self.entradas_prod["Código"].bind("<Return>", self._enfocar_nombre_producto)

        frame_busqueda = ctk.CTkFrame(self.tab_prods, fg_color=self.color_superficie, corner_radius=14)
        frame_busqueda.pack(fill='x', padx=14, pady=8)
        ctk.CTkLabel(frame_busqueda, text="Buscar productos", font=("Segoe UI", 15, "bold"), text_color=self.color_texto).pack(side='left', padx=(14, 8), pady=12)
        self.prod_busqueda = ctk.CTkEntry(frame_busqueda, width=300, placeholder_text="Nombre o código de barras")
        self.prod_busqueda.pack(side='left', padx=5, pady=8)
        self.prod_busqueda.bind("<Return>", self.buscar_productos_desde_entrada)
        ctk.CTkButton(
            frame_busqueda,
            text="Buscar",
            fg_color=self.color_primario,
            hover_color=self.color_hover_primario,
            text_color=self.color_navy,
            command=lambda: self.cargar_tabla_productos(self.prod_busqueda.get()),
        ).pack(side='left', padx=5)
        ctk.CTkButton(
            frame_busqueda,
            text="Mostrar todos",
            fg_color="#EEF1F4",
            text_color=self.color_texto,
            hover_color="#E1E6EB",
            command=lambda: self.limpiar_busqueda_productos(),
        ).pack(side='left', padx=5)

        frame_btns = ctk.CTkFrame(self.tab_prods, fg_color="transparent")
        frame_btns.pack(fill='x', padx=12, pady=4)
        ctk.CTkButton(frame_btns, text="Guardar nuevo", command=self.gui_agregar_prod, fg_color=self.color_verde).pack(side='left', padx=5)
        ctk.CTkButton(
            frame_btns,
            text="Cargar seleccionado",
            command=self.gui_cargar_prod_en_formulario,
            fg_color="#EEF1F4",
            text_color=self.color_texto,
            hover_color="#E1E6EB",
        ).pack(side='left', padx=5)
        ctk.CTkButton(
            frame_btns,
            text="Actualizar producto",
            command=self.gui_actualizar_prod,
            fg_color=self.color_primario,
            hover_color=self.color_hover_primario,
            text_color=self.color_navy,
        ).pack(side='left', padx=5)
        ctk.CTkButton(
            frame_btns,
            text="Limpiar formulario",
            command=self.gui_limpiar_form_prod,
            fg_color="#EEF1F4",
            text_color=self.color_texto,
            hover_color="#E1E6EB",
        ).pack(side='left', padx=5)
        ctk.CTkButton(frame_btns, text="Eliminar seleccionado", command=self.gui_eliminar_prod, fg_color=self.color_rojo, hover_color="#A93226").pack(side='left', padx=5)
        ctk.CTkButton(
            frame_btns,
            text="✨ Regenerar Imagen IA",
            command=self.gui_regenerar_imagen_ia,
            fg_color=self.color_navy,
            hover_color="#244664",
            text_color="#FFFFFF",
        ).pack(side='left', padx=5)
        ctk.CTkButton(frame_btns, text="Refrescar lista", command=self.cargar_tabla_productos, fg_color="#EEF1F4", text_color=self.color_texto, hover_color="#E1E6EB").pack(side='left', padx=5)

        cols = ("Código", "Nombre", "Precio Venta", "Stock", "Categoría")
        panel_lista = ctk.CTkFrame(self.tab_prods, fg_color=self.color_superficie, corner_radius=14)
        panel_lista.pack(fill='both', expand=True, padx=14, pady=(4, 12))
        ctk.CTkLabel(panel_lista, text="Catálogo (doble clic para cargar en el formulario)", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=14, pady=(10, 4))
        contenido_catalogo = ctk.CTkFrame(panel_lista, fg_color="transparent")
        contenido_catalogo.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.tree_prods = ttk.Treeview(contenido_catalogo, columns=cols, show='headings', height=10)
        self._configurar_tabla(self.tree_prods)
        for col in cols:
            self.tree_prods.heading(col, text=col)
            self.tree_prods.column(col, width=150, anchor='center')
        self.tree_prods.pack(side="left", fill='both', expand=True, padx=(0, 10))
        self._crear_vista_imagen(contenido_catalogo)
        self.tree_prods.bind("<<TreeviewSelect>>", self._producto_seleccionado)
        self.tree_prods.bind("<Double-1>", lambda _e: self.gui_cargar_prod_en_formulario())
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
            bajo_stock = len(r) > 5 and r[3] is not None and r[5] is not None and int(r[3]) <= int(r[5])
            etiqueta = "stock_bajo" if bajo_stock else None
            self._insertar_fila(
                self.tree_prods,
                (r[0], r[1], _formatear_precio_clp(r[2]), r[3], r[4]),
                etiqueta=etiqueta,
            )
        filas = self.tree_prods.get_children()
        if filas and self._product_image is None:
            self.tree_prods.selection_set(filas[0])
            self._producto_seleccionado()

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

    def gui_limpiar_form_prod(self):
        for campo, entry in self.entradas_prod.items():
            if campo == "Categoría":
                entry.set(CATEGORIAS_PRODUCTO[0])
            else:
                entry.configure(state="normal")
                entry.delete(0, 'end')

    def gui_cargar_prod_en_formulario(self):
        sel = self.tree_prods.selection()
        if not sel:
            messagebox.showwarning("Selección", "Seleccione un producto de la tabla para editar.")
            return
        codigo = str(self.tree_prods.item(sel[0])['values'][0])
        prod = self.prods.buscar_producto(codigo)
        if not prod:
            messagebox.showwarning("No encontrado", "No se pudo cargar la información del producto.")
            return
        self.gui_limpiar_form_prod()
        e = self.entradas_prod
        e["Código"].insert(0, prod["codigo_barra"])
        e["Nombre"].insert(0, prod["nombre"])
        e["Descripción"].insert(0, prod["descripcion"])
        e["P. Compra"].insert(0, f"{int(round(prod['precio_compra'])):,}".replace(",", "."))
        e["P. Venta"].insert(0, f"{int(round(prod['precio_venta'])):,}".replace(",", "."))
        e["Stock Inicial"].insert(0, str(prod["stock_actual"]))
        e["Stock Inicial"].configure(state="disabled")
        e["Stock Mín"].insert(0, str(prod["stock_minimo"]))
        if prod["categoria"] in CATEGORIAS_PRODUCTO:
            e["Categoría"].set(prod["categoria"])

    def gui_agregar_prod(self):
        try:
            e = self.entradas_prod
            e["Stock Inicial"].configure(state="normal")
            codigo = e["Código"].get().strip()
            nombre = e["Nombre"].get().strip()
            descripcion = e["Descripción"].get().strip()
            categoria = e["Categoría"].get().strip()
            exito, msg = self.prods.crear_producto_db(
                codigo, nombre, descripcion,
                _parsear_precio_clp(e["P. Compra"].get()),
                _parsear_precio_clp(e["P. Venta"].get()),
                int(e["Stock Inicial"].get()), int(e["Stock Mín"].get()), categoria
            )
            if exito:
                self._solicitar_imagen_producto(codigo, nombre, categoria, forzar_ia=True)
                messagebox.showinfo("Éxito", msg)
                self.gui_limpiar_form_prod()
                self.cargar_tabla_productos()
                self.cargar_movimientos_stock()
                self._actualizar_resumen_reportes()
            else:
                messagebox.showerror("Error", msg)
        except ValueError:
            messagebox.showerror(
                "Error",
                "Ingrese precios CLP válidos (ej: 1.900, sin decimales) y stocks enteros.",
            )

    def gui_actualizar_prod(self):
        try:
            e = self.entradas_prod
            codigo = e["Código"].get().strip()
            if not codigo:
                messagebox.showwarning("Código requerido", "Cargue o ingrese el código del producto a actualizar.")
                return
            nombre = e["Nombre"].get().strip()
            descripcion = e["Descripción"].get().strip()
            categoria = e["Categoría"].get().strip()
            exito, msg = self.prods.actualizar_producto_db(
                codigo,
                nombre,
                descripcion,
                _parsear_precio_clp(e["P. Compra"].get()),
                _parsear_precio_clp(e["P. Venta"].get()),
                stock_minimo=int(e["Stock Mín"].get()),
                categoria=categoria,
            )
            if exito:
                self._solicitar_imagen_producto(codigo, nombre, categoria, forzar_ia=True)
                messagebox.showinfo("Éxito", msg)
                self.gui_limpiar_form_prod()
                self.cargar_tabla_productos()
                self._actualizar_resumen_reportes()
            else:
                messagebox.showerror("Error", msg)
        except ValueError:
            messagebox.showerror(
                "Error",
                "Ingrese precios CLP válidos (ej: 1.900, sin decimales) y stock mínimo entero.",
            )

    def gui_regenerar_imagen_ia(self):
        sel = self.tree_prods.selection()
        if not sel:
            messagebox.showwarning("Selección", "Seleccione un producto del catálogo para generar su imagen IA.")
            return
        valores = self.tree_prods.item(sel[0], "values")
        if not valores:
            return
        codigo = str(valores[0])
        nombre = str(valores[1])
        categoria = str(valores[4]) if len(valores) > 4 else "Otros"
        self._solicitar_imagen_producto(codigo, nombre, categoria, forzar_ia=True)

    def gui_eliminar_prod(self):
        sel = self.tree_prods.selection()
        if not sel:
            messagebox.showwarning("Selección", "Seleccione un producto de la tabla.")
            return
        codigo = str(self.tree_prods.item(sel[0])['values'][0])
        if messagebox.askyesno("Confirmar", f"¿Dar de baja el producto {codigo}?"):
            exito, msg = self.prods.eliminar_producto_db(codigo)
            if exito:
                self.carrito = [item for item in self.carrito if str(item["codigo_barra"]) != codigo]
                for child in self.tree_pos.get_children():
                    valores = self.tree_pos.item(child, "values")
                    if valores and str(valores[0]) == codigo:
                        self.tree_pos.delete(child)
                self._recalcular_total_carrito()
                self.cargar_tabla_productos()
                self._actualizar_resumen_reportes()
            else:
                messagebox.showerror("Error", msg)

    # ==========================================
    # PESTAÑA 3: MOVIMIENTOS Y MERMAS
    # ==========================================
    def _construir_tab_inventario(self):
        frame = ctk.CTkFrame(self.tab_inv, fg_color=self.color_superficie, corner_radius=14)
        frame.pack(padx=14, pady=(12, 8), fill='x')
        ctk.CTkLabel(frame, text="Registrar movimiento de stock", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).grid(
            row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(12, 6)
        )

        ctk.CTkLabel(frame, text="Tipo de operación", text_color=self.color_secundario).grid(row=1, column=0, sticky='e', pady=5, padx=8)
        self.inv_tipo = ctk.CTkComboBox(
            frame,
            values=["ENTRADA", "SALIDA", "MERMA"],
            state="readonly",
            width=250,
            command=self._inv_cambio_tipo,
        )
        self.inv_tipo.set("ENTRADA")
        self.inv_tipo.grid(row=1, column=1, pady=5, padx=5, sticky='w')

        ctk.CTkLabel(frame, text="Motivo de merma", text_color=self.color_secundario).grid(row=1, column=2, sticky='e', pady=5, padx=8)
        self.inv_motivo_merma = ctk.CTkComboBox(
            frame,
            values=list(MOTIVOS_MERMA),
            state="disabled",
            width=200,
        )
        self.inv_motivo_merma.set(MOTIVOS_MERMA[0])
        self.inv_motivo_merma.grid(row=1, column=3, pady=5, padx=5, sticky='w')

        ctk.CTkLabel(frame, text="Producto (código o nombre)", text_color=self.color_secundario).grid(row=2, column=0, sticky='e', pady=5, padx=8)
        self._inv_productos_sugeridos = {}
        self._inv_sugerencias_after = None
        self.inv_cod = ttk.Combobox(
            frame,
            width=36,
            font=("Segoe UI", 10),
            postcommand=self._inv_cargar_sugerencias,
        )
        self.inv_cod.grid(row=2, column=1, pady=5, padx=5, sticky='w')
        self.inv_cod.bind("<Return>", self._enfocar_cantidad)
        self.inv_cod.bind("<KeyRelease>", self._inv_actualizar_sugerencias)

        ctk.CTkLabel(frame, text="Cantidad", text_color=self.color_secundario).grid(row=3, column=0, sticky='e', pady=5, padx=8)
        self.inv_cant = ctk.CTkEntry(frame, width=250)
        self.inv_cant.grid(row=3, column=1, pady=5, padx=5, sticky='w')

        ctk.CTkLabel(frame, text="Observación / detalle", text_color=self.color_secundario).grid(row=4, column=0, sticky='e', pady=5, padx=8)
        self.inv_motivo = ctk.CTkEntry(frame, width=360, placeholder_text="Opcional")
        self.inv_motivo.grid(row=4, column=1, columnspan=3, pady=5, padx=5, sticky='w')

        ctk.CTkButton(
            frame,
            text="Ejecutar movimiento",
            command=self.gui_registrar_movimiento,
            fg_color=self.color_primario,
            hover_color=self.color_hover_primario,
            text_color=self.color_navy,
        ).grid(row=5, column=1, pady=(10, 14), sticky='w')

        panel_historial = ctk.CTkFrame(self.tab_inv, fg_color=self.color_superficie, corner_radius=14)
        panel_historial.pack(fill="both", expand=True, padx=14, pady=(8, 12))
        ctk.CTkLabel(panel_historial, text="Historial de movimientos", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=14, pady=(10, 4))
        columnas = ("Fecha", "Código", "Producto", "Tipo", "Cantidad", "Usuario", "Observación")
        self.tree_movimientos = ttk.Treeview(panel_historial, columns=columnas, show='headings', height=7)
        self._configurar_tabla(self.tree_movimientos)
        for columna in columnas:
            self.tree_movimientos.heading(columna, text=columna)
            self.tree_movimientos.column(columna, width=130, anchor='center')
        self.tree_movimientos.pack(fill='both', expand=True, padx=12, pady=(0, 5))
        scrollbar = ttk.Scrollbar(panel_historial, orient='horizontal', command=self.tree_movimientos.xview)
        scrollbar.pack(fill='x', padx=12, pady=(0, 10))
        self.tree_movimientos.configure(xscrollcommand=scrollbar.set)
        self.cargar_movimientos_stock()

    def _inv_cambio_tipo(self, tipo_seleccionado):
        if tipo_seleccionado == "MERMA":
            self.inv_motivo_merma.configure(state="readonly")
        else:
            self.inv_motivo_merma.configure(state="disabled")

    def _inv_actualizar_sugerencias(self, event):
        if event.keysym in {"Return", "Escape", "Up", "Down", "Left", "Right", "Tab"}:
            return
        if self._inv_sugerencias_after is not None:
            self.root.after_cancel(self._inv_sugerencias_after)
        self._inv_sugerencias_after = self.root.after(250, self._inv_cargar_sugerencias)

    def _inv_cargar_sugerencias(self):
        self._inv_sugerencias_after = None
        termino = self.inv_cod.get().strip()
        if termino in self._inv_productos_sugeridos:
            return
        if len(termino) < 2 or termino.isdigit():
            self._inv_productos_sugeridos.clear()
            self.inv_cod.configure(values=())
            return

        productos = self.prods.buscar_productos_db(termino)
        self._inv_productos_sugeridos = {
            f"{producto[1]} — {producto[0]}": str(producto[0])
            for producto in productos[:20]
        }
        self.inv_cod.configure(values=tuple(self._inv_productos_sugeridos))

    def cargar_movimientos_stock(self, fecha_inicio=None, fecha_fin=None):
        try:
            datos = self.reps.obtener_movimientos_stock_db(fecha_inicio, fecha_fin)
        except (ValueError, psycopg2.Error) as error:
            if isinstance(error, psycopg2.Error):
                self.db.connection.rollback()
            messagebox.showerror("Error", f"No se pudieron cargar los movimientos de stock:\n{error}")
            return
        for item in self.tree_movimientos.get_children():
            self.tree_movimientos.delete(item)
        for fila in datos:
            self._insertar_fila(self.tree_movimientos, [str(valor) for valor in fila])

    def _enfocar_cantidad(self, event):
        if event.keysym == "Return":
            self.inv_cant.focus_set()
            return "break"

    def gui_registrar_movimiento(self):
        tipo = self.inv_tipo.get()
        entrada_cod = self.inv_cod.get().strip()
        cod = self._inv_productos_sugeridos.get(entrada_cod, entrada_cod)
        observacion = self.inv_motivo.get().strip() or "Registro GUI"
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
                "Ingrese un código de barras, el nombre exacto o selecciónelo de las sugerencias.",
            )
            return
        cod = producto['codigo_barra']

        if tipo == "ENTRADA":
            exito, msg = self.inv.registrar_entrada_db(cod, cant, observacion)
        elif tipo == "SALIDA":
            exito, msg = self.inv.registrar_salida_db(cod, cant, observacion)
        else:
            motivo_merma = self.inv_motivo_merma.get().strip() or MOTIVOS_MERMA[0]
            exito, msg = self.inv.registrar_merma_db(cod, cant, motivo_merma, observacion)

        if exito:
            messagebox.showinfo("Éxito", msg)
            self.inv_cod.delete(0, 'end')
            self._inv_productos_sugeridos.clear()
            self.inv_cod.configure(values=())
            self.inv_cant.delete(0, 'end')
            self.inv_motivo.delete(0, 'end')
            self.cargar_tabla_productos()
            self.cargar_movimientos_stock()
            self._actualizar_resumen_reportes()
        else:
            messagebox.showerror("Error", msg)

    # ==========================================
    # PESTAÑA 4: REPORTES
    # ==========================================
    def _construir_tab_reportes(self):
        self._crear_tarjetas_resumen_reportes()

        frame_top = ctk.CTkFrame(self.tab_reps, fg_color="transparent")
        frame_top.pack(fill='x', padx=14, pady=(2, 4))
        reportes = (
            ("ventas", "Ventas y detalles"),
            ("diarias", "Ventas diarias"),
            ("top", "Más vendidos"),
            ("stock", "Stock bajo"),
            ("mermas", "Mermas"),
            ("movimientos", "Movimientos de stock"),
        )
        self.reporte_botones = {}
        for clave, texto in reportes:
            comando = (
                self.gui_mostrar_movimientos_stock
                if clave == "movimientos"
                else lambda tipo=clave: self.gui_mostrar_reporte(tipo)
            )
            boton = ctk.CTkButton(
                frame_top,
                text=texto,
                command=comando,
                fg_color=self.color_superficie,
                hover_color="#E9EEF3",
                text_color=self.color_navy,
                height=36,
                corner_radius=10,
            )
            boton.pack(side='left', padx=(0, 7), pady=4)
            self.reporte_botones[clave] = boton
        self.reporte_activo = None

        frame_fechas = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        frame_fechas.pack(fill='x', padx=14, pady=(2, 6))

        hoy = datetime.now().strftime('%d/%m/%Y')
        ctk.CTkLabel(frame_fechas, text="Desde", text_color=self.color_secundario).pack(side='left', padx=(14, 4), pady=10)
        self.rep_fi = ctk.CTkEntry(frame_fechas, width=130)
        self.rep_fi.insert(0, hoy)
        self.rep_fi.pack(side='left')

        ctk.CTkLabel(frame_fechas, text="Hasta", text_color=self.color_secundario).pack(side='left', padx=8)
        self.rep_ff = ctk.CTkEntry(frame_fechas, width=130)
        self.rep_ff.insert(0, hoy)
        self.rep_ff.pack(side='left')

        ctk.CTkButton(
            frame_fechas,
            text="Calcular reporte",
            fg_color=self.color_primario,
            hover_color=self.color_hover_primario,
            text_color=self.color_navy,
            command=self.gui_calcular_balance,
            height=36,
        ).pack(side='left', padx=12, pady=8)

        for etiqueta_rango, dias in (("Hoy", 0), ("7 días", 6), ("30 días", 29)):
            ctk.CTkButton(
                frame_fechas,
                text=etiqueta_rango,
                fg_color="#EEF1F4",
                hover_color="#E1E6EB",
                text_color=self.color_texto,
                width=74,
                height=32,
                command=lambda d=dias: self._aplicar_rango_fechas(d),
            ).pack(side='left', padx=3, pady=8)

        ctk.CTkButton(
            frame_fechas,
            text="Exportar CSV",
            fg_color="#EEF1F4",
            hover_color="#E1E6EB",
            text_color=self.color_navy,
            height=36,
            command=self.gui_exportar_reporte_csv,
        ).pack(side='right', padx=(6, 14), pady=8)

        self.btn_ver_detalle_venta = ctk.CTkButton(
            frame_fechas,
            text="🧾 Ver / Imprimir Boleta",
            fg_color=self.color_navy,
            hover_color="#244664",
            text_color="#FFFFFF",
            height=36,
            command=self.gui_ver_detalle_venta_seleccionada,
        )
        self.btn_ver_detalle_venta.pack(side='right', padx=6, pady=8)

        panel_grafico = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        panel_grafico.pack(fill='x', padx=14, pady=(0, 6))
        ctk.CTkLabel(
            panel_grafico,
            text="Ventas por día",
            font=("Segoe UI", 14, "bold"),
            text_color=self.color_navy,
        ).pack(anchor="w", padx=14, pady=(8, 0))
        self.canvas_reporte = tk.Canvas(
            panel_grafico,
            height=118,
            bg=self.color_superficie,
            highlightthickness=0,
        )
        self.canvas_reporte.pack(fill="x", padx=12, pady=(0, 5))
        self.canvas_reporte.bind("<Configure>", self._dibujar_grafico_reporte)
        self.ventas_grafico = []

        panel_resultados = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        panel_resultados.pack(fill='both', expand=True, padx=14, pady=(0, 10))
        self.tree_reps = ttk.Treeview(panel_resultados, show='headings', height=16)
        self._configurar_tabla(self.tree_reps)
        self.tree_reps.pack(fill='both', expand=True, padx=12, pady=(12, 5))
        self.tree_reps.bind("<Double-1>", lambda _e: self._doble_clic_tabla_reportes())
        self.lbl_reps_vacio = ctk.CTkLabel(
            panel_resultados,
            text="Selecciona un reporte para comenzar",
            font=("Segoe UI", 13),
            text_color=self.color_secundario,
        )
        self.lbl_reps_vacio.place(relx=0.5, rely=0.5, anchor="center")
        scrollbar_x = ttk.Scrollbar(panel_resultados, orient='horizontal', command=self.tree_reps.xview)
        scrollbar_x.pack(fill='x', padx=12, pady=(0, 10))
        self.tree_reps.configure(xscrollcommand=scrollbar_x.set)
        self._actualizar_resumen_reportes()

    def _crear_tarjetas_resumen_reportes(self):
        marco = ctk.CTkFrame(self.tab_reps, fg_color="transparent")
        marco.pack(fill="x", padx=14, pady=(8, 4))
        datos = (
            ("🧾", "Ventas del período", "ventas"),
            ("📦", "Productos vendidos", "productos"),
            ("⚠", "Stock bajo", "stock"),
            ("💰", "Total recaudado", "recaudado"),
        )
        self.resumen_reportes = {}
        for indice, (icono, titulo, clave) in enumerate(datos):
            tarjeta = ctk.CTkFrame(marco, fg_color=self.color_superficie, corner_radius=12)
            tarjeta.grid(row=0, column=indice, sticky="ew", padx=(0 if indice == 0 else 6, 0), pady=2)
            marco.grid_columnconfigure(indice, weight=1, uniform="resumen")
            ctk.CTkLabel(
                tarjeta,
                text=f"{icono}  {titulo}",
                font=("Segoe UI", 11),
                text_color=self.color_secundario,
            ).pack(anchor="w", padx=12, pady=(8, 0))
            valor = ctk.CTkLabel(
                tarjeta,
                text="—",
                font=("Segoe UI", 18, "bold"),
                text_color=self.color_navy,
            )
            valor.pack(anchor="w", padx=12, pady=(0, 8))
            self.resumen_reportes[clave] = valor

    def _configurar_tabla(self, tabla):
        tabla.tag_configure("fila_par", background="#FFFFFF")
        tabla.tag_configure("fila_impar", background="#F6F8FA")
        tabla.tag_configure("stock_bajo", foreground=self.color_rojo, background="#FDECEC")

    def _insertar_fila(self, tabla, valores, etiqueta=None):
        indice = len(tabla.get_children())
        etiqueta_fila = etiqueta or ("fila_par" if indice % 2 == 0 else "fila_impar")
        tabla.insert(
            "",
            "end",
            values=valores,
            tags=(etiqueta_fila,),
        )

    def _seleccionar_reporte(self, clave):
        self.reporte_activo = clave
        for nombre, boton in self.reporte_botones.items():
            activo = nombre == clave
            boton.configure(
                fg_color=self.color_primario if activo else self.color_superficie,
                hover_color=self.color_hover_primario if activo else "#E9EEF3",
                text_color=self.color_navy,
            )

    def _actualizar_resumen_reportes(self):
        try:
            inicio = self.rep_fi.get().strip()
            fin = self.rep_ff.get().strip()
            ventas, productos, recaudado, stock_bajo = self.reps.obtener_resumen_periodo_db(inicio, fin)
            datos_ventas = self.reps.obtener_ventas_diarias_periodo_db(inicio, fin)
        except (ValueError, psycopg2.Error) as error:
            messagebox.showerror("Error", f"No se pudo calcular el reporte:\n{error}")
            return False

        self.resumen_reportes["ventas"].configure(text=str(ventas))
        self.resumen_reportes["productos"].configure(text=str(productos))
        self.resumen_reportes["stock"].configure(text=str(stock_bajo))
        self.resumen_reportes["recaudado"].configure(text=_formatear_precio_clp(recaudado))
        self.ventas_grafico = datos_ventas
        self._dibujar_grafico_reporte()
        if self.reporte_activo == "movimientos":
            self.gui_mostrar_movimientos_stock()
        return True

    def _dibujar_grafico_reporte(self, _event=None):
        canvas = self.canvas_reporte
        canvas.delete("all")
        ancho = max(_event.width if _event else canvas.winfo_width(), 360)
        alto = max(_event.height if _event else canvas.winfo_height(), 100)
        if not self.ventas_grafico:
            canvas.create_text(
                ancho / 2,
                alto / 2,
                text="No hay reportes para este período",
                fill=self.color_secundario,
                font=("Segoe UI", 11),
            )
            return

        datos = self.ventas_grafico[-10:]
        maximo = max(float(fila[2] or 0) for fila in datos)
        if maximo <= 0:
            maximo = 1
        base_y = alto - 24
        espacio = 22
        disponible = max(ancho - espacio * 2, 1)
        ancho_grupo = disponible / len(datos)
        ancho_barra = max(12, min(34, ancho_grupo * 0.55))
        canvas.create_line(espacio, base_y, ancho - espacio, base_y, fill="#D9E0E7")
        for indice, fila in enumerate(datos):
            centro_x = espacio + ancho_grupo * (indice + 0.5)
            alto_barra = (base_y - 20) * float(fila[2] or 0) / maximo
            color = self.color_primario if indice == len(datos) - 1 else self.color_navy
            canvas.create_rectangle(
                centro_x - ancho_barra / 2,
                base_y - alto_barra,
                centro_x + ancho_barra / 2,
                base_y,
                fill=color,
                outline="",
            )
            canvas.create_text(
                centro_x,
                base_y + 12,
                text=str(fila[0])[:5],
                fill=self.color_secundario,
                font=("Segoe UI", 8),
            )

    def gui_mostrar_reporte(self, tipo, actualizar_resumen=True):
        self._seleccionar_reporte(tipo)
        if tipo == "ventas":
            cols = ("N° Boleta", "Fecha y Hora", "Método de Pago", "Unidades", "Productos Vendidos", "Total Venta")
            try:
                datos = self.reps.obtener_historial_ventas_db(
                    self.rep_fi.get().strip(),
                    self.rep_ff.get().strip(),
                )
            except (ValueError, psycopg2.Error) as error:
                messagebox.showerror("Error", f"No se pudo consultar el historial de ventas:\n{error}")
                return
            columnas_monetarias = {5}
        elif tipo == "diarias":
            if actualizar_resumen and not self._actualizar_resumen_reportes():
                return
            cols = ("Fecha", "N° Ventas", "Total Ingresos")
            datos = self.ventas_grafico
            columnas_monetarias = {2}
        elif tipo == "top":
            cols = ("Código", "Producto", "Total Vendido", "Ingresos Generados")
            try:
                datos = self.reps.obtener_mas_vendidos_periodo_db(
                    self.rep_fi.get().strip(),
                    self.rep_ff.get().strip(),
                )
            except (ValueError, psycopg2.Error) as error:
                messagebox.showerror("Error", f"No se pudo consultar más vendidos:\n{error}")
                return
            columnas_monetarias = {3}
        elif tipo == "mermas":
            cols = ("Fecha", "Código", "Producto", "Cantidad", "Motivo", "Pérdida", "Detalle")
            try:
                datos = self.reps.obtener_mermas_db(
                    self.rep_fi.get().strip(),
                    self.rep_ff.get().strip(),
                )
            except (ValueError, psycopg2.Error) as error:
                messagebox.showerror("Error", f"No se pudieron consultar las mermas:\n{error}")
                return
            columnas_monetarias = {5}
        else:
            cols = ("Código", "Producto", "Stock Actual", "Stock Mínimo", "Faltante")
            try:
                datos = self.reps.obtener_bajo_stock_db()
            except (ValueError, psycopg2.Error) as error:
                messagebox.showerror("Error", f"No se pudo consultar el stock bajo:\n{error}")
                return
            columnas_monetarias = set()

        self.tree_reps.config(columns=cols)
        for c in cols:
            self.tree_reps.heading(c, text=c)
            if c == "Productos Vendidos":
                ancho_c = 320
            elif c == "Detalle":
                ancho_c = 180
            else:
                ancho_c = 140
            self.tree_reps.column(c, width=ancho_c, anchor='center')

        for item in self.tree_reps.get_children():
            self.tree_reps.delete(item)
        for fila in datos:
            valores = [
                _formatear_precio_clp(valor)
                if indice in columnas_monetarias and valor is not None
                else str(valor)
                for indice, valor in enumerate(fila)
            ]
            etiqueta = "stock_bajo" if tipo == "stock" else None
            self._insertar_fila(self.tree_reps, valores, etiqueta)
        if datos:
            self.lbl_reps_vacio.place_forget()
        else:
            self.lbl_reps_vacio.configure(text="No hay reportes para este período")
            self.lbl_reps_vacio.place(relx=0.5, rely=0.5, anchor="center")

    def gui_calcular_balance(self):
        try:
            if not self._actualizar_resumen_reportes():
                return
            if self.reporte_activo == "movimientos":
                self.gui_mostrar_movimientos_stock()
            elif self.reporte_activo:
                self.gui_mostrar_reporte(self.reporte_activo, actualizar_resumen=False)
            g, p, n = self.reps.obtener_balance_db(self.rep_fi.get().strip(), self.rep_ff.get().strip())
            messagebox.showinfo(
                "Balance del Período",
                f"Ganancias Ventas: {_formatear_precio_clp(g)}\n"
                f"Pérdidas Mermas: {_formatear_precio_clp(p)}\n\n"
                f"BALANCE NETO: {_formatear_precio_clp(n)}",
            )
        except (ValueError, psycopg2.Error) as e:
            messagebox.showerror("Error", f"Formato de fecha inválido (Use DD/MM/YYYY):\n{e}")

    def gui_mostrar_movimientos_stock(self):
        self._seleccionar_reporte("movimientos")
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
            self._insertar_fila(self.tree_reps, [str(valor) for valor in fila])
        if datos:
            self.lbl_reps_vacio.place_forget()
        else:
            self.lbl_reps_vacio.configure(text="No hay reportes para este período")
            self.lbl_reps_vacio.place(relx=0.5, rely=0.5, anchor="center")

    def _doble_clic_tabla_reportes(self):
        if self.reporte_activo == "ventas":
            self.gui_ver_detalle_venta_seleccionada()

    def gui_ver_detalle_venta_seleccionada(self):
        if self.reporte_activo != "ventas":
            self.gui_mostrar_reporte("ventas")
            messagebox.showinfo(
                "Seleccione una venta",
                "Se cargó la sección 'Ventas y detalles'. Seleccione una fila (o haga doble clic en ella) para ver e imprimir su boleta.",
            )
            return

        seleccion = self.tree_reps.selection()
        if not seleccion:
            messagebox.showwarning(
                "Venta no seleccionada",
                "Seleccione una venta de la tabla (o haga doble clic sobre ella) para ver e imprimir su boleta.",
            )
            return

        valores = self.tree_reps.item(seleccion[0], "values")
        if not valores:
            return
        id_venta = valores[0]
        try:
            encabezado, items = self.reps.obtener_detalle_venta_db(id_venta)
        except (ValueError, psycopg2.Error) as error:
            messagebox.showerror("Error", f"No se pudo obtener el detalle de la venta:\n{error}")
            return

        if not encabezado:
            messagebox.showwarning("No encontrada", f"No se encontró información para la boleta #{id_venta}.")
            return

        self._mostrar_ventana_boleta(
            id_venta=encabezado["id_venta"],
            items=items,
            total=encabezado["total_venta"],
            metodo_pago=encabezado["metodo_pago"],
            fecha_hora=encabezado["fecha_hora"],
        )

    def _aplicar_rango_fechas(self, dias_atras):
        hoy = datetime.now()
        inicio = (hoy - timedelta(days=dias_atras)).strftime('%d/%m/%Y')
        fin = hoy.strftime('%d/%m/%Y')
        self.rep_fi.delete(0, "end")
        self.rep_fi.insert(0, inicio)
        self.rep_ff.delete(0, "end")
        self.rep_ff.insert(0, fin)
        if not self._actualizar_resumen_reportes():
            return
        if self.reporte_activo and self.reporte_activo != "movimientos":
            self.gui_mostrar_reporte(self.reporte_activo, actualizar_resumen=False)

    def gui_exportar_reporte_csv(self):
        filas = self.tree_reps.get_children()
        columnas = self.tree_reps["columns"]
        if not filas or not columnas:
            messagebox.showwarning("Sin datos", "No hay datos en la tabla de reportes para exportar.")
            return
        nombre_reporte = self.reporte_activo or "reporte"
        marca_tiempo = datetime.now().strftime("%Y%m%d_%H%M")
        ruta = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("Archivo CSV", "*.csv")],
            initialfile=f"reporte_{nombre_reporte}_{marca_tiempo}.csv",
            title="Guardar reporte como CSV",
        )
        if not ruta:
            return
        try:
            with open(ruta, mode="w", newline="", encoding="utf-8-sig") as archivo:
                escritor = csv.writer(archivo, delimiter=";")
                escritor.writerow(columnas)
                for item in filas:
                    escritor.writerow(self.tree_reps.item(item, "values"))
            messagebox.showinfo("Exportación exitosa", f"Reporte exportado correctamente en:\n{ruta}")
        except OSError as error:
            messagebox.showerror("Error al exportar", f"No se pudo guardar el archivo CSV:\n{error}")

    def al_cerrar(self):
        self._image_executor.shutdown(wait=False, cancel_futures=True)
        self.db.desconectar()
        self.root.destroy()

if __name__ == "__main__":
    try:
        root = ctk.CTk()
        app = AplicacionGUI(root)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror("Error de inicio", f"No se pudo iniciar la aplicación:\n{exc}")