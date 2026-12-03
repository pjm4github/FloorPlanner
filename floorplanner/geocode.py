"""0414: look up a street address's latitude / longitude ONLINE, via OpenStreet-
Map's Nominatim service. Opt-in -- only the Site dialog's "Look up online" button
calls it -- with no API key, a generic application User-Agent (never the user's
name or email), and ONLY the typed address leaving the app. Every failure (no
network, a timeout, no match, a bad response) is surfaced as one `GeocodeError`.

Chosen over a bundled offline city/ZIP catalogue on Patrick's call (2026-12-03):
a live lookup, nothing to ship or maintain.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# A generic application identifier, as Nominatim's usage policy asks for -- and
# deliberately carrying NO personal data (the user's address is the only user
# datum that leaves the app, and only because they asked for the lookup).
USER_AGENT = "FloorPlanner/1.0 (site-location geocoder)"


class GeocodeError(Exception):
    """Any reason the address could not be turned into a lat/lon."""


def geocode(address, timeout=8.0):
    """Return (lat, lon, display_name) for `address`, or raise `GeocodeError`.

    Sends only the address string to Nominatim. `display_name` is the match the
    service resolved, for the user to sanity-check."""
    q = (address or "").strip()
    if not q:
        raise GeocodeError("Enter an address first.")
    params = urllib.parse.urlencode({"q": q, "format": "json", "limit": 1})
    req = urllib.request.Request(
        f"{NOMINATIM_URL}?{params}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 -- fixed https host
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GeocodeError(f"Lookup failed (no network?): {exc}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise GeocodeError("Unexpected response from the geocoder.") from exc
    if not data:
        raise GeocodeError("No match for that address.")
    top = data[0]
    try:
        return float(top["lat"]), float(top["lon"]), str(top.get("display_name", q))
    except (KeyError, ValueError, TypeError) as exc:
        raise GeocodeError("Unexpected response from the geocoder.") from exc
