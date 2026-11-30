import json
from pathlib import Path

import pytest
import yaml

from tools.check_release import check_release


def project(root, manifest="0.3.0", project="0.3.0"):
    folder = root / "custom_components/tcp_smart_rad"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"version": manifest}))
    (root / "pyproject.toml").write_text(f'[project]\nversion = "{project}"\n')
    (root / "release_notes").mkdir()
    (root / "release_notes/0.3.0.md").write_text("Release features")


def test_matching_release_version(tmp_path):
    project(tmp_path)
    assert check_release("v0.3.0", tmp_path) == "0.3.0"


@pytest.mark.parametrize("tag", ["0.3.0", "v0.3", "v00.3.0", "v0.3.0-rc.1", "v0.3.0/unsafe", "v0.3.0\n"])
def test_invalid_release_tag(tmp_path, tag):
    project(tmp_path)
    with pytest.raises(ValueError, match="stable version tag"):
        check_release(tag, tmp_path)


@pytest.mark.parametrize("manifest,version", [("0.3.1", "0.3.0"), ("0.3.0", "0.3.1")])
def test_mismatched_versions_are_rejected(tmp_path, manifest, version):
    project(tmp_path, manifest, version)
    with pytest.raises(ValueError, match="must match"):
        check_release("v0.3.0", tmp_path)


def test_release_notes_are_required(tmp_path):
    project(tmp_path)
    (tmp_path / "release_notes/0.3.0.md").write_text("  ")
    with pytest.raises(ValueError, match="release notes"):
        check_release("v0.3.0", tmp_path)


def test_release_is_tag_triggered_and_gated_by_validation():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.load((root / ".github/workflows/release.yml").read_text(), Loader=yaml.BaseLoader)
    assert workflow["on"] == {"push": {"tags": ["v*"]}}
    assert workflow["jobs"]["validate"]["needs"] == "version"
    assert workflow["jobs"]["validate"]["uses"] == "./.github/workflows/validate.yml"
    assert set(workflow["jobs"]["publish"]["needs"]) == {"version", "validate"}
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["publish"]["permissions"] == {"contents": "write"}
    validation = yaml.load((root / ".github/workflows/validate.yml").read_text(), Loader=yaml.BaseLoader)
    assert "workflow_call" in validation["on"]
    assert "tags" not in validation["on"]["push"]
