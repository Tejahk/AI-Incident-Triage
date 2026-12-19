import psycopg

from app.core.config import Settings


def check_database(settings: Settings) -> bool:
    """Probe PostgreSQL without exposing credentials or connection errors."""
    password = settings.db_password.get_secret_value()
    if not password:
        return False
    try:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            dbname=settings.db_name,
            user=settings.db_user,
            password=password,
            connect_timeout=3,
            options="-c statement_timeout=2000",
            autocommit=True,
        ) as connection:
            return connection.execute("SELECT 1").fetchone() == (1,)
    except psycopg.Error:
        return False
