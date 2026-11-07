DO $$
DECLARE
    barcode_attribute SMALLINT;
BEGIN
    SELECT attnum
    INTO barcode_attribute
    FROM pg_attribute
    WHERE attrelid = 'public.productos'::regclass
      AND attname = 'codigo_barra'
      AND NOT attisdropped;

    IF barcode_attribute IS NULL THEN
        RAISE EXCEPTION 'No existe la columna public.productos.codigo_barra';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.productos
        WHERE codigo_barra IS NULL OR btrim(codigo_barra::text) = ''
    ) THEN
        RAISE EXCEPTION 'Corrija los códigos de barra vacíos o nulos antes de aplicar esta migración';
    END IF;

    IF EXISTS (
        SELECT codigo_barra
        FROM public.productos
        GROUP BY codigo_barra
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION 'Hay códigos de barra duplicados; resuélvalos antes de aplicar esta migración';
    END IF;

    ALTER TABLE public.productos
        ALTER COLUMN codigo_barra SET NOT NULL;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.productos'::regclass
          AND contype IN ('p', 'u')
          AND conkey = ARRAY[barcode_attribute]
    ) THEN
        ALTER TABLE public.productos
            ADD CONSTRAINT productos_codigo_barra_unique UNIQUE (codigo_barra);
    END IF;
END;
$$;
