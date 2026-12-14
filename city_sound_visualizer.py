"""City Sound Visualizer - QGIS Plugin main class."""

from qgis.core import (
    QgsApplication, QgsProject, QgsRasterLayer,
    QgsCoordinateReferenceSystem, QgsRectangle,
)
from qgis.gui import QgisInterface
from PyQt5.QtWidgets import QAction
from PyQt5.QtGui import QIcon
import os


# Default view: Montreal
DEFAULT_LAT = 45.523
DEFAULT_LON = -73.582
DEFAULT_ZOOM_RADIUS = 0.015  # ~1.5 km in degrees


class CitySoundVisualizer:
    def __init__(self, iface: QgisInterface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dialog = None

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icons", "icon.png")
        if not os.path.exists(icon_path):
            icon = QgsApplication.getThemeIcon("/mActionShowPluginManager.svg")
        else:
            icon = QIcon(icon_path)

        self.action = QAction(icon, "City Sound Visualizer", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.action.setStatusTip("Visualize urban soundscapes from OpenStreetMap data")
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&City Sound Visualizer", self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)
        self.iface.removePluginMenu("&City Sound Visualizer", self.action)
        if self.dialog:
            self.dialog.close()

    def _ensure_basemap(self):
        """Add an OpenStreetMap basemap if no layers are loaded yet."""
        project = QgsProject.instance()
        if project.mapLayers():
            return  # user already has layers, don't interfere

        osm_url = (
            "type=xyz&"
            "url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&"
            "zmax=19&zmin=0"
        )
        basemap = QgsRasterLayer(osm_url, "OpenStreetMap", "wms")
        if basemap.isValid():
            project.addMapLayer(basemap)

            # Set CRS and zoom to default location
            canvas = self.iface.mapCanvas()
            crs = QgsCoordinateReferenceSystem("EPSG:3857")
            project.setCrs(crs)

            # Convert lat/lon to EPSG:3857 for the extent
            from qgis.core import QgsCoordinateTransform
            transform = QgsCoordinateTransform(
                QgsCoordinateReferenceSystem("EPSG:4326"), crs, project)

            from qgis.core import QgsPointXY
            center = transform.transform(QgsPointXY(DEFAULT_LON, DEFAULT_LAT))
            r = DEFAULT_ZOOM_RADIUS * 111320  # rough metres-to-3857 units
            extent = QgsRectangle(
                center.x() - r, center.y() - r,
                center.x() + r, center.y() + r)
            canvas.setExtent(extent)
            canvas.refresh()

    def run(self):
        self._ensure_basemap()

        from .soundscape_dialog import SoundscapeDialog
        if self.dialog is None:
            self.dialog = SoundscapeDialog(self.iface, self.iface.mainWindow())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
