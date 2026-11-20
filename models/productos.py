import psycopg2
import math
from tabulate import tabulate
from models.imagenes_productos import generar_imagen_ia_producto

CATEGORIAS_PRODUCTO = (
    "Abarrotes",
    "Bebidas",
    "Panadería y pastelería",
    "Frutas",
    "Verduras",
    "Carnes y aves",
    "Pescados y mariscos",
    "Lácteos y huevos",
    "Congelados",
    "Snacks y confitería",
    "Aseo del hogar",
    "Cuidado personal",
    "Mascotas",
    "Otros",
)


class GestorProductos:
    def __init__(self, connection, cursor):
        self.connection = connection
        self.cursor = cursor

    def _validar_producto(self, codigo_barra, nombre, descripcion, precio_compra, precio_venta, stock_inicial, stock_minimo, categoria):
        if not codigo_barra or not codigo_barra.strip():
            raise ValueError("El código de barras es obligatorio.")
        codigo_barra = codigo_barra.strip()
        if len(codigo_barra) > 50:
            raise ValueError("El código de barras no puede superar los 50 caracteres.")
        if not nombre or not nombre.strip():
            raise ValueError("El nombre del producto es obligatorio.")
        nombre = nombre.strip()
        if len(nombre) > 100:
            raise ValueError("El nombre del producto no puede superar los 100 caracteres.")
        descripcion = (descripcion or '').strip()
        if len(descripcion) > 255:
            raise ValueError("La descripción no puede superar los 255 caracteres.")
        try:
            precio_compra = float(precio_compra)
            precio_venta = float(precio_venta)
            stock_inicial = int(stock_inicial)
            stock_minimo = int(stock_minimo)
        except (TypeError, ValueError):
            raise ValueError("Verifique que los precios y stocks sean números válidos.")
        if (
            not math.isfinite(precio_compra)
            or not math.isfinite(precio_venta)
            or precio_compra <= 0
            or precio_venta <= 0
        ):
            raise ValueError("Los precios deben ser mayores a cero.")
        if precio_venta < precio_compra:
            raise ValueError("El precio de venta no puede ser menor que el precio de compra.")
        if stock_inicial < 0 or stock_minimo < 0:
            raise ValueError("Los stocks no pueden ser negativos.")
        categoria = (categoria or '').strip()
        if categoria not in CATEGORIAS_PRODUCTO:
            raise ValueError("Seleccione una categoría válida de la lista.")
        return codigo_barra.strip(), nombre.strip(), (descripcion or '').strip(), precio_compra, precio_venta, stock_inicial, stock_minimo, categoria

    # --- MÉTODOS DE DATOS (Usados por GUI y Consola) ---
    def crear_producto_db(self, codigo_barra, nombre, descripcion, precio_compra, precio_venta, stock_inicial, stock_minimo, categoria):
        try:
            codigo_barra, nombre, descripcion, precio_compra, precio_venta, stock_inicial, stock_minimo, categoria = self._validar_producto(
                codigo_barra, nombre, descripcion, precio_compra, precio_venta, stock_inicial, stock_minimo, categoria
            )
            sql = """
            INSERT INTO productos 
            (codigo_barra, nombre, descripcion, precio_compra, precio_venta, 
             stock_actual, stock_minimo, categoria)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            self.cursor.execute(sql, (codigo_barra, nombre, descripcion,
                                     precio_compra, precio_venta,
                                     stock_inicial, stock_minimo, categoria))
            if stock_inicial > 0:
                self.cursor.execute(
                    """
                    INSERT INTO movimientos_stock
                        (codigo_barra, tipo_movimiento, cantidad, usuario, observaciones)
                    VALUES (%s, 'AJUSTE', %s, %s, %s)
                    """,
                    (
                        codigo_barra,
                        stock_inicial,
                        'SISTEMA',
                        'Stock inicial al crear el producto',
                    ),
                )
            self.connection.commit()
            if hasattr(self.connection, "dsn"):
                generar_imagen_ia_producto(
                    codigo_barra,
                    nombre,
                    categoria=categoria,
                    descripcion=descripcion,
                    forzar=True,
                )
            return True, f"Producto '{nombre}' agregado exitosamente con su referencia visual IA"
        except ValueError as error:
            return False, str(error)
        except psycopg2.Error as error:
            self.connection.rollback()
            return False, str(error)

    def buscar_producto(self, codigo_barra):
        try:
            sql_codigo = """
            SELECT codigo_barra, nombre, descripcion, precio_compra, 
                   precio_venta, stock_actual, stock_minimo, categoria
            FROM productos
            WHERE codigo_barra = %s AND activo = 'S'
            """
            termino = str(codigo_barra or '').strip()
            self.cursor.execute(sql_codigo, (termino,))
            resultado = self.cursor.fetchone()
            if not resultado and termino:
                self.cursor.execute(
                    """
                    SELECT codigo_barra, nombre, descripcion, precio_compra,
                           precio_venta, stock_actual, stock_minimo, categoria
                    FROM productos
                    WHERE LOWER(nombre) = LOWER(%s) AND activo = 'S'
                    LIMIT 2
                    """,
                    (termino,),
                )
                resultados = self.cursor.fetchall()
                if len(resultados) != 1:
                    return None
                resultado = resultados[0]
            if not resultado:
                return None
            return {
                'codigo_barra': resultado[0],
                'nombre': resultado[1],
                'descripcion': resultado[2] or '',
                'precio_compra': float(resultado[3]),
                'precio_venta': float(resultado[4]),
                'stock_actual': int(resultado[5]),
                'stock_minimo': int(resultado[6]),
                'categoria': resultado[7] or ''
            }
        except psycopg2.Error as error:
            self.connection.rollback()
            print(f"✗ Error al buscar producto: {error}")
            return None

    def buscar_productos_db(self, termino):
        termino = str(termino or '').strip()
        if not termino:
            return self.obtener_productos_db()
        try:
            self.cursor.execute(
                """
                SELECT codigo_barra, nombre, precio_venta, stock_actual, categoria, stock_minimo
                FROM productos
                WHERE activo = 'S'
                  AND (codigo_barra ILIKE %s OR nombre ILIKE %s)
                ORDER BY nombre
                LIMIT 100
                """,
                (f"%{termino}%", f"%{termino}%"),
            )
            return self.cursor.fetchall()
        except psycopg2.Error as error:
            self.connection.rollback()
            print(f"\n✗ Error al buscar productos: {error}")
            return []

    def actualizar_producto_db(
        self,
        codigo_barra,
        nombre,
        descripcion,
        precio_compra,
        precio_venta,
        stock_minimo=None,
        categoria=None,
    ):
        try:
            if not codigo_barra or not str(codigo_barra).strip():
                return False, "El código de barras es obligatorio."
            codigo_limpio = str(codigo_barra).strip()
            if len(codigo_limpio) > 50:
                return False, "El código de barras no puede superar los 50 caracteres."
            if not nombre or not str(nombre).strip():
                return False, "El nombre del producto es obligatorio."
            nombre_limpio = str(nombre).strip()
            if len(nombre_limpio) > 100:
                return False, "El nombre del producto no puede superar los 100 caracteres."
            descripcion_limpia = str(descripcion or '').strip()
            if len(descripcion_limpia) > 255:
                return False, "La descripción no puede superar los 255 caracteres."
            try:
                precio_compra = float(precio_compra)
                precio_venta = float(precio_venta)
            except (TypeError, ValueError):
                return False, "Verifique que los precios sean números válidos."
            if (
                not math.isfinite(precio_compra)
                or not math.isfinite(precio_venta)
                or precio_compra <= 0
                or precio_venta <= 0
            ):
                return False, "Los precios deben ser mayores a cero."
            if precio_venta < precio_compra:
                return False, "El precio de venta no puede ser menor que el precio de compra."

            campos_extra = []
            valores_extra = []

            if stock_minimo is not None:
                try:
                    stock_minimo = int(stock_minimo)
                except (TypeError, ValueError):
                    return False, "El stock mínimo debe ser un número entero válido."
                if stock_minimo < 0:
                    return False, "El stock mínimo no puede ser negativo."
                campos_extra.append("stock_minimo=%s")
                valores_extra.append(stock_minimo)

            if categoria is not None:
                categoria = str(categoria).strip()
                if categoria not in CATEGORIAS_PRODUCTO:
                    return False, "Seleccione una categoría válida de la lista."
                campos_extra.append("categoria=%s")
                valores_extra.append(categoria)

            set_extra = (", " + ", ".join(campos_extra)) if campos_extra else ""
            sql = f"""
            UPDATE productos 
            SET nombre=%s, descripcion=%s, precio_compra=%s, precio_venta=%s{set_extra}
            WHERE codigo_barra=%s AND activo = 'S'
            """
            parametros = (
                nombre.strip(),
                (descripcion or '').strip(),
                precio_compra,
                precio_venta,
                *valores_extra,
                str(codigo_barra).strip(),
            )
            self.cursor.execute(sql, parametros)
            if self.cursor.rowcount == 0:
                self.connection.rollback()
                return False, "El producto no existe o está inactivo."
            self.connection.commit()
            if hasattr(self.connection, "dsn"):
                generar_imagen_ia_producto(
                    str(codigo_barra).strip(),
                    nombre.strip(),
                    categoria=categoria or "Otros",
                    descripcion=(descripcion or "").strip(),
                    forzar=True,
                )
            return True, "Producto actualizado exitosamente"
        except psycopg2.Error as error:
            self.connection.rollback()
            return False, str(error)

    def eliminar_producto_db(self, codigo_barra):
        try:
            codigo = str(codigo_barra or '').strip()
            if not codigo:
                return False, "El código de barras es obligatorio."
            self.cursor.execute(
                "UPDATE productos SET activo = 'N' WHERE codigo_barra = %s AND activo = 'S'",
                (codigo,),
            )
            if self.cursor.rowcount == 0:
                self.connection.rollback()
                return False, "El producto no existe o ya está inactivo."
            self.connection.commit()
            return True, "Producto eliminado exitosamente"
        except psycopg2.Error as error:
            self.connection.rollback()
            return False, str(error)

    def obtener_productos_db(self):
        try:
            sql = "SELECT codigo_barra, nombre, precio_venta, stock_actual, categoria, stock_minimo FROM productos WHERE activo = 'S' ORDER BY nombre"
            self.cursor.execute(sql)
            return self.cursor.fetchall()
        except psycopg2.Error as error:
            self.connection.rollback()
            print(f"\n✗ Error al listar: {error}")
            return []

    # --- MÉTODOS DE CONSOLA ---
    def agregar_producto(self):
        print("\n" + "="*50)
        print("       AGREGAR NUEVO PRODUCTO")
        print("="*50)
        
        codigo_barra = input("Código de barras (escáner) o identificador interno: ").strip()
        nombre = input("Nombre del producto: ").strip()
        descripcion = input("Descripción: ").strip()
        try:
            precio_compra = float(input("Precio de compra (CLP): "))
            precio_venta = float(input("Precio de venta (CLP): "))
            stock_inicial = int(input("Stock inicial: "))
            stock_minimo = int(input("Stock mínimo: "))
        except ValueError:
            print("✗ Error: Debes ingresar números válidos")
            return

        print("Categorías:")
        for indice, opcion in enumerate(CATEGORIAS_PRODUCTO, start=1):
            print(f"{indice}. {opcion}")
        try:
            seleccion = int(input("Seleccione categoría: ").strip())
            categoria = CATEGORIAS_PRODUCTO[seleccion - 1]
        except (ValueError, IndexError):
            print("✗ Seleccione una categoría válida.")
            return
        exito, msg = self.crear_producto_db(codigo_barra, nombre, descripcion, precio_compra, precio_venta, stock_inicial, stock_minimo, categoria)
        print(f"\n✓ {msg}" if exito else f"\n✗ Error al agregar producto: {msg}")

    def mostrar_producto(self, producto):
        if producto:
            print("\n" + "="*50)
            print(f"Código: {producto['codigo_barra']} | Nombre: {producto['nombre']}")
            print(f"Desc: {producto['descripcion']} | Cat: {producto['categoria']}")
            print(f"Compra: ${producto['precio_compra']:,.0f} | Venta: ${producto['precio_venta']:,.0f}")
            print(f"Stock: {producto['stock_actual']} | Mínimo: {producto['stock_minimo']}")
            margen = ((producto['precio_venta'] - producto['precio_compra']) / producto['precio_compra'] * 100)
            print(f"Margen: {margen:.1f}%")
            print("="*50)
        else:
            print("\n✗ Producto no encontrado")

    def actualizar_producto(self, codigo_barra):
        producto = self.buscar_producto(codigo_barra)
        if not producto:
            print("\n✗ Producto no encontrado")
            return

        codigo_real = producto['codigo_barra']
        self.mostrar_producto(producto)
        print("\nDeje en blanco para mantener el valor actual")

        nombre = input(f"Nuevo nombre [{producto['nombre']}]: ").strip() or producto['nombre']
        descripcion = input(f"Nueva descripción [{producto['descripcion']}]: ").strip() or producto['descripcion']

        try:
            pc_input = input(f"Nuevo precio compra [{producto['precio_compra']}]: ").strip()
            precio_compra = float(pc_input) if pc_input else producto['precio_compra']

            pv_input = input(f"Nuevo precio venta [{producto['precio_venta']}]: ").strip()
            precio_venta = float(pv_input) if pv_input else producto['precio_venta']

            sm_input = input(f"Nuevo stock mínimo [{producto['stock_minimo']}]: ").strip()
            stock_minimo = int(sm_input) if sm_input else producto['stock_minimo']
        except ValueError:
            print("✗ Error: Debe ingresar valores numéricos válidos para precios y stock mínimo.")
            return

        categoria = producto['categoria'] or CATEGORIAS_PRODUCTO[0]
        print("Categorías (Enter para mantener la actual):")
        for indice, opcion in enumerate(CATEGORIAS_PRODUCTO, start=1):
            print(f"{indice}. {opcion}")
        cat_input = input(f"Seleccione categoría [{categoria}]: ").strip()
        if cat_input:
            try:
                seleccion = int(cat_input)
                if not 1 <= seleccion <= len(CATEGORIAS_PRODUCTO):
                    raise IndexError
                categoria = CATEGORIAS_PRODUCTO[seleccion - 1]
            except (ValueError, IndexError):
                print("✗ Seleccione una categoría válida.")
                return

        exito, msg = self.actualizar_producto_db(
            codigo_real,
            nombre,
            descripcion,
            precio_compra,
            precio_venta,
            stock_minimo=stock_minimo,
            categoria=categoria,
        )
        print(f"\n✓ {msg}" if exito else f"\n✗ Error al actualizar: {msg}")

    def eliminar_producto(self, codigo_barra):
        producto = self.buscar_producto(codigo_barra)
        if not producto:
            print("\n✗ Producto no encontrado")
            return

        self.mostrar_producto(producto)
        if input("\n¿Confirmar eliminación? (S/N): ").strip().upper() == 'S':
            exito, msg = self.eliminar_producto_db(producto['codigo_barra'])
            print(f"\n✓ {msg}" if exito else f"\n✗ Error al eliminar: {msg}")

    def listar_productos(self):
        resultados = self.obtener_productos_db()
        if resultados:
            headers = ["Código", "Nombre", "Precio", "Stock", "Categoría"]
            tabla = [[r[0], r[1], f"${float(r[2]):,.0f}", r[3], r[4]] for r in resultados]
            print(tabulate(tabla, headers=headers, tablefmt="grid"))
        else:
            print("\n✗ No hay productos registrados")