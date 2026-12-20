"""Pipeline orchestrator: dirty-stage tracking, proxy caching, and GPU/CPU hybrid execution."""

from dataclasses import dataclass
import time
from ..widgets.light_sphere import LightSphereWidget
from .cpu_backend import CPUBackend
from .gl_backend import GLBackend
from .krita_bridge import (
    ensure_kshader_hierarchy,
    read_node_bgra,
    write_node_bgra,
)


@dataclass
class RenderParams:
    # Stage A
    line_thresh: float = 0.17
    flat_thresh: float = 0.18

    # Stage B (Tier 1)
    inflation_radius: float = 69.0
    relief_depth: float = 1.5
    curvature_profile: int = 0  # 0=Spherical Dome, 1=Smooth Bevel, 2=Sharp Chisel
    chisel_gamma: float = 0.75
    edge_smoothing: float = 7.0

    # Stage C (Tier 2)
    use_guides: bool = True
    guide_influence: float = 0.85

    # Stage D (Tier 3)
    normal_strength: float = 1.0
    normal_blur: float = 1.0
    flip_green_dx: bool = False  # False = OpenGL +Y Up, True = DirectX -Y Down

    # Stage E (Relighting - 3 Light Passes)
    light_u: float = 0.64
    light_v: float = -0.62
    main_light_color: tuple = (1.0, 0.933, 0.867)
    main_light_intensity: float = 0.38
    main_light_blend: str = "soft_light"
    highlight_color: tuple = (1.0, 0.745, 0.435)
    highlight_intensity: float = 0.51
    shadow_color: tuple = (0.647, 0.114, 0.176)
    shadow_opacity: float = 0.27
    shading_mode: int = 1  # 0=Smooth, 1=Cel 2-Tone, 2=Cel 3-Tone
    shadow_thresh: float = 0.45
    softness: float = 0.32
    highlight_thresh: float = 0.81
    terminator_wrap: float = 0.15

    # Backend
    force_cpu: bool = False


