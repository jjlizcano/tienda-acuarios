import unicodedata
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATABASE_URL


def normalizar(texto: str | None) -> str:
    """Minúsculas y sin tildes, para que 'iluminacion' encuentre 'Iluminación'."""
    if not texto:
        return ""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).casefold()


engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _configurar_sqlite(dbapi_conn, _record) -> None:
    # Función SQL usada por la búsqueda de productos (ver app/main.py).
    dbapi_conn.create_function("normalizar", 1, normalizar, deterministic=True)
    dbapi_conn.execute("PRAGMA foreign_keys = ON")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db
