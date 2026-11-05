import psycopg2
from datetime import datetime
from decimal import Decimal, InvalidOperation
from tabulate import tabulate

class GestorVentas:
    def __init__(self, connection, cursor, gestor_productos):
        self.connection = connection
        self.cursor = cursor
        self.gestor_productos = gestor_productos

    def _validar_carrito(self, carrito):
        if not carrito:
            raise ValueError("El carrito está vacío.")
        total = Decimal("0.00")
        cantidades_por_codigo = {}
        carrito_validado = []
        for item in carrito:
            codigo = str(item.get('codigo_barra') or '').strip()
            if not codigo:
                raise ValueError("Hay un producto sin código en el carrito.")
            try:
                cantidad_decimal = Decimal(str(item['cantidad']))
                precio = Decimal(str(item['precio_unitario']))
                subtotal = Decimal(str(item['subtotal']))
            except (KeyError, TypeError, ValueError, InvalidOperation):
                raise ValueError("Hay datos inválidos en el carrito.")
            if (
                not cantidad_decimal.is_finite()
                or cantidad_decimal != cantidad_decimal.to_integral_value()
                or not precio.is_finite()
                or not subtotal.is_finite()
            ):
                raise ValueError("La cantidad, el precio y el subtotal deben ser números válidos.")
            cantidad = int(cantidad_decimal)
            if cantidad <= 0 or precio <= 0 or subtotal <= 0:
                raise ValueError("La cantidad y los valores de venta deben ser mayores a cero.")
            try:
                subtotal_esperado = (precio * cantidad).quantize(Decimal("0.01"))
            except InvalidOperation:
                raise ValueError(f"El precio de {codigo} está fuera del rango permitido.")
            if abs(subtotal - subtotal_esperado) > Decimal("0.01"):
                raise ValueError(f"El subtotal de {codigo} no coincide con la cantidad y el precio.")
            carrito_validado.append({
                **item,
                'codigo_barra': codigo,
                'cantidad': cantidad,
                'precio_unitario': float(precio),
                'subtotal': float(subtotal_esperado),
            })
            cantidades_por_codigo[codigo] = cantidades_por_codigo.get(codigo, 0) + cantidad
            total += subtotal_esperado

        for codigo, cantidad in sorted(cantidades_por_codigo.items()):
            self.cursor.execute(
                "SELECT stock_actual FROM productos "
                "WHERE codigo_barra = %s AND activo = 'S' FOR UPDATE",
                (codigo,),
            )
            resultado = self.cursor.fetchone()
            if not resultado:
                raise ValueError(f"El producto {codigo} no existe o está inactivo.")
            stock_actual = int(resultado[0])
            if cantidad > stock_actual:
                raise ValueError(
                    f"Stock insuficiente para {codigo}. Disponible: {stock_actual}"
                )
        return carrito_validado, total

    # --- MÉTODO DE DATOS (Usado por GUI y Consola) ---
    def procesar_venta_db(self, carrito, total, tipo_pago):
        try:
            carrito, total_validado = self._validar_carrito(carrito)
            if total_validado <= 0:
                raise ValueError("El total de la venta debe ser mayor que cero.")
            try:
                total_recibido = Decimal(str(total))
            except (TypeError, ValueError, InvalidOperation):
                raise ValueError("El total de la venta no es válido.")
            if not total_recibido.is_finite() or abs(total_validado - total_recibido) > Decimal("0.01"):
                raise ValueError("El total no coincide con la suma de los productos.")
            tipo_pago = str(tipo_pago or '').strip().upper()
            if tipo_pago not in {'EFECTIVO', 'TARJETA', 'TRANSFERENCIA'}:
                raise ValueError("El método de pago no es válido.")

            sql_venta = """
            INSERT INTO ventas (total_venta, metodo_pago) 
            VALUES (%s, %s) RETURNING id_venta
            """
            self.cursor.execute(sql_venta, (float(total_validado), tipo_pago))
            id_venta = self.cursor.fetchone()[0]

            sql_det = """
            INSERT INTO detalle_ventas (id_venta, codigo_barra, cantidad, precio_unitario, subtotal) 
            VALUES (%s, %s, %s, %s, %s)
            """
            for item in carrito:
                self.cursor.execute(sql_det, (
                    id_venta, item['codigo_barra'], item['cantidad'],
                    item['precio_unitario'], item['subtotal']
                ))

            self.connection.commit()
            return True, id_venta
        except ValueError as e:
            self.connection.rollback()
            return False, str(e)
        except psycopg2.Error as e:
            self.connection.rollback()
            return False, str(e)

    # --- MÉTODOS DE CONSOLA ---
    def iniciar_punto_de_venta(self):
        print("\n" + "="*50)
        print("          PUNTO DE VENTA")
        print("="*50)
        
        carrito = []
        total_venta = 0
        
        while True:
            print(f"\nTotal actual: ${total_venta:,.0f} CLP")
            print("1. Escanear | 2. Ver Carrito | 3. Finalizar | 4. Cancelar")
            opcion = input("Opción: ").strip()
            
            if opcion == '1':
                codigo = input("Código: ").strip()
                prod = self.gestor_productos.buscar_producto(codigo)
                if prod:
                    self.gestor_productos.mostrar_producto(prod)
                    if prod['stock_actual'] <= 0:
                        print("✗ Sin stock"); continue
                    
                    try:
                        cant = int(input(f"Cantidad (máx {prod['stock_actual']}): "))
                        if cant <= 0 or cant > prod['stock_actual']: 
                            print("✗ Cantidad inválida o stock insuficiente"); continue
                        
                        subtotal = prod['precio_venta'] * cant
                        carrito.append({
                            'codigo_barra': codigo, 'nombre': prod['nombre'],
                            'cantidad': cant, 'precio_unitario': prod['precio_venta'],
                            'subtotal': subtotal
                        })
                        total_venta += subtotal
                        print(f"✓ Agregado: ${subtotal:,.0f}")
                    except ValueError:
                        print("✗ Cantidad inválida")
                else:
                    print("✗ No existe")

            elif opcion == '2':
                self._mostrar_carrito(carrito, total_venta)

            elif opcion == '3':
                if not carrito: print("✗ Carrito vacío"); continue
                self._finalizar_venta(carrito, total_venta)
                return

            elif opcion == '4':
                if input("¿Cancelar? (S/N): ").upper() == 'S': return

    def _mostrar_carrito(self, carrito, total):
        if carrito:
            headers = ["Prod", "Cant", "P.Unit", "Subtotal"]
            tabla = [[i['nombre'], i['cantidad'], f"${i['precio_unitario']:,.0f}", f"${i['subtotal']:,.0f}"] for i in carrito]
            print(tabulate(tabla, headers=headers, tablefmt="simple"))
            print(f"TOTAL: ${total:,.0f}")
        else:
            print("Carro vacío")

    def _finalizar_venta(self, carrito, total):
        print(f"TOTAL A PAGAR: ${total:,.0f}")
        metodo = input("Pago (1:Efectivo, 2:Tarjeta, 3:Transf): ").strip()
        mapa_pagos = {'1': 'EFECTIVO', '2': 'TARJETA', '3': 'TRANSFERENCIA'}
        tipo_pago = mapa_pagos.get(metodo)
        if not tipo_pago:
            print("✗ Método de pago inválido")
            return
        
        if input("¿Confirmar? (S/N): ").upper() == 'S':
            exito, resultado = self.procesar_venta_db(carrito, total, tipo_pago)
            if exito:
                self._imprimir_ticket(resultado, carrito, total, tipo_pago)
            else:
                print(f"✗ Error venta: {resultado}")

    def _imprimir_ticket(self, id_venta, carrito, total, metodo):
        print("\n" + "="*40)
        print(f"TICKET #{id_venta} - {datetime.now().strftime('%d/%m/%Y %H:%M')}")
        print(f"Pago: {metodo}")
        print("-" * 40)
        self._mostrar_carrito(carrito, total)
        print("="*40 + "\n")