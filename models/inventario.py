import psycopg2
from decimal import Decimal, InvalidOperation

MOTIVOS_MERMA = (
    "VENCIDO",
    "DAÑO",
    "ROBO",
    "OTRO",
)


def _validar_cantidad(cantidad):
    try:
        valor = Decimal(str(cantidad))
    except (TypeError, ValueError, InvalidOperation):
        raise ValueError("La cantidad debe ser un número entero.")
    if not valor.is_finite() or valor != valor.to_integral_value():
        raise ValueError("La cantidad debe ser un número entero.")
    return int(valor)

class GestorInventario:
    def __init__(self, connection, cursor, gestor_productos):
        self.connection = connection
        self.cursor = cursor
        self.gestor_productos = gestor_productos

    # --- MÉTODOS DE DATOS (Usados por GUI y Consola) ---
    def registrar_entrada_db(self, codigo, cant, obs, usuario='SISTEMA'):
        try:
            if not codigo or not codigo.strip():
                return False, "El código de barras es obligatorio."
            try:
                cant = _validar_cantidad(cant)
            except ValueError as error:
                return False, str(error)
            if cant <= 0:
                return False, "La cantidad de entrada debe ser mayor a cero."
            codigo = codigo.strip()
            obs = str(obs or "").strip()[:255]
            self.cursor.execute(
                "SELECT stock_actual FROM productos WHERE codigo_barra = %s AND activo = 'S' FOR UPDATE",
                (codigo,),
            )
            producto = self.cursor.fetchone()
            if not producto:
                self.connection.rollback()
                return False, "El producto no existe o está inactivo."
            stock_anterior = int(producto[0])
            self.cursor.execute("CALL sp_registrar_entrada(%s, %s, %s, %s)", (codigo, cant, usuario, obs))
            self.cursor.execute(
                "SELECT stock_actual FROM productos WHERE codigo_barra = %s AND activo = 'S'",
                (codigo,),
            )
            stock_actualizado = self.cursor.fetchone()
            if not stock_actualizado or int(stock_actualizado[0]) != stock_anterior + cant:
                raise psycopg2.DatabaseError(
                    "El procedimiento de entrada no aplicó el cambio de stock esperado."
                )
            self.connection.commit()
            return True, "Entrada registrada exitosamente"
        except psycopg2.Error as e:
            self.connection.rollback()
            return False, str(e)

    def registrar_salida_db(self, codigo, cant, motivo, usuario='SISTEMA'):
        if not codigo or not codigo.strip():
            return False, "El código de barras es obligatorio."
        try:
            cant = _validar_cantidad(cant)
        except ValueError as error:
            return False, str(error)
        if cant <= 0:
            return False, "La cantidad de salida debe ser mayor a cero."

        try:
            codigo = codigo.strip()
            motivo = str(motivo or "").strip()[:255]
            sql_upd = """
            UPDATE productos
            SET stock_actual = stock_actual - %s
            WHERE codigo_barra = %s AND activo = 'S' AND stock_actual >= %s
            RETURNING stock_actual
            """
            self.cursor.execute(sql_upd, (cant, codigo, cant))
            resultado = self.cursor.fetchone()
            if not resultado:
                self.cursor.execute(
                    "SELECT stock_actual FROM productos WHERE codigo_barra = %s AND activo = 'S'",
                    (codigo,),
                )
                producto = self.cursor.fetchone()
                self.connection.rollback()
                if not producto:
                    return False, "El producto no existe o está inactivo."
                return False, f"Stock insuficiente (Actual: {producto[0]})"

            sql_mov = """
            INSERT INTO movimientos_stock (codigo_barra, tipo_movimiento, cantidad, usuario, observaciones) 
            VALUES (%s, 'SALIDA', %s, %s, %s)
            """
            self.cursor.execute(sql_mov, (codigo, cant, usuario, motivo))
            self.connection.commit()
            return True, "Salida registrada exitosamente"
        except psycopg2.Error as e:
            self.connection.rollback()
            return False, str(e)

    def registrar_merma_db(self, codigo, cant, motivo, detalle):
        if not codigo or not str(codigo).strip():
            return False, "El código de barras es obligatorio."
        try:
            cant = _validar_cantidad(cant)
        except ValueError as error:
            return False, str(error)
        if cant <= 0:
            return False, "La cantidad de merma debe ser mayor a cero."
        motivo_limpio = str(motivo or "").strip().upper()[:100]
        if not motivo_limpio:
            return False, "El motivo de la merma es obligatorio."
        detalle = str(detalle or "").strip()[:255]

        try:
            codigo = str(codigo).strip()
            self.cursor.execute(
                "SELECT stock_actual FROM productos "
                "WHERE codigo_barra = %s AND activo = 'S' FOR UPDATE",
                (codigo,),
            )
            producto = self.cursor.fetchone()
            if not producto:
                self.connection.rollback()
                return False, "El producto no existe o está inactivo."
            if cant > int(producto[0]):
                self.connection.rollback()
                return False, f"Stock insuficiente para merma (Actual: {producto[0]})"
            stock_anterior = int(producto[0])
            self.cursor.execute("CALL sp_registrar_merma(%s, %s, %s, %s)", (codigo, cant, motivo_limpio, detalle))
            self.cursor.execute(
                "SELECT stock_actual FROM productos WHERE codigo_barra = %s AND activo = 'S'",
                (codigo,),
            )
            stock_actualizado = self.cursor.fetchone()
            if not stock_actualizado or int(stock_actualizado[0]) != stock_anterior - cant:
                raise psycopg2.DatabaseError(
                    "El procedimiento de merma no aplicó el cambio de stock esperado."
                )
            self.connection.commit()
            return True, "Merma registrada exitosamente"
        except psycopg2.Error as e:
            self.connection.rollback()
            return False, str(e)

    # --- MÉTODOS DE CONSOLA ---
    def registrar_entrada(self):
        codigo = input("Código o nombre exacto: ").strip()
        prod = self.gestor_productos.buscar_producto(codigo)
        if not prod:
            print("✗ No existe")
            return

        self.gestor_productos.mostrar_producto(prod)
        try:
            cant = int(input("Cantidad a ingresar: "))
            obs = input("Observación: ")
            exito, msg = self.registrar_entrada_db(prod['codigo_barra'], cant, obs)
            print(f"✓ {msg}" if exito else f"✗ Error: {msg}")
        except ValueError:
            print("✗ Cantidad inválida")

    def registrar_salida(self):
        codigo = input("Código o nombre exacto: ").strip()
        prod = self.gestor_productos.buscar_producto(codigo)
        if not prod:
            print("✗ No existe")
            return

        self.gestor_productos.mostrar_producto(prod)
        try:
            cant = int(input("Cantidad a retirar: "))
            motivo = input("Motivo: ")
            exito, msg = self.registrar_salida_db(prod['codigo_barra'], cant, motivo)
            print(f"✓ {msg}" if exito else f"✗ Error: {msg}")
        except ValueError:
            print("✗ Cantidad inválida")

    def registrar_merma(self):
        codigo = input("Código o nombre exacto: ").strip()
        prod = self.gestor_productos.buscar_producto(codigo)
        if not prod:
            print("✗ No existe")
            return

        self.gestor_productos.mostrar_producto(prod)
        try:
            cant = int(input("Cantidad perdida: "))
            motivo = input("Motivo (Vencido/Daño/Robo/Otro): ").strip().upper() or "OTRO"
            detalle = input("Detalle: ").strip()
            exito, msg = self.registrar_merma_db(prod['codigo_barra'], cant, motivo, detalle)
            print(f"✓ {msg}" if exito else f"✗ Error: {msg}")
        except ValueError:
            print("✗ Cantidad inválida")