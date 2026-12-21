"""Read and publish on Krita's UI thread. Compute only on detached pixel buffers."""

from dataclasses import dataclass, replace
from hashlib import blake2b
from time import perf_counter
from .direction import DEFAULT_U, DEFAULT_V, light_vector
from . import lighting
from .artwork import analyze
from .cpu_backend import CPUBackend


@dataclass
class RenderParams:
    look: str = "Auto"
    amount: float = 1.0
    normal_strength: float = 1.0
    shadow_strength: float = 1.0
    main_light_strength: float = 1.0
    highlight_strength: float = 1.0
    point: bool = False
    point_x: float = .65
    point_y: float = .30
    reach: float = .48
    light_u: float = DEFAULT_U
    light_v: float = DEFAULT_V
    main_light_color: tuple = (1., 242/255, 220/255)
    main_light_intensity: float = .32
    highlight_color: tuple = (1., 249/255, 230/255)
    highlight_intensity: float = .39
    shadow_color: tuple = (89/255, 88/255, 125/255)
    shadow_opacity: float = .36
    shadow_thresh: float = .44
    highlight_thresh: float = .82
    terminator_wrap: float = .16
    # Derived by artwork.settings, never exposed as artist controls.
    shading_mode: int = 1
    softness: float = .32
    flat_thresh: float = .18
    inflation_radius: float = 69.
    relief_depth: float = 1.5
    curvature_profile: int = 0
    edge_smoothing: float = 7.


@dataclass
class Surface:
    w: int
    h: int
    normals: object
    flat: bytearray
    field: bytearray
    ambient: bytearray
    span: float


@dataclass
class Scene:
    identity: tuple
    artwork: object
    region_count: int
    surface: Surface
    masks: tuple
    proxy: Surface = None
    gpu: bool = False
    depth_inputs: bytes = b""


@dataclass
class Request:
    identity: tuple
    params: RenderParams
    pixels: tuple
    proxy: bool
    scene: Scene


