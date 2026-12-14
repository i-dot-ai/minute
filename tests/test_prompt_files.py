import shutil

import jinja2
import pytest

from common.prompts import files
from common.prompts.files import check_prompts, prompt_version, render_prompt


def test_system_prompt_renders_spec_text():
    text = render_prompt("system.minutes")
    assert text.startswith("You are Minute, an assistant that helps UK public sector staff")
    assert "Use British English spelling in the minutes." in text
    assert "Never write the date the meeting took place" in text


def test_general_task_with_agenda():
    text = render_prompt("tasks.general", agenda="Budget\nResearch")
    assert "<agenda>\nBudget\nResearch\n</agenda>" in text
    assert '"Other business"' in text
    assert "There is no agenda" not in text
    assert "{%" not in text


def test_general_task_without_agenda():
    text = render_prompt("tasks.general", agenda=None)
    assert "There is no agenda." in text
    assert "<agenda>" not in text


def test_override_selects_other_version(monkeypatch, tmp_path):
    prompts_dir = tmp_path / "prompts"
    shutil.copytree(files.PROMPTS_DIR, prompts_dir)
    (prompts_dir / "system" / "minutes" / "v0.md.j2").write_text("old")
    monkeypatch.setattr(files, "PROMPTS_DIR", prompts_dir)
    monkeypatch.setenv("PROMPT_OVERRIDE_SYSTEM_MINUTES", "v0")

    assert prompt_version("system.minutes") == "v0"
    assert render_prompt("system.minutes") == "old"


def test_missing_variable_raises():
    with pytest.raises(jinja2.UndefinedError):
        render_prompt("tasks.general")


def test_check_prompts_passes():
    check_prompts()


def test_check_prompts_rejects_missing_task(monkeypatch):
    monkeypatch.setattr(files, "_manifest", lambda: {"system": {"minutes": "v1"}})
    with pytest.raises(ValueError, match="Missing prompts: .*tasks.general"):
        check_prompts()


def test_check_prompts_rejects_task_without_samples(monkeypatch):
    manifest = {"system": {"minutes": "v1"}, "tasks": {"general": "v1", "user_template": "v1", "extra": "v1"}}
    monkeypatch.setattr(files, "_manifest", lambda: manifest)
    with pytest.raises(ValueError, match="missing sample variables: .*tasks.extra"):
        check_prompts()
