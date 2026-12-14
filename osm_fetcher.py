"""
Fetch OSM data via Overpass API.

Strategy (kept light on the public servers, which are heavily rate-limited):
  1. Send ONE combined query for all POI tags (one request = one rate-limit slot).
  2. Only if that fails, fall back to one query per tag key.
  3. On HTTP 429 / 5xx / timeout, move straight to the next endpoint instead of
     sleeping and retrying the same busy server.
  4. Remember the last endpoint that worked and try it first next time.
"""

import gzip
import hashlib
import json
import math
import os
import socket
import tempfile
import time
from urllib.request import urlopen, Request
from urllib.parse import quote
from urllib.error import URLError, HTTPError

from qgis.core import QgsPointXY, QgsGeometry, QgsFeature, QgsMessageLog, Qgis

from .sound_classification import POI_CLASSIFICATION, classify_feature


# Public instances listed on wiki.openstreetmap.org/wiki/Overpass_API.
# (overpass.openstreetmap.ru and overpass.nchc.org.tw are gone; kumi.systems
#  was renamed to private.coffee.)
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

RATE_LIMIT_PAUSE = 30     # Overpass asks clients to wait 30 s after a 429
CACHE_DIR = os.path.join(tempfile.gettempdir(), "city_sound_visualizer_cache")
CACHE_MAX_AGE = 7 * 24 * 3600   # re-use downloaded areas for a week

_preferred_url = None     # last endpoint that answered successfully


class QueryTooBig(Exception):
    """Overpass ran out of time/memory: other servers would fail the same way."""


def _log(msg, level=Qgis.Info):
    # Shows in QGIS: View > Panels > Log Messages > "City Sound Visualizer"
    QgsMessageLog.logMessage(msg, "City Sound Visualizer", level)


