"""Surface atmospheric weather, air quality (Open-Meteo), and USGS regional seismic feeds (zero API key)."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import time
from typing import Any

from fastapi import APIRouter, Depends, Query
import httpx

from ..config import get_settings, is_serverless_readonly
from ..models import User
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/environment", tags=["Surface Weather & Environment"])

CACHE_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "surface_weather_cache.json"
SERVERLESS_CACHE_PATH = Path("/tmp/surface_weather_cache.json")


def _active_cache_write_path() -> Path:
    return SERVERLESS_CACHE_PATH if is_serverless_readonly() else CACHE_PATH
_MEMORY_CACHE: dict[str, Any] | None = None
_TTL_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_ENV_CACHE_TTL_SECONDS = 420.0  # 7-minute cache window
_DEFAULT_BASELINE_HPA = 1013.25


def reset_environment_cache() -> None:
    """Clear TTL environment caches (primarily for isolated unit tests)."""
    _TTL_CACHE.clear()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * r * math.asin(min(1.0, math.sqrt(a))), 2)


def _correlate_methane_risk(pressure_hpa: float, rain_mm: float, ref_hpa: float) -> dict[str, Any]:
    """Correlate surface barometric pressure drops with underground CH4 outgassing risk."""
    drop_hpa = round(ref_hpa - pressure_hpa, 2)
    if pressure_hpa < 1005.0 or drop_hpa >= 4.0:
        risk = "ELEVATED"
        advisory = (
            "Surface barometric trough detected: declining atmospheric pressure encourages "
            "goaf methane (CH4) migration into active headings. Increase Node 1/Node 2 airflow."
        )
    elif pressure_hpa < 1010.0 or drop_hpa >= 2.0:
        risk = "MODERATE"
        advisory = "Mild barometric decline observed; monitor MQ-4 trend slopes across shifts."
    else:
        risk = "LOW"
        advisory = "Stable surface barometric pressure; nominal atmospheric overburden confinement."

    seepage_risk = "ELEVATED" if rain_mm >= 2.0 else "LOW"
    return {
        "barometric_drop_hpa": drop_hpa,
        "methane_outgassing_risk": risk,
        "rainfall_seepage_risk": seepage_risk,
        "advisory": advisory,
    }


def _load_cached_fallback(lat: float, lon: float) -> dict[str, Any]:
    global _MEMORY_CACHE
    if _MEMORY_CACHE is not None:
        return dict(_MEMORY_CACHE)
    for candidate in (SERVERLESS_CACHE_PATH, CACHE_PATH):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "surface_pressure_hpa" in data:
                    return data
            except Exception:
                pass
    corr = _correlate_methane_risk(1009.4, 0.0, _DEFAULT_BASELINE_HPA)
    return {
        "source": "offline_cached_baseline",
        "live": False,
        "latitude": lat,
        "longitude": lon,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "temperature_c": 29.4,
        "humidity_pct": 64.0,
        "surface_pressure_hpa": 1009.4,
        "rainfall_mm": 0.0,
        **corr,
    }


@router.get("/surface-weather")
async def get_surface_weather(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    _: User = Depends(get_current_user),
):
    """Fetch live Open-Meteo barometric weather (keyless) with offline cache fallback."""
    global _MEMORY_CACHE
    settings = get_settings()
    resolved_lat = settings.open_meteo_latitude if lat is None else lat
    resolved_lon = settings.open_meteo_longitude if lon is None else lon
    lat = resolved_lat
    lon = resolved_lon

    prev_hpa = (
        float(_MEMORY_CACHE["surface_pressure_hpa"])
        if _MEMORY_CACHE and "surface_pressure_hpa" in _MEMORY_CACHE
        else _DEFAULT_BASELINE_HPA
    )

    try:
        async with httpx.AsyncClient(timeout=3.5) as client:
            resp = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,surface_pressure,rain",
                    "timezone": "UTC",
                },
            )
            resp.raise_for_status()
            payload = resp.json()
        cur = payload.get("current", {})
        pressure = float(cur.get("surface_pressure", _DEFAULT_BASELINE_HPA))
        temp = float(cur.get("temperature_2m", 28.0))
        humidity = float(cur.get("relative_humidity_2m", 60.0))
        rain = float(cur.get("rain", 0.0))
        corr = _correlate_methane_risk(pressure, rain, prev_hpa)
        result = {
            "source": "open-meteo",
            "live": True,
            "latitude": lat,
            "longitude": lon,
            "observed_at": str(cur.get("time") or datetime.now(timezone.utc).isoformat()),
            "temperature_c": round(temp, 1),
            "humidity_pct": round(humidity, 1),
            "surface_pressure_hpa": round(pressure, 2),
            "rainfall_mm": round(rain, 2),
            **corr,
        }
        _MEMORY_CACHE = dict(result)
        try:
            write_path = _active_cache_write_path()
            write_path.parent.mkdir(parents=True, exist_ok=True)
            write_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except Exception:
            pass
        return result
    except Exception:
        cached = _load_cached_fallback(lat, lon)
        cached["source"] = "offline_cached_baseline"
        cached["live"] = False
        return cached


async def _fetch_surface_conditions_data(lat: float, lon: float) -> dict[str, Any]:
    cache_key = ("surface_conditions", round(lat, 3), round(lon, 3))
    now_m = time.monotonic()
    hit = _TTL_CACHE.get(cache_key)
    if hit is not None and (now_m - hit[0]) < _ENV_CACHE_TTL_SECONDS:
        return {**hit[1], "cached": True}

    prev_hpa = (
        float(_MEMORY_CACHE["surface_pressure_hpa"])
        if _MEMORY_CACHE and "surface_pressure_hpa" in _MEMORY_CACHE
        else _DEFAULT_BASELINE_HPA
    )

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            wx_coro = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,surface_pressure,rain,wind_speed_10m",
                    "timezone": "UTC",
                },
            )
            aq_coro = client.get(
                "https://air-quality-api.open-meteo.com/v1/air-quality",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "carbon_monoxide,pm2_5,pm10",
                    "timezone": "UTC",
                },
            )
            wx_resp, aq_resp = await asyncio.gather(wx_coro, aq_coro, return_exceptions=True)

        if isinstance(wx_resp, Exception):
            raise wx_resp
        wx_resp.raise_for_status()
        wx_cur = wx_resp.json().get("current", {})

        aq_cur: dict[str, Any] = {}
        if not isinstance(aq_resp, Exception) and aq_resp.status_code == 200:
            aq_cur = aq_resp.json().get("current", {})

        pressure = float(wx_cur.get("surface_pressure", _DEFAULT_BASELINE_HPA))
        temp = float(wx_cur.get("temperature_2m", 28.0))
        humidity = float(wx_cur.get("relative_humidity_2m", 60.0))
        rain = float(wx_cur.get("rain", 0.0))
        wind = float(wx_cur.get("wind_speed_10m", 0.0))
        co_ug = aq_cur.get("carbon_monoxide")
        pm25 = aq_cur.get("pm2_5")
        pm10 = aq_cur.get("pm10")

        corr = _correlate_methane_risk(pressure, rain, prev_hpa)
        result = {
            "source": "open-meteo + open-meteo-air-quality",
            "live": True,
            "cached": False,
            "latitude": lat,
            "longitude": lon,
            "observed_at": str(wx_cur.get("time") or datetime.now(timezone.utc).isoformat()),
            "temperature_c": round(temp, 1),
            "humidity_pct": round(humidity, 1),
            "surface_pressure_hpa": round(pressure, 2),
            "rainfall_mm": round(rain, 2),
            "wind_speed_kmh": round(wind, 1),
            "air_quality": {
                "co_ug_m3": round(float(co_ug), 1) if isinstance(co_ug, (int, float)) else None,
                "pm2_5_ug_m3": round(float(pm25), 1) if isinstance(pm25, (int, float)) else None,
                "pm10_ug_m3": round(float(pm10), 1) if isinstance(pm10, (int, float)) else None,
            },
            **corr,
        }
        _TTL_CACHE[cache_key] = (now_m, result)
        return result
    except Exception:
        fallback = _load_cached_fallback(lat, lon)
        return {
            **fallback,
            "source": "offline_cached_baseline",
            "live": False,
            "cached": True,
            "wind_speed_kmh": fallback.get("wind_speed_kmh", 0.0),
            "air_quality": {"co_ug_m3": None, "pm2_5_ug_m3": None, "pm10_ug_m3": None},
        }


async def _fetch_regional_seismic_data(
    lat: float,
    lon: float,
    radius_km: float = 300.0,
    days: int = 7,
) -> dict[str, Any]:
    cache_key = ("regional_seismic", round(lat, 3), round(lon, 3), round(radius_km, 1), days)
    now_m = time.monotonic()
    hit = _TTL_CACHE.get(cache_key)
    if hit is not None and (now_m - hit[0]) < _ENV_CACHE_TTL_SECONDS:
        return {**hit[1], "cached": True}

    start_date = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(
                "https://earthquake.usgs.gov/fdsnws/event/1/query",
                params={
                    "format": "geojson",
                    "latitude": lat,
                    "longitude": lon,
                    "maxradiuskm": radius_km,
                    "starttime": start_date,
                    "orderby": "time",
                    "limit": 15,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        features = data.get("features", [])
        events: list[dict[str, Any]] = []
        for feat in features:
            props = feat.get("properties", {})
            coords = feat.get("geometry", {}).get("coordinates", [])
            ev_lon = float(coords[0]) if len(coords) >= 2 else lon
            ev_lat = float(coords[1]) if len(coords) >= 2 else lat
            depth_km = float(coords[2]) if len(coords) >= 3 else 0.0
            dist_km = _haversine_km(lat, lon, ev_lat, ev_lon)
            t_ms = props.get("time")
            ts_iso = (
                datetime.fromtimestamp(t_ms / 1000.0, tz=timezone.utc).isoformat()
                if isinstance(t_ms, (int, float))
                else datetime.now(timezone.utc).isoformat()
            )
            events.append(
                {
                    "id": str(feat.get("id", "")),
                    "magnitude": props.get("mag"),
                    "place": str(props.get("place") or "Regional event"),
                    "depth_km": round(depth_km, 1),
                    "distance_km": dist_km,
                    "timestamp": ts_iso,
                }
            )
        events.sort(key=lambda item: item["distance_km"])
        nearest = events[0] if events else None
        advisory = (
            f"Nearest USGS tremor M{nearest['magnitude']} at {nearest['distance_km']} km "
            f"({nearest['place']}) — compare against underground piezo timing to separate tectonic vs strata cracks."
            if nearest is not None
            else f"No USGS regional tremors recorded within {int(radius_km)} km over the last {days} days."
        )
        result = {
            "source": "usgs_earthquake_geojson",
            "live": True,
            "cached": False,
            "latitude": lat,
            "longitude": lon,
            "radius_km": radius_km,
            "lookback_days": days,
            "event_count": len(events),
            "nearest_event": nearest,
            "events": events[:5],
            "tectonic_advisory": advisory,
        }
        _TTL_CACHE[cache_key] = (now_m, result)
        return result
    except Exception:
        return {
            "source": "offline_cached_baseline",
            "live": False,
            "cached": False,
            "latitude": lat,
            "longitude": lon,
            "radius_km": radius_km,
            "lookback_days": days,
            "event_count": 0,
            "nearest_event": None,
            "events": [],
            "tectonic_advisory": "USGS seismic feed unavailable (isolated/offline mine network); relying on local underground piezo array.",
        }


@router.get("/surface-conditions")
async def get_surface_conditions(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    _: User = Depends(get_current_user),
):
    """Fetch TTL-cached Open-Meteo surface barometric weather, precipitation, and air quality (no API key)."""
    settings = get_settings()
    resolved_lat = settings.mine_latitude if lat is None else lat
    resolved_lon = settings.mine_longitude if lon is None else lon
    return await _fetch_surface_conditions_data(resolved_lat, resolved_lon)


@router.get("/regional-seismic")
async def get_regional_seismic(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    radius_km: float = Query(default=300.0, ge=10.0, le=1000.0),
    days: int = Query(default=7, ge=1, le=30),
    _: User = Depends(get_current_user),
):
    """Fetch TTL-cached USGS regional earthquake GeoJSON events within radius_km (no API key)."""
    settings = get_settings()
    resolved_lat = settings.mine_latitude if lat is None else lat
    resolved_lon = settings.mine_longitude if lon is None else lon
    return await _fetch_regional_seismic_data(resolved_lat, resolved_lon, radius_km=radius_km, days=days)


@router.get("/summary")
async def get_environment_summary(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    _: User = Depends(get_current_user),
):
    """Combined Open-Meteo barometric/air-quality + USGS regional seismic summary."""
    settings = get_settings()
    resolved_lat = settings.mine_latitude if lat is None else lat
    resolved_lon = settings.mine_longitude if lon is None else lon
    surface, seismic = await asyncio.gather(
        _fetch_surface_conditions_data(resolved_lat, resolved_lon),
        _fetch_regional_seismic_data(resolved_lat, resolved_lon, radius_km=300.0, days=7),
    )
    return {
        "source": f"{surface['source']} | {seismic['source']}",
        "live": bool(surface.get("live") or seismic.get("live")),
        "cached": bool(surface.get("cached") and seismic.get("cached")),
        "latitude": resolved_lat,
        "longitude": resolved_lon,
        "surface_conditions": surface,
        "regional_seismic": seismic,
    }
