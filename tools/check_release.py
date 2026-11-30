"""Reject release tags that don't match both project version files."""

import argparse
import json
import os
import re
import tomllib
from pathlib import Path

STABLE_TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def check_release(tag, root):
    if not STABLE_TAG.fullmatch(tag):
        raise ValueError("Use a stable version tag such as v0.3.0")
    manifest = json.loads((root / "custom_components/tcp_smart_rad/manifest.json").read_text())
    project = tomllib.loads((root / "pyproject.toml").read_text())
    version = tag[1:]
    if manifest["version"] != version or project["project"]["version"] != version:
        raise ValueError("Tag, manifest.json and pyproject.toml versions must match")
    notes = root / "release_notes" / f"{version}.md"
    if not notes.is_file() or not notes.read_text().strip():
        raise ValueError("Add non-empty release notes at release_notes/<version>.md")
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="Stable release tag, for example v0.3.0")
    args = parser.parse_args()
    try:
        version = check_release(args.tag, Path(__file__).resolve().parents[1])
    except (ValueError, KeyError) as exc:
        parser.exit(1, f"Release check failed: {exc}\n")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a") as handle:
            handle.write(f"version={version}\n")
    print(f"Release version verified: {version}")


if __name__ == "__main__":
    main()
