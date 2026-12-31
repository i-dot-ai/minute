from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
ENVIRONMENTS = {"development", "staging", "production"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_secret_and_oidc_jobs_are_main_only(path):
    workflow = yaml.safe_load(path.read_text())
    for name, job in workflow.get("jobs", {}).items():
        rendered = yaml.safe_dump(job)
        uses_oidc = job.get("permissions", {}).get("id-token") == "write"
        uses_secrets = bool(job.get("secrets")) or "secrets." in rendered
        if not (uses_oidc or uses_secrets):
            continue
        assert job.get("environment") or "github.ref_name == 'main'" in str(
            job.get("if")
        ), f"{path.name}:{name} needs a protected environment or an explicit main guard"


def test_release_targets_are_main_and_three_environments_only():
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    public_site = yaml.safe_load((ROOT / ".github/workflows/release-public-site.yml").read_text())
    # PyYAML's YAML 1.1 loader reads the unquoted GitHub Actions `on` key as True.
    for workflow in (release, public_site):
        assert workflow[True]["push"] == {"branches": ["main"]}
    assert release[True]["workflow_dispatch"]["inputs"]["environment"]["options"] == [
        "development",
        "staging",
        "production",
    ]
    assert public_site[True]["workflow_dispatch"]["inputs"]["env"]["options"] == [
        "development",
        "staging",
        "production",
    ]
    assert release["jobs"]["apply-infra"]["with"]["ENVIRONMENT"] == "${{ needs.set-vars.outputs.environment }}"
    assert {job["with"]["ENVIRONMENT"] for job in public_site["jobs"].values()} == ENVIRONMENTS
