import html
import psycopg2
from datetime import datetime
from decimal import Decimal, InvalidOperation
from tabulate import tabulate


def _fmt_clp(valor):
    monto = Decimal(str(valor or 0))
    return f"${monto:,.0f}".replace(",", ".") + " CLP"


def calcular_desglose_iva(total):
    total_int = int(round(float(Decimal(str(total or 0)))))
    neto = int(round(total_int / 1.19))
    iva = total_int - neto
    return neto, iva, total_int


def generar_texto_boleta(
    id_venta,
    carrito,
    total,
    metodo_pago,
    fecha_hora=None,
    cliente=None,
    monto_recibido=None,
    vuelto=None,
):
    fecha_str = fecha_hora or datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    folio_str = f"#{id_venta:06d}" if isinstance(id_venta, int) else f"#{id_venta}"
    neto, iva, total_int = calcular_desglose_iva(total)
    ancho = 52
    sep = "=" * ancho
    sub = "-" * ancho
    lineas = [
        sep,
        "              MARKET - SUPERMERCADO               ",
        "           BOLETA ELECTRÓNICA DE VENTA            ",
        sep,
        f"N° Boleta      : {folio_str}",
        f"Fecha y Hora   : {fecha_str}",
        f"Método de Pago : {metodo_pago}",
    ]
    if cliente and str(cliente).strip():
        lineas.append(f"Cliente / RUT  : {str(cliente).strip()}")
    lineas.extend([
        sub,
        f"{'PRODUCTO':<24} {'CANT':>4} {'P.UNIT':>10} {'SUBTOTAL':>11}",
        sub,
    ])
    total_unidades = 0
    for item in carrito:
        nombre = str(item.get("nombre") or item.get("codigo_barra") or "")[:24]
        codigo = str(item.get("codigo_barra") or "")
        cant = int(item.get("cantidad", 0))
        total_unidades += cant
        p_unit = f"${Decimal(str(item.get('precio_unitario', 0))):,.0f}".replace(",", ".")
        subtotal = f"${Decimal(str(item.get('subtotal', 0))):,.0f}".replace(",", ".")
        lineas.append(f"{nombre:<24} {cant:>4} {p_unit:>10} {subtotal:>11}")
        if codigo:
            lineas.append(f"  Cód: {codigo}")
    lineas.extend([
        sub,
        f"Total Unidades : {total_unidades}",
        f"Monto Neto     : {_fmt_clp(neto):>33}",
        f"IVA (19%)      : {_fmt_clp(iva):>33}",
        f"TOTAL A PAGAR  : {_fmt_clp(total_int):>33}",
    ])
    if monto_recibido is not None:
        lineas.append(f"Monto Recibido : {_fmt_clp(monto_recibido):>33}")
    if vuelto is not None:
        lineas.append(f"Vuelto         : {_fmt_clp(vuelto):>33}")
    lineas.extend([
        sep,
        "         ¡GRACIAS POR SU COMPRA EN MARKET!        ",
        sep,
    ])
    return "\n".join(lineas)


