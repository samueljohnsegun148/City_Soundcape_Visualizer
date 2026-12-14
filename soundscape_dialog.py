# Main dialog for City Sound Visualizer.


import json
from urllib.request import urlopen, Request
from urllib.parse import quote
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSlider, QComboBox, QGroupBox, QGridLayout,
    QProgressBar, QMessageBox, QDoubleSpinBox, QSpinBox,
    QRadioButton, QButtonGroup, QWidget, QApplication,
)

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QColor, QPainter, QCursor
from qgis.core import QgsMessageLog, Qgis, QgsPointXY, QgsWkbTypes
from qgis.gui import QgsMapTool, QgsRubberBand
from .sound_classification import SOUND_SOURCE_COLORS, POI_TEMPORAL
from .osm_fetcher import (
    build_combined_query, build_chunked_queries,
    build_combined_query_bbox, build_chunked_queries_bbox,
    fetch_one_query, parse_osm_elements
)
from .renderer import (
    create_soundscape_layers, update_temporal_styling, remove_soundscape_layers
)


HOUR_LABELS = [
    "12 AM", "1 AM", "2 AM", "3 AM", "4 AM", "5 AM",
    "6 AM", "7 AM", "8 AM", "9 AM", "10 AM", "11 AM",
    "12 PM", "1 PM", "2 PM", "3 PM", "4 PM", "5 PM",
    "6 PM", "7 PM", "8 PM", "9 PM", "10 PM", "11 PM",
]


class FetchWorker(QThread):
    chunk_done = pyqtSignal(str, int, int, int)
    all_done = pyqtSignal(list)
    error = pyqtSignal(str)
    log = pyqtSignal(str)

    def __init__(self, lat, lon, radius):
        super().__init__()
        self.lat = lat
        self.lon = lon
        self.radius = radius
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            # Fast path: everything in a single request.
            self.chunk_done.emit("all tags (single request)", 0, 1, 0)
            try:
                data = fetch_one_query(
                    build_combined_query(self.lat, self.lon, self.radius),
                    is_cancelled=lambda: self._cancel)
                features = parse_osm_elements(data)
                self.chunk_done.emit("all tags", 1, 1, len(features))
                self.all_done.emit(features)
                return
            except Exception as e:
                if self._cancel:
                    self.log.emit("Fetch cancelled.")
                    return
                QgsMessageLog.logMessage(
                    f"Single request failed: {e}", "City Sound Visualizer", Qgis.Warning)
                self.log.emit(f"Single request failed ({e}); retrying in chunks...")

            # Fallback: one request per tag key (e.g. very large radius).
            queries = build_chunked_queries(self.lat, self.lon, self.radius)
            total_queries = len(queries)
            all_features = []
            seen_ids = set()
            failed_tags = []
            for i, (tag, query) in enumerate(queries):
                if self._cancel:
                    self.log.emit("Fetch cancelled.")
                    return
                try:
                    data = fetch_one_query(query, is_cancelled=lambda: self._cancel)
                    features = parse_osm_elements(data, seen_ids)
                    all_features.extend(features)
                    self.log.emit(f"[{i+1}/{total_queries}] {tag}: +{len(features)} features")
                except Exception as e:
                    failed_tags.append(tag)
                    self.log.emit(f"[{i+1}/{total_queries}] {tag}: FAILED ({e})")
                self.chunk_done.emit(tag, i + 1, total_queries, len(all_features))
            if failed_tags and not all_features:
                self.error.emit(
                    f"All queries failed. Tags: {', '.join(failed_tags)}\n"
                    f"Check your internet connection."
                )
            else:
                self.all_done.emit(all_features)
        except Exception as e:
            self.error.emit(str(e))


