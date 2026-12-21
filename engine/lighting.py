"""Lighting shared by CPU workers, with a portable renderer for compiler-free installs."""

import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from math import sqrt
import os

from .fallback import contacts, light_ray, smoothstep, tint_shadow

_WORKERS = min(6, max(1, (os.cpu_count() or 2) - 1))
_BANDS = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix="KShader band")
Byte = ct.POINTER(ct.c_uint8)
Int = ct.c_int
Float = ct.c_float


class Lighting(ct.Structure):
    """Keep field order in sync with native/lighting.h."""

    _fields_ = [
        ("key", Float*4), ("glint", Float*4), ("shadow", Float*4),
        ("direction", Float*3), ("point", Float*3),
        ("span", Float), ("volume", Float), ("threshold", Float),
        ("softness", Float), ("specular", Float), ("wrap", Float),
        ("mode", Int), ("has_depth", Int), ("tint", Float*4),
    ]

    @classmethod
    def from_params(cls, params, direction, w, h, span, depth):
        point = (params.point_x*(w-1), params.point_y*(h-1),
                 params.reach * max(w, h) if params.point else 0)
        # Saturated lights also tint the surrounding fill. Soft Light alone
        # barely changes the hue of light flats. Keep neutral lights unchanged.
        key = params.main_light_color[::-1]
        lo, hi = min(key), max(key)
        chroma = hi-lo
        tint = tuple((c-lo)/max(.001, chroma) for c in key)
        strength = min(.30, max(0, chroma-.16) * params.main_light_intensity)
        return cls(
            (*params.main_light_color[::-1], params.main_light_intensity),
            (*params.highlight_color[::-1], params.highlight_intensity),
            (*params.shadow_color[::-1], params.shadow_opacity),
            direction, point, span, params.normal_strength, params.shadow_thresh,
            params.softness, params.highlight_thresh, params.terminator_wrap,
            params.shading_mode, depth, (*tint, strength),
        )


def configure(lib):
    lib.kshader_environment.argtypes = [Byte, Byte, Int, Int, Float, Int, Int, Byte]
    lib.kshader_environment.restype = None
    lib.kshader_shade_rows.argtypes = [
        ct.POINTER(Float), Byte, Byte, Byte, Int, Int, Int, Int,
        ct.POINTER(Lighting), Byte, Byte, Byte,
    ]
    lib.kshader_shade_rows.restype = None


def bands(w, h, function):
    if w*h < 128*1024 or _WORKERS == 1:
        function(0, h)
        return
    size = max(1, (h+_WORKERS*2-1)//(_WORKERS*2))
    jobs = [_BANDS.submit(function, start, min(h, start+size)) for start in range(0, h, size)]
    for job in jobs:
        job.result()


def environment(cpu, flat, field, w, h, span):
    ambient = bytearray(len(flat))
    if cpu.is_native:
        fp, dp, ap = map(cpu._u8_ptr, (flat, field, ambient))
        bands(w, h, lambda a, b: cpu._lib.kshader_environment(fp, dp, w, h, span, a, b, ap))
        return ambient

    contacts(field, w, h, span)
    ambient[3::4] = field[1::4]
    radius = max(3, min(72, span*.025))
    for i in range(0, len(flat), 4):
        if not field[i+3]:
            continue
        y, x = divmod(i//4, w)
        rgb = list(flat[i:i+3])
        total = 1
        for dx, dy in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)):
            r = int(radius*(.85 if dx and dy else 1.35))
            sx, sy = x+dx*r, y+dy*r
            if 0 <= sx < w and 0 <= sy < h:
                j = 4*(sy*w+sx)
                diff = sum((flat[i+c]-flat[j+c])**2 for c in range(3))
                weight = field[j+3]/255*(.18+.82*min(1, diff/18000))
                total += weight
                for c in range(3):
                    rgb[c] += flat[j+c]*weight
        ambient[i:i+3] = bytes(round(c/total) for c in rgb)
    return ambient


def channel(value):
    return max(0, min(255, round(255*value)))


