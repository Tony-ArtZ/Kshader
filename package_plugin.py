"""Build an installable Krita plugin ZIP from the runtime files."""

import argparse
import zipfile
from pathlib import Path

from native.build import build_native_library

ROOT = Path(__file__).resolve().parent
BINARIES = ("libkshader.so", "kshader.dll", "libkshader.dylib")
RUNTIME_FILES = (
    "__init__.py", "docker.py", "qt_compat.py", "LICENSE.md", "README.md",
    "engine/*.py", "widgets/*.py", "native/*.py",
)
NATIVE_FILES = ("shaders/*.vert", "shaders/*.frag", "native/*.c", "native/*.h")


def create_release_zip(output_zip: str = "KShader.zip", *, prebuilt=False, python_only=False) -> Path:
    """Build locally, bundle all platform libraries or ship only Python."""
    if python_only:
        files = []
    elif prebuilt:
        files = [ROOT / "bin" / name for name in BINARIES]
    else:
        files = [build_native_library()]
    patterns = RUNTIME_FILES if python_only else RUNTIME_FILES + NATIVE_FILES
    for pattern in patterns:
        files.extend(ROOT.glob(pattern))
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(path)

    output = ROOT / output_zip
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / "kshader.desktop", "kshader.desktop")
        # The Krita importer looks for an explicit package directory entry.
        archive.writestr("kshader/", b"")
        for path in sorted(files):
            archive.write(path, "kshader/" + path.relative_to(ROOT).as_posix())
    print(f"Built {output}")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prebuilt", action="store_true",
                      help="Package the Linux, Windows and macOS libraries from bin/")
    mode.add_argument("--python-only", action="store_true",
                      help="Build KShader-python.zip without a compiler or native libraries")
    args = parser.parse_args()
    create_release_zip("KShader-python.zip" if args.python_only else "KShader.zip",
                       prebuilt=args.prebuilt, python_only=args.python_only)
