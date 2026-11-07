import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
import re
import psycopg2
import customtkinter as ctk
from PIL import Image
from models.conexion import Database
from models.productos import GestorProductos, CATEGORIAS_PRODUCTO
from models.imagenes_productos import obtener_imagen_producto
from models.ventas import GestorVentas
from models.inventario import GestorInventario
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
        self.color_fondo = "#F3F6FB"
        self.color_superficie = "#FFFFFF"
        self.color_texto = "#152238"
        self.color_secundario = "#64748B"
        self.color_primario = "#2563EB"
        self.color_verde = "#15966A"
        self._image_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="product-image")
        self._image_request_id = 0
        self._product_image = None
        self._image_views = []
        self._fallback_images = {
            "Abarrotes": "🛒",
            "Bebidas": "🥤",
            "Panadería y pastelería": "🥖",
            "Frutas": "🍎",
            "Verduras": "🥬",
            "Carnes y aves": "🥩",
            "Pescados y mariscos": "🐟",
            "Lácteos y huevos": "🥛",
            "Congelados": "🧊",
            "Snacks y confitería": "🍪",
            "Aseo del hogar": "🧽",
            "Cuidado personal": "🧴",
            "Mascotas": "🐾",
            "Otros": "📦",
        }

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
            background="#E9EFF8",
            foreground=self.color_texto,
            font=("Segoe UI Semibold", 10),
            relief="flat",
        )
        style.map(
            "Treeview",
            background=[("selected", "#DBEAFE")],
            foreground=[("selected", self.color_texto)],
        )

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
        encabezado = ctk.CTkFrame(self.root, fg_color="transparent")
        encabezado.pack(fill="x", padx=24, pady=(20, 6))
        ctk.CTkLabel(
            encabezado,
            text="NIU MARKET",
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
            segmented_button_fg_color="#E5EAF2",
            segmented_button_selected_color=self.color_primario,
            segmented_button_selected_hover_color="#1D4ED8",
            segmented_button_unselected_color="#E5EAF2",
            segmented_button_unselected_hover_color="#D7E0ED",
            text_color=self.color_texto,
            corner_radius=14,
        )
        self.notebook.pack(fill="both", expand=True, padx=20, pady=(4, 18))
        self.tab_pos = self.notebook.add("🛒  Punto de venta")
        self.tab_prods = self.notebook.add("📦  Productos")
        self.tab_inv = self.notebook.add("🔄  Inventario")
        self.tab_reps = self.notebook.add("📊  Reportes")

        self._construir_tab_pos()
        self._construir_tab_productos()
        self._construir_tab_inventario()
        self._construir_tab_reportes()

    # ==========================================
    # PESTAÑA 1: PUNTO DE VENTA
    # ==========================================
    def _construir_tab_pos(self):
        frame_top = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        frame_top.pack(fill='x', padx=14, pady=(12, 8))
        ctk.CTkLabel(frame_top, text="Agregar al carrito", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).grid(
            row=0, column=0, columnspan=6, sticky="w", padx=16, pady=(12, 4)
        )

        ctk.CTkLabel(frame_top, text="Código de barra", text_color=self.color_secundario).grid(row=1, column=0, padx=8, pady=8)
        self.pos_codigo = ctk.CTkEntry(frame_top, width=220, placeholder_text="Escanee o escriba el código")
        self.pos_codigo.grid(row=1, column=1, padx=5, pady=8)
        self.pos_codigo.bind("<Return>", self._pos_agregar_al_presionar_enter)

        ctk.CTkLabel(frame_top, text="Cantidad", text_color=self.color_secundario).grid(row=1, column=2, padx=5, pady=8)
        self.pos_cantidad = ctk.CTkEntry(frame_top, width=90)
        self.pos_cantidad.insert(0, "1")
        self.pos_cantidad.grid(row=1, column=3, padx=5, pady=8)

        ctk.CTkButton(frame_top, text="Agregar producto", command=self.pos_agregar_item, fg_color=self.color_primario).grid(row=1, column=4, padx=10, pady=8)
        ctk.CTkButton(frame_top, text="Vaciar carrito", command=self.pos_limpiar, fg_color="#E9EFF8", text_color=self.color_texto, hover_color="#D7E0ED").grid(row=1, column=5, padx=8, pady=8)

        cols = ("Código", "Nombre", "Cant", "P. Unitario", "Subtotal")
        panel_carrito = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        panel_carrito.pack(fill="both", expand=True, padx=14, pady=8)
        ctk.CTkLabel(panel_carrito, text="Detalle de venta", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=16, pady=(12, 6))
        contenido = ctk.CTkFrame(panel_carrito, fg_color="transparent")
        contenido.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        contenido.grid_columnconfigure(0, weight=1)
        contenido.grid_rowconfigure(0, weight=1)
        self.tree_pos = ttk.Treeview(contenido, columns=cols, show='headings', height=14)
        for c in cols:
            self.tree_pos.heading(c, text=c)
            self.tree_pos.column(c, width=150, anchor='center')
        self.tree_pos.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._crear_vista_imagen(contenido, row=0, column=1)

        frame_bot = ctk.CTkFrame(self.tab_pos, fg_color=self.color_superficie, corner_radius=14)
        frame_bot.pack(fill='x', padx=14, pady=(8, 12))

        self.lbl_total = ctk.CTkLabel(frame_bot, text="TOTAL: $0 CLP", font=("Segoe UI", 22, "bold"), text_color=self.color_primario)
        self.lbl_total.pack(side='left', padx=18, pady=12)

        ctk.CTkButton(frame_bot, text="Finalizar venta", command=self.pos_finalizar, fg_color=self.color_verde, hover_color="#0F7A56", height=40).pack(side='right', padx=14, pady=10)
        self.pos_metodo = ctk.CTkComboBox(frame_bot, values=["EFECTIVO", "TARJETA", "TRANSFERENCIA"], state="readonly", width=180)
        self.pos_metodo.set("EFECTIVO")
        self.pos_metodo.pack(side='right', padx=10)
        ctk.CTkLabel(frame_bot, text="Método de pago", text_color=self.color_secundario).pack(side='right')

    def _crear_vista_imagen(self, parent, row=None, column=None, side="right"):
        tarjeta = ctk.CTkFrame(parent, width=220, fg_color="#F3F6FB", corner_radius=12)
        if row is not None and column is not None:
            tarjeta.grid(row=row, column=column, sticky="ns")
        else:
            tarjeta.pack(side=side, fill="y", padx=(10, 0))
        tarjeta.grid_propagate(False)
        ctk.CTkLabel(
            tarjeta,
            text="Imagen del producto",
            font=("Segoe UI", 13, "bold"),
            text_color=self.color_texto,
        ).pack(pady=(14, 8))
        image_label = ctk.CTkLabel(tarjeta, text="📦", font=("Segoe UI Emoji", 64))
        image_label.pack(expand=True, padx=10, pady=5)
        status_label = ctk.CTkLabel(
            tarjeta,
            text="Escanee un producto para ver su imagen",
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

    def _solicitar_imagen_producto(self, codigo_barra, nombre, categoria="Otros"):
        self._image_request_id += 1
        request_id = self._image_request_id
        icono = self._fallback_images.get(categoria, "📦")
        for image_label, status_label in self._image_views:
            image_label.configure(image=None, text=icono, font=("Segoe UI Emoji", 64))
            status_label.configure(text=f"Buscando imagen de {nombre}…")
        self._product_image = None
        future = self._image_executor.submit(obtener_imagen_producto, codigo_barra, nombre)

        def completar(resultado):
            try:
                ruta = resultado.result()
            except Exception:
                ruta = None
            try:
                self.root.after(0, self._mostrar_imagen_producto, request_id, ruta, nombre, icono)
            except (RuntimeError, tk.TclError):
                pass

        future.add_done_callback(completar)

    def _mostrar_imagen_producto(self, request_id, ruta, nombre, icono):
        if request_id != self._image_request_id or not self.root.winfo_exists():
            return
        if ruta:
            try:
                with Image.open(Path(ruta)) as imagen:
                    imagen_cargada = imagen.convert("RGB")
                self._product_image = ctk.CTkImage(
                    light_image=imagen_cargada,
                    dark_image=imagen_cargada,
                    size=(190, 190),
                )
                for image_label, status_label in self._image_views:
                    image_label.configure(image=self._product_image, text="")
                    status_label.configure(text=f"{nombre} · Open Food Facts")
                return
            except (OSError, ValueError):
                pass
        for image_label, status_label in self._image_views:
            image_label.configure(image=None, text=icono, font=("Segoe UI Emoji", 64))
            status_label.configure(text=f"Sin foto disponible · {nombre}")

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
        self._solicitar_imagen_producto(codigo, prod["nombre"], prod["categoria"])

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
                        self.tree_pos.item(
                            child,
                            values=(
                                codigo,
                                prod['nombre'],
                                nueva_cantidad,
                                _formatear_precio_clp(prod['precio_venta']),
                                _formatear_precio_clp(subtotal_nuevo),
                            ),
                        )
                        break
                self.lbl_total.config(text=f"TOTAL: {_formatear_precio_clp(self.total_venta)}")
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
        self.tree_pos.insert(
            "",
            "end",
            values=(
                codigo,
                prod['nombre'],
                cant,
                _formatear_precio_clp(prod['precio_venta']),
                _formatear_precio_clp(subtotal),
            ),
        )
        self.lbl_total.config(text=f"TOTAL: {_formatear_precio_clp(self.total_venta)}")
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
            messagebox.showinfo(
                "Venta Exitosa",
                f"Ticket #{res} registrado.\nTotal pagado: {_formatear_precio_clp(self.total_venta)}",
            )
            self.pos_limpiar()
            self.cargar_tabla_productos()
            self.cargar_movimientos_stock()
        else:
            messagebox.showerror("Error en Venta", res)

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
            command=lambda: self.cargar_tabla_productos(self.prod_busqueda.get()),
        ).pack(side='left', padx=5)
        ctk.CTkButton(
            frame_busqueda,
            text="Mostrar todos",
            fg_color="#E9EFF8",
            text_color=self.color_texto,
            hover_color="#D7E0ED",
            command=lambda: self.limpiar_busqueda_productos(),
        ).pack(side='left', padx=5)

        frame_btns = ctk.CTkFrame(self.tab_prods, fg_color="transparent")
        frame_btns.pack(fill='x', padx=12, pady=4)
        ctk.CTkButton(frame_btns, text="Guardar producto", command=self.gui_agregar_prod, fg_color=self.color_verde).pack(side='left', padx=5)
        ctk.CTkButton(frame_btns, text="Eliminar seleccionado", command=self.gui_eliminar_prod, fg_color="#DC4C4C", hover_color="#B83232").pack(side='left', padx=5)
        ctk.CTkButton(frame_btns, text="Refrescar lista", command=self.cargar_tabla_productos, fg_color="#E9EFF8", text_color=self.color_texto, hover_color="#D7E0ED").pack(side='left', padx=5)

        cols = ("Código", "Nombre", "Precio Venta", "Stock", "Categoría")
        panel_lista = ctk.CTkFrame(self.tab_prods, fg_color=self.color_superficie, corner_radius=14)
        panel_lista.pack(fill='both', expand=True, padx=14, pady=(4, 12))
        ctk.CTkLabel(panel_lista, text="Catálogo", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=14, pady=(10, 4))
        contenido_catalogo = ctk.CTkFrame(panel_lista, fg_color="transparent")
        contenido_catalogo.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.tree_prods = ttk.Treeview(contenido_catalogo, columns=cols, show='headings', height=10)
        for col in cols:
            self.tree_prods.heading(col, text=col)
            self.tree_prods.column(col, width=150, anchor='center')
        self.tree_prods.pack(side="left", fill='both', expand=True, padx=(0, 10))
        self._crear_vista_imagen(contenido_catalogo)
        self.tree_prods.bind("<<TreeviewSelect>>", self._producto_seleccionado)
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
            self.tree_prods.insert(
                "",
                "end",
                values=(r[0], r[1], _formatear_precio_clp(r[2]), r[3], r[4]),
            )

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
                _parsear_precio_clp(e["P. Compra"].get()),
                _parsear_precio_clp(e["P. Venta"].get()),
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
            messagebox.showerror(
                "Error",
                "Ingrese precios CLP válidos (ej: 1.900, sin decimales) y stocks enteros.",
            )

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
        frame = ctk.CTkFrame(self.tab_inv, fg_color=self.color_superficie, corner_radius=14)
        frame.pack(padx=14, pady=(12, 8), fill='x')
        ctk.CTkLabel(frame, text="Registrar movimiento de stock", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 6)
        )

        ctk.CTkLabel(frame, text="Tipo de operación", text_color=self.color_secundario).grid(row=1, column=0, sticky='e', pady=5, padx=8)
        self.inv_tipo = ctk.CTkComboBox(frame, values=["ENTRADA", "SALIDA", "MERMA"], state="readonly", width=250)
        self.inv_tipo.set("ENTRADA")
        self.inv_tipo.grid(row=1, column=1, pady=5, padx=5, sticky='w')

        ctk.CTkLabel(frame, text="Código o nombre exacto", text_color=self.color_secundario).grid(row=2, column=0, sticky='e', pady=5, padx=8)
        self.inv_cod = ctk.CTkEntry(frame, width=250, placeholder_text="Escanee o escriba el nombre")
        self.inv_cod.grid(row=2, column=1, pady=5, padx=5, sticky='w')
        self.inv_cod.bind("<Return>", self._enfocar_cantidad)

        ctk.CTkLabel(frame, text="Cantidad", text_color=self.color_secundario).grid(row=3, column=0, sticky='e', pady=5, padx=8)
        self.inv_cant = ctk.CTkEntry(frame, width=250)
        self.inv_cant.grid(row=3, column=1, pady=5, padx=5, sticky='w')

        ctk.CTkLabel(frame, text="Motivo / observación", text_color=self.color_secundario).grid(row=4, column=0, sticky='e', pady=5, padx=8)
        self.inv_motivo = ctk.CTkEntry(frame, width=360, placeholder_text="Opcional")
        self.inv_motivo.grid(row=4, column=1, pady=5, padx=5, sticky='w')

        ctk.CTkButton(frame, text="Ejecutar movimiento", command=self.gui_registrar_movimiento, fg_color=self.color_primario).grid(row=5, column=1, pady=(10, 14), sticky='w')

        panel_historial = ctk.CTkFrame(self.tab_inv, fg_color=self.color_superficie, corner_radius=14)
        panel_historial.pack(fill="both", expand=True, padx=14, pady=(8, 12))
        ctk.CTkLabel(panel_historial, text="Historial de movimientos", font=("Segoe UI", 16, "bold"), text_color=self.color_texto).pack(anchor="w", padx=14, pady=(10, 4))
        columnas = ("Fecha", "Código", "Producto", "Tipo", "Cantidad", "Usuario", "Observación")
        self.tree_movimientos = ttk.Treeview(panel_historial, columns=columnas, show='headings', height=7)
        for columna in columnas:
            self.tree_movimientos.heading(columna, text=columna)
            self.tree_movimientos.column(columna, width=130, anchor='center')
        self.tree_movimientos.pack(fill='both', expand=True, padx=12, pady=(0, 5))
        scrollbar = ttk.Scrollbar(panel_historial, orient='horizontal', command=self.tree_movimientos.xview)
        scrollbar.pack(fill='x', padx=12, pady=(0, 10))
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
        frame_top = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        frame_top.pack(fill='x', padx=14, pady=(12, 6))

        ctk.CTkButton(frame_top, text="Ventas diarias", command=lambda: self.gui_mostrar_reporte("diarias"), fg_color=self.color_primario).pack(side='left', padx=5, pady=10)
        ctk.CTkButton(frame_top, text="Más vendidos", command=lambda: self.gui_mostrar_reporte("top"), fg_color=self.color_primario).pack(side='left', padx=5, pady=10)
        ctk.CTkButton(frame_top, text="Stock bajo", command=lambda: self.gui_mostrar_reporte("stock"), fg_color=self.color_primario).pack(side='left', padx=5, pady=10)
        ctk.CTkButton(frame_top, text="Mermas", command=lambda: self.gui_mostrar_reporte("mermas"), fg_color=self.color_primario).pack(side='left', padx=5, pady=10)
        ctk.CTkButton(
            frame_top,
            text="Movimientos de stock",
            fg_color="#E9EFF8",
            text_color=self.color_texto,
            hover_color="#D7E0ED",
            command=self.gui_mostrar_movimientos_stock,
        ).pack(side='left', padx=5, pady=10)

        frame_fechas = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        frame_fechas.pack(fill='x', padx=14, pady=6)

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
            text="Calcular balance",
            fg_color=self.color_verde,
            command=self.gui_calcular_balance,
        ).pack(side='left', padx=12, pady=8)

        panel_resultados = ctk.CTkFrame(self.tab_reps, fg_color=self.color_superficie, corner_radius=14)
        panel_resultados.pack(fill='both', expand=True, padx=14, pady=(6, 12))
        self.tree_reps = ttk.Treeview(panel_resultados, show='headings', height=16)
        self.tree_reps.pack(fill='both', expand=True, padx=12, pady=(12, 5))
        scrollbar_x = ttk.Scrollbar(panel_resultados, orient='horizontal', command=self.tree_reps.xview)
        scrollbar_x.pack(fill='x', padx=12, pady=(0, 10))
        self.tree_reps.configure(xscrollcommand=scrollbar_x.set)

    def gui_mostrar_reporte(self, tipo):
        if tipo == "diarias":
            cols = ("Fecha", "N° Ventas", "Total Ingresos")
            datos = self.reps.obtener_ventas_diarias_db()
            columnas_monetarias = {2}
        elif tipo == "top":
            cols = ("Código", "Producto", "Total Vendido", "Ingresos Generados")
            datos = self.reps.obtener_mas_vendidos_db()
            columnas_monetarias = {3}
        elif tipo == "mermas":
            cols = ("Fecha", "Código", "Producto", "Cantidad", "Motivo", "Pérdida", "Detalle")
            datos = self.reps.obtener_mermas_db()
            columnas_monetarias = {5}
        else:
            cols = ("Código", "Producto", "Stock Actual", "Stock Mínimo", "Faltante")
            datos = self.reps.obtener_bajo_stock_db()
            columnas_monetarias = set()

        self.tree_reps.config(columns=cols)
        for c in cols:
            self.tree_reps.heading(c, text=c)
            self.tree_reps.column(c, width=180 if c == "Detalle" else 150, anchor='center')

        for item in self.tree_reps.get_children():
            self.tree_reps.delete(item)
        for fila in datos:
            valores = [
                _formatear_precio_clp(valor)
                if indice in columnas_monetarias and valor is not None
                else str(valor)
                for indice, valor in enumerate(fila)
            ]
            self.tree_reps.insert("", "end", values=valores)

    def gui_calcular_balance(self):
        try:
            g, p, n = self.reps.obtener_balance_db(self.rep_fi.get().strip(), self.rep_ff.get().strip())
            self.gui_mostrar_movimientos_stock()
            messagebox.showinfo(
                "Balance del Período",
                f"Ganancias Ventas: {_formatear_precio_clp(g)}\n"
                f"Pérdidas Mermas: {_formatear_precio_clp(p)}\n\n"
                f"BALANCE NETO: {_formatear_precio_clp(n)}",
            )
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