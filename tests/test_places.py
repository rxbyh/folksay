
import pytest

from folksay import report, review as rv, zone


def test_zone_gives_country_and_counts(backend):
    result = rv.review("Healthy lunches for offices", zone="Old Town", use_map=True, competitors="two salad bars",
                       use_osm=True, backend=backend)
    assert result["markets"][0]["iso3"] == "TST"
    assert result["zone"]["lat"] == 10.12346 and result["counts"]["counts"]["all shops"] == 6
    prompt = backend.seen[0][2]
    assert "<owner_notes>" in prompt and "two salad bars" in prompt and "AREA COUNTS within 800 m" in prompt


def test_overpass_query_only_counts():
    q = zone.overpass_query(10.0, 20.0)
    assert q.count("out count;") == len(zone.CATEGORIES)
    assert "out body" not in q and "out tags" not in q and "out center" not in q and "name" not in q


def test_osm_failure_is_a_warning(backend, monkeypatch):
    def boom(req, timeout):
        raise zone.ZoneError("OpenStreetMap service unavailable: test")
    monkeypatch.setattr(zone, "_polite_request", boom)
    result = rv.review("Lunches in Testland", zone="Old Town", use_osm=True, backend=backend)
    assert result["zone"] is None and result["warnings"]


def test_public_map_services_can_be_switched_off(monkeypatch):
    from folksay import zone

    assert zone.endpoint("tile").startswith("https://tile.openstreetmap.org/")
    monkeypatch.setenv("FOLKSAY_NOMINATIM_URL", "off")
    monkeypatch.setenv("FOLKSAY_OVERPASS_URL", "https://maps.example.org/api/interpreter")
    assert zone.endpoint("nominatim") == "" and zone.geocode("Old Town") is None
    assert zone.endpoint("overpass") == "https://maps.example.org/api/interpreter"


def test_nothing_goes_to_openstreetmap_unless_asked(backend, monkeypatch):
    from folksay import zone

    monkeypatch.setattr(zone, "_polite_request", lambda req, timeout: pytest.fail("contacted OpenStreetMap"))
    result = rv.review("Lunches in Testland", zone="Old Town", backend=backend)
    assert result["zone"] is None and result["zone_text"] == "Old Town"
    assert not any("OpenStreetMap" in w for w in result["warnings"])


def test_daily_limit_on_public_map_servers(monkeypatch):
    from folksay import zone

    monkeypatch.setattr(zone, "DAILY_LIMIT", 2)
    assert zone.geocode("Old Town") and zone.geocode("Old Town")  # the second one is cached, so it is free
    assert zone.geocode("New Town")
    with pytest.raises(zone.ZoneError, match="limit"):
        zone.geocode("Third Town")


def test_count_server_is_picked_by_continent(monkeypatch):
    from folksay import zone

    assert zone.endpoint("overpass", "MX").endswith("/api-na/interpreter")
    assert zone.endpoint("overpass", "CL").endswith("/api-sa/interpreter")
    assert zone.endpoint("overpass", "DE").endswith("/api/interpreter")
    assert zone.endpoint("overpass", "IN").endswith("/api-as/interpreter")
    assert zone.endpoint("overpass", "RU") == "" and zone.endpoint("overpass", "") == ""
    with pytest.raises(zone.ZoneError, match="no free count server"):
        zone.count_businesses(55.75, 37.61, country_code="RU")
    monkeypatch.setenv("FOLKSAY_OVERPASS_URL", "https://maps.example.org/api/interpreter")
    assert zone.endpoint("overpass", "RU") == "https://maps.example.org/api/interpreter"


def test_kind_counts_places_like_yours(backend, monkeypatch, tmp_path):
    fake_osm = zone._polite_request  # the offline fixture
    result = rv.review("Lunches in Testland", zone="Old Town", kind="eat", use_osm=True, backend=backend, use_cache=False)
    # nothing mapped is not nothing there: no "0 counted" line, and the report still says competition was not looked at
    assert result["similar"] is None and "0 places to eat" not in report.to_markdown(result)
    assert any("Competition was not looked at" in w for w in result["warnings"])
    people_prompt = next(p for tag, _, p in backend.seen if tag == "people")
    assert "places to eat or drink: 0" not in people_prompt and "not mapped rather than absent" in people_prompt
    gyms = rv.review("A gym in Testland", zone="Old Town", kind="gym", use_osm=True, backend=backend, use_cache=False)
    assert gyms["similar"]["count"] == 18
    md = report.to_markdown(gyms)
    assert "18 gyms and sports counted within 800 m" in md and "treat it as a minimum" in md
    assert not any("Competition was not looked at" in w for w in gyms["warnings"])
    assert set(zone.KINDS.values()) == set(zone.CATEGORIES)

    def busy(req, timeout):
        if "nominatim" in req.full_url:
            return fake_osm(req, timeout)
        raise zone.ZoneError("busy")

    monkeypatch.setattr(zone, "_polite_request", busy)
    monkeypatch.setenv("FOLKSAY_CACHE_DIR", str(tmp_path / "empty"))  # no count kept from before
    soft = rv.review("A cafe in Testland", zone="Old Town", kind="eat", use_osm=True, backend=backend, use_cache=False)
    assert soft["similar"] is None and any("without area counts" in w for w in soft["warnings"]) and soft["report"]["blockers"]
    assert rv.review("A cafe in Testland", kind="nonsense", backend=backend, use_cache=False)["similar"] is None


def test_kind_alone_sends_nothing_to_a_map_service(backend, monkeypatch):
    def no_map(req, timeout):
        raise AssertionError("the area was sent to a map service without being asked: " + req.full_url)

    monkeypatch.setattr(zone, "_polite_request", no_map)
    result = rv.review("A gym in Testland", zone="Old Town", kind="gym", backend=backend, use_cache=False)
    assert result["similar"] is None and result["counts"] is None
