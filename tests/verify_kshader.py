"""
Standalone smoke-test suite for KShader (no Krita / PyQt dependency required).

Run from the project root:
    python -m pytest tests/verify_kshader.py -v
or directly:
    python tests/verify_kshader.py
"""

import ctypes
import math
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Make the project root importable so relative imports inside the package
# resolve correctly when run outside of Krita.
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# We import the native build helper using an absolute path so this script
# works both as a standalone runner and as a pytest module.
from native.build import build_native_library, get_binary_name  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_lib():
    """Compile (if needed) and load the native shared library."""
    bin_dir = PROJECT_ROOT / "bin"
    bin_path = bin_dir / get_binary_name()
    if not bin_path.exists():
        try:
            bin_path = build_native_library(force=False)
        except Exception as exc:
            return None, str(exc)
    try:
        return ctypes.CDLL(str(bin_path)), None
    except OSError as exc:
        return None, str(exc)


# ---------------------------------------------------------------------------
# Test: native library loads
# ---------------------------------------------------------------------------

def test_native_library_loads():
    lib, err = _load_lib()
    assert lib is not None, f"Failed to load native library: {err}"
    print("PASS: native library loaded")


# ---------------------------------------------------------------------------
# Test: extract_edges smoke
# ---------------------------------------------------------------------------

def test_extract_edges_smoke():
    lib, _ = _load_lib()
    if lib is None:
        print("SKIP: test_extract_edges_smoke (no native library)")
        return

    W, H = 32, 32
    n = W * H
    # Flat BGRA: fully opaque grey square
    flat = bytearray(n * 4)
    for i in range(n):
        flat[i * 4 + 0] = 100
        flat[i * 4 + 1] = 100
        flat[i * 4 + 2] = 100
        flat[i * 4 + 3] = 255
    # Transparent line layer
    line = bytearray(n * 4)
    omega = bytearray(n)
    edges = bytearray(n)

    c_u8 = ctypes.c_uint8

    lib.kshader_extract_edges.argtypes = [
        ctypes.POINTER(c_u8), ctypes.POINTER(c_u8), ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float,
        ctypes.c_int, ctypes.POINTER(c_u8), ctypes.POINTER(c_u8),
    ]
    lib.kshader_extract_edges.restype = None

    lib.kshader_extract_edges(
        (c_u8 * len(line)).from_buffer(line),
        (c_u8 * len(flat)).from_buffer(flat),
        None,
        W, H, 0.25, 0.08, 0,
        (c_u8 * n).from_buffer(omega),
        (c_u8 * n).from_buffer(edges),
    )

    # All pixels should be inside omega (alpha > 10)
    assert all(omega), "Expected all pixels inside omega mask"
    # Boundary pixels must be marked as edges
    assert edges[0] == 1, "Top-left corner must be an edge"
    assert edges[W - 1] == 1, "Top-right corner must be an edge"
    print("PASS: extract_edges smoke")


# ---------------------------------------------------------------------------
# Test: EDT and height→normals smoke
# ---------------------------------------------------------------------------

