"""Ergänzt Angaben für Läufe, die vor ihrer Einführung importiert wurden."""

from sqlalchemy import Engine, func, null, or_, select
from sqlalchemy.orm import Session

from app.activity_detail import elevation_gain
from app.activity_import.effort import EFFORT_VERSION, effort_from_details
from app.activity_import.route import route_from_details
from app.best_times import BEST_TIMES_VERSION, best_times_from_details
from app.models import Activity, ActivityDetailsRecord


def fill_missing_values(engine: Engine) -> None:
    """Berechnet fehlende Streckenformen, Anstrengung, Höhenmeter und Bestzeiten.

    Läufe ganz ohne Höhe, z. B. auf dem Laufband, werden bei jedem Start noch einmal
    geprüft. Das sind wenige und es geht schnell.
    """
    with Session(engine) as session:
        rows = session.execute(
            select(Activity, ActivityDetailsRecord)
            .join(ActivityDetailsRecord, ActivityDetailsRecord.activity_id == Activity.id)
            .where(
                or_(
                    Activity.route.is_(null()),
                    Activity.elevation_gain_m.is_(null()),
                    func.coalesce(func.json_extract(Activity.effort, "$.version"), 0)
                    != EFFORT_VERSION,
                    func.coalesce(func.json_extract(Activity.best_times, "$.version"), 0)
                    != BEST_TIMES_VERSION,
                )
            )
        )
        for activity, details in rows.all():
            # Ohne GPS ist die Form leer und wird nicht noch einmal berechnet.
            activity.route = route_from_details(details.data)
            activity.effort = effort_from_details(details.data)
            activity.elevation_gain_m = elevation_gain(details.data)
            activity.best_times = best_times_from_details(details.data)
        session.commit()
