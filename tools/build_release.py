"""Build an installable ZIP containing the integration and its brand assets."""

import json
import zipfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    component = root / "custom_components" / "tcp_smart_rad"
    version = json.loads((component / "manifest.json").read_text())["version"]
    destination = root / "dist" / f"tcp_smart_rad-{version}.zip"
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(component.rglob("*")):
            if path.is_file() and path.suffix in (".py", ".json", ".png") and "__pycache__" not in path.parts:
                archive.write(path, path.relative_to(root).as_posix())
        for name in ("README.md", "LICENSE", "assets/tcp-smart-rad.png"):
            archive.write(root / name, name)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Release archive verification failed")
    print(destination)


if __name__ == "__main__":
    main()
