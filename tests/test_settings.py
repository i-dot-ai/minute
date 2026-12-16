"""The shared Settings model must boot without the model environment."""

import pytest

from common.settings import Settings

REQUIRED = {
    "POSTGRES_HOST": "localhost",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "minute_db",
    "POSTGRES_USER": "postgres",
    "POSTGRES_PASSWORD": "password",
    "APP_URL": "http://localhost",
    "REPO": "minute",
    "AUTH_API_URL": "http://auth",
}


def test_settings_boot_without_model_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COHERE_PYTHON", raising=False)
    monkeypatch.delenv("TRANSCRIPTION_SERVICES", raising=False)
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert not settings.COHERE_PYTHON
    assert settings.TRANSCRIPTION_SERVICES == ["cohere"]