class BboxFetchWorker(QThread):
    """Same as FetchWorker but takes a raw bounding box instead of center+radius."""
    chunk_done = pyqtSignal(str, int, int, int)
    all_done = pyqtSignal(list)
    error = pyqtSignal(str)
    log = pyqtSignal(str)

    def __init__(self, south, west, north, east):
        super().__init__()
        self.south = south
        self.west = west
        self.north = north
        self.east = east
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.chunk_done.emit("all tags (single request)", 0, 1, 0)
            try:
                data = fetch_one_query(
                    build_combined_query_bbox(
                        self.south, self.west, self.north, self.east),
                    is_cancelled=lambda: self._cancel)
                features = parse_osm_elements(data)
                self.chunk_done.emit("all tags", 1, 1, len(features))
                self.all_done.emit(features)
                return
            except Exception as e:
                if self._cancel:
                    self.log.emit("Fetch cancelled.")
                    return
                QgsMessageLog.logMessage(
                    f"Single request failed: {e}", "City Sound Visualizer", Qgis.Warning)
                self.log.emit(f"Single request failed ({e}); retrying in chunks...")

            queries = build_chunked_queries_bbox(
                self.south, self.west, self.north, self.east)
            total_queries = len(queries)
            all_features = []
            seen_ids = set()
            failed_tags = []
            for i, (tag, query) in enumerate(queries):
                if self._cancel:
                    self.log.emit("Fetch cancelled.")
                    return
                try:
                    data = fetch_one_query(query, is_cancelled=lambda: self._cancel)
                    features = parse_osm_elements(data, seen_ids)
                    all_features.extend(features)
                    self.log.emit(f"[{i+1}/{total_queries}] {tag}: +{len(features)} features")
                except Exception as e:
                    failed_tags.append(tag)
                    self.log.emit(f"[{i+1}/{total_queries}] {tag}: FAILED ({e})")
                self.chunk_done.emit(tag, i + 1, total_queries, len(all_features))
            if failed_tags and not all_features:
                self.error.emit(
                    f"All queries failed. Tags: {', '.join(failed_tags)}\n"
                    f"Check your internet connection.")
            else:
                self.all_done.emit(all_features)
        except Exception as e:
            self.error.emit(str(e))


class RectangleMapTool(QgsMapTool):
    """Click-and-drag rectangle selection on the QGIS map canvas."""
    rectangle_drawn = pyqtSignal(float, float, float, float)  # south, west, north, east

    def __init__(self, canvas):
        super().__init__(canvas)
        self.rubberband = QgsRubberBand(canvas, QgsWkbTypes.PolygonGeometry)
        self.rubberband.setColor(QColor(45, 100, 235, 60))
        self.rubberband.setStrokeColor(QColor(45, 100, 235, 200))
        self.rubberband.setWidth(2)
        self.start_point = None
        self.is_drawing = False
        self.setCursor(QCursor(Qt.CrossCursor))

    def canvasPressEvent(self, event):
        self.start_point = self.toMapCoordinates(event.pos())
        self.is_drawing = True
        self.rubberband.reset(QgsWkbTypes.PolygonGeometry)

    def canvasMoveEvent(self, event):
        if not self.is_drawing or self.start_point is None:
            return
        end_point = self.toMapCoordinates(event.pos())
        self.rubberband.reset(QgsWkbTypes.PolygonGeometry)
        self.rubberband.addPoint(QgsPointXY(self.start_point.x(), self.start_point.y()))
        self.rubberband.addPoint(QgsPointXY(end_point.x(), self.start_point.y()))
        self.rubberband.addPoint(QgsPointXY(end_point.x(), end_point.y()))
        self.rubberband.addPoint(QgsPointXY(self.start_point.x(), end_point.y()))
        self.rubberband.addPoint(QgsPointXY(self.start_point.x(), self.start_point.y()))
        self.rubberband.show()

    def canvasReleaseEvent(self, event):
        if not self.is_drawing or self.start_point is None:
            return
        self.is_drawing = False
        end_point = self.toMapCoordinates(event.pos())
        south = min(self.start_point.y(), end_point.y())
        north = max(self.start_point.y(), end_point.y())
        west = min(self.start_point.x(), end_point.x())
        east = max(self.start_point.x(), end_point.x())
        self.rubberband.reset()
        if abs(north - south) > 0.0001 and abs(east - west) > 0.0001:
            self.rectangle_drawn.emit(south, west, north, east)

    def deactivate(self):
        self.rubberband.reset()
        super().deactivate()


class ColorSwatch(QWidget):
    def __init__(self, hex_color, size=14, parent=None):
        super().__init__(parent)
        self.hex_color = hex_color
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self.hex_color))
        if self.hex_color.upper() in ("#FFFFFF", "#FFF"):
            p.setPen(QColor("#cccccc"))
        else:
            p.setPen(Qt.NoPen)
        p.drawRoundedRect(0, 0, self.width(), self.height(), 3, 3)
        p.end()


