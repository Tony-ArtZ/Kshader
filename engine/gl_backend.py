"""Offscreen OpenGL 3.3 Core FBO + GLSL shader backend via PyQt5/PyQt6."""

import ctypes
import math
from pathlib import Path
from ..qt_compat import (
    GLCoreProfile,
    GLFragmentShader,
    GLVertexShader,
    QOffscreenSurface,
    QOpenGLContext,
    QOpenGLFramebufferObject,
    QOpenGLFramebufferObjectFormat,
    QOpenGLShaderProgram,
    QSurfaceFormat,
)


class GLBackend:
    """Zero-dependency GPU compute runner using QOffscreenSurface + QOpenGLFramebufferObject."""

    def __init__(self):
        self._available = False
        self._surface = None
        self._context = None
        self._programs = {}
        self._gl = None
        self._quad_vbo = None
        self._quad_vao = None
        self._init_gl()

    @property
    def is_available(self) -> bool:
        return self._available

    def _init_gl(self):
        try:
            fmt = QSurfaceFormat()
            fmt.setVersion(3, 3)
            fmt.setProfile(GLCoreProfile)
            fmt.setDepthBufferSize(0)
            fmt.setStencilBufferSize(0)

            self._surface = QOffscreenSurface()
            self._surface.setFormat(fmt)
            self._surface.create()
            if not self._surface.isValid():
                return

            self._context = QOpenGLContext()
            self._context.setFormat(fmt)
            if not self._context.create():
                self._context = QOpenGLContext()
                if not self._context.create():
                    return

            if not self._context.makeCurrent(self._surface):
                return

            self._gl = self._resolve_gl_functions()
            if self._gl is None:
                self._context.doneCurrent()
                return

            self._compile_all_shaders()
            self._create_fullscreen_quad()
            self._context.doneCurrent()
            self._available = True
        except Exception:
            self._available = False

    def _resolve_gl_functions(self):
        # PyQt6 path
        try:
            from PyQt6.QtOpenGL import (
                QOpenGLVersionFunctionsFactory,
                QOpenGLVersionProfile,
            )

            prof = QOpenGLVersionProfile()
            prof.setVersion(3, 3)
            prof.setProfile(GLCoreProfile)
            gl = QOpenGLVersionFunctionsFactory.get(prof, self._context)
            if gl is not None and hasattr(gl, "initializeOpenGLFunctions"):
                gl.initializeOpenGLFunctions()
            return gl
        except Exception:
            pass

        # PyQt5 path
        try:
            from PyQt5.QtGui import QOpenGLVersionProfile

            prof = QOpenGLVersionProfile()
            prof.setVersion(3, 3)
            prof.setProfile(GLCoreProfile)
            gl = self._context.versionFunctions(prof)
            if gl is not None and hasattr(gl, "initializeOpenGLFunctions"):
                gl.initializeOpenGLFunctions()
            return gl
        except Exception:
            return None

    def _compile_all_shaders(self):
        shader_dir = Path(__file__).resolve().parent.parent / "shaders"
        vert_src = (shader_dir / "fullscreen.vert").read_text(encoding="utf-8")

        for name in (
            "edge_detect",
            "jfa_step",
            "height_normal",
            "poisson_step",
            "relight",
        ):
            frag_src = (shader_dir / f"{name}.frag").read_text(encoding="utf-8")
            prog = QOpenGLShaderProgram()
            if not prog.addShaderFromSourceCode(GLVertexShader, vert_src):
                raise RuntimeError(f"Vertex shader failed: {prog.log()}")
            if not prog.addShaderFromSourceCode(GLFragmentShader, frag_src):
                raise RuntimeError(f"Fragment shader {name} failed: {prog.log()}")
            if not prog.link():
                raise RuntimeError(f"Shader link {name} failed: {prog.log()}")
            self._programs[name] = prog

    def _create_fullscreen_quad(self):
        gl = self._gl
        quad_data = (ctypes.c_float * 8)(
            -1.0,
            -1.0,
            1.0,
            -1.0,
            -1.0,
            1.0,
            1.0,
            1.0,
        )
        self._quad_vao = gl.glGenVertexArrays(1)
        self._quad_vbo = gl.glGenBuffers(1)
        gl.glBindVertexArray(self._quad_vao)
        gl.glBindBuffer(0x8892, self._quad_vbo)  # GL_ARRAY_BUFFER
        gl.glBufferData(
            0x8892, ctypes.sizeof(quad_data), quad_data, 0x88E4
        )  # GL_STATIC_DRAW
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, 0x1406, False, 0, None)  # GL_FLOAT
        gl.glBindVertexArray(0)

    def _make_fbo(
        self, width: int, height: int, internal_format: int
    ) -> QOpenGLFramebufferObject:
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setInternalTextureFormat(internal_format)
        no_att = (
            QOpenGLFramebufferObject.Attachment.NoAttachment
            if hasattr(QOpenGLFramebufferObject, "Attachment")
            else QOpenGLFramebufferObject.NoAttachment
        )
        fmt.setAttachment(no_att)
        return QOpenGLFramebufferObject(width, height, fmt)

    def _upload_bgra_texture(self, bgra: bytearray, width: int, height: int) -> int:
        gl = self._gl
        tex_id = gl.glGenTextures(1)
        gl.glBindTexture(0x0DE1, tex_id)
        gl.glTexParameteri(0x0DE1, 0x2801, 0x2600)  # GL_NEAREST
        gl.glTexParameteri(0x0DE1, 0x2800, 0x2600)
        gl.glTexParameteri(0x0DE1, 0x2802, 0x812F)  # GL_CLAMP_TO_EDGE
        gl.glTexParameteri(0x0DE1, 0x2803, 0x812F)
        raw_ptr = (ctypes.c_uint8 * len(bgra)).from_buffer(bgra)
        gl.glTexImage2D(0x0DE1, 0, 0x8058, width, height, 0, 0x80E1, 0x1401, raw_ptr)
        gl.glBindTexture(0x0DE1, 0)
        return tex_id

    def _draw_quad(self):
        gl = self._gl
        gl.glBindVertexArray(self._quad_vao)
        gl.glDrawArrays(0x0005, 0, 4)  # GL_TRIANGLE_STRIP
        gl.glBindVertexArray(0)

    def _bind_tex_unit(self, unit: int, tex_id: int):
        gl = self._gl
        gl.glActiveTexture(0x84C0 + unit)
        gl.glBindTexture(0x0DE1, tex_id)

    def _read_fbo_normals(self, fbo: QOpenGLFramebufferObject, width: int, height: int):
        """Reads RGBA32F normal FBO directly into a packed RGB float32 ctypes array."""
        gl = self._gl
        fbo.bind()
        rgba_buf = (ctypes.c_float * (width * height * 4))()
        gl.glReadPixels(
            0, 0, width, height, 0x1908, 0x1406, rgba_buf
        )  # GL_RGBA, GL_FLOAT
        fbo.release()

        normals = (ctypes.c_float * (width * height * 3))()
        # Unpack RGBA32F -> RGB float array (ctypes arrays don't support stride slicing)
        n_pixels = width * height
        for i in range(n_pixels):
            normals[i * 3 + 0] = rgba_buf[i * 4 + 0]
            normals[i * 3 + 1] = rgba_buf[i * 4 + 1]
            normals[i * 3 + 2] = rgba_buf[i * 4 + 2]
        return normals

    def run_full_pass(
        self,
        line_bgra: bytearray,
        flat_bgra: bytearray,
        guide_bgra: bytearray,
        width: int,
        height: int,
        params,
        light_dir,
    ):
        """
        Executes Stages A -> B -> C -> E on GPU FBOs.
        Returns (shadow_bgra, high_bgra, gpu_normals_f32) or None on failure.
        """
        if not self._available or not self._context.makeCurrent(self._surface):
            return None

        gl = self._gl
        GL_RGBA32F = 0x8814
        GL_RGBA8 = 0x8058

        tex_line = 0
        tex_flat = 0
        tex_guide = 0
        fbos = []

        try:
            gl.glViewport(0, 0, width, height)
            gl.glDisable(0x0BE2)  # GL_BLEND

            tex_line = self._upload_bgra_texture(line_bgra, width, height)
            tex_flat = self._upload_bgra_texture(flat_bgra, width, height)
            has_guides = guide_bgra is not None and params.use_guides
            if guide_bgra is not None:
                tex_guide = self._upload_bgra_texture(guide_bgra, width, height)
            else:
                tex_guide = self._upload_bgra_texture(bytearray(4), 1, 1)

            fbo_ping = self._make_fbo(width, height, GL_RGBA32F)
            fbo_pong = self._make_fbo(width, height, GL_RGBA32F)
            fbo_auto = self._make_fbo(width, height, GL_RGBA32F)
            fbos.extend([fbo_ping, fbo_pong, fbo_auto])

            # Stage A: Edge & Silhouette Detection
            prog_edge = self._programs["edge_detect"]
            fbo_ping.bind()
            prog_edge.bind()
            self._bind_tex_unit(0, tex_line)
            self._bind_tex_unit(1, tex_flat)
            self._bind_tex_unit(2, tex_guide)
            prog_edge.setUniformValue("uLineTex", 0)
            prog_edge.setUniformValue("uFlatTex", 1)
            prog_edge.setUniformValue("uGuideTex", 2)
            prog_edge.setUniformValue("uResolution", float(width), float(height))
            prog_edge.setUniformValue("uLineThresh", float(params.line_thresh))
            prog_edge.setUniformValue("uFlatThresh", float(params.flat_thresh))
            prog_edge.setUniformValue("uUseGuides", 1 if has_guides else 0)
            self._draw_quad()
            prog_edge.release()
            fbo_ping.release()

            # Stage B1: Jump Flooding Algorithm (JFA)
            prog_jfa = self._programs["jfa_step"]
            max_dim = max(width, height)
            steps = []
            s = 1 << max(0, int(math.ceil(math.log2(max(2, max_dim)))) - 1)
            while s >= 1:
                steps.append(s)
                s //= 2
            steps.append(1)

            src_fbo, dst_fbo = fbo_ping, fbo_pong
            prog_jfa.bind()
            prog_jfa.setUniformValue("uResolution", float(width), float(height))
            for step in steps:
                dst_fbo.bind()
                self._bind_tex_unit(0, src_fbo.texture())
                prog_jfa.setUniformValue("uSeedTex", 0)
                prog_jfa.setUniformValue("uStep", int(step))
                self._draw_quad()
                dst_fbo.release()
                src_fbo, dst_fbo = dst_fbo, src_fbo
            prog_jfa.release()

            # Stage B2: Distance -> Height Profile -> Scharr Normals
            prog_hn = self._programs["height_normal"]
            fbo_auto.bind()
            prog_hn.bind()
            self._bind_tex_unit(0, src_fbo.texture())
            self._bind_tex_unit(1, tex_guide)
            prog_hn.setUniformValue("uSeedTex", 0)
            prog_hn.setUniformValue("uGuideTex", 1)
            prog_hn.setUniformValue("uResolution", float(width), float(height))
            prog_hn.setUniformValue("uRadius", float(params.inflation_radius))
            prog_hn.setUniformValue("uDepth", float(params.relief_depth))
            prog_hn.setUniformValue("uProfile", int(params.curvature_profile))
            prog_hn.setUniformValue("uChiselGamma", float(params.chisel_gamma))
            prog_hn.setUniformValue("uSmoothSigma", float(params.edge_smoothing))
            prog_hn.setUniformValue("uUseGuides", 1 if has_guides else 0)
            self._draw_quad()
            prog_hn.release()
            fbo_auto.release()

            final_normal_fbo = fbo_auto

            # Stage C: Guide-Constrained Screened Poisson Normal Diffusion
            if has_guides and params.guide_influence > 0.001:
                prog_poi = self._programs["poisson_step"]
                lam = max(0.001, 0.2 * (1.0 - params.guide_influence))
                n_src, n_dst = fbo_auto, fbo_ping
                prog_poi.bind()
                prog_poi.setUniformValue("uResolution", float(width), float(height))
                prog_poi.setUniformValue("uLambda", float(lam))
                self._bind_tex_unit(1, fbo_auto.texture())
                self._bind_tex_unit(2, tex_guide)
                prog_poi.setUniformValue("uAutoNormalTex", 1)
                prog_poi.setUniformValue("uGuideTex", 2)

                steps = [32, 16, 8, 4, 2, 1, 1, 1, 1, 1, 1, 1]
                for st in steps:
                    n_dst.bind()
                    self._bind_tex_unit(0, n_src.texture())
                    prog_poi.setUniformValue("uCurrNormalTex", 0)
                    prog_poi.setUniformValue("uStep", int(st))
                    self._draw_quad()
                    n_dst.release()
                    if n_src is fbo_auto:
                        n_src, n_dst = fbo_ping, fbo_pong
                    else:
                        n_src, n_dst = n_dst, n_src
                prog_poi.release()
                final_normal_fbo = n_src

            # Read back solved normal field directly from GPU FBO
            gpu_normals = self._read_fbo_normals(final_normal_fbo, width, height)

            # Stage E: Relighting (MRT: Shadow + Main Light + Highlight)
            fbo_relight = self._make_fbo(width, height, GL_RGBA8)
            fbo_relight.addColorAttachment(width, height, GL_RGBA8)
            fbo_relight.addColorAttachment(width, height, GL_RGBA8)
            fbos.append(fbo_relight)

            fbo_relight.bind()
            bufs = (ctypes.c_uint * 3)(0x8CE0, 0x8CE1, 0x8CE2)
            gl.glDrawBuffers(3, bufs)

            prog_rel = self._programs["relight"]
            prog_rel.bind()
            self._bind_tex_unit(0, final_normal_fbo.texture())
            prog_rel.setUniformValue("uNormalTex", 0)
            prog_rel.setUniformValue(
                "uLightDir",
                float(light_dir[0]),
                float(light_dir[1]),
                float(light_dir[2]),
            )
            prog_rel.setUniformValue(
                "uMainLightColor",
                float(params.main_light_color[0]),
                float(params.main_light_color[1]),
                float(params.main_light_color[2]),
            )
            prog_rel.setUniformValue(
                "uMainLightIntensity", float(params.main_light_intensity)
            )
            prog_rel.setUniformValue(
                "uHighlightColor",
                float(params.highlight_color[0]),
                float(params.highlight_color[1]),
                float(params.highlight_color[2]),
            )
            prog_rel.setUniformValue(
                "uHighlightIntensity", float(params.highlight_intensity)
            )
            prog_rel.setUniformValue(
                "uShadowColor",
                float(params.shadow_color[0]),
                float(params.shadow_color[1]),
                float(params.shadow_color[2]),
            )
            prog_rel.setUniformValue("uShadowOpacity", float(params.shadow_opacity))
            prog_rel.setUniformValue("uShadingMode", int(params.shading_mode))
            prog_rel.setUniformValue("uShadowThresh", float(params.shadow_thresh))
            prog_rel.setUniformValue("uSoftness", float(params.softness))
            prog_rel.setUniformValue("uHighThresh", float(params.highlight_thresh))
            prog_rel.setUniformValue("uWrap", float(params.terminator_wrap))
            self._draw_quad()
            prog_rel.release()

            shadow_bgra = bytearray(width * height * 4)
            main_light_bgra = bytearray(width * height * 4)
            high_bgra = bytearray(width * height * 4)
            gl.glReadBuffer(0x8CE0)
            gl.glReadPixels(
                0,
                0,
                width,
                height,
                0x80E1,
                0x1401,
                (ctypes.c_uint8 * len(shadow_bgra)).from_buffer(shadow_bgra),
            )
            gl.glReadBuffer(0x8CE1)
            gl.glReadPixels(
                0,
                0,
                width,
                height,
                0x80E1,
                0x1401,
                (ctypes.c_uint8 * len(main_light_bgra)).from_buffer(main_light_bgra),
            )
            gl.glReadBuffer(0x8CE2)
            gl.glReadPixels(
                0,
                0,
                width,
                height,
                0x80E1,
                0x1401,
                (ctypes.c_uint8 * len(high_bgra)).from_buffer(high_bgra),
            )
            gl.glReadBuffer(0x8CE0)
            gl.glDrawBuffer(0x8CE0)
            fbo_relight.release()

            return shadow_bgra, main_light_bgra, high_bgra, gpu_normals
        except Exception:
            return None
        finally:
            for f in fbos:
                try:
                    f.release()
                    del f
                except Exception:
                    pass
            for tid in (tex_line, tex_flat, tex_guide):
                if tid:
                    try:
                        gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tid))
                    except Exception:
                        pass
            self._context.doneCurrent()
