-- Migración recomendada para optimizar procedimientos almacenados, trazabilidad de mermas e índices de reportes.
-- Puede ejecutarse de forma segura varias veces (idempotente) en Supabase > SQL Editor.

-- 1. Mejorar sp_registrar_entrada: eliminar el bloque EXCEPTION WHEN OTHERS que silenciaba errores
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
        nextval('seq_movimientos'),
        p_codigo_barra,
        'ENTRADA',
        p_cantidad,
        COALESCE(NULLIF(p_usuario, ''), CURRENT_USER),
        LEFT(COALESCE(p_observaciones, ''), 255)
    );
END;
$$;

-- 2. Mejorar sp_registrar_merma:
--    - Elimina el bloque EXCEPTION WHEN OTHERS que ocultaba errores reales.
--    - Registra el detalle completo de la merma en movimientos_stock.observaciones.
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
        nextval('seq_mermas'),
        p_codigo_barra,
        p_cantidad,
        LEFT(COALESCE(p_motivo, 'OTRO'), 100),
        v_valor_perdida,
        LEFT(COALESCE(p_detalle, ''), 255)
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

-- 3. Índices para acelerar los reportes por rango de fechas y consulta de detalle de boletas
CREATE INDEX IF NOT EXISTS idx_ventas_fecha_hora ON public.ventas (fecha_hora DESC);
CREATE INDEX IF NOT EXISTS idx_detalle_ventas_id_venta ON public.detalle_ventas (id_venta);
CREATE INDEX IF NOT EXISTS idx_movimientos_stock_fecha_hora ON public.movimientos_stock (fecha_hora DESC);
CREATE INDEX IF NOT EXISTS idx_mermas_perdidas_fecha_registro ON public.mermas_perdidas (fecha_registro DESC);
