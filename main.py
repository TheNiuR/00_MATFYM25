import os
import customtkinter as ctk
from models.conexion import Database
from models.productos import GestorProductos
from models.ventas import GestorVentas
from models.inventario import GestorInventario
from models.reportes import GestorReportes
from gui import AplicacionGUI

class SistemaPrincipal:
    def __init__(self):
        # 1. Conectar BD en Supabase
        self.db = Database()
        self.db.conectar()
        
        # 2. Inicializar Módulos inyectando la conexión
        self.prods = GestorProductos(self.db.connection, self.db.cursor)
        self.ventas = GestorVentas(self.db.connection, self.db.cursor, self.prods)
        self.inv = GestorInventario(self.db.connection, self.db.cursor, self.prods)
        self.reps = GestorReportes(self.db.cursor, self.db.connection)

    def ejecutar(self):
        while True:
            os.system('cls' if os.name == 'nt' else 'clear')
            print("\n=== SISTEMA DE GESTIÓN (SUPABASE) ===")
            print("1. Punto de Venta")
            print("2. Inventario (Productos)")
            print("3. Movimientos Stock (Entrada/Salida)")
            print("4. Reportes")
            print("5. Salir")
            
            op = input("\nSeleccione: ").strip()
            
            if op == '1': self.ventas.iniciar_punto_de_venta()
            elif op == '2': self.menu_inventario()
            elif op == '3': self.menu_movimientos()
            elif op == '4': self.menu_reportes()
            elif op == '5': 
                self.db.desconectar()
                break
            else: input("Opción inválida. Enter para continuar...")

    def menu_inventario(self):
        while True:
            print("\n--- PRODUCTOS ---")
            print("1. Agregar  2. Buscar  3. Actualizar  4. Eliminar  5. Listar  6. Volver")
            op = input("Opción: ").strip()
            if op == '1': self.prods.agregar_producto()
            elif op == '2': 
                c = input("Código de barras o nombre exacto: ").strip()
                self.prods.mostrar_producto(self.prods.buscar_producto(c))
            elif op == '3': self.prods.actualizar_producto(input("Código de barras o nombre exacto: ").strip())
            elif op == '4': self.prods.eliminar_producto(input("Código de barras o nombre exacto: ").strip())
            elif op == '5': self.prods.listar_productos()
            elif op == '6': break

    def menu_movimientos(self):
        while True:
            print("\n--- MOVIMIENTOS ---")
            print("1. Entrada  2. Salida  3. Merma  4. Volver")
            op = input("Opción: ").strip()
            if op == '1': self.inv.registrar_entrada()
            elif op == '2': self.inv.registrar_salida()
            elif op == '3': self.inv.registrar_merma()
            elif op == '4': break

    def menu_reportes(self):
        while True:
            print("\n--- REPORTES ---")
            print("1. Balance  2. Diario  3. Top Ventas  4. Stock Bajo  5. Mermas  6. Movimientos  7. Ventas y Detalles  8. Volver")
            op = input("Opción: ").strip()
            if op == '1': self.reps.calcular_ganancias()
            elif op == '2': self.reps.ventas_diarias()
            elif op == '3': self.reps.mas_vendidos()
            elif op == '4': self.reps.bajo_stock()
            elif op == '5': self.reps.mermas()
            elif op == '6': self.reps.movimientos_stock()
            elif op == '7': self.reps.historial_ventas()
            elif op == '8': break

if __name__ == "__main__":
    try:
        modo = input("¿Iniciar en Interfaz Gráfica [1] o Consola [2]? (Enter = 1): ").strip()
        if modo == '2':
            app = SistemaPrincipal()
            app.ejecutar()
        else:
            root = ctk.CTk()
            root.title("Sistema de Gestión")
            app_gui = AplicacionGUI(root)
            root.mainloop()
    except Exception as exc:
        print(f"\nNo se pudo iniciar la aplicación: {exc}")
        input("Presione Enter para salir...")