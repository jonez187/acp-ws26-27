"""Ergänzt Angaben für Läufe, die vor ihrer Einführung importiert wurden."""

from sqlalchemy import Engine, null, select
from sqlalchemy.orm import Session

from app.activity_import.route import route_from_details
from app.models import Activity, ActivityDetailsRecord


def fill_missing_routes(engine: Engine) -> None:
    """Berechnet fehlende Streckenformen aus den gespeicherten Messpunkten."""
    with Session(engine) as session:
        rows = session.execute(
            select(Activity, ActivityDetailsRecord)
            .join(ActivityDetailsRecord, ActivityDetailsRecord.activity_id == Activity.id)
            .where(Activity.route.is_(null()))
        )
        for activity, details in rows.all():
            # Ohne GPS ist das Ergebnis leer und wird nicht noch einmal berechnet.
            activity.route = route_from_details(details.data)
        session.commit()