class SoundscapeDialog(QDialog):

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.parsed_features = []
        self.worker = None
        self.rect_tool = None
        self.previous_map_tool = None
        self.selected_bbox = None          # (south, west, north, east) or None
        self.setWindowTitle("City Sound Visualizer")
        self.setMinimumWidth(440)
        self.setMinimumHeight(720)
        self._build_ui()

    def _build_ui(self):
        main = QVBoxLayout()
        main.setSpacing(8)

        # ── LOCATION ──
        grp = QGroupBox("Location")
        g = QGridLayout()
        g.setSpacing(6)
        g.addWidget(QLabel("Place name:"), 0, 0)
        self.place_edit = QLineEdit()
        self.place_edit.setPlaceholderText("e.g. Mile End, Montreal")
        g.addWidget(self.place_edit, 0, 1, 1, 2)
        self.geocode_btn = QPushButton("Search")
        self.geocode_btn.clicked.connect(self._geocode)
        g.addWidget(self.geocode_btn, 0, 3)
        g.addWidget(QLabel("-- or enter coordinates --"), 1, 0, 1, 4, Qt.AlignCenter)
        g.addWidget(QLabel("Latitude:"), 2, 0)
        self.lat_spin = QDoubleSpinBox()
        self.lat_spin.setRange(-90, 90)
        self.lat_spin.setDecimals(6)
        self.lat_spin.setValue(45.523000)
        g.addWidget(self.lat_spin, 2, 1)
        g.addWidget(QLabel("Longitude:"), 2, 2)
        self.lon_spin = QDoubleSpinBox()
        self.lon_spin.setRange(-180, 180)
        self.lon_spin.setDecimals(6)
        self.lon_spin.setValue(-73.582000)
        g.addWidget(self.lon_spin, 2, 3)
        g.addWidget(QLabel("Radius (m):"), 3, 0)
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(100, 10000)
        self.radius_spin.setSingleStep(100)
        self.radius_spin.setValue(500)
        g.addWidget(self.radius_spin, 3, 1)
        self.goto_btn = QPushButton("Go")
        self.goto_btn.setToolTip("Zoom map to these coordinates")
        self.goto_btn.setStyleSheet(
            "QPushButton{padding:4px 10px;border-radius:3px;"
            "background:#f3f4f6;border:1px solid #d1d5db;}"
            "QPushButton:hover{background:#e5e7eb;}")
        self.goto_btn.clicked.connect(
            lambda: self._zoom_to(self.lat_spin.value(), self.lon_spin.value()))
        g.addWidget(self.goto_btn, 3, 3)

        # Separator
        g.addWidget(QLabel("-- or draw a rectangle --"), 4, 0, 1, 4, Qt.AlignCenter)

        # Select Area button
        self.select_area_btn = QPushButton("Select Area on Map")
        self.select_area_btn.setStyleSheet(
            "QPushButton{background:#7c3aed;color:white;font-weight:bold;"
            "padding:6px;border-radius:4px;}"
            "QPushButton:hover{background:#6d28d9;}"
            "QPushButton:checked{background:#4c1d95;}")
        self.select_area_btn.setCheckable(True)
        self.select_area_btn.clicked.connect(self._toggle_rect_tool)
        g.addWidget(self.select_area_btn, 5, 0, 1, 4)

        # Label showing selected bbox
        self.bbox_label = QLabel("")
        self.bbox_label.setStyleSheet("color:#7c3aed;font-size:11px;font-style:italic;")
        self.bbox_label.setWordWrap(True)
        g.addWidget(self.bbox_label, 6, 0, 1, 4)

        grp.setLayout(g)
        main.addWidget(grp)

        # ── FETCH ──
        btn_row = QHBoxLayout()
        self.fetch_btn = QPushButton("1. Fetch OSM Data")
        self.fetch_btn.setStyleSheet(
            "QPushButton{background:#2563eb;color:white;font-weight:bold;"
            "padding:8px;border-radius:4px;}"
            "QPushButton:hover{background:#1d4ed8;}"
            "QPushButton:disabled{background:#93c5fd;}")
        self.fetch_btn.clicked.connect(self._fetch_data)
        btn_row.addWidget(self.fetch_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setStyleSheet(
            "QPushButton{color:#dc2626;border:1px solid #dc2626;"
            "padding:8px;border-radius:4px;}"
            "QPushButton:hover{background:#fef2f2;}")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_fetch)
        btn_row.addWidget(self.cancel_btn)
        main.addLayout(btn_row)

        # ── VISUALIZE ──
        self.visualize_btn = QPushButton("2. Visualize Soundscape")
        self.visualize_btn.setStyleSheet(
            "QPushButton{background:#16a34a;color:white;font-weight:bold;"
            "padding:8px;border-radius:4px;}"
            "QPushButton:hover{background:#15803d;}"
            "QPushButton:disabled{background:#86efac;color:#166534;}")
        self.visualize_btn.setEnabled(False)
        self.visualize_btn.clicked.connect(self._visualize)
        main.addWidget(self.visualize_btn)

        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        main.addWidget(self.progress_bar)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color:#6b7280;font-size:11px;")
        main.addWidget(self.status_label)

        # Data source indicator
        self.data_label = QLabel("")
        self.data_label.setWordWrap(True)
        self.data_label.setStyleSheet("color:#059669;font-size:11px;font-style:italic;")
        main.addWidget(self.data_label)

        # ── TEMPORAL CONTROLS ──
        tgrp = QGroupBox("Temporal Controls")
        tl = QVBoxLayout()
        tl.setSpacing(6)
        hr = QHBoxLayout()
        hr.addWidget(QLabel("Hour:"))
        self.hour_slider = QSlider(Qt.Horizontal)
        self.hour_slider.setRange(0, 23)
        self.hour_slider.setValue(12)
        self.hour_slider.setTickPosition(QSlider.TicksBelow)
        self.hour_slider.setTickInterval(1)
        self.hour_slider.valueChanged.connect(self._on_time_changed)
        hr.addWidget(self.hour_slider)
        self.hour_label = QLabel("12 PM")
        self.hour_label.setFixedWidth(55)
        self.hour_label.setStyleSheet("font-weight:bold;font-size:13px;")
        hr.addWidget(self.hour_label)
        tl.addLayout(hr)
        self.time_desc = QLabel("")
        self.time_desc.setStyleSheet("color:#9ca3af;font-size:11px;")
        tl.addWidget(self.time_desc)
        dr = QHBoxLayout()
        dr.addWidget(QLabel("Day type:"))
        self.day_group = QButtonGroup()
        self.weekday_radio = QRadioButton("Weekday")
        self.weekend_radio = QRadioButton("Weekend")
        self.weekday_radio.setChecked(True)
        self.day_group.addButton(self.weekday_radio)
        self.day_group.addButton(self.weekend_radio)
        self.weekday_radio.toggled.connect(self._on_time_changed)
        dr.addWidget(self.weekday_radio)
        dr.addWidget(self.weekend_radio)
        dr.addStretch()
        tl.addLayout(dr)
        ar = QHBoxLayout()
        self.play_btn = QPushButton("Play 24h")
        self.play_btn.setCheckable(True)
        self.play_btn.clicked.connect(self._toggle_animation)
        ar.addWidget(self.play_btn)
        ar.addWidget(QLabel("Speed:"))
        self.speed_combo = QComboBox()
        self.speed_combo.addItems([
            "Slow (2s/hr)", "Normal (1s/hr)",
            "Fast (0.5s/hr)", "Very Fast (0.2s/hr)"])
        self.speed_combo.setCurrentIndex(1)
        ar.addWidget(self.speed_combo)
        ar.addStretch()
        tl.addLayout(ar)
        tgrp.setLayout(tl)
        main.addWidget(tgrp)
        self.anim_timer = QTimer()
        self.anim_timer.timeout.connect(self._anim_step)

        # ── LEGEND ──
        lgrp = QGroupBox("Sound Source Legend")
        ll = QGridLayout()
        ll.setSpacing(4)
        ll.setColumnStretch(1, 1)
        ll.setColumnStretch(3, 1)
        sorted_src = sorted(SOUND_SOURCE_COLORS.items())
        col = 0
        row_i = 0
        for src, color in sorted_src:
            ll.addWidget(ColorSwatch(color), row_i, col * 2)
            lbl = QLabel(src)
            lbl.setStyleSheet("font-size:11px;")
            ll.addWidget(lbl, row_i, col * 2 + 1)
            col += 1
            if col > 1:
                col = 0
                row_i += 1
        lgrp.setLayout(ll)
        main.addWidget(lgrp)

        # ── CLEAR ──
        self.clear_btn = QPushButton("Clear Layers")
        self.clear_btn.setStyleSheet(
            "QPushButton{color:#dc2626;border:1px solid #dc2626;"
            "padding:5px;border-radius:4px;}"
            "QPushButton:hover{background:#fef2f2;}")
        self.clear_btn.clicked.connect(self._clear_layers)
        main.addWidget(self.clear_btn)
        main.addStretch()
        self.setLayout(main)
        self._update_time_desc()

    # ── GEOCODE ──

    def _geocode(self):
        place = self.place_edit.text().strip()
        if not place:
            return
        self.status_label.setText("Geocoding...")
        QApplication.processEvents()
        try:
            url = (f"https://nominatim.openstreetmap.org/search"
                   f"?q={quote(place)}&format=json&limit=1")
            req = Request(url)
            req.add_header("User-Agent", "QGIS-CitySoundVisualizer/1.0")
            with urlopen(req, timeout=15) as resp:
                results = json.loads(resp.read().decode("utf-8"))
            if results:
                lat = float(results[0]["lat"])
                lon = float(results[0]["lon"])
                self.lat_spin.setValue(lat)
                self.lon_spin.setValue(lon)
                name = results[0].get("display_name", place)
                self.status_label.setText(f"Found: {name[:80]}")
                self._zoom_to(lat, lon)
            else:
                self.status_label.setText("Location not found.")
        except Exception as e:
            self.status_label.setText(f"Geocode error: {e}")

    def _zoom_to(self, lat, lon):
        """Zoom the map canvas to a lat/lon location."""
        from qgis.core import (
            QgsPointXY, QgsCoordinateReferenceSystem,
            QgsCoordinateTransform, QgsProject, QgsRectangle,
        )
        canvas = self.iface.mapCanvas()
        project = QgsProject.instance()
        canvas_crs = canvas.mapSettings().destinationCrs()

        point = QgsPointXY(lon, lat)
        if canvas_crs.authid() != "EPSG:4326":
            transform = QgsCoordinateTransform(
                QgsCoordinateReferenceSystem("EPSG:4326"),
                canvas_crs, project)
            point = transform.transform(point)

        # Zoom to roughly 1 km around the point
        radius = self.radius_spin.value()
        # Scale factor depends on CRS; for EPSG:3857 ~1 degree ≈ 111 km
        if canvas_crs.authid() == "EPSG:3857":
            r = radius * 1.5  # metres work directly in 3857 near equator-ish
        else:
            r = radius / 111320.0 * 1.5  # convert metres to degrees

        extent = QgsRectangle(
            point.x() - r, point.y() - r,
            point.x() + r, point.y() + r)
        canvas.setExtent(extent)
        canvas.refresh()

    # ── RECTANGLE SELECTION ──

    def _toggle_rect_tool(self, checked):
        canvas = self.iface.mapCanvas()
        if checked:
            self.select_area_btn.setText("Click & drag on map...")
            self.previous_map_tool = canvas.mapTool()
            self.rect_tool = RectangleMapTool(canvas)
            self.rect_tool.rectangle_drawn.connect(self._on_rectangle_drawn)
            canvas.setMapTool(self.rect_tool)
        else:
            self.select_area_btn.setText("Select Area on Map")
            if self.previous_map_tool:
                canvas.setMapTool(self.previous_map_tool)
            self.rect_tool = None

    def _on_rectangle_drawn(self, south, west, north, east):
        self.selected_bbox = (south, west, north, east)
        self.bbox_label.setText(
            f"Selected: ({south:.4f}, {west:.4f}) to ({north:.4f}, {east:.4f})")
        self.select_area_btn.setChecked(False)
        self.select_area_btn.setText("Select Area on Map")
        if self.previous_map_tool:
            self.iface.mapCanvas().setMapTool(self.previous_map_tool)
        self.rect_tool = None
        self.status_label.setText("Area selected. Click 'Fetch OSM Data' to download.")

    # ── FETCH ──

    def _fetch_data(self):
        self.fetch_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.visualize_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting fetch...")
        self.data_label.setText("")
        self.parsed_features = []

        if self.selected_bbox:
            s, w, n, e = self.selected_bbox
            self.worker = BboxFetchWorker(s, w, n, e)
        else:
            self.worker = FetchWorker(
                self.lat_spin.value(), self.lon_spin.value(), self.radius_spin.value())

        self.worker.chunk_done.connect(self._on_chunk_done)
        self.worker.all_done.connect(self._on_fetch_done)
        self.worker.error.connect(self._on_fetch_error)
        self.worker.log.connect(lambda msg: self.status_label.setText(msg))
        self.worker.start()

    def _cancel_fetch(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.status_label.setText("Cancelling...")
            # Give the thread 2 seconds to stop gracefully,
            # then force-kill it (urlopen blocks and ignores the flag)
            if not self.worker.wait(2000):
                self.worker.terminate()
                self.worker.wait()
            self.progress_bar.setVisible(False)
            self.cancel_btn.setVisible(False)
            self.fetch_btn.setEnabled(True)
            self.status_label.setText("Fetch cancelled.")

    def _on_chunk_done(self, tag, current, total_queries, feat_count):
        if current == 0:
            self.progress_bar.setRange(0, 0)   # busy indicator while waiting
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(int(100 * current / max(total_queries, 1)))
        self.status_label.setText(
            f"Fetching [{current}/{total_queries}]: {tag}  |  {feat_count} features so far")

    def _on_fetch_done(self, features):
        self.parsed_features = features
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.fetch_btn.setEnabled(True)
        if not features:
            self.status_label.setText(
                "No features found. Try a different location or larger radius.")
            self.visualize_btn.setEnabled(False)
        else:
            # Count real vs modeled
            real = sum(1 for f in features
                       if (f["poi_tag"], f["poi_key"]) in POI_TEMPORAL)
            modeled = len(features) - real
            self.status_label.setText(
                f"Fetched {len(features)} features. Click 'Visualize' to render.")
            self.data_label.setText(
                f"Temporal data: {real} with real schedules, "
                f"{modeled} using modeled profiles.")
            self.visualize_btn.setEnabled(True)

    def _on_fetch_error(self, msg):
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.fetch_btn.setEnabled(True)
        self.visualize_btn.setEnabled(False)
        self.status_label.setText(f"Error: {msg[:200]}")
        QMessageBox.critical(self, "Fetch Error", msg)

    # ── VISUALIZE ──

    def _visualize(self):
        if not self.parsed_features:
            self.status_label.setText("No data. Fetch first.")
            return
        self.status_label.setText(f"Rendering {len(self.parsed_features)} features...")
        QApplication.processEvents()
        hour = float(self.hour_slider.value())
        is_weekend = self.weekend_radio.isChecked()
        layers = create_soundscape_layers(self.parsed_features, hour, is_weekend)
        if layers:
            from qgis.core import QgsRectangle
            extent = QgsRectangle()
            for lyr in layers:
                extent.combineExtentWith(lyr.extent())
            if not extent.isEmpty():
                extent.grow(extent.width() * 0.05)
                self.iface.mapCanvas().setExtent(extent)
                self.iface.mapCanvas().refresh()
        self.status_label.setText(
            f"Rendered {len(self.parsed_features)} features. "
            f"Use the hour slider to explore.")

    # ── TEMPORAL CONTROLS ──

    def _on_time_changed(self):
        hour = self.hour_slider.value()
        self.hour_label.setText(HOUR_LABELS[hour])
        self._update_time_desc()
        if self.parsed_features:
            update_temporal_styling(float(hour), self.weekend_radio.isChecked())
            self.iface.mapCanvas().refresh()

    def _update_time_desc(self):
        h = self.hour_slider.value()
        descs = {
            range(1, 5): "Deep night - minimal activity",
            range(5, 7): "Dawn - birds waking, early commuters",
            range(7, 9): "Morning rush - traffic peaks, schools open",
            range(9, 12): "Late morning - full activity",
            range(12, 14): "Midday - lunch crowds, steady traffic",
            range(14, 17): "Afternoon - offices, schools, construction",
            range(17, 19): "Evening rush - traffic peaks again",
            range(19, 22): "Evening - nightlife ramps up, traffic fades",
        }
        text = "Late night - clubs peak, city quiets"
        for r, desc in descs.items():
            if h in r:
                text = desc
                break
        self.time_desc.setText(text)

    def _toggle_animation(self, checked):
        if checked:
            self.play_btn.setText("Pause")
            speeds = [2000, 1000, 500, 200]
            self.anim_timer.start(speeds[self.speed_combo.currentIndex()])
        else:
            self.play_btn.setText("Play 24h")
            self.anim_timer.stop()

    def _anim_step(self):
        self.hour_slider.setValue((self.hour_slider.value() + 1) % 24)

    # ── CLEAR ──

    def _clear_layers(self):
        remove_soundscape_layers()
        self.parsed_features = []
        self.selected_bbox = None
        self.bbox_label.setText("")
        self.visualize_btn.setEnabled(False)
        self.data_label.setText("")
        self.iface.mapCanvas().refresh()
        self.status_label.setText("Layers cleared.")

    def closeEvent(self, event):
        self.anim_timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(3000)
        if self.rect_tool:
            self.rect_tool.deactivate()
            self.rect_tool = None
        super().closeEvent(event)