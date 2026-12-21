"""KShader dock. Only this thread reads or changes Krita documents."""

from concurrent.futures import ThreadPoolExecutor

from krita import DockWidget, Krita
from .engine.krita_bridge import (
    CORRECTIONS, activate_brush, get_active_document, list_paint_layers,
)
from .engine.pipeline import KShaderPipeline, RenderParams
from .engine import presets
from .engine.presets import LIGHTING_PRESETS, LOOKS
from .qt_compat import AlignCenter, FrameNoFrame, Horizontal, QtCore, QtGui, QtWidgets
from .widgets.color_button import ColorButton
from .widgets.light_sphere import LightSphereWidget
from .widgets.point_light import PointLight


_RENDERER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="KShader render")


class KShaderDocker(DockWidget):
    ASYNC_PIXELS = 262144

    def __init__(self):
        super().__init__()
        self.setWindowTitle("KShader")
        self._pipeline = KShaderPipeline()
        self._params = RenderParams()
        self._layers_map = []
        self._root_id = object()
        self._comparing = None
        self._ready = False
        self._painting = False
        self._editing = None
        self._is_updating_ui = False
        self._sliders = {}
        self._saved = presets.saved_presets()
        self._saved_labels = {}
        self._job = None
        self._pending = None
        self._refresh_requested = False
        self._revision = 0
        self._poll = QtCore.QTimer(self)
        self._poll.timeout.connect(self._finish_job)
        self._settle_timer = QtCore.QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.timeout.connect(self._commit)
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(lambda: self._render(proxy=True))
        self._build_ui()
        self.visibilityChanged.connect(lambda visible: visible or self._restore_output())
        self._connect_krita_notifier()
        self._refresh_layers()

    def _connect_krita_notifier(self):
        try:
            notifier = Krita.instance().notifier()
            notifier.setActive(True)
            notifier.imageCreated.connect(self._refresh_layers)
            notifier.imageClosed.connect(self._refresh_layers)
        except Exception:
            pass

    def canvasChanged(self, canvas):
        self._refresh_layers()

    def _slider(self, layout, name, label, maximum, tip):
        container = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        title = QtWidgets.QLabel(label)
        title.setMinimumWidth(self.fontMetrics().horizontalAdvance("Main light"))
        slider = QtWidgets.QSlider(Horizontal)
        slider.setAccessibleName(label)
        slider.setRange(10 if name == "reach" else 0, maximum)
        value = QtWidgets.QLabel()
        value.setMinimumWidth(self.fontMetrics().horizontalAdvance("100%"))
        row.addWidget(title)
        row.addWidget(slider, 1)
        row.addWidget(value)
        layout.addWidget(container)
        container.setToolTip(tip)

        def changed(raw):
            value.setText(f"{raw}%")
            if not self._is_updating_ui:
                setattr(self._params, name, raw/100)
                self.point_pad.reach = self._params.reach
                self.point_pad.update()
                self._custom()
                self._schedule()

        self._sliders[name] = slider
        slider.valueChanged.connect(changed)
        slider.sliderReleased.connect(self._commit)
        return container

    def _add_preset(self, name, data):
        # Preview the three colors in the menu, including artist presets.
        params = presets.restore(data)
        pixmap = QtGui.QPixmap(36, 14)
        painter = QtGui.QPainter(pixmap)
        for i, key in enumerate(("shadow_color", "main_light_color", "highlight_color")):
            painter.fillRect(i*12, 0, 12, 14, QtGui.QColor.fromRgbF(*getattr(params, key)))
        painter.end()
        self.combo_preset.addItem(QtGui.QIcon(pixmap), name)
        self.combo_preset.setItemData(
            self.combo_preset.count()-1, data.get("description", "Saved preset"),
            QtCore.Qt.ItemDataRole.ToolTipRole)

    def _build_ui(self):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(FrameNoFrame)
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        def heading(title, action, tip, callback):
            row = QtWidgets.QHBoxLayout()
            label = QtWidgets.QLabel(title)
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            row.addWidget(label, 1)
            button = QtWidgets.QToolButton()
            button.setText(action)
            button.setAutoRaise(True)
            button.setToolTip(tip)
            button.clicked.connect(callback)
            row.addWidget(button)
            layout.addLayout(row)

        def selector(grid, row, label):
            combo = QtWidgets.QComboBox()
            combo.setAccessibleName(label)
            combo.setMinimumContentsLength(5)
            combo.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            title = QtWidgets.QLabel(label)
            title.setBuddy(combo)
            grid.addWidget(title, row, 0)
            grid.addWidget(combo, row, 1)
            grid.setColumnStretch(1, 1)
            return combo

        heading("Artwork", "Refresh", "Reload the layer list", self._refresh_layers)
        sources = QtWidgets.QGridLayout()
        self.combo_flat = selector(sources, 0, "Flats")
        self.combo_line = selector(sources, 1, "Ink")
        self.combo_line.currentIndexChanged.connect(self._source_changed)
        self.combo_flat.currentIndexChanged.connect(self._source_changed)
        layout.addLayout(sources)

        heading("Lighting", "Reset", "Restore standard lighting and volume", self._reset_light)
        choices = QtWidgets.QGridLayout()
        self.combo_look = selector(choices, 0, "Look")
        self.combo_look.addItems(list(LOOKS))
        self.combo_look.currentTextChanged.connect(self._look_changed)
        self.combo_preset = selector(choices, 1, "Preset")
        self.combo_preset.setIconSize(QtCore.QSize(36, 14))
        self.combo_preset.addItem("Custom")
        for preset in LIGHTING_PRESETS:
            self._add_preset(preset["name"], preset)
        for name, data in self._saved.items():
            # An older artist preset can share a name with a new built-in.
            label = name
            while self.combo_preset.findText(label) >= 0:
                label += " (saved)"
            self._saved_labels[label] = name
            self._add_preset(label, data)
        save = QtWidgets.QToolButton()
        save.setText("Save")
        save.setToolTip("Save these settings as a new preset")
        save.clicked.connect(self._save_preset)
        choices.addWidget(save, 1, 2)
        choices.addWidget(self.combo_look, 0, 1, 1, 2)
        self.combo_flat.setToolTip("Select a paint layer or a group to use its layer order.")
        self.combo_preset.currentIndexChanged.connect(self._preset_changed)
        for grid in (sources, choices):
            grid.setColumnMinimumWidth(0, self.fontMetrics().horizontalAdvance("Preset") + 8)
        layout.addLayout(choices)
        self.hint = QtWidgets.QLabel(LOOKS["Auto"])
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        self.light_type = QtWidgets.QComboBox()
        self.light_type.addItems(["Directional", "Point"])
        self.light_type.setAccessibleName("Light type")
        self.light_type.currentIndexChanged.connect(self._type_changed)
        choices.addWidget(QtWidgets.QLabel("Light"), 2, 0)
        choices.addWidget(self.light_type, 2, 1, 1, 2)
        sphere_row = QtWidgets.QHBoxLayout()
        sphere_row.setSpacing(10)
        self.sphere = LightSphereWidget()
        self.sphere.setToolTip(
            "Drag toward the light source. Use the outer ring for rim light. "
            "Arrow keys fine-tune the direction. Right-click to reset.")
        self.sphere.lightChanged.connect(self._sphere_drag)
        self.sphere.lightCommitted.connect(lambda u, v: self._commit())
        sphere_row.addWidget(self.sphere)
        self.point_pad = PointLight()
        self.point_pad.moved.connect(self._point_drag)
        self.point_pad.committed.connect(self._commit)
        sphere_row.addWidget(self.point_pad)
        side = QtWidgets.QVBoxLayout()
        self.direction = QtWidgets.QLabel()
        self.direction.setAlignment(AlignCenter)
        side.addWidget(self.direction)
        self.colors = {}
        for key, label in (("main_light_color", "Light"), ("highlight_color", "Glint"),
                           ("shadow_color", "Shade")):
            button = ColorButton(LIGHTING_PRESETS[0][key], label)
            button.colorChanged.connect(lambda color, k=key: self._color_changed(k))
            button.colorCommitted.connect(lambda color: self._commit())
            self.colors[key] = button
            side.addWidget(button)
        sphere_row.addLayout(side, 1)
        layout.addLayout(sphere_row)
        self.reach_row = self._slider(layout, "reach", "Reach", 150, "Size of the light pool")
        self._slider(layout, "amount", "Strength", 150, "Fade all lighting together")
        self._slider(layout, "normal_strength", "Volume", 300, "Roundness and shadow length")

        self.layer_toggle = QtWidgets.QToolButton()
        self.layer_toggle.setText("Layer strength")
        self.layer_toggle.setAutoRaise(True)
        self.layer_toggle.setCheckable(True)
        self.layer_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.layer_toggle)
        self.layer_controls = QtWidgets.QWidget()
        levels = QtWidgets.QVBoxLayout(self.layer_controls)
        levels.setContentsMargins(0, 0, 0, 0)
        for key, label in (("shadow", "Shadow"), ("main_light", "Main light"),
                           ("highlight", "Highlight")):
            self._slider(levels, key + "_strength", label, 150,
                         f"Adjust only the {label} layer. 100% keeps the preset strength.")
        layout.addWidget(self.layer_controls)
        self.layer_toggle.toggled.connect(self._show_layer_controls)
        self._show_layer_controls(False)

        actions = QtWidgets.QHBoxLayout()
        self.btn_generate = QtWidgets.QPushButton("Shade artwork")
        self.btn_generate.setMinimumHeight(32)
        self.btn_generate.setStyleSheet(
            "QPushButton:enabled {background: #3462bd; color: white; font-weight: bold;"
            " border-radius: 4px;} QPushButton:hover:enabled {background: #4272cf;}"
        )
        self.btn_generate.clicked.connect(self._generate)
        actions.addWidget(self.btn_generate, 1)
        self.compare = QtWidgets.QPushButton("Original")
        self.compare.setMinimumHeight(32)
        self.compare.setToolTip("Hold to see the artwork without KShader")
        self.compare.pressed.connect(self._show_original)
        self.compare.released.connect(self._restore_output)
        actions.addWidget(self.compare)
        layout.addLayout(actions)

        self.tools = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.tools)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        for name, tip in zip(CORRECTIONS, (
            "Bring this shape forward", "Push this shape behind others",
            "Leave painted pixels unshaded",
        )):
            brush = QtWidgets.QPushButton(name)
            brush.setToolTip(tip + ". Paint with any color, then apply.")
            brush.clicked.connect(lambda _, key=name: self._brush(key))
            row.addWidget(brush)
        heading("Refine", "Touch-ups", "Paint finishing details on a separate layer",
                lambda: self._brush("Touch-ups"))
        layout.addWidget(self.tools)
        self.lbl_backend = QtWidgets.QLabel()
        self.lbl_backend.setWordWrap(True)
        layout.addWidget(self.lbl_backend)
        layout.addStretch()
        scroll.setWidget(body)
        self.setWidget(scroll)

    def _show_layer_controls(self, expanded):
        arrows = QtCore.Qt.ArrowType
        self.layer_toggle.setArrowType(arrows.DownArrow if expanded else arrows.RightArrow)
        self.layer_controls.setVisible(expanded)

    def _show_original(self):
        doc = get_active_document()
        if not self._ready or not doc or doc.rootNode().uniqueId() != self._root_id:
            return
        node = self._pipeline.layers["group"]
        if node.visible():
            self._comparing = doc, node
            node.setVisible(False)
            doc.refreshProjection()

    def _restore_output(self):
        if self._comparing:
            doc, node = self._comparing
            self._comparing = None
            try:
                node.setVisible(True)
                doc.refreshProjection()
            except RuntimeError:
                # Krita can close the document before delivering mouse release.
                pass

    def _selected_nodes(self):
        def node(index):
            return self._layers_map[index][1] if 0 <= index < len(self._layers_map) else None
        return node(self.combo_line.currentIndex() - 1), node(self.combo_flat.currentIndex())

    def _refresh_layers(self):
        doc = get_active_document()
        root = doc.rootNode().uniqueId() if doc else None
        new_document = root != self._root_id
        stored = presets.read_document(doc) if new_document else {}
        old_line, old_flat = self._selected_nodes() if root == self._root_id else (None, None)
        self._root_id = root
        self._is_updating_ui = True
        try:
            self._layers_map = list_paint_layers(doc)
            self.combo_line.clear()
            self.combo_flat.clear()
            self.combo_line.addItem("None (optional)")
            active = doc.activeNode() if doc else None
            flat, line, named, previous = 0, 0, None, None
            for i, (label, node) in enumerate(self._layers_map):
                self.combo_line.addItem(label)
                self.combo_flat.addItem(label)
                name = label.strip().lower()
                if node == active:
                    flat = i
                if any(word in name for word in ("flat", "base", "fill")):
                    named = i
                if old_line is None and (name in ("line", "ink", "lines") or any(
                    word in name for word in ("line art", "lineart", "outline", "inks")
                )):
                    line = i + 1
                if node == old_flat:
                    previous = i
                if node == old_line:
                    line = i + 1
            if previous is not None:
                flat = previous
                if old_line is None:
                    line = 0
            elif named is not None and (flat == line-1 or active is None):
                flat = named
            if stored:
                indexes = {str(n.uniqueId()): i for i, (_, n) in enumerate(self._layers_map)}
                flat = indexes.get(str(stored.get("flat")), flat)
                line = indexes.get(str(stored.get("ink")), -1) + 1
            if self._layers_map:
                self.combo_flat.setCurrentIndex(flat)
                self.combo_line.setCurrentIndex(0 if line == flat+1 else line)
        finally:
            self._is_updating_ui = False
        if new_document:
            self._params = presets.restore(stored)
            name = stored.get("preset", LIGHTING_PRESETS[0]["name"])
            if stored and "pad_version" not in stored and isinstance(name, str):
                name = next((label for label, key in self._saved_labels.items() if key == name),
                            "Custom")
            self._sync(name if isinstance(name, str) else "Custom")
        self._source_changed()

    def _source_changed(self):
        if self._is_updating_ui:
            return
        self._stop_timers()
        self._revision += 1
        self._pending = None
        if self._editing:
            doc, marks = self._editing
            self._editing = None
            try:
                marks.setVisible(False)
                doc.refreshProjection()
            except RuntimeError:
                pass
        self._painting = self._ready = False
        self._restore_output()
        self.compare.setEnabled(False)
        self.tools.setEnabled(False)
        self._refresh_requested = False
        self._pipeline.invalidate_all()
        self.point_pad.set_surface(None)
        ink, flat = self._selected_nodes()
        self.btn_generate.setEnabled(flat is not None and flat != ink)
        self.btn_generate.setText("Shade artwork")
        self.hint.setText(LOOKS[self._params.look])
        self.lbl_backend.setText(
            "Choose your artwork." if flat is None else
            "Choose a separate ink layer." if flat == ink else
            "Select a group to use layer order."
        )

    def _sync(self, name):
        self._is_updating_ui = True
        p = self._params
        try:
            self.combo_look.setCurrentText(p.look)
            self.combo_preset.setCurrentIndex(max(0, self.combo_preset.findText(name)))
            index = self.combo_preset.currentIndex()
            if 1 <= index <= len(LIGHTING_PRESETS):
                self.combo_preset.setToolTip(LIGHTING_PRESETS[index-1]["description"])
            else:
                self.combo_preset.setToolTip("Save the current lighting to use it again.")
            self.light_type.setCurrentIndex(int(p.point))
            for key, button in self.colors.items():
                button.setColor(QtGui.QColor.fromRgbF(*getattr(p, key)), emit_signal=False)
            for key, slider in self._sliders.items():
                slider.setValue(round(getattr(p, key)*100))
            self.sphere.setLightUV(p.light_u, p.light_v, emit_signal=False)
            self.point_pad.x_pos, self.point_pad.y_pos = p.point_x, p.point_y
            self.point_pad.reach = p.reach
            self.hint.setText(LOOKS[p.look])
            self._update_light()
        finally:
            self._is_updating_ui = False

    def _custom(self):
        self.combo_preset.setCurrentIndex(0)
        self.combo_preset.setToolTip("Save the current lighting to use it again.")

    def _look_changed(self, look):
        if not self._is_updating_ui:
            self._params.look = look
            self.hint.setText(LOOKS[look])
            if self.combo_preset.currentIndex() > len(LIGHTING_PRESETS):
                self._custom()
            self._commit()

    def _preset_changed(self, index):
        if index <= 0 or self._is_updating_ui:
            return
        name = self.combo_preset.currentText()
        if index > len(LIGHTING_PRESETS):
            self._params = presets.restore(self._saved[self._saved_labels[name]])
        else:
            self._params = presets.restore(
                LIGHTING_PRESETS[index-1], RenderParams(look=self._params.look))
        self._sync(name)
        self._commit()

    def _save_preset(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "Save lighting", "Preset name")
        name = name.strip()
        if not ok or not name:
            return
        if self.combo_preset.findText(name) >= 0:
            self.lbl_backend.setText("That name is in use. Choose another name.")
            return
        self._saved[name] = presets.settings(self._params)
        if not presets.store_presets(self._saved):
            self.lbl_backend.setText("Could not save the preset.")
            del self._saved[name]
            return
        self._saved_labels[name] = name
        self._add_preset(name, self._saved[name])
        self.combo_preset.setCurrentIndex(self.combo_preset.count()-1)

    def _reset_light(self):
        self._params = RenderParams(look=self._params.look)
        self._sync(LIGHTING_PRESETS[0]["name"])
        self._commit()

    def _type_changed(self, index):
        if not self._is_updating_ui:
            self._params.point = bool(index)
            self._custom()
            self._update_light()
            self._commit()

    def _update_light(self):
        point = self._params.point
        self.point_pad.setVisible(point)
        self.reach_row.setVisible(point)
        self.sphere.setVisible(not point)
        self.sphere.setColors(*(button.color() for button in self.colors.values()))
        self.point_pad.color = self.colors["main_light_color"].color()
        self.point_pad.update()
        self.direction.setText("Drag dot" if point else self.sphere.direction_name())

    def _color_changed(self, key):
        setattr(self._params, key, self.colors[key].rgb_tuple())
        self._custom()
        self._update_light()
        self._schedule()

    def _sphere_drag(self, u, v, dragging):
        self._params.light_u, self._params.light_v = u, v
        self.direction.setText(self.sphere.direction_name())
        self._custom()
        if dragging:
            self._preview()

    def _point_drag(self, x, y):
        self._params.point_x, self._params.point_y = x, y
        self._custom()
        self._preview()

    def _preview(self):
        if self._ready and not self._painting and self._pipeline.cpu.is_native:
            if not self._preview_timer.isActive():
                self._preview_timer.start(55)

    def _brush(self, name):
        doc = get_active_document()
        _, flat = self._selected_nodes()
        if not self._ready or not doc or not flat or self._job:
            return
        self._stop_timers()
        layer = activate_brush(doc, flat, name)
        self._painting = name in CORRECTIONS
        self._editing = (doc, layer) if self._painting else None
        self.btn_generate.setText("Apply marks" if self._painting else "Update shading")
        self.lbl_backend.setText(
            f"{name} · Paint with any color. Erase to undo." if self._painting else
            "Paint here to keep your edits when shading changes."
        )

    def _stop_timers(self):
        self._preview_timer.stop()
        self._settle_timer.stop()

    def _can_relight(self):
        rendering = self._job is not None and self._job[2] == self._revision
        return (self._ready or rendering) and not self._painting

    def _schedule(self):
        if self._can_relight():
            self._settle_timer.start(200)

    def _commit(self):
        self._stop_timers()
        if self._can_relight():
            self._render()

    def _generate(self):
        self._stop_timers()
        self._revision += 1
        self._refresh_requested = True
        self._render()

    def _render(self, proxy=False):
        if self._job:
            # Coalesce drags. A pending full frame always wins over a proxy.
            self._pending = proxy and self._pending is not False
            return
        doc = get_active_document()
        if not doc or doc.rootNode().uniqueId() != self._root_id:
            self._refresh_layers()
            return
        ink, flat = self._selected_nodes()
        if not flat or ink == flat:
            return
        try:
            request = self._pipeline.snapshot(
                doc, ink, flat, self._params, proxy, self._refresh_requested)
            self._refresh_requested = False
            if doc.width()*doc.height() >= self.ASYNC_PIXELS or not self._pipeline.cpu.is_native:
                future = _RENDERER.submit(self._pipeline.compute, request)
                self._job = (future, request, self._revision)
                self._poll.start(16)
                self.tools.setEnabled(False)
                if not proxy:
                    self.lbl_backend.setText("Shading…")
                return
            self._display(doc, flat, request, self._pipeline.compute(request))
        except Exception as exc:
            self._failed(exc)

    def _finish_job(self):
        future, request, revision = self._job
        if not future.done():
            return
        self._poll.stop()
        self._job = None
        pending, self._pending = self._pending, None
        try:
            doc = get_active_document()
            if revision == self._revision and doc and doc.rootNode().uniqueId() == self._root_id:
                ink, flat = self._selected_nodes()
                if request.identity == self._pipeline.identity(doc, ink, flat, self._params.look):
                    self._display(doc, flat, request, future.result(), pending is None)
                elif pending is None:
                    self._source_changed()
            if pending is not None:
                self._render(pending)
        except Exception as exc:
            self._failed(exc)

    def _display(self, doc, flat, request, result, persist=True):
        new_surface = self._pipeline.scene is None
        info = self._pipeline.publish(doc, flat, result)
        self._editing = None
        self._ready = True
        self._painting = False
        self.tools.setEnabled(True)
        self.compare.setEnabled(True)
        self.btn_generate.setText("Update shading")
        scene = self._pipeline.scene
        if new_surface:
            self.point_pad.set_surface(scene.surface)
        look = scene.artwork.look(request.params.look)
        self.hint.setText(("Auto chose " + look + ". " if request.params.look == "Auto" else "")
                          + LOOKS[look])
        self.lbl_backend.setToolTip(info)
        self.lbl_backend.setText("Hold Original to compare.")
        if persist and not request.proxy:
            ink, _ = self._selected_nodes()
            presets.write_document(doc, request.params, flat, ink, self.combo_preset.currentText())

    def _failed(self, exc):
        self._source_changed()
        self.lbl_backend.setText(str(exc) or "Insufficient memory for this document.")
