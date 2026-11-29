"""SAARTHI RAASTA: find a place, get a route, and keep the family in the loop while someone travels.

Free, no card:
- Place search: Photon (OpenStreetMap, komoot), biased to where you are; Nominatim as backup.
- Routes: openrouteservice when you add its free key (best walking/two-wheeler routes); otherwise the free
  OpenStreetMap routers at routing.openstreetmap.de. Live traffic: hand the trip to Google Maps with one tap.
- The map itself is drawn in the browser (MapLibre + OpenFreeMap tiles).

Privacy: only the latest position of an active trip is kept, only shared with the owner when the traveller has
agreed (Ghar consent), and it's wiped when the trip ends.
"""

from __future__ import annotations

import os
import secrets
import time

import httpx

import store
import vault

UA = {"User-Agent": "SAARTHI-family-assistant/0.9 (babriteast@gmail.com)"}
ORS = "https://api.openrouteservice.org"
OSM_ROUTER = "https://routing.openstreetmap.de/routed-{kind}/route/v1/driving/{a};{b}"
PROFILES = {"drive": ("driving-car", "car"), "bike": ("driving-car", "car"), "walk": ("foot-walking", "foot")}

# our turn codes (same as openrouteservice): 0 left, 1 right, 2 sharp left, 3 sharp right, 4 slight left,
# 5 slight right, 6 straight, 7 roundabout, 8 exit roundabout, 9 u-turn, 10 arrive, 11 depart, 12 keep left, 13 keep right
OSRM_MOD = {"left": 0, "right": 1, "sharp left": 2, "sharp right": 3, "slight left": 4, "slight right": 5,
            "straight": 6, "uturn": 9}


class RaastaError(Exception):
    pass


def ors_key() -> str:
    return os.getenv("ORS_API_KEY", "") or (vault.get("ors") or {}).get("key", "")


def save_key(key: str | None) -> None:
    vault.put("ors", {"key": key.strip()} if key else None)


# ------------------------------------------------------------------ places

async def search(q: str, lat: float | None, lng: float | None) -> list[dict]:
    params = {"q": q, "limit": 6, "lang": "en"}
    if lat is not None and lng is not None:
        params.update(lat=lat, lon=lng, location_bias_scale=0.4)
    out = []
    async with httpx.AsyncClient(timeout=12, headers=UA) as c:
        try:
            r = await c.get("https://photon.komoot.io/api/", params=params)
            for f in r.json().get("features", []):
                p, (x, y) = f["properties"], f["geometry"]["coordinates"]
                where = ", ".join(v for v in (p.get("street"), p.get("district") or p.get("locality"), p.get("city"), p.get("state")) if v)
                out.append({"name": p.get("name") or p.get("street") or q, "where": where, "lat": y, "lng": x})
        except Exception:
            pass
        if not out:  # backup: Nominatim (OpenStreetMap's own search; India only)
            try:
                r = await c.get("https://nominatim.openstreetmap.org/search",
                                params={"q": q, "format": "jsonv2", "limit": 5, "countrycodes": "in"})
                for p in r.json():
                    parts = p.get("display_name", "").split(", ")
                    out.append({"name": parts[0], "where": ", ".join(parts[1:4]), "lat": float(p["lat"]), "lng": float(p["lon"])})
            except Exception:
                pass
    return out


# ------------------------------------------------------------------ routes

async def route(a: tuple[float, float], b: tuple[float, float], mode: str) -> dict:
    """a, b are (lat, lng). Returns {geometry: [[lng,lat],...], distance m, duration s, steps, source}."""
    prof, kind = PROFILES.get(mode, PROFILES["drive"])
    key = ors_key()
    if key:
        try:
            return await _ors(a, b, prof, key)
        except RaastaError:
            pass
    return await _osrm(a, b, kind)


async def _ors(a, b, prof, key) -> dict:
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"{ORS}/v2/directions/{prof}/geojson", headers={"Authorization": key},
                         json={"coordinates": [[a[1], a[0]], [b[1], b[0]]], "instructions": True, "units": "m"})
    if r.status_code != 200:
        raise RaastaError(f"openrouteservice {r.status_code}")
    f = r.json()["features"][0]
    seg = f["properties"]["segments"][0] if f["properties"].get("segments") else {"steps": []}
    steps = [{"type": s["type"], "name": "" if s.get("name") in (None, "-") else s["name"], "distance": s["distance"],
              "duration": s["duration"], "at": s["way_points"][0], "exit": s.get("exit_number")} for s in seg["steps"]]
    summ = f["properties"]["summary"]
    return {"geometry": f["geometry"]["coordinates"], "distance": summ.get("distance", 0), "duration": summ.get("duration", 0),
            "steps": steps, "source": "openrouteservice"}


