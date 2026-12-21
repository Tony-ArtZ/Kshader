"""Cross-platform build helper compiling kshader_core.c into kshader/bin/."""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def get_binary_name() -> str:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return "kshader.dll"
    if sys_name == "darwin":
        return "libkshader.dylib"
    return "libkshader.so"


def build_native_library(force: bool = True) -> Path:
    native_dir = Path(__file__).resolve().parent
    src_path = native_dir / "kshader_core.c"
    bin_dir = native_dir.parent / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    out_path = bin_dir / get_binary_name()

    if out_path.exists() and not force:
        return out_path

    sys_name = platform.system().lower()
    commands = []

    if sys_name == "windows":
        if shutil.which("cl"):
            obj_path = bin_dir / "kshader_core.obj"
            commands.append(
                [
                    "cl",
                    "/nologo",
                    "/O2",
                    "/LD",
                    str(src_path),
                    f"/Fo{obj_path}",
                    f"/Fe{out_path}",
                ]
            )
        if shutil.which("gcc"):
            commands.append(
                [
                    "gcc",
                    "-O3",
                    "-std=c99",
                    "-shared",
                    str(src_path),
                    "-o",
                    str(out_path),
                    "-lm",
                ]
            )
        if shutil.which("clang"):
            commands.append(
                [
                    "clang",
                    "-O3",
                    "-std=c99",
                    "-shared",
                    str(src_path),
                    "-o",
                    str(out_path),
                ]
            )
    else:
        for compiler in ("cc", "gcc", "clang"):
            if shutil.which(compiler):
                cmd = [
                    compiler,
                    "-O3",
                    "-std=c99",
                    "-fno-math-errno", "-fPIC",
                    "-shared",
                    str(src_path),
                    "-o",
                    str(out_path),
                    "-lm",
                ]
                commands.append(cmd)

    last_err = None
    for cmd in commands:
        try:
            subprocess.run(
                cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            if out_path.exists():
                return out_path
        except Exception as exc:
            last_err = exc

    raise RuntimeError(
        f"Failed to compile {src_path} to {out_path}. Ensure gcc, clang, or MSVC cl is installed. Last error: {last_err}"
    )


if __name__ == "__main__":
    built = build_native_library(force=True)
    print(f"Successfully built: {built}")
