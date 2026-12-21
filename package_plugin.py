"""Build an installable Krita plugin ZIP from the runtime files."""

import argparse
import zipfile
from pathlib import Path

from native.build import build_native_library

ROOT = Path(__file__).resolve().parent
BINARIES = ("libkshader.so", "kshader.dll", "libkshader.dylib")
RUNTIME_FILES = (
    "__init__.py", "docker.py", "qt_compat.py", "LICENSE.md", "README.md",
    "engine/*.py", "widgets/*.py", "shaders/*.vert", "shaders/*.frag",
    "native/*.py", "native/*.c", "native/*.h",
)


def create_release_zip(output_zip: str = "KShader.zip", *, prebuilt=False) -> Path:
    """Use the native library for this platform or all three release binaries."""
    if prebuilt:
        files = [ROOT / "bin" / name for name in BINARIES]
    else:
        files = [build_native_library()]
    for pattern in RUNTIME_FILES:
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
    parser.add_argument("--prebuilt", action="store_true",
                        help="Package the Linux, Windows and macOS libraries from bin/")
    create_release_zip(prebuilt=parser.parse_args().prebuilt)
