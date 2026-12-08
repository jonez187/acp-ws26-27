"""Gilt für alle Tests."""

import pytest


@pytest.fixture(autouse=True)
def without_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kein Test erreicht einen echten KI-Dienst, auch wenn ein Schlüssel gesetzt ist."""
    for name in ("AI_API_KEY", "AI_BASE_URL", "AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
