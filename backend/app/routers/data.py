"""Alle Daten löschen (US-12)."""

from fastapi import APIRouter, Request, Response

from app.database import clear_db

router = APIRouter(prefix="/api/data", tags=["data"])


@router.delete("", status_code=204)
def delete_everything(request: Request) -> Response:
    """Löscht Profil, Läufe, Empfehlungen, Hinweise, Feedback und die Einstellungen zur KI.

    DELETE dürfen fremde Webseiten nicht ohne Erlaubnis senden. Eine andere Seite im
    Browser kann deshalb nichts löschen.
    """
    clear_db(request.app.state.engine)
    return Response(status_code=204)
