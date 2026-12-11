"""Verschlüsselt Geheimnisse wie den Garmin-Schlüssel, bevor sie in die Datenbank kommen (US-20).

Der Schlüssel zum Entschlüsseln liegt nie in der Datenbank. Er kommt aus der Umgebungsvariable
RUNNING_COACH_SECRET, z. B. bei einem Hoster, oder aus der Datei secret.key neben der Datenbank.
Die Datei legt die App selbst an, sobald sie ein Geheimnis speichert. Eine kopierte Datenbankdatei verrät so
keinen Schlüssel.
"""

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

SECRET_ENV = "RUNNING_COACH_SECRET"
SECRET_FILE = "secret.key"


class SecretBox:
    def __init__(self, key: bytes):
        # Wirft bei einem ungültigen Schlüssel, die App startet dann nicht.
        self._fernet = Fernet(key)

    def seal(self, text: str) -> str:
        return self._fernet.encrypt(text.encode()).decode()

    def open(self, sealed: str) -> str | None:
        """None, wenn sich der Text nicht entschlüsseln lässt, z. B. nach neuem secret.key."""
        try:
            return self._fernet.decrypt(sealed.encode()).decode()
        except InvalidToken:
            return None


def load_secret_box(db_path: Path) -> SecretBox:
    from_env = os.environ.get(SECRET_ENV, "").strip()
    if from_env:
        return SecretBox(from_env.encode())
    path = db_path.parent / SECRET_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Nur neu anlegen, nie überschreiben. Lesbar nur für das eigene Benutzerkonto.
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "wb") as file:
            file.write(Fernet.generate_key())
    except FileExistsError:
        pass
    return SecretBox(path.read_bytes().strip())
