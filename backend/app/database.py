"""Datenbankanbindung (SQLite über SQLAlchemy)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    """Basisklasse für alle ORM-Modelle (siehe app/models.py)."""


def create_db_engine(db_path: Path) -> Engine:
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        # FastAPI kann Anfragen in verschiedenen Threads bearbeiten.
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def overwrite_deleted(connection: Any, _: Any) -> None:
        # Gelöschtes wird mit Nullen überschrieben. Sonst bliebe es in der Datei lesbar,
        # bis SQLite den Platz neu vergibt (US-12).
        connection.execute("PRAGMA secure_delete = ON")

    return engine


def clear_db(engine: Engine) -> None:
    """Leert alle Tabellen der Datei, auch solche aus früheren Versionen (US-12).

    Danach wird die Datei verkleinert. Klappt das nicht, weil gerade eine andere Anfrage
    liest, ist trotzdem alles gelöscht, siehe secure_delete.
    """
    with engine.begin() as connection:
        for table in inspect(connection).get_table_names():
            connection.execute(text(f'DELETE FROM "{table}"'))
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.exec_driver_sql("VACUUM")
    except OperationalError:
        pass


def init_db(engine: Engine, db_path: Path) -> None:
    """Legt Datenordner, Datenbankdatei und alle bekannten Tabellen an."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine: Engine) -> None:
    """Ergänzt neue optionale Spalten in einer schon vorhandenen Datenbank.

    create_all legt nur fehlende Tabellen an. Vorhandene Daten bleiben unverändert.
    """
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing and column.nullable:
                    column_type = column.type.compile(engine.dialect)
                    connection.execute(
                        text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {column_type}")
                    )


def get_session(request: Request) -> Iterator[Session]:
    """Stellt pro Anfrage eine Datenbank-Session bereit."""
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def check_db(engine: Engine) -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