async def _osrm(a, b, kind) -> dict:
    url = OSM_ROUTER.format(kind=kind, a=f"{a[1]},{a[0]}", b=f"{b[1]},{b[0]}")
    async with httpx.AsyncClient(timeout=20, headers=UA) as c:
        r = await c.get(url, params={"overview": "full", "geometries": "geojson", "steps": "true"})
    j = r.json() if r.status_code == 200 else {}
    if j.get("code") != "Ok" or not j.get("routes"):
        raise RaastaError("No route found between these places")
    rt = j["routes"][0]
    geom = rt["geometry"]["coordinates"]
    steps, idx = [], 0
    for leg in rt["legs"]:
        for s in leg["steps"]:
            m = s["maneuver"]
            t, mod = m.get("type"), m.get("modifier", "straight")
            code = (11 if t == "depart" else 10 if t == "arrive" else 7 if t in ("roundabout", "rotary") else
                    8 if t in ("exit roundabout", "exit rotary") else 12 if (t == "fork" and "left" in mod) else
                    13 if (t == "fork" and "right" in mod) else OSRM_MOD.get(mod, 6))
            # where this step starts on the line: nearest geometry index to the manoeuvre point
            loc = m["location"]
            best = min(range(idx, len(geom)), key=lambda i: (geom[i][0] - loc[0]) ** 2 + (geom[i][1] - loc[1]) ** 2, default=idx)
            idx = best
            steps.append({"type": code, "name": s.get("name") or "", "distance": s["distance"], "duration": s["duration"],
                          "at": best, "exit": m.get("exit")})
    return {"geometry": geom, "distance": rt["distance"], "duration": rt["duration"], "steps": steps, "source": "openstreetmap"}


# ------------------------------------------------------------------ trips (family safety)

def start_trip(uid: int, dest: dict, mode: str, distance: float, duration: float) -> dict:
    store.q("UPDATE trips SET status = 'ended', lat = NULL, lng = NULL WHERE user_id = ? AND status = 'active'", (uid,), fetch=False)
    tid = secrets.token_urlsafe(10)
    now = int(time.time())
    store.q("""INSERT INTO trips (id, user_id, dest, dest_lat, dest_lng, mode, distance, eta, status, started, updated, moved_at, flags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, '')""",
            (tid, uid, dest["name"][:120], dest["lat"], dest["lng"], mode, int(distance), now + int(duration), now, now, now), fetch=False)
    return trip(tid)


def trip(tid: str) -> dict | None:
    return store.q("SELECT t.*, u.name, u.role FROM trips t JOIN users u ON u.id = t.user_id WHERE t.id = ?", (tid,), one=True)


def ping(tid: str, lat: float, lng: float, speed: float | None, remaining: float | None, eta_s: float | None) -> dict:
    t = trip(tid)
    if not t or t["status"] != "active":
        return t or {}
    now = int(time.time())
    moved = t["moved_at"]
    if t["lat"] is None or _dist(t["lat"], t["lng"], lat, lng) > 60:
        moved = now
    store.q("""UPDATE trips SET lat = ?, lng = ?, speed = ?, remaining = ?, eta = ?, updated = ?, moved_at = ? WHERE id = ?""",
            (lat, lng, speed, int(remaining) if remaining is not None else None,
             now + int(eta_s) if eta_s is not None else t["eta"], now, moved, tid), fetch=False)
    return trip(tid)


def finish(tid: str, status: str) -> dict | None:
    store.q("UPDATE trips SET status = ?, lat = NULL, lng = NULL, speed = NULL, updated = ? WHERE id = ?",
            (status, int(time.time()), tid), fetch=False)
    return trip(tid)


def flag(tid: str, f: str) -> bool:
    """Mark that an alert was sent (once per trip). True if it's new."""
    t = trip(tid)
    if not t or f in (t["flags"] or "").split(","):
        return False
    store.q("UPDATE trips SET flags = ? WHERE id = ?", (((t["flags"] or "") + "," + f).strip(","), tid), fetch=False)
    return True


def active(role: str | None = None) -> list[dict]:
    sql = "SELECT t.*, u.name, u.role FROM trips t JOIN users u ON u.id = t.user_id WHERE t.status = 'active'"
    return store.q(sql + (" AND u.role = ?" if role else ""), (role,) if role else ())


def _dist(a_lat, a_lng, b_lat, b_lng) -> float:
    from math import asin, cos, radians, sin, sqrt
    dlat, dlng = radians(b_lat - a_lat), radians(b_lng - a_lng)
    h = sin(dlat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(dlng / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def maps_link(lat: float, lng: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lng:.6f}"


# ------------------------------------------------------------------ auto fare (Kavach on the road)

def fare(km: float) -> dict:
    """A rough guide only. Rates are the owner's setting (Raasta panel); defaults are deliberately wide."""
    lo, hi, minimum = (float(x) for x in (store.setting("fare_rates") or "15,22,40").split(","))
    return {"low": max(minimum, round(km * lo / 10) * 10), "high": max(minimum + 20, round(km * hi / 10) * 10),
            "rates": [lo, hi, minimum]}
