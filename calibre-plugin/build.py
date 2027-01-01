"""Build the plugin ZIP that calibre installs: python3 calibre-plugin/build.py"""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "lesebegleiter"
TARGET = ROOT / "dist" / "Lesebegleiter.zip"


def build(target: Path = TARGET) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SOURCE.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                archive.write(path, path.relative_to(SOURCE).as_posix())
    return target


if __name__ == "__main__":
    print(build())
