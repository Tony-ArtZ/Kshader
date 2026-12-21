"""Estimate surface and lighting settings from a bounded sample of BGRA artwork."""

from dataclasses import dataclass, replace
from math import sqrt


def clamp(value, low, high):
    return max(low, min(high, value))


@dataclass(frozen=True)
class Artwork:
    span: float
    texture: float
    noise: float
    contrast: float
    brightness: float
    full_bleed: bool
    ink: bool

    def look(self, requested):
        if requested != "Auto":
            return requested
        if self.texture < 0.23:
            return "Anime"
        if self.texture < 0.70 or self.ink:
            return "Illustration"
        return "Realistic"

    def settings(self, params):
        """Resolve from the original controls each time so edits never accumulate."""
        look = self.look(params.look)
        # Increasing texture shifts relief from hard boundaries to broad value changes.
        paint = {"Anime": 0.0, "Illustration": 0.48, "Realistic": 1.0}[look]
        radius = clamp(self.span * (0.095 + 0.055 * paint), 4, 420)
        edge = 0.10 + 0.24 * paint * self.texture + min(0.85, self.noise * 4)
        # Compress the strongest recipes, including settings saved by older
        # versions. The artist's Strength slider still scales from zero.
        def compress(value, knee, headroom):
            excess = max(0, value - knee)
            return min(value, knee) + headroom * excess / (headroom + excess)

        light = params.amount * (1.13 - .40 * self.brightness)
        shadow = params.amount * (.78 + .42 * self.brightness)
        key = compress(params.main_light_intensity, .42, .19)
        glint = compress(params.highlight_intensity, .46, .24)
        opacity = compress(params.shadow_opacity, .38, .18)
        # Cel shading reads through the shape of the shadow. Soft shading
        # needs a wider range of values to describe the same form.
        key_scale, shine_scale, shade_scale = {
            "Anime": (.74, .62, .78),
            "Illustration": (.91, .84, .94),
            "Realistic": (1.14, .87, 1.16),
        }[look]
        return replace(
            params,
            inflation_radius=radius,
            relief_depth=1.12 - .10 * paint,
            curvature_profile=int(paint > .3),
            edge_smoothing=clamp(radius * (.085 + .047 * paint), .8, 12),
            flat_thresh=edge,
            shading_mode={"Anime": 1, "Illustration": 2, "Realistic": 0}[look],
            softness=.14 + .27 * paint,
            shadow_thresh=clamp(params.shadow_thresh + .11*paint - .045, .25, .64),
            main_light_intensity=key * light * key_scale,
            highlight_intensity=glint * light * shine_scale,
            shadow_opacity=opacity * shadow * shade_scale,
        )

    def tone_settings(self, look):
        weight = {"Anime": 0.65, "Illustration": 0.45, "Realistic": 1}[look]
        weight *= clamp((self.texture - 0.18) / 0.56, 0, 1)
        # Measure slopes over two neighborhoods proportional to the painted area.
        radius = max(1, round(self.span * (0.012 + min(self.noise, 0.12) * 0.08)))
        return radius, weight * 2.8 / max(0.32, self.contrast)


def analyze(pixels, lines, width, height):
    """Measure small and medium color changes inside the silhouette, ignoring hidden RGB."""
    step = max(1, int(sqrt(width * height / 24000)))
    reach = max(2, round(min(width, height) / 64))
    values, deltas = [], []
    samples = changes = ink = 0
    for y in range(step // 2, height, step):
        for x in range(step // 2, width, step):
            i = (y * width + x) * 4
            samples += 1
            if pixels[i + 3] <= 10:
                continue
            b, g, r = pixels[i:i + 3]
            values.append((54 * r + 183 * g + 19 * b) / 65280)
            ink += lines is not None and lines[i + 3] > 43
            nearby = distant = 0
            for offset in (1, reach):
                dx = offset if x + offset < width else -min(x, offset)
                dy = offset if y + offset < height else -min(y, offset)
                delta = 0
                for j in (i + 4 * dx, i + 4 * dy * width):
                    if pixels[j + 3] > 10:
                        delta = max(delta, abs(b - pixels[j]), abs(g - pixels[j+1]),
                                    abs(r - pixels[j+2]))
                if offset == 1:
                    nearby = delta
                else:
                    distant = delta
            deltas.append(nearby)
            changes += nearby >= 2 or distant >= 2

    if not values:
        # A thin stroke can fall between samples. Keep its true area.
        count = sum(pixels[3::4].translate(_VISIBLE))
        if not count:
            raise ValueError("Choose an artwork layer with visible pixels.")
        return Artwork(sqrt(count), 0, 0, 0, 0.5, False, False)

    values.sort()
    deltas.sort()
    n = len(values)
    coverage = n / samples
    return Artwork(
        sqrt(coverage * width * height),
        changes / n,
        deltas[n // 2] / 255,
        values[int(0.95 * n)] - values[int(0.05 * n)],
        sum(values) / n,
        coverage > 0.995,
        0 < ink < n * 0.9,
    )


_VISIBLE = bytes(int(a > 10) for a in range(256))
