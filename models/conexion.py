import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
from dotenv import load_dotenv


if getattr(sys, "frozen", False):
    env_path = Path(sys.executable).resolve().parent / ".env"
else:
    env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)


class Database:
    def __init__(self):
        self.connection = None
        self.cursor = None

    def conectar(self):
        db_url = os.getenv("DATABASE_URL")
        pooler_url = os.getenv("SUPABASE_POOLER_URL")
        connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
        connection_candidates = []

        if db_url:
            connection_candidates.append(
                ("DATABASE_URL", {"dsn": db_url})
            )

        host = (
            os.getenv("SUPABASE_DB_HOST")
            or os.getenv("DB_HOST")
            or os.getenv("SUPABASE_HOST")
        )
        supabase_url = os.getenv("SUPABASE_URL")
        if not host and supabase_url:
            project_host = urlsplit(supabase_url).hostname
            if project_host and project_host.endswith(".supabase.co"):
                host = f"db.{project_host}"

        password = (
            os.getenv("SUPABASE_DB_PASSWORD")
            or os.getenv("DB_PASSWORD")
        )
        if host and password and not db_url:
            connection_candidates.append(
                (
                    "conexión directa",
                    {
                        "host": host,
                        "user": (
                            os.getenv("SUPABASE_DB_USER")
                            or os.getenv("DB_USER")
                            or os.getenv("SUPABASE_USER")
                            or "postgres"
                        ),
                        "password": password,
                        "dbname": (
                            os.getenv("SUPABASE_DB_NAME")
                            or os.getenv("DB_NAME")
                            or os.getenv("SUPABASE_DB")
                            or "postgres"
                        ),
                        "port": (
                            os.getenv("SUPABASE_DB_PORT")
                            or os.getenv("DB_PORT")
                            or os.getenv("SUPABASE_PORT")
                            or "5432"
                        ),
                    },
                )
            )

        if pooler_url and pooler_url != db_url:
            connection_candidates.append(
                ("SUPABASE_POOLER_URL", {"dsn": pooler_url})
            )
        if not connection_candidates:
            if not host:
                raise RuntimeError(
                    "Falta el host de PostgreSQL. Configure DATABASE_URL, "
                    "SUPABASE_POOLER_URL o SUPABASE_URL/SUPABASE_DB_HOST en .env."
                )
            raise RuntimeError(
                "Falta la contraseña de PostgreSQL. Configure "
                "SUPABASE_DB_PASSWORD o una URL de conexión de Supabase "
                "en .env."
            )

        last_error = None
        for _, connection_options in connection_candidates:
            try:
                self.connection = psycopg2.connect(
                    **connection_options,
                    sslmode=os.getenv("DB_SSLMODE", "require"),
                    connect_timeout=connect_timeout,
                )
                self.cursor = self.connection.cursor()
                last_error = None
                break
            except psycopg2.Error as error:
                last_error = error
                self.desconectar()

        if last_error:
            error_message = str(last_error).lower()
            if (
                "could not translate host name" in error_message
                or "getaddrinfo failed" in error_message
                or "name or service not known" in error_message
            ):
                detail = (
                    "No se pudo resolver el DNS del servidor PostgreSQL. "
                    "Revise la red/DNS. Si su red es IPv4, copie la cadena "
                    "Session pooler desde Supabase Dashboard > Connect y "
                    "configúrela como SUPABASE_POOLER_URL en .env."
                )
            elif "password authentication failed" in error_message:
                detail = (
                    "La contraseña de PostgreSQL no es válida. Revise la "
                    "contraseña de BD en Supabase Dashboard > Connect."
                )
            elif "timeout" in error_message or "timed out" in error_message:
                detail = (
                    "Se agotó el tiempo de conexión. Revise la red/firewall; "
                    "si usa IPv4, configure SUPABASE_POOLER_URL en .env con "
                    "la cadena Session pooler del panel Connect."
                )
            else:
                detail = (
                    "No se pudo conectar a PostgreSQL. Revise el host, "
                    "puerto, usuario, contraseña y SSL en los datos de "
                    "conexión del panel Connect."
                )
            raise ConnectionError(detail) from last_error

        print("✓ Conexión a Supabase (PostgreSQL) establecida")

    def desconectar(self):
        if self.cursor:
            self.cursor.close()
            self.cursor = None
        if self.connection:
            self.connection.close()
            self.connection = None
            print("Conexión cerrada.")