def shade(cpu, normals, flat, field, ambient, w, h, s):
    passes = tuple(bytearray(len(flat)) for _ in range(3))
    if cpu.is_native:
        inputs = [cpu._u8_ptr(buf) for buf in (flat, field, ambient)]
        outputs = [cpu._u8_ptr(buf) for buf in passes]
        bands(w, h, lambda a, b: cpu._lib.kshader_shade_rows(
            normals, *inputs, w, h, a, b, ct.byref(s), *outputs))
        return passes
    shadow, key, high = passes
    volume = s.volume if s.has_depth else 0
    ray = list(light_ray(s.direction, s.span, volume, not s.mode))
    feather = min(.03, max(.004,s.softness*.12)) if s.mode else s.softness
    for i in range(0, len(flat), 4):
        if not field[i+3]:
            continue
        y, x = divmod(i//4, w)
        j = 3*(i//4)
        nx, ny, nz = normals[j]*s.volume, normals[j+1]*s.volume, max(.05, normals[j+2])
        length = sqrt(nx*nx+ny*ny+nz*nz)
        nx, ny, nz = nx/length, ny/length, nz/length
        lx, ly, lz = s.direction
        energy = 1
        if s.point[2]:
            px, py, reach = s.point
            lx, ly, lz = px-x, y-py, reach*.38
            r2 = lx*lx+ly*ly
            length = sqrt(r2+lz*lz)
            lx, ly, lz = lx/length, ly/length, lz/length
            energy = 1/(1+2.8*r2/reach**2)
            ray = light_ray((lx,ly,lz), s.span, volume, not s.mode)
        cast = 0
        for dx, dy, rise, radius in ray:
            if not (0 <= x+dx < w and 0 <= y+dy < h):
                break
            k = 4*((y+dy)*w+x+dx)
            if not field[k+3]:
                break
            delta = (field[k]-field[i])/255
            if delta > .025:
                cast = max(cast, smoothstep(rise, radius, delta)*field[k+3]/255)
        dot = nx*lx + ny*ly + nz*lz
        diffuse = max(0, min(1, (dot+s.wrap)/(1+s.wrap)))
        shade = 1-smoothstep(s.threshold, feather, diffuse)
        if s.mode == 0:
            shade = .74*shade + .26*(1-diffuse)
            cast *= .78
        elif s.mode == 2:
            shade = .55*shade+.45*(1-smoothstep(s.threshold*.55, feather, diffuse))
        contact = ambient[i+3]/255*min(1.5, volume)
        darkness = max(shade, cast*.92)
        alpha = darkness*s.shadow[3]*(1-.30*smoothstep(.325,.325,-lz))
        alpha += (1-alpha)*s.shadow[3]*.48*contact
        shadow[i:i+3] = bytes(map(channel,s.shadow[:3]))
        alpha *= tint_shadow(flat, shadow, i)
        lum = (19*flat[i]+183*flat[i+1]+54*flat[i+2])/65280
        halfdot = (dot+nz)/sqrt(max(.0001,2+2*lz))
        peak = .85+.13*s.specular+(.021 if s.mode else 0)
        width = .014 if s.mode else .09
        spec = smoothstep(peak+(.015-width)/2, (width+.015)/2, halfdot)
        spec *= smoothstep(.54,.24,diffuse)*(.33+.67*lum)
        edge = 1-nz
        rim = smoothstep(.41,.37,edge)*smoothstep(.485,.435,nx*lx+ny*ly-lz*.34)
        rim *= 1-smoothstep(.15,.30,lz)
        if s.mode:
            spec *= .45+.55*smoothstep(.085,.075,edge)
        else:
            spec *= .58+.42*smoothstep(.0975,.0825,edge)
        direct = max(spec,rim)*(1-cast)
        bounce = .16*darkness*(1-.65*contact)*(.35+.65*edge)
        tint = s.tint[3]*(1-.45*darkness)
        filter_alpha = tint*(1-alpha)
        highlight = (direct+bounce)*s.glint[3]+tint*.72
        for c in range(3):
            if tint:
                shadow[i+c] = channel((shadow[i+c]/255*alpha + s.tint[c]*filter_alpha)
                                      / max(.0001,alpha+filter_alpha))
            shine = s.glint[c]*(.68+.32*flat[i+c]/255)
            reflected = ambient[i+c]/255*(.68+.32*s.key[c])
            contribution = (shine*direct+reflected*bounce)*s.glint[3] + s.tint[c]*tint*.72
            high[i+c] = channel(contribution/max(.0001,highlight))
            key[i+c] = channel(s.key[c])
        lit = (1-shade)*(1 if s.mode else .25+.75*diffuse)
        key[i+3] = channel(lit*(1-cast)*energy*s.key[3])
        high[i+3] = channel(highlight*energy)
        shadow[i+3] = channel((alpha+filter_alpha)*energy)
    return passes
