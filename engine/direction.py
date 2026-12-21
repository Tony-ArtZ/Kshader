"""Map the light pad to a unit vector. Image coordinates have Y down."""

from math import cos, hypot, pi, sin

DEFAULT_U, DEFAULT_V = .59, -.565
MAX_RADIUS = 1.35


def clamp_pad(u, v):
    scale = MAX_RADIUS / max(MAX_RADIUS, hypot(u, v))
    return u * scale, v * scale


def light_vector(u, v):
    radius = hypot(u, v)
    if not radius:
        return (0., 0., 1.)
    # A continuous angular speed at the horizon prevents a small mouse
    # movement from flipping the whole drawing into shadow. Retain some
    # lateral light even at the outer stop so the rim stays directional.
    r = min(MAX_RADIUS, radius)
    if r <= 1:
        angle = pi / 2 * r * (.65 + .35 * r * r)
    else:
        d = r - 1
        angle = pi / 2 * (1 + d * (1.7 - d))
    k = sin(angle) / radius
    return u * k, -v * k, cos(angle)


def legacy_pad(u, v):
    """Preserve the angle of lights saved with the former orthographic pad."""
    r = hypot(u, v)
    if r == 0:
        return u, v
    z = (max(0, 1-r*r)**.5 if r <= 1 else
         -sin(min(1, (r-1)/.35) * pi/2))
    # Invert the new, monotone radial mapping once on import.
    lo, hi = 0., MAX_RADIUS
    for _ in range(24):
        mid = (lo+hi)*.5
        if light_vector(mid, 0)[2] > z:
            lo = mid
        else:
            hi = mid
    return u * mid/r, v * mid/r
