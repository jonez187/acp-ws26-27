"""Gilt für alle Tests."""

import pytest


@pytest.fixture(autouse=True)
def without_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kein Test erreicht einen echten KI-Dienst, auch wenn ein Schlüssel gesetzt ist."""
    for name in ("AI_API_KEY", "AI_BASE_URL", "AI_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def without_garmin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kein Test erreicht Garmin. Geheimnisse kommen aus secret.key im Testordner."""
    monkeypatch.delenv("RUNNING_COACH_SECRET", raising=False)

    def refuse(*args: object) -> None:
        raise AssertionError("Tests dürfen Garmin nicht erreichen")

    for method in ("get_token", "list_activities", "download"):
        monkeypatch.setattr(f"app.garmin_client.PersonalApiClient.{method}", refuse)
