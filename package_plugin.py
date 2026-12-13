"""
Build + package KShader into KShader.zip for Krita.

Krita expects the zip to contain:
    kshader/                   ← Python package (pykrita/<name>)
        __init__.py
        docker.py
        qt_compat.py
        engine/
        widgets/
        shaders/
        native/
        bin/                   ← compiled shared library (optional, built here)
    kshader.desktop            ← service descriptor at pykrita root

Install via: Tools → Scripts → Import Python Plugin from File…
"""

import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


# ---------------------------------------------------------------------------
# Native C99 build (duplicated inline so the script works stand-alone)
# ---------------------------------------------------------------------------

def _get_binary_name() -> str:
    s = platform.system().lower()
    if s == "windows":
        return "kshader.dll"
    if s == "darwin":
        return "libkshader.dylib"
    return "libkshader.so"


def _build_native(src_c: Path, out_dir: Path) -> Path | None:
    """Compile kshader_core.c → out_dir/<binary>. Returns path or None on failure."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / _get_binary_name()
    sys_name = platform.system().lower()
    commands = []

    if sys_name == "windows":
        for cc in ("cl", "gcc", "clang"):
            if shutil.which(cc):
                if cc == "cl":
                    obj = out_dir / "kshader_core.obj"
                    commands.append(["cl", "/nologo", "/O2", "/LD",
                                     str(src_c), f"/Fo{obj}", f"/Fe{out_path}"])
                else:
                    commands.append([cc, "-O3", "-std=c99", "-shared",
                                     str(src_c), "-o", str(out_path), "-lm"])
    else:
        for cc in ("cc", "gcc", "clang"):
            if shutil.which(cc):
                commands.append([cc, "-O3", "-std=c99", "-fPIC", "-shared",
                                 str(src_c), "-o", str(out_path), "-lm"])

    for cmd in commands:
        try:
            subprocess.run(cmd, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if out_path.exists():
                print(f"  Built native library: {out_path.name}")
                return out_path
        except Exception as exc:
            print(f"  Warning: {cmd[0]} failed: {exc}", file=sys.stderr)

    print("  Warning: Could not compile native library — plugin will fall back "
          "to pure-Python mode.", file=sys.stderr)
    return None


# ---------------------------------------------------------------------------
# Packaging
# ---------------------------------------------------------------------------

EXCLUDE_PARTS = {
    "__pycache__", ".pytest_cache", ".DS_Store", ".git", ".github",
    ".gitignore", "package_plugin.py", "tests", "public",
}
# Files handled explicitly (placed at root of zip, not inside kshader/)
DESKTOP_FILES = {"kshader.desktop"}


def create_release_zip(output_zip: str = "KShader.zip") -> Path:
    project_root = Path(__file__).resolve().parent
    src_c = project_root / "native" / "kshader_core.c"
    bin_dir = project_root / "bin"

    # 1. Compile native library into project/bin/
    print("Building native C99 library…")
    _build_native(src_c, bin_dir)

    # 2. Walk source tree and collect files to zip
    # Zip layout:
    #   kshader/<all source files>   (pykrita package directory)
    #   kshader.desktop              (service descriptor)
    out_path = project_root / output_zip
    skip_names = EXCLUDE_PARTS | {output_zip}

    def should_skip(rel: Path) -> bool:
        return any(part in skip_names for part in rel.parts) or rel.name in DESKTOP_FILES

    print(f"Building archive: {out_path.name}")
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Desktop descriptor at pykrita root
        desktop_src = project_root / "kshader.desktop"
        if desktop_src.exists():
            zf.write(desktop_src, "kshader.desktop")
            print(f"  + kshader.desktop")

        # Krita's plugin_importer.py uses get_source_module() which scans
        # namelist() for entries ending with '/kshader/' (explicit directory
        # entries). Python's zipfile.write() doesn't create directory entries
        # automatically — we must add them manually or the importer returns
        # "No plugins found in archive".
        seen_dirs: set[str] = set()

        def _ensure_dir_entry(arc_dir: str):
            """Write an explicit directory entry if not already written."""
            if arc_dir and arc_dir not in seen_dirs:
                # Add every ancestor directory entry as well
                parts = arc_dir.rstrip("/").split("/")
                for depth in range(1, len(parts) + 1):
                    entry = "/".join(parts[:depth]) + "/"
                    if entry not in seen_dirs:
                        dir_info = zipfile.ZipInfo(entry)
                        dir_info.external_attr = 0o40755 << 16  # drwxr-xr-x
                        zf.writestr(dir_info, "")
                        seen_dirs.add(entry)

        # All plugin source files under kshader/
        for file_path in sorted(project_root.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(project_root)
            if should_skip(rel):
                continue
            arc = Path("kshader") / rel
            arc_str = arc.as_posix()
            # Ensure parent directory entries exist before the file entry
            _ensure_dir_entry(arc_str.rsplit("/", 1)[0] + "/" if "/" in arc_str else "")
            zf.write(file_path, arc_str)
            print(f"  + {arc}")

    print(f"\nDone → {out_path}")
    print("Install: Krita → Tools → Scripts → Import Python Plugin from File…")
    return out_path


if __name__ == "__main__":
    create_release_zip()