class KShaderPipeline:
    PROXY_MAX_DIM = 768

    def __init__(self):
        self.gl = GLBackend()
        self.cpu = CPUBackend()

        self._doc_id = None
        self._width = 0
        self._height = 0
        self._proxy_w = 0
        self._proxy_h = 0

        self.last_render_ms = 0.0

        # Dirty flags
        self.dirty_edges = True
        self.dirty_auto = True
        self.dirty_diffuse = True
        self.dirty_normal_adj = True

        # Full-res cached buffers
        self._omega_full = None
        self._edges_full = None
        self._guide_bgra_full = None
        self._auto_normals_full = None
        self._diffused_normals_full = None
        self._final_normals_full = None

        # Proxy cached buffers (768px max side for 60 FPS dragging)
        self._omega_proxy = None
        self._final_normals_proxy = None

    def active_backend_label(self, force_cpu: bool) -> str:
        if not force_cpu and self.gl.is_available:
            return "GPU (OpenGL 3.3 FBO)"
        if self.cpu.is_native:
            return "CPU (C99 Native)"
        return "CPU (Python Fallback)"

    def invalidate_all(self):
        self.dirty_edges = True
        self.dirty_auto = True
        self.dirty_diffuse = True
        self.dirty_normal_adj = True

    def invalidate_from_auto(self):
        self.dirty_auto = True
        self.dirty_diffuse = True
        self.dirty_normal_adj = True

    def invalidate_from_diffuse(self):
        self.dirty_diffuse = True
        self.dirty_normal_adj = True

    def invalidate_from_normal_adjust(self):
        self.dirty_normal_adj = True

    def _compute_proxy_dims(self, w: int, h: int):
        longest = max(w, h)
        if longest <= self.PROXY_MAX_DIM:
            return w, h
        scale = self.PROXY_MAX_DIM / float(longest)
        return max(16, int(round(w * scale))), max(16, int(round(h * scale)))

    def _rebuild_proxy_cache(self):
        if self._omega_full is None or self._final_normals_full is None:
            return
        pw, ph = self._compute_proxy_dims(self._width, self._height)
        self._proxy_w, self._proxy_h = pw, ph
        if pw == self._width and ph == self._height:
            self._omega_proxy = self._omega_full
            self._final_normals_proxy = self._final_normals_full
            return

        norm_bgra = self.cpu.encode_normal_bgra(
            self._final_normals_full, self._omega_full, self._width, self._height, False
        )
        proxy_bgra = self.cpu.resize_bgra(norm_bgra, self._width, self._height, pw, ph)
        omega_p = bytearray(pw * ph)
        for i in range(pw * ph):
            omega_p[i] = 1 if proxy_bgra[i * 4 + 3] > 127 else 0
        self._omega_proxy = omega_p
        self._final_normals_proxy = self.cpu.decode_normal_bgra(
            proxy_bgra, omega_p, pw, ph, False
        )

    def import_edits_from_normal_layer(self, doc, flat_node, params: RenderParams):
        """Decodes manual brush strokes painted on KShader Normal Map into the active normal field."""
        if doc is None or flat_node is None:
            return
        w, h = doc.width(), doc.height()
        layers = ensure_kshader_hierarchy(doc, flat_node)
        if self._omega_full is None or w != self._width or h != self._height:
            flat_bgra = read_node_bgra(flat_node, w, h)
            line_bgra = bytearray(w * h * 4)
            self._width, self._height = w, h
            self._omega_full, self._edges_full = self.cpu.extract_edges(
                line_bgra,
                flat_bgra,
                None,
                w,
                h,
                params.line_thresh,
                params.flat_thresh,
                False,
            )

        norm_bgra = read_node_bgra(layers["normal"], w, h)
        self._diffused_normals_full = self.cpu.decode_normal_bgra(
            norm_bgra, self._omega_full, w, h, params.flip_green_dx
        )
        self.dirty_edges = False
        self.dirty_auto = False
        self.dirty_diffuse = False
        self.dirty_normal_adj = True

    def render(
        self,
        doc,
        line_node,
        flat_node,
        params: RenderParams,
        is_proxy: bool = False,
        write_normal_layer: bool = True,
    ) -> float:
        if doc is None or flat_node is None:
            return 0.0

        t0 = time.perf_counter()
        w, h = doc.width(), doc.height()
        doc_key = doc.fileName() or doc.name() or "untitled"
        if doc_key != self._doc_id or w != self._width or h != self._height:
            self._doc_id = doc_key
            self._width = w
            self._height = h
            self.invalidate_all()

        layers = ensure_kshader_hierarchy(doc, flat_node)
        if params.main_light_blend:
            try:
                layers["main_light"].setBlendingMode(params.main_light_blend)
            except Exception:
                pass
        light_dir = LightSphereWidget.uv_to_light_vector(params.light_u, params.light_v)

        # Fast 768px proxy path during live mouse dragging (60 FPS)
        if (
            is_proxy
            and not self.dirty_normal_adj
            and self._final_normals_proxy is not None
        ):
            pw, ph = self._proxy_w, self._proxy_h
            s_proxy, ml_proxy, h_proxy = self.cpu.relight(
                self._final_normals_proxy,
                self._omega_proxy,
                pw,
                ph,
                light_dir,
                params.main_light_color,
                params.main_light_intensity,
                params.highlight_color,
                params.highlight_intensity,
                params.shadow_color,
                params.shadow_opacity,
                params.shading_mode,
                params.shadow_thresh,
                params.softness,
                params.highlight_thresh,
                params.terminator_wrap,
            )
            s_full = self.cpu.resize_bgra(s_proxy, pw, ph, w, h)
            ml_full = self.cpu.resize_bgra(ml_proxy, pw, ph, w, h)
            h_full = self.cpu.resize_bgra(h_proxy, pw, ph, w, h)
            write_node_bgra(layers["shadow"], s_full, w, h)
            write_node_bgra(layers["main_light"], ml_full, w, h)
            write_node_bgra(layers["highlight"], h_full, w, h)
            doc.refreshProjection()
            self.last_render_ms = (time.perf_counter() - t0) * 1000.0
            return self.last_render_ms

        line_bgra = None
        flat_bgra = None

        if self.dirty_edges or self._omega_full is None:
            line_bgra = read_node_bgra(line_node, w, h)
            flat_bgra = read_node_bgra(flat_node, w, h)
            self._guide_bgra_full = (
                read_node_bgra(layers["guides"], w, h) if params.use_guides else None
            )
            self._omega_full, self._edges_full = self.cpu.extract_edges(
                line_bgra,
                flat_bgra,
                self._guide_bgra_full,
                w,
                h,
                params.line_thresh,
                params.flat_thresh,
                params.use_guides,
            )
            self.dirty_edges = False
            self.dirty_auto = True

        # Pure GPU single-pass execution with direct FBO normal readback
        use_gpu = (
            not params.force_cpu
            and self.gl.is_available
            and self.dirty_auto
            and abs(params.normal_strength - 1.0) < 1e-3
            and params.normal_blur <= 0.1
        )
        if use_gpu:
            if line_bgra is None:
                line_bgra = read_node_bgra(line_node, w, h)
            if flat_bgra is None:
                flat_bgra = read_node_bgra(flat_node, w, h)
            gpu_res = self.gl.run_full_pass(
                line_bgra, flat_bgra, self._guide_bgra_full, w, h, params, light_dir
            )
            if gpu_res is not None:
                s_full, ml_full, h_full, gpu_normals = gpu_res
                write_node_bgra(layers["shadow"], s_full, w, h)
                write_node_bgra(layers["main_light"], ml_full, w, h)
                write_node_bgra(layers["highlight"], h_full, w, h)

                self._auto_normals_full = gpu_normals
                self._diffused_normals_full = gpu_normals
                self._final_normals_full = gpu_normals
                self.dirty_auto = False
                self.dirty_diffuse = False
                self.dirty_normal_adj = False

                if write_normal_layer:
                    norm_bgra = self.cpu.encode_normal_bgra(
                        self._final_normals_full,
                        self._omega_full,
                        w,
                        h,
                        params.flip_green_dx,
                    )
                    write_node_bgra(layers["normal"], norm_bgra, w, h)
                self._rebuild_proxy_cache()
                doc.refreshProjection()
                self.last_render_ms = (time.perf_counter() - t0) * 1000.0
                return self.last_render_ms

        # C99 Native Pipeline (Stages B -> C -> D -> E)
        if self.dirty_auto or self._auto_normals_full is None:
            self._auto_normals_full = self.cpu.compute_auto_normals(
                self._omega_full,
                self._edges_full,
                self._guide_bgra_full,
                w,
                h,
                params.inflation_radius,
                params.relief_depth,
                params.curvature_profile,
                params.chisel_gamma,
                params.edge_smoothing,
                params.use_guides,
            )
            self.dirty_auto = False
            self.dirty_diffuse = True

        if self.dirty_diffuse or self._diffused_normals_full is None:
            if params.use_guides:
                self._guide_bgra_full = read_node_bgra(layers["guides"], w, h)
            lam = max(0.001, 0.2 * (1.0 - params.guide_influence))
            iters = (
                128 if (params.use_guides and self._guide_bgra_full is not None) else 0
            )
            self._diffused_normals_full = self.cpu.diffuse_normals(
                self._auto_normals_full,
                self._omega_full,
                self._guide_bgra_full,
                w,
                h,
                lam,
                iters,
            )
            self.dirty_diffuse = False
            self.dirty_normal_adj = True

        if self.dirty_normal_adj or self._final_normals_full is None:
            self._final_normals_full = self.cpu.adjust_normals(
                self._diffused_normals_full,
                self._omega_full,
                w,
                h,
                params.normal_strength,
                params.normal_blur,
            )
            if write_normal_layer:
                norm_bgra = self.cpu.encode_normal_bgra(
                    self._final_normals_full,
                    self._omega_full,
                    w,
                    h,
                    params.flip_green_dx,
                )
                write_node_bgra(layers["normal"], norm_bgra, w, h)
            self.dirty_normal_adj = False
            self._rebuild_proxy_cache()

        s_full, ml_full, h_full = self.cpu.relight(
            self._final_normals_full,
            self._omega_full,
            w,
            h,
            light_dir,
            params.main_light_color,
            params.main_light_intensity,
            params.highlight_color,
            params.highlight_intensity,
            params.shadow_color,
            params.shadow_opacity,
            params.shading_mode,
            params.shadow_thresh,
            params.softness,
            params.highlight_thresh,
            params.terminator_wrap,
        )
        write_node_bgra(layers["shadow"], s_full, w, h)
        write_node_bgra(layers["main_light"], ml_full, w, h)
        write_node_bgra(layers["highlight"], h_full, w, h)
        doc.refreshProjection()
        self.last_render_ms = (time.perf_counter() - t0) * 1000.0
        return self.last_render_ms
