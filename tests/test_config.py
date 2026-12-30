"""Offline configuration and startup checks."""

from dataclasses import fields, replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from mindstride.config import Config, DISCLAIMER, load_config


def test_optional_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for item in fields(Config):
        monkeypatch.delenv(item.name.upper(), raising=False)
    path = tmp_path / ".env"
    assert load_config(path) == Config()
    path.write_text("OPENAI_MODEL=local\nOPENAI_API_KEY=synthetic-value\n")
    monkeypatch.setenv("OPENAI_MODEL", "override")
    settings = load_config(path)
    assert settings.openai_model == "override"
    assert "synthetic-value" not in repr(settings)
    settings.validate_openai()
    with pytest.raises(ValueError):
        settings.validate_smtp()


def test_smtp_independent_of_ai() -> None:
    settings = Config(
        smtp_host="smtp.example.invalid", smtp_port="587", smtp_security="starttls",
        smtp_username="fixture", smtp_password="synthetic-value",
        smtp_from="from@example.invalid", test_email_recipient="test@example.invalid",
    )
    settings.validate_smtp()
    with pytest.raises(ValueError):
        settings.validate_openai()
    for changes in (dict(smtp_port="65536"), dict(smtp_security="plain"),
                    dict(smtp_password=""), dict(test_email_recipient="a@b,c@d")):
        with pytest.raises(ValueError):
            replace(settings, **changes).validate_smtp()


def test_prototype_screen() -> None:
    assert DISCLAIMER == (
        "Hackathon prototype. Not a medical device. It gives no medical advice "
        "and uses made-up data only."
    )
    screen = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=10)
    assert not screen.exception
    assert screen.title[0].value == "Mindstride Alerts"
    assert screen.info[0].value == DISCLAIMER
