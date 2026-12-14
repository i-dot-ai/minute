"""Prompts kept as versioned files, with a manifest naming the live version of each.

A prompt is named ``<section>.<name>`` (for example ``system.minutes``) and lives at
``<section>/<name>/<version>.md.j2`` next to this module. Only these files are Jinja templates: text from users
is always passed in as a variable value, so it is inserted as typed and never rendered.
"""

import os
import tomllib
from pathlib import Path

import jinja2

PROMPTS_DIR = Path(__file__).parent

# Variables every prompt is rendered with at start-up, so a broken file or a missing variable stops the service
# rather than a summary job.
SAMPLE_VARIABLES: dict[str, list[dict[str, object]]] = {
    "system.minutes": [{}],
    "tasks.general": [{"agenda": "Item one\nItem two"}, {"agenda": None}],
    "tasks.user_template": [
        {"mode": "template", "layout": "Section 1: Notes"},
        {"mode": "instructions", "layout": "Instructions:\nSummarise."},
    ],
}


def _manifest() -> dict[str, dict[str, str]]:
    with (PROMPTS_DIR / "manifest.toml").open("rb") as manifest:
        return tomllib.load(manifest)


def prompt_version(key: str) -> str:
    """The live version of a prompt: its ``PROMPT_OVERRIDE_<SECTION>_<NAME>`` variable if set, else the manifest's."""
    section, name = key.split(".")
    override = os.environ.get(f"PROMPT_OVERRIDE_{section}_{name}".upper())
    return override or _manifest()[section][name]


def render_prompt(key: str, **variables: object) -> str:
    """Render the live version of a prompt.

    Raises:
        jinja2.UndefinedError: If the prompt uses a variable that wasn't passed.
        jinja2.TemplateNotFound: If the version's file doesn't exist.
    """
    section, name = key.split(".")
    environment = jinja2.Environment(
        loader=jinja2.FileSystemLoader(PROMPTS_DIR),
        undefined=jinja2.StrictUndefined,
        autoescape=False,  # noqa: S701 - prompts are plain text sent to a model, not HTML
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = environment.get_template(f"{section}/{name}/{prompt_version(key)}.md.j2")
    return template.render(**variables).strip()


def check_prompts() -> None:
    """Check that every required prompt is declared and every declared prompt has sample inputs."""
    declared = {f"{section}.{name}" for section, names in _manifest().items() for name in names}
    missing = SAMPLE_VARIABLES.keys() - declared
    if missing:
        msg = f"Missing prompts: {sorted(missing)}"
        raise ValueError(msg)
    unexpected = declared - SAMPLE_VARIABLES.keys()
    if unexpected:
        msg = f"Prompts missing sample variables: {sorted(unexpected)}"
        raise ValueError(msg)

    for key, samples in SAMPLE_VARIABLES.items():
        for variables in samples:
            render_prompt(key, **variables)
