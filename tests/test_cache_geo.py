"""Behavior tests use synthetic fixtures only, never submission evidence."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from src import cache, geo


@pytest.fixture(autouse=True)
def fast_throttle(monkeypatch):
    monkeypatch.setattr(cache.config, "API_MIN_INTERVAL_SECONDS", 0.0)
    cache.reset_stats()


def test_compatibility_tuple_and_repeat_cache(tmp_path):
    calls = []
    def fetch():
        calls.append(True)
        return {"hotels": [{"key": "hotel-7", "price": 123.45}]}
    first = cache.cached_json(["fixture", "request"], fetch, cache_dir=tmp_path)
    second = cache.cached_json(["fixture", "request"], fetch, cache_dir=tmp_path)
    assert len(first) == 3
    assert first[0] == second[0]
    assert first[1] == second[1]
    assert first[1].endswith("+00:00")
    assert first[2] is False and second[2] is True
    assert first[0]["hotels"][0]["key"] == "hotel-7"
    assert len(calls) == 1
    assert cache.get_stats() == {"api_calls": 1, "cache_hits": 1, "stale_fallbacks": 0}


def test_cache_identity_separates_dates_and_guests(tmp_path):
    first = {"check_in": "2027-03-12", "guests": 2}
    cache.cached_response("hotel", first, lambda: {"price": 100}, cache_dir=tmp_path)
    for changed in ({"check_in": "2027-03-13", "guests": 2},
                    {"check_in": "2027-03-12", "guests": 3}):
        with pytest.raises(cache.CacheUnavailableError):
            cache.cached_response("hotel", changed, lambda: pytest.fail("Offline fetched"),
                                  cache_dir=tmp_path, offline=True)


def test_failed_refresh_preserves_price_time_and_labels_stale(tmp_path):
    original = cache.cached_response("hotel", "same-stay", lambda: {"price": 160}, cache_dir=tmp_path)
    def failing_fetch():
        raise RuntimeError("URL accidentally included private-api-key")
    fallback = cache.cached_response("hotel", "same-stay", failing_fetch,
                                    cache_dir=tmp_path, refresh=True)
    assert fallback["data"] == original["data"]
    assert fallback["retrieved_at"] == original["retrieved_at"]
    assert fallback["from_cache"] and fallback["stale"]
    assert fallback["age_seconds"] >= 0
    assert "unavailable" in fallback["warning"]
    assert "private-api-key" not in fallback["warning"]
    offline = cache.cached_response("hotel", "same-stay", failing_fetch, cache_dir=tmp_path, offline=True)
    assert offline["data"] == original["data"]
    assert cache.get_stats()["stale_fallbacks"] == 1


def test_expired_offline_cache_requires_allow_stale(tmp_path):
    cache.cached_response("hotel", "stay", lambda: [150], cache_dir=tmp_path)
    with pytest.raises(cache.CacheUnavailableError):
        cache.cached_response("hotel", "stay", lambda: pytest.fail("Offline fetched"),
                              cache_dir=tmp_path, ttl_seconds=0, offline=True, allow_stale=False)
    result = cache.cached_response("hotel", "stay", lambda: pytest.fail("Offline fetched"),
                                   cache_dir=tmp_path, ttl_seconds=0, offline=True)
    assert result["stale"] and result["from_cache"]


def test_reject_invalid_refresh_without_losing_last_good(tmp_path):
    def validator(payload):
        if payload.get("error"):
            raise ValueError("service response includes an error")
    cache.cached_response("hotel", "stay", lambda: {"price": 99}, cache_dir=tmp_path, validate=validator)
    result = cache.cached_response("hotel", "stay", lambda: {"error": "rate limited"},
        cache_dir=tmp_path, refresh=True, validate=validator)
    assert result["data"] == {"price": 99} and result["stale"]
    logs = [json.loads(path.read_text()) for path in (tmp_path / "responses").rglob("*.json")]
    assert any(record["response"] == {"error": "rate limited"} for record in logs)
    assert all(record["retrieved_at"].endswith("+00:00") for record in logs)


def test_no_fallback_raises_safe_message(tmp_path):
    def fail():
        raise RuntimeError("GROQ_API_KEY=secret-that-must-not-escape")
    with pytest.raises(cache.ServiceUnavailableError) as caught:
        cache.cached_response("llm", "unknown", fail, cache_dir=tmp_path)
    assert "secret-that" not in str(caught.value)


def test_corrupt_cache_can_be_refetched(tmp_path):
    cache.cached_response("fixture", "key", lambda: {"value": 1}, cache_dir=tmp_path)
    for path in (tmp_path / "entries").rglob("*.json"):
        path.write_text("{incomplete")
    second = cache.cached_response("fixture", "key", lambda: {"value": 2}, cache_dir=tmp_path)
    assert second["data"] == {"value": 2} and not second["from_cache"]


def test_concurrent_same_request_fetches_once(tmp_path):
    calls = []
    lock = threading.Lock()
    def fetch():
        with lock:
            calls.append(1)
        time.sleep(0.03)
        return {"price": 75}
    def run(_):
        return cache.cached_response("fixture", "same", fetch, cache_dir=tmp_path)
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(run, range(5)))
    assert len(calls) == 1
    assert sum(not r["from_cache"] for r in results) == 1
    assert all(r["data"] == {"price": 75} for r in results)


def test_service_throttle_shared_by_processes(tmp_path):
    script = (
        "import json,sys,time; from src.cache import cached_response; "
        "r=cached_response('shared-service',sys.argv[2],lambda:{'started':time.time()},cache_dir=sys.argv[1]); "
        "print(json.dumps(r['data']))"
    )
    cwd = Path(__file__).resolve().parents[1]
    processes = [subprocess.Popen([sys.executable, "-c", script, str(tmp_path), str(i)],
                 cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(2)]
    starts = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=15)
        assert process.returncode == 0, stderr
        starts.append(json.loads(stdout)["started"])
    assert abs(starts[1] - starts[0]) >= 0.99


class FakeResponse:
    def __init__(self, payload, status=200, *, text=None):
        self.payload, self.status_code = payload, status
        self.text = text if text is not None else json.dumps(payload)
    def json(self):
        if self.payload is None:
            raise ValueError("Not JSON")
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = iter(responses), []
    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        result = next(self.responses)
        if isinstance(result, Exception):
            raise result
        return result


def test_http_keeps_all_sites_and_redacts_credentials_everywhere(tmp_path):
    secret = "private-credential-98765"
    session = FakeSession([FakeResponse({"hotel": {"key": "g35805-d123"},
        "rates": [{"name": "Site A", "rate": 140}, {"name": "Site B", "rate": 132}],
        "debug": "https://service.invalid/?api_key=" + secret})])
    result = cache.request_json("fixture", "https://service.invalid/rates", params={"api_key": secret, "guests": 2},
        headers={"Authorization": "Bearer " + secret}, cache_dir=tmp_path, session=session)
    assert result["data"]["hotel"]["key"] == "g35805-d123"
    assert len(result["data"]["rates"]) == 2
    all_disk_text = "\n".join(p.read_text() for p in tmp_path.rglob("*.json"))
    assert secret not in all_disk_text
    assert "Authorization" not in all_disk_text
    assert session.calls[0][1]["allow_redirects"] is False
    second = cache.request_json("fixture", "https://service.invalid/rates", params={"api_key": "changed-secret", "guests": 2},
        cache_dir=tmp_path, session=session)
    assert second["from_cache"] and len(session.calls) == 1


def test_http_errors_and_nonjson_responses_are_logged(tmp_path):
    session = FakeSession([FakeResponse({"rate": 105}), FakeResponse(None, 503, text="Service temporarily unavailable")])
    first = cache.request_json("fixture", "https://service.invalid/rates", cache_dir=tmp_path, session=session)
    second = cache.request_json("fixture", "https://service.invalid/rates", cache_dir=tmp_path, session=session, refresh=True)
    assert second["stale"] and second["data"] == first["data"]
    logs = [json.loads(p.read_text()) for p in (tmp_path / "responses").rglob("*.json")]
    assert sorted(row["status_code"] for row in logs) == [200, 503]
    error = next(row for row in logs if row["status_code"] == 503)
    assert error["response"]["body_text"] == "Service temporarily unavailable"


@pytest.mark.parametrize("bad", [-1, float("inf"), float("nan"), True])
def test_invalid_ttl_rejected(tmp_path, bad):
    with pytest.raises(ValueError):
        cache.cached_response("fixture", "key", lambda: [], cache_dir=tmp_path, ttl_seconds=bad)


OUTER = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
HOLE = [[3, 3], [7, 3], [7, 7], [3, 7], [3, 3]]


@pytest.mark.parametrize("point,expected", [((1, 1), True), ((5, 5), False),
    ((10, 5), True), ((3, 5), False), ((0, 0), True), ((11, 1), False)])
def test_polygon_hole_and_boundary_policy(point, expected):
    assert geo.point_in_polygon(*point, [OUTER, HOLE]) is expected
    assert geo.point_in_polygon(*point, [list(reversed(OUTER)), list(reversed(HOLE))]) is expected


def test_concave_polygon_and_multipolygon():
    concave = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 4], [0, 4], [0, 0]]
    assert geo.point_in_polygon(0.5, 3, [concave])
    assert not geo.point_in_polygon(3, 3, [concave])
    far = [[20, 20], [21, 20], [21, 21], [20, 21], [20, 20]]
    multi = {"type": "MultiPolygon", "coordinates": [[concave], [far]]}
    assert geo.point_in_polygon(20.5, 20.5, multi)
    assert not geo.point_in_polygon(15, 15, multi)


def test_neighbourhood_names_bbox_and_deterministic_shared_edge():
    east = [[10, 0], [20, 0], [20, 10], [10, 10], [10, 0]]
    def feature(name, ring, ident):
        return {"type": "Feature", "properties": {"community": name, "area_numbe": ident},
                "geometry": {"type": "Polygon", "coordinates": [ring]}}
    features = [feature("Zulu", OUTER, "9"), feature("alpha", east, "1")]
    collection = {"type": "FeatureCollection", "features": features}
    assert geo.find_neighbourhood(10, 5, features) == "ALPHA"
    assert geo.find_neighbourhood(10, 5, list(reversed(features))) == "ALPHA"
    assert geo.locate_neighbourhood(5, 10, collection) == {"neighbourhood": "ALPHA", "name": "ALPHA", "area_id": "1"}
    assert geo.find_neighbourhood(-5, -5, features) is None
    assert geo.boundary_bbox(collection) == (0, 0, 10, 20)


def test_haversine_known_arc_identity_symmetry_and_antipodes():
    assert geo.haversine_km(41.9, -87.6, 41.9, -87.6) == 0
    assert geo.haversine_km(0, 0, 0, 1) == pytest.approx(111.195, abs=0.001)
    assert geo.haversine_km(0, 0, 0, 180) == pytest.approx(20015.114, abs=0.001)
    assert geo.haversine_km(41.9, -87.6, 41.91, -87.61) == pytest.approx(geo.haversine_km(41.91, -87.61, 41.9, -87.6))


@pytest.mark.parametrize("lat,lon", [(91, 0), (0, 181), (float("nan"), 0), (True, 0)])
def test_invalid_coordinates_are_rejected(lat, lon):
    with pytest.raises(ValueError):
        geo.haversine_km(lat, lon, 0, 0)
    with pytest.raises(ValueError):
        geo.point_in_polygon(lon, lat, [OUTER])


def test_empty_geometry_does_not_invent_neighbourhood():
    assert geo.point_in_polygon(0, 0, []) is False
    assert geo.point_in_polygon(0, 0, [[]]) is False
    assert geo.find_neighbourhood(0, 0, []) is None
    with pytest.raises(ValueError):
        geo.boundary_bbox({"type": "FeatureCollection", "features": []})


def test_prepared_bounds_preserve_containment_and_do_not_mutate_raw():
    raw = {"type": "FeatureCollection", "features": [{"type": "Feature",
        "properties": {"community": "fixture"},
        "geometry": {"type": "Polygon", "coordinates": [OUTER, HOLE]}}]}
    prepared = geo.prepare_boundaries(raw)
    assert "bbox" not in raw["features"][0]
    assert prepared["features"][0]["bbox"] == [0, 0, 10, 10]
    for lon, lat in [(1, 1), (5, 5), (10, 10), (11, 5)]:
        assert geo.find_neighbourhood(lon, lat, raw) == geo.find_neighbourhood(lon, lat, prepared)