def test_normals_smoke():
    lib, _ = _load_lib()
    if lib is None:
        print("SKIP: test_normals_smoke (no native library)")
        return

    W, H = 16, 16
    n = W * H
    edge_mask = bytearray(n)
    omega_mask = bytearray(n)
    for i in range(n):
        omega_mask[i] = 1
    # Put an edge ring around the border
    for x in range(W):
        edge_mask[x] = 1
        edge_mask[(H - 1) * W + x] = 1
    for y in range(H):
        edge_mask[y * W] = 1
        edge_mask[y * W + W - 1] = 1

    c_u8 = ctypes.c_uint8
    dist = (ctypes.c_float * n)()
    normals = (ctypes.c_float * (n * 3))()

    lib.kshader_edt_meijster.argtypes = [
        ctypes.POINTER(c_u8), ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_float),
    ]
    lib.kshader_edt_meijster.restype = None
    lib.kshader_edt_meijster(
        (c_u8 * n).from_buffer(edge_mask),
        (c_u8 * n).from_buffer(omega_mask),
        W, H, dist,
    )

    # Interior pixels should have dist > 0
    center_dist = dist[(H // 2) * W + W // 2]
    assert center_dist > 0, f"Center pixel dist should be > 0, got {center_dist}"

    lib.kshader_height_to_normals.argtypes = [
        ctypes.POINTER(ctypes.c_float), ctypes.POINTER(c_u8),
        ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float,
        ctypes.c_int, ctypes.c_float, ctypes.c_float,
        ctypes.c_int, ctypes.POINTER(ctypes.c_float),
    ]
    lib.kshader_height_to_normals.restype = None
    lib.kshader_height_to_normals(
        dist,
        (c_u8 * n).from_buffer(omega_mask),
        None,
        W, H, 65.0, 1.6, 0, 0.75, 1.5, 0, normals,
    )

    # Z component of center pixel should be large (front-facing)
    cz = normals[(H // 2 * W + W // 2) * 3 + 2]
    assert cz > 0.5, f"Center normal Z should be > 0.5, got {cz}"

    # Verify that near edge the normal has strong 3D curvature (NOT flat!)
    edge_nx = normals[(H // 2 * W + 1) * 3 + 0]
    assert abs(edge_nx) > 0.2, f"Expected real 3D curvature near edge, got nx={edge_nx}"
    print("PASS: normals smoke (real 3D curvature verified)")


# ---------------------------------------------------------------------------
# Test: encode / decode round-trip
# ---------------------------------------------------------------------------

def test_encode_decode_roundtrip():
    lib, _ = _load_lib()
    if lib is None:
        print("SKIP: test_encode_decode_roundtrip (no native library)")
        return

    W, H = 4, 4
    n = W * H
    c_u8 = ctypes.c_uint8

    # Front-facing normals (0, 0, 1)
    normals_in = (ctypes.c_float * (n * 3))()
    omega = bytearray(n)
    for i in range(n):
        omega[i] = 1
        normals_in[i * 3 + 2] = 1.0

    bgra = bytearray(n * 4)
    normals_out = (ctypes.c_float * (n * 3))()

    lib.kshader_encode_normal_bgra.argtypes = [
        ctypes.POINTER(ctypes.c_float), ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(c_u8),
    ]
    lib.kshader_encode_normal_bgra.restype = None
    lib.kshader_encode_normal_bgra(
        normals_in, (c_u8 * n).from_buffer(omega), W, H, 0,
        (c_u8 * len(bgra)).from_buffer(bgra),
    )

    lib.kshader_decode_normal_bgra.argtypes = [
        ctypes.POINTER(c_u8), ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_float),
    ]
    lib.kshader_decode_normal_bgra.restype = None
    lib.kshader_decode_normal_bgra(
        (c_u8 * len(bgra)).from_buffer(bgra),
        (c_u8 * n).from_buffer(omega),
        W, H, 0, normals_out,
    )

    for i in range(n):
        nz = normals_out[i * 3 + 2]
        assert nz > 0.98, f"Decoded Z should be ~1.0, pixel {i} got {nz:.4f}"
    print("PASS: encode/decode round-trip")


# ---------------------------------------------------------------------------
# Test: relight smoke
# ---------------------------------------------------------------------------

def test_relight_smoke():
    lib, _ = _load_lib()
    if lib is None:
        print("SKIP: test_relight_smoke (no native library)")
        return

    W, H = 4, 4
    n = W * H
    c_u8 = ctypes.c_uint8

    normals = (ctypes.c_float * (n * 3))()
    omega = bytearray(n)
    for i in range(n):
        omega[i] = 1
        normals[i * 3 + 2] = 1.0  # straight up

    shadow = bytearray(n * 4)
    main_light = bytearray(n * 4)
    highlight = bytearray(n * 4)

    lib.kshader_relight.argtypes = [
        ctypes.POINTER(ctypes.c_float), ctypes.POINTER(c_u8),
        ctypes.c_int, ctypes.c_int,
        ctypes.c_float, ctypes.c_float, ctypes.c_float,  # lx, ly, lz
        ctypes.c_float, ctypes.c_float, ctypes.c_float,  # ml_r, ml_g, ml_b
        ctypes.c_float,                                   # ml_intensity
        ctypes.c_float, ctypes.c_float, ctypes.c_float,  # hl_r, hl_g, hl_b
        ctypes.c_float,                                   # hl_intensity
        ctypes.c_float, ctypes.c_float, ctypes.c_float,  # sr, sg, sb
        ctypes.c_float,                                   # shadow_opacity
        ctypes.c_int,                                     # shading_mode
        ctypes.c_float, ctypes.c_float,                   # shadow_thresh, softness
        ctypes.c_float, ctypes.c_float,                   # high_thresh, wrap
        ctypes.POINTER(c_u8), ctypes.POINTER(c_u8), ctypes.POINTER(c_u8),
    ]
    lib.kshader_relight.restype = None
    lib.kshader_relight(
        normals,
        (c_u8 * n).from_buffer(omega),
        W, H,
        0.0, 0.0, 1.0,   # light from front
        1.0, 0.9, 0.8,   # warm main light
        0.50,
        1.0, 1.0, 1.0,   # white highlight
        0.75,
        0.0, 0.0, 0.1,   # dark shadow color
        0.75,
        0,               # smooth mode
        0.48, 0.12,
        0.82, 0.15,
        (c_u8 * len(shadow)).from_buffer(shadow),
        (c_u8 * len(main_light)).from_buffer(main_light),
        (c_u8 * len(highlight)).from_buffer(highlight),
    )

    # With front-facing normals and frontal light, shadow alpha should be near 0
    assert shadow[3] < 128, f"Shadow alpha should be low for front-lit pixel, got {shadow[3]}"
    # Main light alpha should be active for front-lit pixel
    assert main_light[3] > 60, f"Main light alpha should be active for front-lit pixel, got {main_light[3]}"
    # Highlight alpha should be active for front-facing light (d = 1.0 > 0.82)
    assert highlight[3] > 60, f"Highlight alpha should be active for front-lit pixel, got {highlight[3]}"
    print("PASS: relight smoke (3-color pass verified)")


# ---------------------------------------------------------------------------
# Test: guide influence (Tilt Left stroke steers normals left)
# ---------------------------------------------------------------------------

def test_guide_influence_smoke():
    lib, _ = _load_lib()
    if lib is None:
        print("SKIP: test_guide_influence_smoke (no native library)")
        return

    W, H = 32, 32
    n = W * H
    c_u8 = ctypes.c_uint8

    omega = bytearray([1] * n)
    auto_normals = (ctypes.c_float * (n * 3))()
    # Fill auto_normals with flat (0, 0, 1)
    for i in range(n):
        auto_normals[i * 3 + 2] = 1.0

    # Draw a "Tilt Left" guide stroke (#A06CD5 -> R=160, G=108, B=213) at x=10..14, y=10..22
    guide_bgra = bytearray(n * 4)
    for y in range(10, 23):
        for x in range(10, 15):
            idx = (y * W + x) * 4
            guide_bgra[idx + 0] = 213  # B
            guide_bgra[idx + 1] = 108  # G
            guide_bgra[idx + 2] = 160  # R
            guide_bgra[idx + 3] = 255  # A

    out_normals = (ctypes.c_float * (n * 3))()

    lib.kshader_poisson_diffuse.argtypes = [
        ctypes.POINTER(ctypes.c_float), ctypes.POINTER(c_u8),
        ctypes.POINTER(c_u8), ctypes.c_int, ctypes.c_int,
        ctypes.c_float, ctypes.c_int, ctypes.POINTER(ctypes.c_float),
    ]
    lib.kshader_poisson_diffuse.restype = None

    lib.kshader_poisson_diffuse(
        auto_normals,
        (c_u8 * n).from_buffer(omega),
        (c_u8 * len(guide_bgra)).from_buffer(guide_bgra),
        W, H, 0.05, 32, out_normals,
    )

    # Check that pixels at and around the guide have tilted left (nx < -0.3)
    nx_at_guide = out_normals[(16 * W + 12) * 3 + 0]
    assert nx_at_guide < -0.3, f"Expected normal to tilt left at guide, got nx={nx_at_guide}"

    # Check that guide influence diffused several pixels away (e.g. at x=18, y=16)
    nx_diffused = out_normals[(16 * W + 18) * 3 + 0]
    assert nx_diffused < -0.1, f"Expected guide influence to diffuse into neighbor area, got nx={nx_diffused}"
    print("PASS: guide influence smoke (directional steering & propagation verified)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_native_library_loads,
        test_extract_edges_smoke,
        test_normals_smoke,
        test_encode_decode_roundtrip,
        test_relight_smoke,
        test_guide_influence_smoke,
    ]
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"FAIL: {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"ERROR: {t.__name__}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)
