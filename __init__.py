"""KShader — Interactive 2.5D/3D Shading Assist Docker Plugin for Krita 5.3+ and 6.0+."""

from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita
from .docker import KShaderDocker


def _dock_right_position():
    # Krita 5 (PyQt5): DockWidgetFactoryBase.DockRight (plain int attribute)
    # Krita 6 (PyQt6): DockWidgetFactoryBase.DockPosition.DockRight (nested enum)
    if hasattr(DockWidgetFactoryBase, "DockPosition"):
        return DockWidgetFactoryBase.DockPosition.DockRight
    return DockWidgetFactoryBase.DockRight


class KShaderDockFactory(DockWidgetFactory):
    def __init__(self):
        super().__init__(
            "kshader_docker",
            _dock_right_position(),
            KShaderDocker,
        )

    def createDockWidget(self):
        return KShaderDocker()


Krita.instance().addDockWidgetFactory(KShaderDockFactory())
