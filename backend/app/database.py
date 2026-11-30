"""Datenbankanbindung (SQLite über SQLAlchemy)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    """Basisklasse für alle ORM-Modelle (siehe app/models.py)."""


def create_db_engine(db_path: Path) -> Engine:
    return create_engine(
        f"sqlite:///{db_path.as_posix()}",
        # FastAPI kann Anfragen in verschiedenen Threads bearbeiten.
        connect_args={"check_same_thread": False},
    )


def init_db(engine: Engine, db_path: Path) -> None:
    """Legt Datenordner, Datenbankdatei und alle bekannten Tabellen an."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)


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
