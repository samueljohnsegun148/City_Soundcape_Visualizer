"""City Sound Visualizer - QGIS Plugin"""


def classFactory(iface):
    from .city_sound_visualizer import CitySoundVisualizer
    return CitySoundVisualizer(iface)
