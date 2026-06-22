"""
Fetch OSM data via Overpass API. C
"""

import json
import math
import time
from urllib.request import urlopen, Request
from urllib.parse import quote
from urllib.error import URLError, HTTPError

from qgis.core import QgsPointXY, QgsGeometry, QgsFeature, QgsField
#from PyQt5.QtCore import QVariant

from .sound_classification import POI_CLASSIFICATION, classify_feature


OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

MAX_RETRIES = 2
RETRY_DELAY = 3


def _build_bbox(lat, lon, radius):
    dlat = radius / 111320.0
    dlon = radius / (111320.0 * max(math.cos(math.radians(lat)), 0.01))
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def build_chunked_queries(lat, lon, radius):
    s, w, n, e = _build_bbox(lat, lon, radius)
    bbox = f"{s},{w},{n},{e}"
    tag_values = {}
    for entry in POI_CLASSIFICATION:
        poi = entry[0].strip().lower()
        key = entry[1].strip().lower()
        tag_values.setdefault(poi, set()).add(key)
    queries = []
    for tag, values in tag_values.items():
        if "*" in values:
            filt = f'["{tag}"]'
        else:
            vals_re = "|".join(sorted(values))
            filt = f'["{tag}"~"^({vals_re})$"]'
        q = (f"[out:json][timeout:45][bbox:{bbox}];\n"
             f"(\n  nwr{filt};\n);\nout body;\n>;\nout skel qt;")
        queries.append((tag, q))
    return queries


def fetch_one_query(query):
    data_bytes = f"data={quote(query)}".encode("utf-8")
    errors = []
    for url in OVERPASS_URLS:
        for attempt in range(MAX_RETRIES):
            try:
                req = Request(url, data=data_bytes, method="POST")
                req.add_header("Content-Type", "application/x-www-form-urlencoded")
                req.add_header("User-Agent", "QGIS-CitySoundVisualizer/1.0")
                with urlopen(req, timeout=45) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except HTTPError as e:
                msg = f"{url} -> HTTP {e.code}"
                if e.code == 429:
                    errors.append(msg + " (rate limited)")
                    time.sleep(RETRY_DELAY * (attempt + 1))
                    continue
                else:
                    errors.append(msg)
                    break
            except URLError as e:
                errors.append(f"{url} -> {e.reason}")
                break
            except Exception as e:
                errors.append(f"{url} -> {type(e).__name__}: {e}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)
                    continue
                break
    detail = "\n".join(f"  - {err}" for err in errors)
    raise ConnectionError(
        f"All Overpass endpoints failed.\n\nDiagnostics:\n{detail}\n\n"
        f"Fixes: check internet, try smaller radius, wait 30s, check firewall."
    )


def parse_osm_elements(data, seen_ids=None):
    if seen_ids is None:
        seen_ids = set()
    elements = data.get("elements", [])
    nodes = {}
    for el in elements:
        if el["type"] == "node":
            nodes[el["id"]] = (el["lat"], el["lon"])
    features = []
    for el in elements:
        tags = el.get("tags", {})
        if not tags:
            continue
        uid = (el["type"], el["id"])
        if uid in seen_ids:
            continue
        classification = classify_feature(tags)
        if classification is None:
            continue
        seen_ids.add(uid)
        category, sound_source, color, poi_tag, poi_key = classification
        geom = None
        geom_type = None
        if el["type"] == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if lat is not None and lon is not None:
                geom_type = "point"
                geom = (lat, lon)
        elif el["type"] == "way":
            node_refs = el.get("nodes", [])
            coords = [nodes[nid] for nid in node_refs if nid in nodes]
            if len(coords) >= 2:
                if node_refs[0] == node_refs[-1] and len(coords) >= 4:
                    geom_type = "polygon"
                else:
                    geom_type = "line"
                geom = coords
        if geom is not None:
            features.append({
                "osm_id": el["id"], "osm_type": el["type"],
                "geom_type": geom_type, "geom": geom,
                "name": tags.get("name", ""),
                "category": category, "sound_source": sound_source,
                "color": color, "poi_tag": poi_tag, "poi_key": poi_key,
                "tags": tags,
            })
    return features


def create_qgis_features(parsed_features, geom_type_filter):
    """Fields: osm_id, name, category, sound_source, color, poi_tag, poi_key"""
    qgis_features = []
    for pf in parsed_features:
        if pf["geom_type"] != geom_type_filter:
            continue
        feat = QgsFeature()
        if geom_type_filter == "point":
            lat, lon = pf["geom"]
            feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))
        elif geom_type_filter == "line":
            pts = [QgsPointXY(lon, lat) for lat, lon in pf["geom"]]
            feat.setGeometry(QgsGeometry.fromPolylineXY(pts))
        elif geom_type_filter == "polygon":
            pts = [QgsPointXY(lon, lat) for lat, lon in pf["geom"]]
            feat.setGeometry(QgsGeometry.fromPolygonXY([pts]))
        feat.setAttributes([
            pf["osm_id"], pf["name"], pf["category"],
            pf["sound_source"], pf["color"],
            pf["poi_tag"], pf["poi_key"],
        ])
        qgis_features.append(feat)
    return qgis_features
