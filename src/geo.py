"""From-scratch ray casting and haversine distance; no geometry libraries.

Outer edges belong to a polygon. A hole's interior and edges do not.
Shared community-area edges are assigned by alphabetical community name.
"""
from __future__ import annotations
import math

try:
    from . import config
except ImportError:
    import config


def _coordinate(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        raise ValueError("Coordinates must be finite numbers")
    lat, lon = float(lat), float(lon)
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Coordinates are outside latitude/longitude bounds")
    return lat, lon


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres on the mean Earth sphere."""
    lat1, lon1 = _coordinate(lat1, lon1)
    lat2, lon2 = _coordinate(lat2, lon2)
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((phi2 - phi1) / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return config.EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def _ring_position(lon, lat, ring):
    """0 outside, 1 inside, 2 on an edge: horizontal-ray crossing parity."""
    if not isinstance(ring, (list, tuple)) or len(ring) < 3:
        return 0
    inside = False
    epsilon = config.GEO_EPSILON
    previous = ring[-1]
    for current in ring:
        x1, y1 = float(previous[0]), float(previous[1])
        x2, y2 = float(current[0]), float(current[1])
        if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
            raise ValueError("Polygon coordinates must be finite")
        dx, dy = x2 - x1, y2 - y1
        cross = (lon - x1) * dy - (lat - y1) * dx
        if abs(cross) <= epsilon * max(1.0, math.hypot(dx, dy)) and min(x1, x2) - epsilon <= lon <= max(x1, x2) + epsilon and min(y1, y2) - epsilon <= lat <= max(y1, y2) + epsilon:
            return 2
        if (y1 > lat) != (y2 > lat):
            crossing_lon = x1 + (lat - y1) * dx / dy
            if lon < crossing_lon:
                inside = not inside
        previous = current
    return 1 if inside else 0


def point_in_polygon(lon, lat, rings):
    """Test Polygon rings; additionally accepts GeoJSON Polygon/MultiPolygon.

    First ring is exterior, later rings are holes. Orientation is irrelevant.
    A bare exterior ring is accepted for convenience.
    """
    lat, lon = _coordinate(lat, lon)
    if isinstance(rings, dict):
        kind = rings.get("type")
        if kind == "Feature":
            return point_in_polygon(lon, lat, rings.get("geometry") or {})
        if kind == "MultiPolygon":
            return any(point_in_polygon(lon, lat, polygon) for polygon in rings.get("coordinates", []))
        if kind != "Polygon":
            return False
        rings = rings.get("coordinates", [])
    if not rings or not rings[0]:
        return False
    if isinstance(rings[0][0], (int, float)):
        rings = [rings]
    if not _ring_position(lon, lat, rings[0]):
        return False
    return not any(_ring_position(lon, lat, hole) for hole in rings[1:])


def _features(geojson):
    if isinstance(geojson, dict):
        if geojson.get("type") == "FeatureCollection":
            return geojson.get("features", [])
        if geojson.get("type") == "Feature":
            return [geojson]
        return []
    return geojson


def _matching_feature(lon, lat, features):
    candidates = []
    for feature in _features(features):
        bbox = feature.get("bbox")
        if bbox is not None:
            west, south, east, north = bbox
            epsilon = config.GEO_EPSILON
            if not (west - epsilon <= lon <= east + epsilon and south - epsilon <= lat <= north + epsilon):
                continue
        properties = feature.get("properties") or {}
        name = str(properties.get(config.GEO_NAME_FIELD, "")).strip().upper()
        if name and point_in_polygon(lon, lat, feature.get("geometry") or {}):
            candidates.append((name, feature))
    return min(candidates, key=lambda pair: pair[0])[1] if candidates else None


def prepare_boundaries(geojson):
    """Add calculated feature bounding boxes once before locating many points.

    This returns new feature dictionaries without changing the cached API data.
    Bboxes only skip impossible candidates; containment still uses ray casting.
    """
    prepared = []
    for feature in _features(geojson):
        south, west, north, east = boundary_bbox(feature)
        prepared.append(dict(feature, bbox=[west, south, east, north]))
    return {"type": "FeatureCollection", "features": prepared}


def find_neighbourhood(lon, lat, features):
    """Canonical uppercase Chicago community name, or None outside boundaries."""
    feature = _matching_feature(lon, lat, features)
    return str(feature["properties"][config.GEO_NAME_FIELD]).strip().upper() if feature else None


def locate_neighbourhood(lat, lon, geojson):
    """Rich adapter; neighbourhood stays the shared uppercase-name join key."""
    feature = _matching_feature(lon, lat, geojson)
    if feature is None:
        return None
    properties = feature["properties"]
    name = str(properties[config.GEO_NAME_FIELD]).strip().upper()
    area_id = next((properties[k] for k in config.GEO_ID_FIELDS if properties.get(k) is not None), None)
    return {"neighbourhood": name, "name": name,
            "area_id": str(area_id) if area_id is not None else None}


def boundary_bbox(geojson):
    """Return (south, west, north, east), suitable for Overpass queries."""
    points = []
    for feature in _features(geojson):
        geometry = feature.get("geometry") or {}
        kind = geometry.get("type")
        polygons = [geometry.get("coordinates", [])] if kind == "Polygon" else geometry.get("coordinates", []) if kind == "MultiPolygon" else []
        for polygon in polygons:
            for ring in polygon:
                for point in ring:
                    points.append(_coordinate(point[1], point[0]))
    if not points:
        raise ValueError("No polygon coordinates in boundaries")
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))
