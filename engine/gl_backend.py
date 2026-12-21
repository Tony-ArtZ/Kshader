"""Optional GL 3.3 environment pass. The surface belongs to the UI thread.
The context, shaders and textures live entirely within a single worker job.
"""

import ctypes as ct
from pathlib import Path
from ..qt_compat import PYQT_VERSION, QtGui

QOffscreenSurface = QtGui.QOffscreenSurface
QOpenGLContext = QtGui.QOpenGLContext
QSurfaceFormat = QtGui.QSurfaceFormat
if PYQT_VERSION == 6:
    from PyQt6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLShader, QOpenGLShaderProgram
    GLVertexShader = QOpenGLShader.ShaderTypeBit.Vertex
    GLFragmentShader = QOpenGLShader.ShaderTypeBit.Fragment
    GLCoreProfile = QSurfaceFormat.OpenGLContextProfile.CoreProfile
else:
    from PyQt5.QtGui import QOpenGLFramebufferObject, QOpenGLShader, QOpenGLShaderProgram
    GLVertexShader = QOpenGLShader.Vertex
    GLFragmentShader = QOpenGLShader.Fragment
    GLCoreProfile = QSurfaceFormat.CoreProfile


class GLBackend:
    def __init__(self):
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(GLCoreProfile)
        self.surface = QOffscreenSurface()
        self.surface.setFormat(fmt)
        self.surface.create()

    def environment(self, flat, field, w, h, span):
        if not self.surface.isValid():
            return None
        context = QOpenGLContext()
        context.setFormat(self.surface.format())
        if not context.create() or context.isOpenGLES() or not context.makeCurrent(self.surface):
            return None
        try:
            return self._draw(context, flat, field, w, h, span)
        except (RuntimeError, OSError, TypeError, ValueError, ct.ArgumentError):
            return None
        finally:
            context.doneCurrent()

    @staticmethod
    def _draw(ctx, flat, field, w, h, span):
        # Qt's generated OpenGL function wrappers are optional in PyQt builds.
        integer, ptr = ct.c_int, ct.c_void_p
        convention = getattr(ct, "WINFUNCTYPE", ct.CFUNCTYPE)

        def gl(name, args, result=None):
            address = ctx.getProcAddress(("gl"+name).encode())
            if not address:
                raise RuntimeError(name)
            return convention(result, *args)(int(address))

        shader_dir = Path(__file__).resolve().parents[1] / "shaders"
        program = QOpenGLShaderProgram()
        for kind, name in ((GLVertexShader, "fullscreen.vert"), (GLFragmentShader, "environment.frag")):
            if not program.addShaderFromSourceCode(kind, (shader_dir/name).read_text()):
                return None
        if not program.link() or not program.bind():
            return None
        fbo = QOpenGLFramebufferObject(w, h)
        if not fbo.isValid() or not fbo.bind():
            return None
        textures = (ct.c_uint*2)()
        vao = ct.c_uint()
        delete_tex = gl("DeleteTextures", [integer, ptr])
        delete_vao = gl("DeleteVertexArrays", [integer, ptr])
        gl("GenTextures", [integer, ptr])(2, textures)
        gl("GenVertexArrays", [integer, ptr])(1, ct.byref(vao))
        try:
            gl("BindVertexArray", [integer])(vao.value)
            for unit, (name, pixels) in enumerate((("depthField", field), ("pigment", flat))):
                gl("ActiveTexture", [integer])(0x84C0+unit)
                gl("BindTexture", [integer]*2)(0x0DE1, textures[unit])
                for key in (0x2801, 0x2800):
                    gl("TexParameteri", [integer]*3)(0x0DE1, key, 0x2600)
                data = (ct.c_uint8*len(pixels)).from_buffer(pixels)
                gl("TexImage2D", [integer]*8+[ptr])(0x0DE1,0,0x8058,w,h,0,0x1908,0x1401,data)
                program.setUniformValue(name, unit)
            program.setUniformValue("radius", float(max(3, min(72, span*.025))))
            gl("Viewport", [integer]*4)(0,0,w,h)
            gl("Disable", [integer])(0x0BD0)  # GL_DITHER
            gl("DrawArrays", [integer]*3)(4,0,3)
            out = bytearray(w*h*4)
            data = (ct.c_uint8*len(out)).from_buffer(out)
            gl("ReadPixels", [integer]*6+[ptr])(0,0,w,h,0x1908,0x1401,data)
            if gl("GetError", [], integer)():
                return None
            return out
        finally:
            delete_tex(2, textures)
            delete_vao(1, ct.byref(vao))
            fbo.release()
            program.release()
