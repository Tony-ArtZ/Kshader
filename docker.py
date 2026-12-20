"""Main KShaderDocker UI, layer selectors, 3-tier mode tabs, and live/debounced update loop."""

from krita import DockWidget, Krita
from .engine.krita_bridge import (
    activate_guide_brush,
    bake_and_clean_guides,
    ensure_kshader_hierarchy,
    export_normal_png,
    get_active_document,
    list_paint_layers,
)
from .engine.pipeline import KShaderPipeline, RenderParams
from .qt_compat import (
    AlignCenter,
    FrameNoFrame,
    Horizontal,
    QtCore,
    QtGui,
    QtWidgets,
)
from .widgets.color_button import ColorButton
from .widgets.light_sphere import LightSphereWidget


GUIDE_PRESETS = [
    ("Ridge", "#FFE066", "Boost outward ridge height"),
    ("Crease", "#5C2D91", "Sharp fold / normal discontinuity"),
    ("Flatten", "#4DD0E1", "Pin flat front-facing plane (0,0,1)"),
    ("Tilt Up", "#FF6B6B", "45° upward-tilted surface normal"),
    ("Tilt Down", "#4ECDC4", "45° downward-tilted surface normal"),
    ("Tilt Left", "#A06CD5", "45° left-tilted surface normal"),
    ("Tilt Right", "#FF9F1C", "45° right-tilted surface normal"),
]

LIGHTING_PRESETS = [
    {
        "name": "Standard",
        "description": "Warm everyday key light with crisp 2-tone cel shading",
        "light_u": 0.64,
        "light_v": -0.62,
        "main_light_color": "#FFEEDD",
        "main_light_intensity": 0.38,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFBE6F",
        "highlight_intensity": 0.51,
        "shadow_color": "#A51D2D",
        "shadow_opacity": 0.27,
        "shading_mode": 1,  # Cel (2-Tone)
        "shadow_thresh": 0.45,
        "softness": 0.32,
        "highlight_thresh": 0.81,
        "terminator_wrap": 0.15,
    },
    {
        "name": "Evening",
        "description": "Golden sunset hour with warm amber light and deep plum shadows",
        "light_u": -0.65,
        "light_v": -0.25,
        "main_light_color": "#FF9C42",
        "main_light_intensity": 0.75,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFE299",
        "highlight_intensity": 0.85,
        "shadow_color": "#3D1B2D",
        "shadow_opacity": 0.80,
        "shading_mode": 1,
        "shadow_thresh": 0.46,
        "softness": 0.10,
        "highlight_thresh": 0.78,
        "terminator_wrap": 0.18,
    },
    {
        "name": "Night",
        "description": "Moonlit night scene with cool lavender wash and midnight navy shadows",
        "light_u": -0.35,
        "light_v": -0.60,
        "main_light_color": "#99A8E8",
        "main_light_intensity": 0.65,
        "main_light_blend": "soft_light",
        "highlight_color": "#E2E8FF",
        "highlight_intensity": 0.60,
        "shadow_color": "#14172E",
        "shadow_opacity": 0.85,
        "shading_mode": 1,
        "shadow_thresh": 0.52,
        "softness": 0.12,
        "highlight_thresh": 0.86,
        "terminator_wrap": 0.10,
    },
    {
        "name": "Morning",
        "description": "Fresh early dawn sunlight with gentle peach tones and sky-blue shadows",
        "light_u": -0.55,
        "light_v": -0.35,
        "main_light_color": "#FFDFC4",
        "main_light_intensity": 0.55,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFFEEB",
        "highlight_intensity": 0.80,
        "shadow_color": "#2C3966",
        "shadow_opacity": 0.68,
        "shading_mode": 1,
        "shadow_thresh": 0.48,
        "softness": 0.10,
        "highlight_thresh": 0.82,
        "terminator_wrap": 0.16,
    },
    {
        "name": "Simple light",
        "description": "High-key direct sun from above with bright ivory wash and crisp highlights",
        "light_u": -0.40,
        "light_v": -0.65,
        "main_light_color": "#FFF8EC",
        "main_light_intensity": 0.55,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFFFFF",
        "highlight_intensity": 0.90,
        "shadow_color": "#36332D",
        "shadow_opacity": 0.72,
        "shading_mode": 1,
        "shadow_thresh": 0.48,
        "softness": 0.08,
        "highlight_thresh": 0.80,
        "terminator_wrap": 0.14,
    },
    {
        "name": "Faint backlight",
        "description": "Subject in shade with subtle cyan rim light along the edge",
        "light_u": 0.80,
        "light_v": -0.60,
        "main_light_color": "#B89C8D",
        "main_light_intensity": 0.35,
        "main_light_blend": "soft_light",
        "highlight_color": "#7CE4F8",
        "highlight_intensity": 0.90,
        "shadow_color": "#2B2022",
        "shadow_opacity": 0.75,
        "shading_mode": 1,
        "shadow_thresh": 0.60,
        "softness": 0.10,
        "highlight_thresh": 0.78,
        "terminator_wrap": 0.08,
    },
    {
        "name": "Backlight",
        "description": "Brilliant golden sun rim from behind with warm bounce fill in the front",
        "light_u": 0.75,
        "light_v": -0.70,
        "main_light_color": "#C78852",
        "main_light_intensity": 0.55,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFF3D6",
        "highlight_intensity": 1.00,
        "shadow_color": "#331916",
        "shadow_opacity": 0.82,
        "shading_mode": 1,
        "shadow_thresh": 0.62,
        "softness": 0.08,
        "highlight_thresh": 0.72,
        "terminator_wrap": 0.06,
    },
    {
        "name": "Stage light",
        "description": "Theatrical stage concert spotlights with aqua wash and dark navy shadows",
        "light_u": 0.15,
        "light_v": -0.85,
        "main_light_color": "#36E5E8",
        "main_light_intensity": 0.75,
        "main_light_blend": "soft_light",
        "highlight_color": "#C7FFFF",
        "highlight_intensity": 0.95,
        "shadow_color": "#0E2336",
        "shadow_opacity": 0.85,
        "shading_mode": 1,
        "shadow_thresh": 0.48,
        "softness": 0.09,
        "highlight_thresh": 0.75,
        "terminator_wrap": 0.15,
    },
    {
        "name": "Color light",
        "description": "Intense neon cyan frontal light shining across the subject",
        "light_u": -0.60,
        "light_v": -0.30,
        "main_light_color": "#00F0FF",
        "main_light_intensity": 0.85,
        "main_light_blend": "soft_light",
        "highlight_color": "#FFFFFF",
        "highlight_intensity": 1.00,
        "shadow_color": "#0C2B36",
        "shadow_opacity": 0.78,
        "shading_mode": 1,
        "shadow_thresh": 0.45,
        "softness": 0.08,
        "highlight_thresh": 0.75,
        "terminator_wrap": 0.18,
    },
    {
        "name": "High Contrast",
        "description": "Dramatic stormy magenta fill with electric cyan rim highlight and obsidian shadows",
        "light_u": 0.45,
        "light_v": -0.80,
        "main_light_color": "#A638C6",
        "main_light_intensity": 0.65,
        "main_light_blend": "soft_light",
        "highlight_color": "#4DF2FF",
        "highlight_intensity": 1.00,
        "shadow_color": "#180829",
        "shadow_opacity": 0.88,
        "shading_mode": 1,
        "shadow_thresh": 0.55,
        "softness": 0.06,
        "highlight_thresh": 0.76,
        "terminator_wrap": 0.10,
    },
]


class KShaderDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("KShader")
        self._pipeline = KShaderPipeline()
        self._params = RenderParams()
        self._layers_map = []
        self._is_updating_ui = False
        self._is_rendering = False

        # Debounce timer for settled preview (renders after interaction settles)
        self._settle_timer = QtCore.QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(280)
        self._settle_timer.timeout.connect(self._on_settled_preview)

        self._build_ui()
        # Apply Standard preset (index 1) as the default without triggering a render
        self._is_updating_ui = True
        try:
            self.combo_preset.setCurrentIndex(1)
        finally:
            self._is_updating_ui = False
        self._on_preset_changed(1)
        self._connect_krita_notifier()
        self._refresh_layers()

    def _connect_krita_notifier(self):
        try:
            notifier = Krita.instance().notifier()
            notifier.setActive(True)
            notifier.imageCreated.connect(lambda _doc=None: self._refresh_layers())
            notifier.imageClosed.connect(lambda _url=None: self._refresh_layers())
        except Exception:
            pass

    def canvasChanged(self, canvas):
        self._refresh_layers()

    def _mark_custom_preset(self):
        if (
            not self._is_updating_ui
            and hasattr(self, "combo_preset")
            and self.combo_preset.currentIndex() != 0
        ):
            self._is_updating_ui = True
            try:
                self.combo_preset.setCurrentIndex(0)
            finally:
                self._is_updating_ui = False

    def _make_slider_row(
        self,
        parent_layout,
        label_text,
        min_val,
        max_val,
        init_val,
        scale=1.0,
        suffix="",
        on_change=None,
        live_proxy=False,
    ):
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        lbl = QtWidgets.QLabel(label_text)
        lbl.setMinimumWidth(112)
        slider = QtWidgets.QSlider(Horizontal)
        slider.setRange(int(round(min_val * scale)), int(round(max_val * scale)))
        slider.setValue(int(round(init_val * scale)))
        val_lbl = QtWidgets.QLabel()
        val_lbl.setMinimumWidth(46)
        val_lbl.setAlignment(AlignCenter)

        def fmt(raw_v):
            v = raw_v / scale
            if scale >= 100:
                return f"{v:.2f}{suffix}"
            if scale >= 10:
                return f"{v:.1f}{suffix}"
            return f"{int(round(v))}{suffix}"

        val_lbl.setText(fmt(slider.value()))

        def handle_move(raw_v):
            val_lbl.setText(fmt(raw_v))
            if self._is_updating_ui:
                return
            self._mark_custom_preset()
            if on_change is not None:
                on_change(raw_v / scale)
            if live_proxy:
                self._schedule_settled_preview()

        def handle_release():
            if not self._is_updating_ui and live_proxy:
                self._commit_settled_immediately()

        slider.valueChanged.connect(handle_move)
        slider.sliderReleased.connect(handle_release)

        row.addWidget(lbl)
        row.addWidget(slider, 1)
        row.addWidget(val_lbl)
        parent_layout.addLayout(row)
        return lbl, slider, val_lbl

    def _build_ui(self):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(FrameNoFrame)

        root_widget = QtWidgets.QWidget()
        main_layout = QtWidgets.QVBoxLayout(root_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # 1. Source Layer Selectors
        src_group = QtWidgets.QGroupBox("Source Layers")
        src_grid = QtWidgets.QGridLayout(src_group)
        src_grid.setSpacing(6)

        self.combo_line = QtWidgets.QComboBox()
        self.combo_flat = QtWidgets.QComboBox()
        self.btn_refresh = QtWidgets.QPushButton("↻")
        self.btn_refresh.setFixedWidth(28)
        self.btn_refresh.setToolTip("Refresh document layers")
        self.btn_refresh.clicked.connect(self._refresh_layers)

        self.combo_line.currentIndexChanged.connect(self._on_source_layer_changed)
        self.combo_flat.currentIndexChanged.connect(self._on_source_layer_changed)

        src_grid.addWidget(QtWidgets.QLabel("Line Art:"), 0, 0)
        src_grid.addWidget(self.combo_line, 0, 1)
        src_grid.addWidget(self.btn_refresh, 0, 2)
        src_grid.addWidget(QtWidgets.QLabel("Flat Colors:"), 1, 0)
        src_grid.addWidget(self.combo_flat, 1, 1, 1, 2)
        main_layout.addWidget(src_group)

        # 2. 3-Tier Workflow Mode Tabs
        self.tabs = QtWidgets.QTabWidget()
        self._build_tab_auto()
        self._build_tab_guides()
        self._build_tab_normal_map()
        main_layout.addWidget(self.tabs)

        # 3. Interactive Light Sphere & Colors
        light_group = QtWidgets.QGroupBox("Light Sphere & Palette")
        light_vbox = QtWidgets.QVBoxLayout(light_group)
        light_vbox.setSpacing(6)

        # Preset selector row
        preset_row = QtWidgets.QHBoxLayout()
        preset_row.addWidget(QtWidgets.QLabel("Preset:"))
        self.combo_preset = QtWidgets.QComboBox()
        self.combo_preset.addItem("— Custom —")
        for p in LIGHTING_PRESETS:
            self.combo_preset.addItem(p["name"])
        self.combo_preset.setToolTip("Select a lighting preset to quickly set all colors and parameters")
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)
        preset_row.addWidget(self.combo_preset, 1)
        light_vbox.addLayout(preset_row)

        sphere_row = QtWidgets.QHBoxLayout()
        self.sphere = LightSphereWidget()
        self.sphere.lightChanged.connect(self._on_sphere_drag)
        self.sphere.lightCommitted.connect(self._on_sphere_commit)

        sphere_side = QtWidgets.QVBoxLayout()
        self.lbl_angles = QtWidgets.QLabel(self.sphere.azimuth_elevation_text())
        self.lbl_angles.setAlignment(AlignCenter)
        self.lbl_angles.setStyleSheet("font-size: 11px; color: #BBBBBB;")

        self.btn_reset_light = QtWidgets.QPushButton("Reset Light")
        self.btn_reset_light.clicked.connect(self._on_reset_light_clicked)

        self.btn_main_light_color = ColorButton("#FFEEDD", "Main Light")
        self.btn_main_light_color.colorChanged.connect(self._on_main_light_color_changed)
        self.btn_main_light_color.colorCommitted.connect(lambda _c: self._commit_settled_immediately())

        self.btn_highlight_color = ColorButton("#FFBE6F", "Highlight")
        self.btn_highlight_color.colorChanged.connect(self._on_highlight_color_changed)
        self.btn_highlight_color.colorCommitted.connect(lambda _c: self._commit_settled_immediately())

        self.btn_shadow_color = ColorButton("#A51D2D", "Shadow")
        self.btn_shadow_color.colorChanged.connect(self._on_shadow_color_changed)
        self.btn_shadow_color.colorCommitted.connect(lambda _c: self._commit_settled_immediately())

        sphere_side.addWidget(self.lbl_angles)
        sphere_side.addWidget(self.btn_main_light_color)
        sphere_side.addWidget(self.btn_highlight_color)
        sphere_side.addWidget(self.btn_shadow_color)
        sphere_side.addWidget(self.btn_reset_light)
        sphere_side.addStretch(1)

        sphere_row.addWidget(self.sphere)
        sphere_row.addLayout(sphere_side, 1)
        light_vbox.addLayout(sphere_row)

        self._ml_intensity_lbl, self._ml_intensity_slider, self._ml_intensity_val = \
            self._make_slider_row(
                light_vbox,
                "Main Light",
                0.0,
                1.5,
                self._params.main_light_intensity,
                scale=100.0,
                suffix="",
                on_change=lambda v: (
                    setattr(self._params, "main_light_intensity", v),
                    self._mark_custom_preset(),
                ),
                live_proxy=True,
            )
        self._hl_intensity_lbl, self._hl_intensity_slider, self._hl_intensity_val = \
            self._make_slider_row(
                light_vbox,
                "Highlight",
                0.0,
                1.5,
                self._params.highlight_intensity,
                scale=100.0,
                suffix="",
                on_change=lambda v: (
                    setattr(self._params, "highlight_intensity", v),
                    self._mark_custom_preset(),
                ),
                live_proxy=True,
            )
        self._sh_opacity_lbl, self._sh_opacity_slider, self._sh_opacity_val = \
            self._make_slider_row(
                light_vbox,
                "Shadow Opacity",
                0.0,
                1.0,
                self._params.shadow_opacity,
                scale=100.0,
                suffix="",
                on_change=lambda v: (
                    setattr(self._params, "shadow_opacity", v),
                    self._mark_custom_preset(),
                ),
                live_proxy=True,
            )
        main_layout.addWidget(light_group)

        # 4. Shading Style Controls
        style_group = QtWidgets.QGroupBox("Shading Style")
        style_vbox = QtWidgets.QVBoxLayout(style_group)
        style_vbox.setSpacing(6)

        mode_row = QtWidgets.QHBoxLayout()
        self.btn_group_style = QtWidgets.QButtonGroup(self)
        for idx, title in enumerate(("Smooth", "Cel (2-Tone)", "Cel (3-Tone)")):
            btn = QtWidgets.QPushButton(title)
            btn.setCheckable(True)
            if idx == self._params.shading_mode:
                btn.setChecked(True)
            self.btn_group_style.addButton(btn, idx)
            mode_row.addWidget(btn)
        self.btn_group_style.idClicked.connect(self._on_shading_style_changed)
        style_vbox.addLayout(mode_row)

        _, self._sh_thresh_slider, _ = self._make_slider_row(
            style_vbox,
            "Shadow Threshold",
            0.0,
            1.0,
            self._params.shadow_thresh,
            scale=100.0,
            on_change=lambda v: setattr(self._params, "shadow_thresh", v),
            live_proxy=True,
        )
        _, self._softness_slider, _ = self._make_slider_row(
            style_vbox,
            "Softness / Feather",
            0.01,
            0.50,
            self._params.softness,
            scale=100.0,
            on_change=lambda v: setattr(self._params, "softness", v),
            live_proxy=True,
        )
        _, self._hl_thresh_slider, _ = self._make_slider_row(
            style_vbox,
            "Highlight Thresh",
            0.0,
            1.0,
            self._params.highlight_thresh,
            scale=100.0,
            on_change=lambda v: setattr(self._params, "highlight_thresh", v),
            live_proxy=True,
        )
        _, self._wrap_slider, _ = self._make_slider_row(
            style_vbox,
            "Terminator Wrap",
            0.0,
            0.50,
            self._params.terminator_wrap,
            scale=100.0,
            on_change=lambda v: setattr(self._params, "terminator_wrap", v),
            live_proxy=True,
        )
        main_layout.addWidget(style_group)

        # 5. Backend Status & Action Footer
        footer_box = QtWidgets.QVBoxLayout()
        footer_box.setSpacing(6)

        backend_row = QtWidgets.QHBoxLayout()
        self.lbl_backend = QtWidgets.QLabel(
            f"Engine: {self._pipeline.active_backend_label(False)}"
        )
        self.lbl_backend.setStyleSheet("font-size: 11px; color: #9AA0A6;")
        self.chk_force_cpu = QtWidgets.QCheckBox("Force CPU")
        self.chk_force_cpu.toggled.connect(self._on_force_cpu_toggled)
        backend_row.addWidget(self.lbl_backend, 1)
        backend_row.addWidget(self.chk_force_cpu)
        footer_box.addLayout(backend_row)

        self.btn_generate = QtWidgets.QPushButton("Generate / Update Shading")
        self.btn_generate.setMinimumHeight(32)
        self.btn_generate.setStyleSheet(
            "QPushButton { background-color: #2E6BE6; color: white; font-weight: bold; border-radius: 4px; }"
            "QPushButton:hover { background-color: #3C7AF5; }"
        )
        self.btn_generate.clicked.connect(self._on_generate_clicked)

        self.btn_bake = QtWidgets.QPushButton("Bake & Clean Guides")
        self.btn_bake.clicked.connect(self._on_bake_clicked)

        footer_box.addWidget(self.btn_generate)
        footer_box.addWidget(self.btn_bake)
        main_layout.addLayout(footer_box)
        main_layout.addStretch(1)

        scroll.setWidget(root_widget)
        self.setWidget(scroll)

    def _build_tab_auto(self):
        tab = QtWidgets.QWidget()
        vbox = QtWidgets.QVBoxLayout(tab)
        vbox.setSpacing(6)

        prof_row = QtWidgets.QHBoxLayout()
        prof_row.addWidget(QtWidgets.QLabel("Curvature Profile:"))
        self.combo_profile = QtWidgets.QComboBox()
        self.combo_profile.addItems(["Spherical Dome", "Smooth Bevel", "Sharp Chisel"])
        self.combo_profile.currentIndexChanged.connect(self._on_profile_changed)
        prof_row.addWidget(self.combo_profile, 1)
        vbox.addLayout(prof_row)

        self._gamma_lbl, self._gamma_slider, self._gamma_val = self._make_slider_row(
            vbox,
            "Chisel Gamma",
            0.40,
            2.00,
            self._params.chisel_gamma,
            scale=100.0,
            on_change=lambda v: (
                setattr(self._params, "chisel_gamma", v),
                self._pipeline.invalidate_from_auto(),
            ),
        )
        self._set_gamma_controls_enabled(False)

        self._make_slider_row(
            vbox,
            "Inflation Radius",
            5,
            300,
            self._params.inflation_radius,
            scale=1.0,
            suffix="px",
            on_change=lambda v: (
                setattr(self._params, "inflation_radius", v),
                self._pipeline.invalidate_from_auto(),
            ),
        )
        self._make_slider_row(
            vbox,
            "Relief Depth",
            0.1,
            5.0,
            self._params.relief_depth,
            scale=10.0,
            on_change=lambda v: (
                setattr(self._params, "relief_depth", v),
                self._pipeline.invalidate_from_auto(),
            ),
        )
        self._make_slider_row(
            vbox,
            "Edge Smoothing",
            0.0,
            10.0,
            self._params.edge_smoothing,
            scale=10.0,
            suffix="px",
            on_change=lambda v: (
                setattr(self._params, "edge_smoothing", v),
                self._pipeline.invalidate_from_auto(),
            ),
        )
        self._make_slider_row(
            vbox,
            "Line Threshold",
            0.05,
            0.90,
            self._params.line_thresh,
            scale=100.0,
            on_change=lambda v: (
                setattr(self._params, "line_thresh", v),
                self._pipeline.invalidate_all(),
            ),
        )
        self._make_slider_row(
            vbox,
            "Flat Edge Sens.",
            0.01,
            0.50,
            self._params.flat_thresh,
            scale=100.0,
            on_change=lambda v: (
                setattr(self._params, "flat_thresh", v),
                self._pipeline.invalidate_all(),
            ),
        )
        self.tabs.addTab(tab, "Auto")

    def _set_gamma_controls_enabled(self, enabled: bool):
        self._gamma_lbl.setEnabled(enabled)
        self._gamma_slider.setEnabled(enabled)
        self._gamma_val.setEnabled(enabled)

    def _build_tab_guides(self):
        tab = QtWidgets.QWidget()
        vbox = QtWidgets.QVBoxLayout(tab)
        vbox.setSpacing(6)

        hint = QtWidgets.QLabel(
            "Select a stroke preset to paint directional/ridge/crease hints on KShader Guides:"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 11px; color: #BBBBBB;")
        vbox.addWidget(hint)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        for i, (label, hex_col, tip) in enumerate(GUIDE_PRESETS):
            btn = QtWidgets.QPushButton(label)
            btn.setToolTip(tip)
            qc = QtGui.QColor(hex_col)
            lum = 0.299 * qc.redF() + 0.587 * qc.greenF() + 0.114 * qc.blueF()
            fg = "#111111" if lum > 0.55 else "#FFFFFF"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: {fg}; border-radius: 3px; padding: 4px; font-weight: 600; font-size: 11px; }}"
            )
            btn.clicked.connect(
                lambda _chk=False, c=hex_col: self._on_guide_preset_clicked(c)
            )
            grid.addWidget(btn, i // 2, i % 2)
        vbox.addLayout(grid)

        self._make_slider_row(
            vbox,
            "Guide Influence",
            0.0,
            1.0,
            self._params.guide_influence,
            scale=100.0,
            suffix="%",
            on_change=lambda v: (
                setattr(self._params, "guide_influence", v),
                self._pipeline.invalidate_from_diffuse(),
            ),
        )

        self.btn_recompute_guides = QtWidgets.QPushButton(
            "Recompute Normals from Guides"
        )
        self.btn_recompute_guides.clicked.connect(self._on_recompute_guides)
        vbox.addWidget(self.btn_recompute_guides)
        self.tabs.addTab(tab, "Guide Strokes")

    def _build_tab_normal_map(self):
        tab = QtWidgets.QWidget()
        vbox = QtWidgets.QVBoxLayout(tab)
        vbox.setSpacing(6)

        row_top = QtWidgets.QHBoxLayout()
        self.chk_show_normal = QtWidgets.QCheckBox("Show Normal Layer")
        self.chk_show_normal.toggled.connect(self._on_toggle_normal_layer)
        self.chk_flip_y = QtWidgets.QCheckBox("DirectX (-Y)")
        self.chk_flip_y.setToolTip(
            "Toggle Green channel between OpenGL (+Y Up) and DirectX (-Y Down)"
        )
        self.chk_flip_y.toggled.connect(self._on_flip_y_toggled)
        row_top.addWidget(self.chk_show_normal)
        row_top.addWidget(self.chk_flip_y)
        vbox.addLayout(row_top)

        self._make_slider_row(
            vbox,
            "Normal Strength",
            0.0,
            3.0,
            self._params.normal_strength,
            scale=100.0,
            on_change=lambda v: (
                setattr(self._params, "normal_strength", v),
                self._pipeline.invalidate_from_normal_adjust(),
            ),
        )
        self._make_slider_row(
            vbox,
            "Normal Blur",
            0.0,
            10.0,
            self._params.normal_blur,
            scale=10.0,
            suffix="px",
            on_change=lambda v: (
                setattr(self._params, "normal_blur", v),
                self._pipeline.invalidate_from_normal_adjust(),
            ),
        )

        self.btn_import_normal = QtWidgets.QPushButton("Import Edits from Normal Layer")
        self.btn_import_normal.clicked.connect(self._on_import_normal_edits)
        vbox.addWidget(self.btn_import_normal)

        self.btn_export_normal = QtWidgets.QPushButton("Export Normal PNG...")
        self.btn_export_normal.clicked.connect(self._on_export_normal_png)
        vbox.addWidget(self.btn_export_normal)
        self.tabs.addTab(tab, "Normal Map")

    def _selected_nodes(self):
        line_idx = self.combo_line.currentIndex()
        flat_idx = self.combo_flat.currentIndex()
        line_node = (
            self._layers_map[line_idx][1]
            if 0 <= line_idx < len(self._layers_map)
            else None
        )
        flat_node = (
            self._layers_map[flat_idx][1]
            if 0 <= flat_idx < len(self._layers_map)
            else None
        )
        return line_node, flat_node

    def _refresh_layers(self):
        doc = get_active_document()
        self._is_updating_ui = True
        try:
            prev_line = self.combo_line.currentText().strip()
            prev_flat = self.combo_flat.currentText().strip()

            self._layers_map = list_paint_layers(doc)
            self.combo_line.clear()
            self.combo_flat.clear()

            line_guess = 0
            flat_guess = 0
            active_node = doc.activeNode() if doc else None

            for idx, (label, node) in enumerate(self._layers_map):
                self.combo_line.addItem(label)
                self.combo_flat.addItem(label)
                low = label.strip().lower()
                if (
                    any(k in low for k in ("line", "ink", "outline"))
                    or node.blendingMode() == "multiply"
                ):
                    line_guess = idx
                if any(k in low for k in ("flat", "color", "base", "fill")):
                    flat_guess = idx
                if active_node is not None and node == active_node:
                    flat_guess = idx

            if prev_line:
                for i, (lbl, _) in enumerate(self._layers_map):
                    if lbl.strip() == prev_line:
                        line_guess = i
                        break
            if prev_flat:
                for i, (lbl, _) in enumerate(self._layers_map):
                    if lbl.strip() == prev_flat:
                        flat_guess = i
                        break

            if self._layers_map:
                self.combo_line.setCurrentIndex(line_guess)
                self.combo_flat.setCurrentIndex(flat_guess)
        finally:
            self._is_updating_ui = False

    def _update_backend_status(self, elapsed_ms: float = None):
        base = self._pipeline.active_backend_label(self._params.force_cpu)
        if elapsed_ms is not None and elapsed_ms > 0.0:
            self.lbl_backend.setText(f"Engine: {base} ({elapsed_ms:.1f} ms)")
        else:
            self.lbl_backend.setText(f"Engine: {base}")

    def _on_source_layer_changed(self):
        if not self._is_updating_ui:
            self._pipeline.invalidate_all()

    def _on_profile_changed(self, idx: int):
        self._params.curvature_profile = idx
        self._set_gamma_controls_enabled(idx == 2)
        self._pipeline.invalidate_from_auto()

    def _schedule_settled_preview(self):
        """Debounces canvas updates so dragging sliders, sphere, or color dialog doesn't freeze the screen."""
        self._settle_timer.start(280)

    def _commit_settled_immediately(self):
        """Immediately commits preview to canvas without waiting for debounce (e.g. on mouse release / dialog accept)."""
        self._settle_timer.stop()
        self._on_settled_preview()

    def _on_settled_preview(self):
        if self._is_rendering:
            self._settle_timer.start(60)
            return
        self._is_rendering = True
        try:
            self._on_full_res_commit(write_normal=False)
        finally:
            self._is_rendering = False

    def _on_reset_light_clicked(self):
        self.sphere.resetLight()
        self._is_updating_ui = True
        try:
            self.btn_main_light_color.setColor(QtGui.QColor("#FFEEDD"), emit_signal=False)
            self.btn_highlight_color.setColor(QtGui.QColor("#FFBE6F"), emit_signal=False)
            self.btn_shadow_color.setColor(QtGui.QColor("#A51D2D"), emit_signal=False)
            self._ml_intensity_slider.setValue(38)
            self._hl_intensity_slider.setValue(51)
            self._sh_opacity_slider.setValue(27)
        finally:
            self._is_updating_ui = False
        self._params.main_light_color = (1.0, 0.933, 0.867)
        self._params.main_light_intensity = 0.38
        self._params.highlight_color = (1.0, 0.745, 0.435)
        self._params.highlight_intensity = 0.51
        self._params.shadow_color = (0.647, 0.114, 0.176)
        self._params.shadow_opacity = 0.27
        self._update_sphere_colors()
        self._commit_settled_immediately()

    def _update_sphere_colors(self):
        self.sphere.setColors(
            self.btn_main_light_color.color(),
            self.btn_highlight_color.color(),
            self.btn_shadow_color.color(),
        )

    def _on_sphere_drag(self, u: float, v: float, is_dragging: bool):
        self._params.light_u = u
        self._params.light_v = v
        self.lbl_angles.setText(self.sphere.azimuth_elevation_text())
        self._mark_custom_preset()
        self._schedule_settled_preview()

    def _on_sphere_commit(self, u: float, v: float):
        self._params.light_u = u
        self._params.light_v = v
        self._mark_custom_preset()
        self._commit_settled_immediately()

    @staticmethod
    def _compute_dark_shadow_color(light_qc: QtGui.QColor) -> QtGui.QColor:
        h, s, v, _ = light_qc.getHsvF()
        if s < 0.08:
            return QtGui.QColor("#2B234A")
        shadow_h = (h + 0.5) % 1.0
        shadow_s = max(0.40, min(0.75, s * 1.25))
        shadow_v = 0.20
        res = QtGui.QColor()
        res.setHsvF(shadow_h, shadow_s, shadow_v)
        return res

    def _on_main_light_color_changed(self, color: QtGui.QColor):
        self._params.main_light_color = (color.redF(), color.greenF(), color.blueF())
        self._update_sphere_colors()
        self._mark_custom_preset()
        self._schedule_settled_preview()

    def _on_highlight_color_changed(self, color: QtGui.QColor):
        self._params.highlight_color = (color.redF(), color.greenF(), color.blueF())
        self._update_sphere_colors()
        self._mark_custom_preset()
        self._schedule_settled_preview()

    def _on_shadow_color_changed(self, color: QtGui.QColor):
        self._params.shadow_color = (color.redF(), color.greenF(), color.blueF())
        self._update_sphere_colors()
        self._mark_custom_preset()
        self._schedule_settled_preview()

    def _on_preset_changed(self, combo_index: int):
        if self._is_updating_ui:
            return
        if combo_index == 0:
            # "— Custom —" selected; don't apply anything
            return
        preset = LIGHTING_PRESETS[combo_index - 1]  # offset by 1 for Custom item
        self._is_updating_ui = True
        try:
            ml_qc = QtGui.QColor(preset["main_light_color"])
            hl_qc = QtGui.QColor(preset["highlight_color"])
            sh_qc = QtGui.QColor(preset["shadow_color"])

            self.btn_main_light_color.setColor(ml_qc, emit_signal=False)
            self.btn_highlight_color.setColor(hl_qc, emit_signal=False)
            self.btn_shadow_color.setColor(sh_qc, emit_signal=False)

            self._params.main_light_color = (ml_qc.redF(), ml_qc.greenF(), ml_qc.blueF())
            self._params.main_light_intensity = preset["main_light_intensity"]
            self._params.main_light_blend = preset["main_light_blend"]
            self._params.highlight_color = (hl_qc.redF(), hl_qc.greenF(), hl_qc.blueF())
            self._params.highlight_intensity = preset["highlight_intensity"]
            self._params.shadow_color = (sh_qc.redF(), sh_qc.greenF(), sh_qc.blueF())
            self._params.shadow_opacity = preset["shadow_opacity"]
            self._params.shading_mode = preset["shading_mode"]
            self._params.shadow_thresh = preset["shadow_thresh"]
            self._params.softness = preset["softness"]
            self._params.highlight_thresh = preset["highlight_thresh"]
            self._params.terminator_wrap = preset["terminator_wrap"]

            # Update light sphere position
            self.sphere.setLightUV(preset["light_u"], preset["light_v"], emit_signal=False)
            self._params.light_u = preset["light_u"]
            self._params.light_v = preset["light_v"]
            self.lbl_angles.setText(self.sphere.azimuth_elevation_text())

            # Update intensity & shading sliders
            self._ml_intensity_slider.setValue(int(round(preset["main_light_intensity"] * 100)))
            self._hl_intensity_slider.setValue(int(round(preset["highlight_intensity"] * 100)))
            self._sh_opacity_slider.setValue(int(round(preset["shadow_opacity"] * 100)))
            self._sh_thresh_slider.setValue(int(round(preset["shadow_thresh"] * 100)))
            self._softness_slider.setValue(int(round(preset["softness"] * 100)))
            self._hl_thresh_slider.setValue(int(round(preset["highlight_thresh"] * 100)))
            self._wrap_slider.setValue(int(round(preset["terminator_wrap"] * 100)))

            # Update shading mode buttons
            for btn_id, btn in enumerate(self.btn_group_style.buttons()):
                btn.setChecked(btn_id == preset["shading_mode"])
        finally:
            self._is_updating_ui = False

        self._update_sphere_colors()
        self._commit_settled_immediately()

    def _on_shading_style_changed(self, idx: int):
        self._params.shading_mode = idx
        self._mark_custom_preset()
        self._commit_settled_immediately()

    def _on_force_cpu_toggled(self, checked: bool):
        self._params.force_cpu = checked
        self._update_backend_status()

    def _on_guide_preset_clicked(self, hex_color: str):
        doc = get_active_document()
        _, flat_node = self._selected_nodes()
        activate_guide_brush(doc, flat_node, hex_color)

    def _on_recompute_guides(self):
        self._pipeline.invalidate_all()
        self._on_full_res_commit(write_normal=True)

    def _on_toggle_normal_layer(self, visible: bool):
        doc = get_active_document()
        if doc is None:
            return
        _, flat_node = self._selected_nodes()
        layers = ensure_kshader_hierarchy(doc, flat_node)
        layers["normal"].setVisible(visible)
        if visible:
            doc.setActiveNode(layers["normal"])
        doc.refreshProjection()

    def _on_flip_y_toggled(self, checked: bool):
        self._params.flip_green_dx = checked
        self._pipeline.invalidate_from_normal_adjust()
        self._on_full_res_commit(write_normal=True)

    def _on_import_normal_edits(self):
        doc = get_active_document()
        line_node, flat_node = self._selected_nodes()
        if doc is None or flat_node is None:
            return
        self._pipeline.import_edits_from_normal_layer(doc, flat_node, self._params)
        ms = self._pipeline.render(
            doc,
            line_node,
            flat_node,
            self._params,
            is_proxy=False,
            write_normal_layer=False,
        )
        self._update_backend_status(ms)

    def _on_export_normal_png(self):
        doc = get_active_document()
        if doc is None:
            return
        _, flat_node = self._selected_nodes()
        layers = ensure_kshader_hierarchy(doc, flat_node)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Export Normal Map PNG",
            f"{doc.name()}_normal.png",
            "PNG Images (*.png)",
        )
        if path:
            export_normal_png(doc, layers["normal"], path)

    def _on_full_res_commit(self, write_normal: bool = False):
        doc = get_active_document()
        line_node, flat_node = self._selected_nodes()
        if doc is None or flat_node is None:
            return
        ms = self._pipeline.render(
            doc,
            line_node,
            flat_node,
            self._params,
            is_proxy=False,
            write_normal_layer=write_normal,
        )
        self._update_backend_status(ms)

    def _on_generate_clicked(self):
        self._pipeline.invalidate_all()
        doc = get_active_document()
        line_node, flat_node = self._selected_nodes()
        if doc is None or flat_node is None:
            return
        ms = self._pipeline.render(
            doc,
            line_node,
            flat_node,
            self._params,
            is_proxy=False,
            write_normal_layer=True,
        )
        self._update_backend_status(ms)
        # Explicitly hide normal map layer after generating
        layers = ensure_kshader_hierarchy(doc, flat_node)
        layers["normal"].setVisible(False)
        self.chk_show_normal.setChecked(False)
        doc.refreshProjection()

    def _on_bake_clicked(self):
        bake_and_clean_guides(get_active_document())