def generar_html_boleta(
    id_venta,
    carrito,
    total,
    metodo_pago,
    fecha_hora=None,
    cliente=None,
    monto_recibido=None,
    vuelto=None,
    auto_print=True,
):
    fecha_str = html.escape(str(fecha_hora or datetime.now().strftime("%d/%m/%Y %H:%M:%S")))
    folio_str = html.escape(f"#{id_venta:06d}" if isinstance(id_venta, int) else f"#{id_venta}")
    metodo_esc = html.escape(str(metodo_pago or ""))
    neto, iva, total_int = calcular_desglose_iva(total)

    filas_html = []
    total_unidades = 0
    for item in carrito:
        codigo = html.escape(str(item.get("codigo_barra") or ""))
        nombre = html.escape(str(item.get("nombre") or codigo))
        cant = int(item.get("cantidad", 0))
        total_unidades += cant
        p_unit = html.escape(_fmt_clp(item.get("precio_unitario", 0)))
        subtotal = html.escape(_fmt_clp(item.get("subtotal", 0)))
        filas_html.append(
            f"<tr>"
            f"<td><strong>{nombre}</strong><br><small style='color:#64748B'>Cód: {codigo}</small></td>"
            f"<td style='text-align:center'>{cant}</td>"
            f"<td style='text-align:right'>{p_unit}</td>"
            f"<td style='text-align:right'><strong>{subtotal}</strong></td>"
            f"</tr>"
        )

    cliente_html = ""
    if cliente and str(cliente).strip():
        cliente_html = f"<div><strong>Cliente / RUT:</strong> {html.escape(str(cliente).strip())}</div>"

    efectivo_html = ""
    if monto_recibido is not None:
        efectivo_html += (
            f"<div class='tot-row'><span>Monto Recibido:</span>"
            f"<span>{html.escape(_fmt_clp(monto_recibido))}</span></div>"
        )
    if vuelto is not None:
        efectivo_html += (
            f"<div class='tot-row'><span>Vuelto:</span>"
            f"<span>{html.escape(_fmt_clp(vuelto))}</span></div>"
        )

    script_print = "<script>window.onload = function() { window.print(); };</script>" if auto_print else ""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Boleta de Venta {folio_str}</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #F2F4F7; margin: 0; padding: 24px; color: #17324D; }}
  .boleta {{ max-width: 460px; margin: 0 auto; background: #FFFFFF; padding: 24px; border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.08); }}
  .header {{ text-align: center; border-bottom: 2px dashed #CBD5E1; padding-bottom: 14px; margin-bottom: 14px; }}
  .header h1 {{ margin: 0; font-size: 22px; letter-spacing: 1px; }}
  .header p {{ margin: 4px 0 0; color: #64748B; font-size: 13px; }}
  .meta {{ font-size: 13px; line-height: 1.6; margin-bottom: 14px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 14px; }}
  th {{ border-bottom: 2px solid #17324D; text-align: left; padding: 6px 4px; }}
  td {{ border-bottom: 1px solid #E2E8F0; padding: 8px 4px; vertical-align: top; }}
  .totales {{ border-top: 2px dashed #CBD5E1; padding-top: 12px; font-size: 13px; }}
  .tot-row {{ display: flex; justify-content: space-between; margin: 4px 0; }}
  .tot-final {{ font-size: 17px; font-weight: bold; margin-top: 8px; padding-top: 8px; border-top: 1px solid #CBD5E1; }}
  .footer {{ text-align: center; margin-top: 18px; font-size: 12px; color: #64748B; }}
  .no-print {{ text-align: center; margin-bottom: 16px; }}
  .btn-print {{ background: #17324D; color: #FFFFFF; border: none; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-size: 14px; }}
  @media print {{
    body {{ background: #FFFFFF; padding: 0; }}
    .boleta {{ box-shadow: none; max-width: 100%; padding: 8px; }}
    .no-print {{ display: none; }}
  }}
</style>
{script_print}
</head>
<body>
  <div class="no-print">
    <button class="btn-print" onclick="window.print()">🖨️ Imprimir Boleta</button>
  </div>
  <div class="boleta">
    <div class="header">
      <h1>MARKET</h1>
      <p>BOLETA ELECTRÓNICA DE VENTA</p>
    </div>
    <div class="meta">
      <div><strong>N° Boleta:</strong> {folio_str}</div>
      <div><strong>Fecha y Hora:</strong> {fecha_str}</div>
      <div><strong>Método de Pago:</strong> {metodo_esc}</div>
      {cliente_html}
    </div>
    <table>
      <thead>
        <tr>
          <th>Producto</th>
          <th style="text-align:center">Cant.</th>
          <th style="text-align:right">P. Unit</th>
          <th style="text-align:right">Subtotal</th>
        </tr>
      </thead>
      <tbody>
        {"".join(filas_html)}
      </tbody>
    </table>
    <div class="totales">
      <div class="tot-row"><span>Total Unidades:</span><span>{total_unidades}</span></div>
      <div class="tot-row"><span>Monto Neto:</span><span>{html.escape(_fmt_clp(neto))}</span></div>
      <div class="tot-row"><span>IVA (19%):</span><span>{html.escape(_fmt_clp(iva))}</span></div>
      <div class="tot-row tot-final"><span>TOTAL PAGADO:</span><span>{html.escape(_fmt_clp(total_int))}</span></div>
      {efectivo_html}
    </div>
    <div class="footer">
      ¡Gracias por su preferencia!
    </div>
  </div>
</body>
</html>"""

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
                codigo = input("Código o nombre exacto: ").strip()
                prod = self.gestor_productos.buscar_producto(codigo)
                if prod:
                    codigo_real = prod['codigo_barra']
                    self.gestor_productos.mostrar_producto(prod)
                    item_existente = next((i for i in carrito if i['codigo_barra'] == codigo_real), None)
                    en_carrito = item_existente['cantidad'] if item_existente else 0
                    disponible = prod['stock_actual'] - en_carrito
                    if disponible <= 0:
                        print("✗ Sin stock disponible"); continue
                    
                    try:
                        cant = int(input(f"Cantidad (máx {disponible}): "))
                        if cant <= 0 or cant > disponible: 
                            print("✗ Cantidad inválida o stock insuficiente"); continue
                        
                        subtotal = prod['precio_venta'] * cant
                        if item_existente:
                            item_existente['cantidad'] += cant
                            item_existente['subtotal'] += subtotal
                        else:
                            carrito.append({
                                'codigo_barra': codigo_real, 'nombre': prod['nombre'],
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
        neto, iva, total_int = calcular_desglose_iva(total)
        print("\n" + "=" * 52)
        print("         RESUMEN PREVIO A LA VENTA")
        print("=" * 52)
        self._mostrar_carrito(carrito, total)
        print("-" * 52)
        print(f"Monto Neto     : {_fmt_clp(neto)}")
        print(f"IVA (19%)      : {_fmt_clp(iva)}")
        print(f"TOTAL A PAGAR  : {_fmt_clp(total_int)}")
        print("=" * 52)
        cliente = input("Cliente / RUT (opcional, Enter para omitir): ").strip()
        metodo = input("Pago (1:Efectivo, 2:Tarjeta, 3:Transf): ").strip()
        mapa_pagos = {'1': 'EFECTIVO', '2': 'TARJETA', '3': 'TRANSFERENCIA'}
        tipo_pago = mapa_pagos.get(metodo)
        if not tipo_pago:
            print("✗ Método de pago inválido")
            return

        monto_recibido = None
        vuelto = None
        if tipo_pago == 'EFECTIVO':
            rec_str = input(f"Monto recibido en efectivo (mín {total_int}): ").strip().replace(".", "")
            if rec_str:
                try:
                    monto_recibido = int(rec_str)
                except ValueError:
                    print("✗ Monto recibido inválido")
                    return
                if monto_recibido < total_int:
                    print("✗ El monto recibido es menor al total a pagar")
                    return
                vuelto = monto_recibido - total_int
                print(f"Vuelto a entregar: {_fmt_clp(vuelto)}")

        if input("¿Confirmar y registrar venta? (S/N): ").strip().upper() == 'S':
            exito, resultado = self.procesar_venta_db(carrito, total, tipo_pago)
            if exito:
                self._imprimir_ticket(
                    resultado,
                    carrito,
                    total,
                    tipo_pago,
                    cliente=cliente,
                    monto_recibido=monto_recibido,
                    vuelto=vuelto,
                )
            else:
                print(f"✗ Error venta: {resultado}")

    def _imprimir_ticket(
        self,
        id_venta,
        carrito,
        total,
        metodo,
        cliente=None,
        monto_recibido=None,
        vuelto=None,
    ):
        boleta_txt = generar_texto_boleta(
            id_venta,
            carrito,
            total,
            metodo,
            cliente=cliente,
            monto_recibido=monto_recibido,
            vuelto=vuelto,
        )
        print("\n" + boleta_txt + "\n")