def _budget(radius, chunk=False):
    """(timeout_s, maxsize_MiB) to declare in the query.

    overpass-api.de only starts a query that needs at most half of its free
    capacity, judged by these declared values (default 180 s / 512 MiB).
    Small, honest numbers get admitted immediately instead of queueing.
    """
    if radius <= 1000:
        t, m = 25, 64
    elif radius <= 3000:
        t, m = 60, 256
    else:
        t, m = 120, 1024
    if chunk:
        m = max(32, m // 2)
    return t, m


def _build_bbox(lat, lon, radius):
    dlat = radius / 111320.0
    dlon = radius / (111320.0 * max(math.cos(math.radians(lat)), 0.01))
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def _tag_filters():
    """{tag_key: overpass filter string}, one per OSM key."""
    tag_values = {}
    for entry in POI_CLASSIFICATION:
        poi = entry[0].strip().lower()
        key = entry[1].strip().lower()
        tag_values.setdefault(poi, set()).add(key)
    filters = {}
    for tag, values in tag_values.items():
        if "*" in values:
            filters[tag] = f'["{tag}"]'
        else:
            vals_re = "|".join(sorted(values))
            filters[tag] = f'["{tag}"~"^({vals_re})$"]'
    return filters


def _wrap(bbox, body, budget):
    # "out body geom" returns way coordinates inline, so we no longer need the
    # recursive ">; out skel" pass that downloaded every member node separately.
    timeout, maxsize_mib = budget
    return (f"[out:json][timeout:{timeout}][maxsize:{maxsize_mib * 1048576}]"
            f"[bbox:{bbox}];\n(\n{body});\nout body geom qt;")


def _bbox_str(lat, lon, radius):
    # Rounded so the same place gives the same query text (and cache hit).
    return ",".join(f"{v:.5f}" for v in _build_bbox(lat, lon, radius))


def build_combined_query(lat, lon, radius):
    body = "".join(f"  nwr{filt};\n" for filt in _tag_filters().values())
    return _wrap(_bbox_str(lat, lon, radius), body, _budget(radius))


def build_chunked_queries(lat, lon, radius):
    bbox = _bbox_str(lat, lon, radius)
    budget = _budget(radius, chunk=True)
    return [(tag, _wrap(bbox, f"  nwr{filt};\n", budget))
            for tag, filt in _tag_filters().items()]


# ── Bounding-box variants (for rectangle selection) ──

def _bbox_budget(south, west, north, east):
    """Estimate budget from bbox span (metres)."""
    height_m = abs(north - south) * 111320.0
    width_m = abs(east - west) * 111320.0 * max(
        math.cos(math.radians((north + south) / 2)), 0.01)
    equiv_radius = max(height_m, width_m) / 2
    return _budget(equiv_radius)


def _raw_bbox_str(south, west, north, east):
    return f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"


def build_combined_query_bbox(south, west, north, east):
    bbox = _raw_bbox_str(south, west, north, east)
    body = "".join(f"  nwr{filt};\n" for filt in _tag_filters().values())
    return _wrap(bbox, body, _bbox_budget(south, west, north, east))


def build_chunked_queries_bbox(south, west, north, east):
    bbox = _raw_bbox_str(south, west, north, east)
    budget = _bbox_budget(south, west, north, east)
    budget = (budget[0], max(32, budget[1] // 2))
    return [(tag, _wrap(bbox, f"  nwr{filt};\n", budget))
            for tag, filt in _tag_filters().items()]


def _cache_path(query):
    return os.path.join(CACHE_DIR, hashlib.sha1(query.encode("utf-8")).hexdigest() + ".json.gz")


def _cache_get(query):
    path = _cache_path(query)
    try:
        if time.time() - os.path.getmtime(path) < CACHE_MAX_AGE:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
    except (OSError, ValueError):
        pass
    return None


def _cache_put(query, data):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = _cache_path(query) + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, _cache_path(query))
    except OSError:
        pass


def _query_timeout(query):
    try:
        return int(query.split("[timeout:", 1)[1].split("]", 1)[0])
    except (IndexError, ValueError):
        return 60


def _ordered_urls():
    if _preferred_url in OVERPASS_URLS:
        return [_preferred_url] + [u for u in OVERPASS_URLS if u != _preferred_url]
    return list(OVERPASS_URLS)


def _post(url, data_bytes, http_timeout):
    req = Request(url, data=data_bytes, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept-Encoding", "gzip")
    req.add_header("User-Agent", "QGIS-CitySoundVisualizer/1.2")
    with urlopen(req, timeout=http_timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding", "").lower() == "gzip":
            raw = gzip.decompress(raw)
    data = json.loads(raw.decode("utf-8"))
    # Overpass reports server-side timeouts/memory errors inside a 200 response.
    remark = data.get("remark", "")
    if "runtime error" in remark.lower():
        if "timed out" in remark.lower() or "out of memory" in remark.lower():
            raise QueryTooBig(remark.strip())
        raise RuntimeError(remark.strip())
    return data


def fetch_one_query(query, is_cancelled=None):
    """POST a query, trying each endpoint once. Returns parsed JSON."""
    global _preferred_url
    cached = _cache_get(query)
    if cached is not None:
        _log("Loaded from local cache (no network request).")
        return cached

    data_bytes = f"data={quote(query)}".encode("utf-8")
    http_timeout = _query_timeout(query) + 10
    errors = []
    all_rate_limited = True

    for pass_no in range(2):
        for url in _ordered_urls():
            if is_cancelled and is_cancelled():
                raise ConnectionError("Cancelled.")
            started = time.time()
            try:
                data = _post(url, data_bytes, http_timeout)
                _preferred_url = url
                _log(f"OK {url} in {time.time() - started:.1f}s, "
                     f"{len(data.get('elements', []))} elements")
                _cache_put(query, data)
                return data
            except QueryTooBig as e:
                # Same query would hit the same limit elsewhere: let the caller
                # split it into smaller requests instead of trying every server.
                _log(f"{url}: query too big ({e}) after {time.time() - started:.1f}s",
                     Qgis.Warning)
                raise
            except HTTPError as e:
                _log(f"{url}: HTTP {e.code} after {time.time() - started:.1f}s",
                     Qgis.Warning)
                errors.append(f"{url} -> HTTP {e.code}"
                              + (" (rate limited)" if e.code == 429 else ""))
                if e.code not in (429, 406):
                    all_rate_limited = False
            except (socket.timeout, TimeoutError):
                errors.append(f"{url} -> no answer after {http_timeout}s")
                all_rate_limited = False
            except URLError as e:
                errors.append(f"{url} -> {e.reason}")
                all_rate_limited = False
            except Exception as e:
                errors.append(f"{url} -> {type(e).__name__}: {e}")
                all_rate_limited = False
            if "HTTP" not in errors[-1]:     # HTTP errors were logged above
                _log(f"{errors[-1]} (after {time.time() - started:.1f}s)", Qgis.Warning)
        # Second pass only when every server just said "slow down".
        if pass_no == 0 and all_rate_limited:
            for _ in range(RATE_LIMIT_PAUSE):
                if is_cancelled and is_cancelled():
                    raise ConnectionError("Cancelled.")
                time.sleep(1)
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
    # Fallback node table, used only if a way comes without inline geometry.
    nodes = {el["id"]: (el["lat"], el["lon"])
             for el in elements
             if el["type"] == "node" and "lat" in el}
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
            if "geometry" in el:
                coords = [(p["lat"], p["lon"]) for p in el["geometry"] if p]
            else:
                coords = [nodes[nid] for nid in node_refs if nid in nodes]
            if len(coords) >= 2:
                closed = (node_refs[0] == node_refs[-1]) if node_refs \
                    else coords[0] == coords[-1]
                if closed and len(coords) >= 4:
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