class KShaderPipeline:
    PROXY_MAX_DIM = 768

    def __init__(self):
        self.cpu = CPUBackend()
        self.gl = None
        if self.cpu.is_native:
            # Qt's OpenGL bindings are optional in some Krita distributions.
            try:
                from .gl_backend import GLBackend
                self.gl = GLBackend()
            except (ImportError, AttributeError, OSError, RuntimeError):
                pass
        self.invalidate_all()

    def invalidate_all(self):
        self.scene = None
        self.layers = None

    @staticmethod
    def identity(doc, ink, flat, look):
        return (doc.rootNode().uniqueId(), flat.uniqueId(), ink.uniqueId() if ink else None,
                doc.width(), doc.height(), look)

    def snapshot(self, doc, ink, flat, params, proxy, refresh=False):
        from .krita_bridge import (
            ensure_kshader_hierarchy, read_controls, read_node_bgra, selection_mask,
        )
        identity = self.identity(doc, ink, flat, params.look)
        w, h = doc.width(), doc.height()
        pixels = None
        previous = self.scene if self.scene and self.scene.identity == identity else None
        if refresh or not previous:
            self.invalidate_all()
            colors = read_node_bgra(flat, w, h)
            if not any(colors[3::4].translate(bytes(11) + bytes([1])*245)):
                raise ValueError("Choose a layer with visible pixels.")
            lines = read_node_bgra(ink, w, h)
            self.layers = ensure_kshader_hierarchy(doc, flat)
            controls = read_controls(flat, self.layers, w, h, self.cpu.merge_rank)
            if previous and colors != previous.surface.flat:
                previous = None
            pixels = (colors, lines, controls, selection_mask(doc, w, h))
            proxy = False
        elif not proxy:
            self.layers = ensure_kshader_hierarchy(doc, flat)
        return Request(identity, replace(params), pixels, proxy, previous)

    def _prepare(self, request):
        cpu = self.cpu
        w, h, look = request.identity[-3:]
        flat, ink, controls, selection = request.pixels
        masks = [flat[3::4]]
        if controls and any(controls[3::4]):
            masks.append(controls[3::4].translate(bytes(reversed(range(256)))))
        if selection is not None:
            masks.append(selection)
        # Selection and Protect affect only the output. Reuse the surface if
        # the source colors, ink, layer ranks and depth marks are unchanged.
        inputs = blake2b(ink, digest_size=16)
        if controls:
            for offset in range(3):
                plane = controls[offset::4]
                if any(plane):
                    inputs.update(bytes([offset]))
                    inputs.update(plane)
            del plane
        signature = inputs.digest()
        if request.scene and request.scene.depth_inputs == signature:
            request.pixels = None
            return replace(request.scene, masks=tuple(masks))
        request.scene = None
        artwork = analyze(flat, ink, w, h)
        settings = artwork.settings(request.params)
        if not artwork.ink:
            ink = bytearray(len(flat))
        style = artwork.look(look)
        # Open ink strokes such as a knuckle crease can bend a soft surface
        # without becoming a cut between separate shadow-casting regions.
        ink_threshold = .34 if style == "Realistic" and artwork.ink else 1.
        mask, edges = cpu.extract_edges(ink, flat, w, h, ink_threshold, 3.)
        count, field = cpu.regions(flat, ink, w, h, artwork.span, settings.flat_thresh,
                                   edges, artwork.texture < .5, controls)
        if artwork.full_bleed:
            edges[:w] = edges[-w:] = bytes(w)
            edges[::w] = edges[w-1::w] = bytes(h)
        request.pixels = None
        del controls, ink
        normals = cpu.compute_auto_normals(
            mask, edges, w, h, settings.inflation_radius, settings.relief_depth,
            settings.curvature_profile, .75, settings.edge_smoothing,
        )
        if not artwork.full_bleed:
            weight = {"Anime": .66, "Illustration": .64, "Realistic": .70}[style]
            cpu.blend_surface(normals, mask, w, h, weight)
        radius, gain = artwork.tone_settings(style)
        if gain:
            cpu.add_tones(flat, normals, mask, w, h, radius, gain)
        ambient = None
        if self.gl is not None and w*h >= 524288:
            ambient = self.gl.environment(flat, field, w, h, artwork.span)
        gpu = ambient is not None
        if not gpu:
            ambient = lighting.environment(cpu, flat, field, w, h, artwork.span)
        surface = Surface(w, h, normals, flat, field, ambient, artwork.span)
        return Scene(request.identity, artwork, count, surface, tuple(masks), gpu=gpu,
                     depth_inputs=signature)

    def _reduce(self, surface):
        cpu = self.cpu
        w, h = surface.w, surface.h
        scale = self.PROXY_MAX_DIM / max(w, h)
        if scale >= 1:
            return surface
        pw, ph = max(1, round(w*scale)), max(1, round(h*scale))

        def resize(pixels):
            return cpu.resize_bgra(pixels, w, h, pw, ph)

        mask = surface.field[3::4]
        encoded = resize(cpu.encode_normal_bgra(surface.normals, mask, w, h, False))
        field = resize(surface.field)
        normals = cpu.decode_normal_bgra(encoded, field[3::4], pw, ph, False)
        return Surface(pw, ph, normals, resize(surface.flat), field,
                       resize(surface.ambient), surface.span*scale)

    def compute(self, request):
        """No Krita calls or UI mutations. Return a new cache only with a complete frame."""
        start = perf_counter()
        scene = self._prepare(request) if request.pixels is not None else request.scene
        p = scene.artwork.settings(request.params)
        full = scene.surface
        if request.proxy and scene.proxy is None:
            scene = replace(scene, proxy=self._reduce(full))
        surface = scene.proxy if request.proxy else full
        w, h = surface.w, surface.h
        direction = light_vector(p.light_u, p.light_v)
        config = lighting.Lighting.from_params(p, direction, w, h, surface.span, scene.region_count > 1)
        passes = lighting.shade(self.cpu, surface.normals, surface.flat, surface.field,
                                surface.ambient, w, h, config)
        if surface is not full:
            passes = tuple(self.cpu.resize_bgra(buf,w,h,full.w,full.h) for buf in passes)
        # Scale the finished passes independently, including bounce and tint.
        # Clip afterwards so boosting a pass cannot defeat a partial mask.
        strengths = (p.shadow_strength, p.main_light_strength, p.highlight_strength)
        for buf, strength in zip(passes, strengths):
            if strength != 1:
                table = bytes(min(255, int(a * strength + .5)) for a in range(256))
                buf[3::4] = buf[3::4].translate(table)
        for alpha in scene.masks:
            self.cpu.clip_passes(alpha, *passes)
        return scene, passes, (perf_counter()-start)*1000

    def publish(self, doc, flat, result):
        from .krita_bridge import finish_brush, write_node_bgra

        scene, passes, elapsed = result
        w, h = scene.surface.w, scene.surface.h
        if self.scene is None:
            finish_brush(doc, flat, self.layers)
        for name, buf in zip(("shadow", "main_light", "highlight"), passes):
            write_node_bgra(self.layers[name], buf, w, h)
        self.scene = scene
        doc.refreshProjection()
        backend = "Native" if self.cpu.is_native else "Python"
        return f"{backend}{' + GPU' if scene.gpu else ''} · {elapsed:.0f} ms"
