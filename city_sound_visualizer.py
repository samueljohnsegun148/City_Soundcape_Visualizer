"""City Sound Visualizer - QGIS Plugin main class."""

from qgis.core import QgsApplication
from qgis.gui import QgisInterface
from PyQt5.QtWidgets import QAction
from PyQt5.QtGui import QIcon
import os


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

    def run(self):
        from .soundscape_dialog import SoundscapeDialog
        if self.dialog is None:
            self.dialog = SoundscapeDialog(self.iface, self.iface.mainWindow())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
