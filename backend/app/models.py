"""ORM-Modelle (Tabellen der SQLite-Datenbank)."""

from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# Der MVP kennt genau eine lokale Person, daher gibt es nur diese eine Zeile.
PROFILE_ID = 1


class Profile(Base):
    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    goal: Mapped[str]
    experience_level: Mapped[str]
    running_days: Mapped[int]
