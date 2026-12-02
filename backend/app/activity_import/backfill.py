"""Ergänzt Angaben für Läufe, die vor ihrer Einführung importiert wurden."""

from sqlalchemy import Engine, func, null, or_, select
from sqlalchemy.orm import Session

from app.activity_import.effort import EFFORT_VERSION, effort_from_details
from app.activity_import.route import route_from_details
from app.models import Activity, ActivityDetailsRecord


def fill_missing_values(engine: Engine) -> None:
    """Berechnet fehlende Streckenformen und Anstrengung aus den gespeicherten Messpunkten."""
    with Session(engine) as session:
        rows = session.execute(
            select(Activity, ActivityDetailsRecord)
            .join(ActivityDetailsRecord, ActivityDetailsRecord.activity_id == Activity.id)
            .where(
                or_(
                    Activity.route.is_(null()),
                    func.coalesce(func.json_extract(Activity.effort, "$.version"), 0)
                    != EFFORT_VERSION,
                )
            )
        )
        for activity, details in rows.all():
            # Ohne GPS ist die Form leer und wird nicht noch einmal berechnet.
            activity.route = route_from_details(details.data)
            activity.effort = effort_from_details(details.data)
        session.commit()
