-- Esquema base idempotente alineado con la base de datos de Supabase (PostgreSQL)

CREATE SEQUENCE IF NOT EXISTS public.seq_ventas START 1;
CREATE SEQUENCE IF NOT EXISTS public.seq_detalle_ventas START 1;
CREATE SEQUENCE IF NOT EXISTS public.seq_movimientos START 1;
CREATE SEQUENCE IF NOT EXISTS public.seq_mermas START 1;

CREATE TABLE IF NOT EXISTS public.productos (
    codigo_barra VARCHAR(50) PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    descripcion VARCHAR(255),
    precio_compra NUMERIC(10, 2) NOT NULL,
    precio_venta NUMERIC(10, 2) NOT NULL,
    stock_actual INTEGER DEFAULT 0,
    stock_minimo INTEGER DEFAULT 5,
    categoria VARCHAR(50),
    fecha_ingreso TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    activo CHAR(1) DEFAULT 'S',
    CONSTRAINT chk_precios CHECK (precio_venta >= precio_compra),
    CONSTRAINT chk_stock CHECK (stock_actual >= 0)
);

CREATE TABLE IF NOT EXISTS public.ventas (
    id_venta BIGINT PRIMARY KEY DEFAULT nextval('seq_ventas'::regclass),
    fecha_hora TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    total_venta NUMERIC(12, 2) NOT NULL,
    metodo_pago VARCHAR(20),
    estado VARCHAR(20) DEFAULT 'COMPLETADA',
    CONSTRAINT chk_total CHECK (total_venta >= 0)
);

CREATE TABLE IF NOT EXISTS public.detalle_ventas (
    id_detalle BIGINT PRIMARY KEY DEFAULT nextval('seq_detalle_ventas'::regclass),
    id_venta BIGINT NOT NULL,
    codigo_barra VARCHAR(50) NOT NULL,
    cantidad INTEGER NOT NULL,
    precio_unitario NUMERIC(10, 2) NOT NULL,
    subtotal NUMERIC(12, 2) NOT NULL,
    CONSTRAINT chk_cantidad CHECK (cantidad > 0),
    CONSTRAINT fk_venta FOREIGN KEY (id_venta) REFERENCES public.ventas(id_venta),
    CONSTRAINT fk_producto_venta FOREIGN KEY (codigo_barra) REFERENCES public.productos(codigo_barra)
);

CREATE TABLE IF NOT EXISTS public.movimientos_stock (
    id_movimiento BIGINT PRIMARY KEY DEFAULT nextval('seq_movimientos'::regclass),
    codigo_barra VARCHAR(50) NOT NULL,
    tipo_movimiento VARCHAR(20) NOT NULL,
    cantidad INTEGER NOT NULL,
    fecha_hora TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    usuario VARCHAR(50),
    observaciones VARCHAR(255),
    CONSTRAINT fk_producto_mov FOREIGN KEY (codigo_barra) REFERENCES public.productos(codigo_barra)
);

CREATE TABLE IF NOT EXISTS public.mermas_perdidas (
    id_merma BIGINT PRIMARY KEY DEFAULT nextval('seq_mermas'::regclass),
    codigo_barra VARCHAR(50) NOT NULL,
    cantidad INTEGER NOT NULL,
    motivo VARCHAR(100) NOT NULL,
    valor_perdida NUMERIC(12, 2) NOT NULL,
    fecha_registro TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    detalle_merma VARCHAR(255),
    CONSTRAINT fk_producto_merma FOREIGN KEY (codigo_barra) REFERENCES public.productos(codigo_barra)
);

-- Vistas de reportes
CREATE OR REPLACE VIEW public.v_ventas_diarias AS
SELECT
    (fecha_hora)::date AS fecha,
    COUNT(*) AS num_ventas,
    SUM(total_venta) AS total_ingresos
FROM public.ventas
GROUP BY (fecha_hora)::date
ORDER BY (fecha_hora)::date DESC;

CREATE OR REPLACE VIEW public.v_productos_mas_vendidos AS
SELECT
    p.codigo_barra,
    p.nombre,
    SUM(dv.cantidad) AS total_vendido,
    SUM(dv.subtotal) AS ingresos_generados
FROM public.productos p
JOIN public.detalle_ventas dv ON p.codigo_barra::text = dv.codigo_barra::text
GROUP BY p.codigo_barra, p.nombre
ORDER BY SUM(dv.cantidad) DESC
LIMIT 10;

CREATE OR REPLACE VIEW public.v_productos_bajo_stock AS
SELECT
    codigo_barra,
    nombre,
    stock_actual,
    stock_minimo,
    (stock_minimo - stock_actual) AS cantidad_necesaria
FROM public.productos
WHERE stock_actual <= stock_minimo
  AND activo = 'S'::bpchar;

-- Funciones de balance
CREATE OR REPLACE FUNCTION public.fn_calcular_ganancias(p_fecha_inicio DATE, p_fecha_fin DATE)
RETURNS NUMERIC
LANGUAGE plpgsql AS $$
DECLARE
    v_ganancia_total NUMERIC := 0;
