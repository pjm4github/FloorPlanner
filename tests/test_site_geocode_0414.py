"""0414 -- online geocoding of a street address + the bespoke Site dialog
(address + lat/lon + North, an opt-in online lookup). NO real network: the
geocoder's urlopen is mocked, and the dialog's geocode is monkeypatched.
"""
import json

import pytest

from floorplanner import geocode as gc


class _FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# -- the geocoder -----------------------------------------------------------
def test_geocode_parses_a_match(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=0):
        seen["url"] = req.full_url
        seen["ua"] = dict(req.header_items())
        return _FakeResp([{"lat": "43.0731", "lon": "-89.4012",
                           "display_name": "Madison, WI, USA"}])

    monkeypatch.setattr(gc.urllib.request, "urlopen", fake_urlopen)
    lat, lon, name = gc.geocode("Madison WI")
    assert abs(lat - 43.0731) < 1e-6 and abs(lon + 89.4012) < 1e-6
    assert "Madison" in name
    assert "nominatim" in seen["url"]
    # only a generic User-Agent, no personal data
    assert any("FloorPlanner" in str(v) for v in seen["ua"].values())


def test_geocode_empty_address():
    with pytest.raises(gc.GeocodeError):
        gc.geocode("   ")


def test_geocode_no_match(monkeypatch):
    monkeypatch.setattr(gc.urllib.request, "urlopen",
                        lambda req, timeout=0: _FakeResp([]))
    with pytest.raises(gc.GeocodeError, match="No match"):
        gc.geocode("nowhere zzz")


def test_geocode_network_error(monkeypatch):
    def boom(req, timeout=0):
        raise gc.urllib.error.URLError("down")

    monkeypatch.setattr(gc.urllib.request, "urlopen", boom)
    with pytest.raises(gc.GeocodeError, match="no network"):
        gc.geocode("123 Main St")


# -- the dialog -------------------------------------------------------------
def test_dialog_accept_writes_all_fields(qapp):
    from floorplanner.site_dialog import SiteDialog
    dlg = SiteDialog({"street": "1 A St", "city": "Madison", "state": "WI",
                      "zip": "53703", "lat": 43.07, "lon": -89.4,
                      "north_deg": 30.0})
    dlg.accept()
    r = dlg.result_site()
    assert r["street"] == "1 A St" and r["city"] == "Madison"
    assert abs(r["lat"] - 43.07) < 1e-6 and abs(r["north_deg"] - 30.0) < 1e-6


def test_dialog_lookup_fills_latlon(qapp, monkeypatch):
    from floorplanner.site_dialog import SiteDialog
    monkeypatch.setattr("floorplanner.geocode.geocode",
                        lambda addr, timeout=8.0: (10.0, 20.0, "Somewhere"))
    dlg = SiteDialog({"street": "1 A St", "city": "Madison"})
    dlg._do_lookup()
    assert abs(dlg.lat.value() - 10.0) < 1e-6
    assert abs(dlg.lon.value() - 20.0) < 1e-6


def test_open_site_dialog_merges_and_keeps_pos(win, monkeypatch):
    from floorplanner import site_dialog
    win._site = {"pos": [50.0, 60.0], "north_deg": 0.0}

    def fake_exec(self):
        self.street.setText("9 B Rd")
        self.city.setText("Madison")
        self.lat.setValue(1.0)
        self.lon.setValue(2.0)
        self.north.setValue(15.0)
        self.accept()
        return 1

    monkeypatch.setattr(site_dialog.SiteDialog, "exec", fake_exec)
    site_dialog.open_site_dialog(win)
    assert win._site["pos"] == [50.0, 60.0]          # arrow position kept
    assert win._site["street"] == "9 B Rd"
    assert abs(win._site["lat"] - 1.0) < 1e-6
    assert abs(win._site["north_deg"] - 15.0) < 1e-6


def test_empty_address_lines_are_dropped(win, monkeypatch):
    from floorplanner import site_dialog
    win._site = {}

    def fake_exec(self):
        self.lat.setValue(1.0)
        self.lon.setValue(2.0)
        self.accept()
        return 1

    monkeypatch.setattr(site_dialog.SiteDialog, "exec", fake_exec)
    site_dialog.open_site_dialog(win)
    assert "street" not in win._site and "city" not in win._site
    assert abs(win._site["lat"] - 1.0) < 1e-6


def test_address_round_trips_and_validates(win):
    from floorplanner.design.validate import check
    win._site = {"street": "1 A St", "city": "Madison", "state": "WI",
                 "zip": "53703", "lat": 43.07, "lon": -89.4, "north_deg": 30.0}
    doc = win.design_document()
    assert doc["site"]["street"] == "1 A St"
    assert not check(doc, deep=True)
