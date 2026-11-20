# Sistema de Gestión de Inventario y Punto de Venta (POS)

Aplicación de escritorio y consola en Python conectada a **PostgreSQL / Supabase** para la gestión integral de un supermercado o minimarket: punto de venta, catálogo de productos, control de inventario/mermas y reportes financieros.

## Características principales

- **Punto de Venta (POS)**:
  - Búsqueda de productos por código de barras (compatible con lector de códigos) o autocompletado por nombre.
  - Control de stock en tiempo real con bloqueo transaccional (`SELECT ... FOR UPDATE`) y cálculo exacto mediante `Decimal`.
  - Ajuste rápido de unidades (`+1`, `-1`, eliminar ítem) y previsualización automática de imagen desde **Open Food Facts API v3** con caché local.
- **Catálogo de Productos**:
  - Creación, edición completa (nombre, descripción, precios CLP, stock mínimo y categoría), baja lógica (`activo = 'N'`) y búsqueda parcial.
  - Resaltado visual automático de productos con stock crítico (`stock_actual <= stock_minimo`).
- **Inventario y Mermas**:
  - Registro de entradas (`sp_registrar_entrada`), salidas y mermas (`sp_registrar_merma`) con selector de motivos (`VENCIDO`, `DAÑO`, `ROBO`, `OTRO`).
  - Historial auditable de movimientos de stock (`movimientos_stock`).
- **Reportes y Estadísticas**:
  - Tarjetas de resumen del período, gráfico de barras de ventas diarias y balance neto (ganancias menos pérdidas por merma).
  - Filtros rápidos por período (**Hoy**, **7 días**, **30 días**) y exportación de cualquier reporte a **CSV** (`UTF-8 con BOM`, compatible con Excel).

## Estructura del proyecto

```text
├── gui.py                 # Interfaz gráfica moderna (CustomTkinter + ttk)
├── main.py                # Punto de entrada (permite elegir GUI o Consola)
├── models/
│   ├── conexion.py        # Conexión a PostgreSQL / Supabase (directa o pooler)
│   ├── productos.py       # CRUD y validaciones de productos
│   ├── inventario.py      # Entradas, salidas y mermas de stock
│   ├── ventas.py          # Procesamiento transaccional de ventas
│   ├── reportes.py        # Consultas de balance, métricas y reportes
│   └── imagenes_productos.py # Cliente Open Food Facts con rate-limit y caché
├── migrations/
│   ├── 00000000_schema_inicial.sql        # Esquema completo de BD (tablas, vistas, SPs, triggers)
│   └── 20261106_unique_product_barcode.sql # Migración de unicidad de código de barras
├── tests/                 # Suite de pruebas unitarias (unittest)
├── .env.example           # Plantilla de variables de entorno
└── requirements.txt       # Dependencias del proyecto
```

## Requisitos e instalación

1. Crear y activar un entorno virtual con Python 3.10+:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Instalar las dependencias:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copiar `.env.example` a `.env` y configurar las credenciales de Supabase / PostgreSQL:
   ```powershell
   Copy-Item .env.example .env
   ```
4. Ejecutar los scripts SQL de la carpeta `migrations/` en el editor SQL de Supabase (comenzando por `00000000_schema_inicial.sql`).

## Uso

- **Iniciar con selector de modo (GUI o Consola)**:
  ```powershell
  python main.py
  ```
- **Iniciar directamente la interfaz gráfica**:
  ```powershell
  python gui.py
  ```

## Ejecución de pruebas

```powershell
python -m unittest discover -s tests -v
```