BEGIN
    SELECT SUM((dv.precio_unitario - p.precio_compra) * dv.cantidad)
    INTO v_ganancia_total
    FROM public.detalle_ventas dv
    JOIN public.ventas v ON dv.id_venta = v.id_venta
    JOIN public.productos p ON dv.codigo_barra = p.codigo_barra
    WHERE CAST(v.fecha_hora AS DATE) BETWEEN p_fecha_inicio AND p_fecha_fin;

    RETURN COALESCE(v_ganancia_total, 0);
EXCEPTION
    WHEN OTHERS THEN RETURN 0;
END;
$$;

CREATE OR REPLACE FUNCTION public.fn_calcular_perdidas_mermas(p_fecha_inicio DATE, p_fecha_fin DATE)
RETURNS NUMERIC
LANGUAGE plpgsql AS $$
DECLARE
    v_perdida_total NUMERIC := 0;
BEGIN
    SELECT SUM(valor_perdida)
    INTO v_perdida_total
    FROM public.mermas_perdidas
    WHERE CAST(fecha_registro AS DATE) BETWEEN p_fecha_inicio AND p_fecha_fin;

    RETURN COALESCE(v_perdida_total, 0);
EXCEPTION
    WHEN OTHERS THEN RETURN 0;
END;
$$;

-- Procedimientos almacenados
CREATE OR REPLACE PROCEDURE public.sp_registrar_entrada(
    IN p_codigo_barra VARCHAR,
    IN p_cantidad INTEGER,
    IN p_usuario VARCHAR,
    IN p_observaciones VARCHAR DEFAULT NULL
)
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.productos
    SET stock_actual = stock_actual + p_cantidad
    WHERE codigo_barra = p_codigo_barra AND activo = 'S';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'El producto % no existe o está inactivo', p_codigo_barra;
    END IF;

    INSERT INTO public.movimientos_stock (
        id_movimiento, codigo_barra, tipo_movimiento, cantidad, usuario, observaciones
    )
    VALUES (
        nextval('seq_movimientos'), p_codigo_barra, 'ENTRADA', p_cantidad, p_usuario, p_observaciones
    );
END;
$$;

CREATE OR REPLACE PROCEDURE public.sp_registrar_merma(
    IN p_codigo_barra VARCHAR,
    IN p_cantidad INTEGER,
    IN p_motivo VARCHAR,
    IN p_detalle VARCHAR DEFAULT NULL
)
LANGUAGE plpgsql AS $$
DECLARE
    v_precio_compra NUMERIC(10, 2);
    v_valor_perdida NUMERIC(12, 2);
BEGIN
    SELECT precio_compra
    INTO v_precio_compra
    FROM public.productos
    WHERE codigo_barra = p_codigo_barra AND activo = 'S';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'El producto % no existe o está inactivo', p_codigo_barra;
    END IF;

    v_valor_perdida := v_precio_compra * p_cantidad;

    UPDATE public.productos
    SET stock_actual = stock_actual - p_cantidad
    WHERE codigo_barra = p_codigo_barra AND activo = 'S' AND stock_actual >= p_cantidad;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Stock insuficiente para registrar merma de %', p_codigo_barra;
    END IF;

    INSERT INTO public.mermas_perdidas (
        id_merma, codigo_barra, cantidad, motivo, valor_perdida, detalle_merma
    )
    VALUES (
        nextval('seq_mermas'), p_codigo_barra, p_cantidad, p_motivo, v_valor_perdida, p_detalle
    );

    INSERT INTO public.movimientos_stock (
        id_movimiento, codigo_barra, tipo_movimiento, cantidad, usuario, observaciones
    )
    VALUES (
        nextval('seq_movimientos'),
        p_codigo_barra,
        'MERMA',
        p_cantidad,
        CURRENT_USER,
        LEFT('MERMA (' || COALESCE(p_motivo, '') || '): ' || COALESCE(p_detalle, ''), 255)
    );
END;
$$;

-- Triggers de venta
CREATE OR REPLACE FUNCTION public.fn_trg_actualizar_stock_venta()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.productos
    SET stock_actual = stock_actual - NEW.cantidad
    WHERE codigo_barra = NEW.codigo_barra;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.fn_trg_registrar_movimiento_venta()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.movimientos_stock (
        id_movimiento, codigo_barra, tipo_movimiento, cantidad, usuario, observaciones
    )
    VALUES (
        nextval('seq_movimientos'),
        NEW.codigo_barra,
        'VENTA',
        NEW.cantidad,
        CURRENT_USER,
        'Venta ID: ' || NEW.id_venta
    );
    RETURN NEW;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_actualizar_stock_venta') THEN
        CREATE TRIGGER trg_actualizar_stock_venta
        AFTER INSERT ON public.detalle_ventas
        FOR EACH ROW
        EXECUTE FUNCTION public.fn_trg_actualizar_stock_venta();
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_registrar_movimiento_venta') THEN
        CREATE TRIGGER trg_registrar_movimiento_venta
        AFTER INSERT ON public.detalle_ventas
        FOR EACH ROW
        EXECUTE FUNCTION public.fn_trg_registrar_movimiento_venta();
    END IF;
END;
$$;
