"""
Rendering engine with per-POI temporal weighting, with each unique (poi_tag, poi_key) gets
its own temporal profile.
"""

from qgis.core import (
    QgsVectorLayer, QgsField, QgsFeature, QgsProject,
    QgsRendererCategory, QgsCategorizedSymbolRenderer,
    QgsSimpleFillSymbolLayer, QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer, QgsMarkerSymbol,
    QgsFillSymbol, QgsLineSymbol,
)
from PyQt5.QtCore import Qt, QVariant
from PyQt5.QtGui import QColor

from .sound_classification import SOUND_SOURCE_COLORS, get_interpolated_weight
from .osm_fetcher import create_qgis_features


FIELDS = [
    QgsField("osm_id", QVariant.LongLong),
    QgsField("name", QVariant.String),
    QgsField("category", QVariant.String),
    QgsField("sound_source", QVariant.String),
    QgsField("color", QVariant.String),
    QgsField("poi_tag", QVariant.String),
    QgsField("poi_key", QVariant.String),
    QgsField("source_key", QVariant.String),
]

LAYER_GROUP_NAME = "City Sound Visualizer"
MIN_ALPHA = 8
MAX_ALPHA = 200


def _color_with_alpha(hex_color, weight):
    c = QColor(hex_color)
    alpha = int(MIN_ALPHA + weight * (MAX_ALPHA - MIN_ALPHA))
    c.setAlpha(max(0, min(255, alpha)))
    return c


def _collect_source_keys(layer):
    #Collect unique source_key -> {sound_source, color, poi_tag, poi_key} from features.
    keys = {}
    for feat in layer.getFeatures():
        a = feat.attributes()
        # [osm_id(0), name(1), category(2), sound_source(3), color(4),
        #  poi_tag(5), poi_key(6), source_key(7)]
        sk = a[7]
        if sk not in keys:
            keys[sk] = {
                "sound_source": a[3], "color": a[4],
                "poi_tag": a[5], "poi_key": a[6],
            }
    return keys


def _build_categorized_renderer(geom_kind, hour, is_weekend, source_keys):
    #Per-POI categorized renderer keyed on source_key.
    categories = []

    for sk, info in source_keys.items():
        weight = get_interpolated_weight(
            info["sound_source"], hour, is_weekend,
            poi_tag=info["poi_tag"], poi_key=info["poi_key"],
        )
        color = _color_with_alpha(info["color"], weight)
        border_color = QColor(info["color"])
        border_color.setAlpha(min(255, int(color.alpha() * 1.3)))

        if geom_kind == "polygon":
            symbol = QgsFillSymbol.createSimple({})
            symbol.deleteSymbolLayer(0)
            sl = QgsSimpleFillSymbolLayer()
            sl.setColor(color)
            sl.setBrushStyle(Qt.SolidPattern)
            sl.setStrokeColor(border_color)
            sl.setStrokeWidth(0.3)
            symbol.appendSymbolLayer(sl)
        elif geom_kind == "line":
            symbol = QgsLineSymbol.createSimple({})
            symbol.deleteSymbolLayer(0)
            sl = QgsSimpleLineSymbolLayer()
            sl.setColor(color)
            sl.setWidth(2.0)
            symbol.appendSymbolLayer(sl)
        elif geom_kind == "point":
            symbol = QgsMarkerSymbol.createSimple({})
            symbol.deleteSymbolLayer(0)
            sl = QgsSimpleMarkerSymbolLayer()
            sl.setColor(color)
            sl.setStrokeColor(border_color)
            sl.setSize(6)
            symbol.appendSymbolLayer(sl)
        else:
            continue

        label = f"{info['poi_key']} ({info['sound_source']})"
        cat = QgsRendererCategory(sk, symbol, label)
        categories.append(cat)

    return QgsCategorizedSymbolRenderer("source_key", categories)


def _add_features_with_source_key(layer, parsed_features, geom_kind):
    #Add features, computing source_key = poi_tag|poi_key.
    dp = layer.dataProvider()
    raw_feats = create_qgis_features(parsed_features, geom_kind)

    enriched = []
    for feat in raw_feats:
        attrs = feat.attributes()
        poi_tag = attrs[5] if len(attrs) > 5 else ""
        poi_key = attrs[6] if len(attrs) > 6 else ""
        source_key = f"{poi_tag}|{poi_key}"
        attrs.append(source_key)
        feat.setAttributes(attrs)
        enriched.append(feat)

    if enriched:
        dp.addFeatures(enriched)
    return len(enriched)


def create_soundscape_layers(parsed_features, hour, is_weekend):
    remove_soundscape_layers()
    root = QgsProject.instance().layerTreeRoot()
    group = root.insertGroup(0, LAYER_GROUP_NAME)
    created_layers = []

    for geom_kind, qgis_geom_type in [
        ("polygon", "Polygon"), ("line", "LineString"), ("point", "Point"),
    ]:
        uri = f"{qgis_geom_type}?crs=EPSG:4326"
        layer_name = f"City Sound - {geom_kind.title()}s"
        layer = QgsVectorLayer(uri, layer_name, "memory")
        dp = layer.dataProvider()
        dp.addAttributes(FIELDS)
        layer.updateFields()

        count = _add_features_with_source_key(layer, parsed_features, geom_kind)
        if count == 0:
            continue

        layer.updateExtents()
        source_keys = _collect_source_keys(layer)
        renderer = _build_categorized_renderer(geom_kind, hour, is_weekend, source_keys)
        layer.setRenderer(renderer)
        layer.setOpacity(0.85)

        QgsProject.instance().addMapLayer(layer, False)
        group.addLayer(layer)
        created_layers.append(layer)

    return created_layers


def update_temporal_styling(hour, is_weekend):
    project = QgsProject.instance()
    for layer in project.mapLayers().values():
        if not layer.name().startswith("City Sound - "):
            continue
        if "Polygon" in layer.name():
            gk = "polygon"
        elif "Line" in layer.name():
            gk = "line"
        elif "Point" in layer.name():
            gk = "point"
        else:
            continue
        source_keys = _collect_source_keys(layer)
        renderer = _build_categorized_renderer(gk, hour, is_weekend, source_keys)
        layer.setRenderer(renderer)
        layer.triggerRepaint()


def remove_soundscape_layers():
    project = QgsProject.instance()
    root = project.layerTreeRoot()
    group = root.findGroup(LAYER_GROUP_NAME)
    if group:
        for child in group.children():
            if hasattr(child, "layerId"):
                project.removeMapLayer(child.layerId())
        root.removeChildNode(group)
    to_remove = [lid for lid, layer in project.mapLayers().items()
                 if layer.name().startswith("City Sound - ")]
    for lid in to_remove:
        project.removeMapLayer(lid)
