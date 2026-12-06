"""Surface atmospheric weather & barometric pressure correlation via Open-Meteo."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
import httpx

from ..config import get_settings
from ..models import User
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/environment", tags=["Surface Weather & Environment"])

CACHE_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "surface_weather_cache.json"
_MEMORY_CACHE: dict[str, Any] | None = None
_DEFAULT_BASELINE_HPA = 1013.25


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
    if CACHE_PATH.is_file():
        try:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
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
async def get_surface_weather(_: User = Depends(get_current_user)):
    """Fetch live Open-Meteo barometric weather (keyless) with offline cache fallback."""
    global _MEMORY_CACHE
    settings = get_settings()
    lat = settings.open_meteo_latitude
    lon = settings.open_meteo_longitude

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
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            CACHE_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except Exception:
            pass
        return result
    except Exception:
        cached = _load_cached_fallback(lat, lon)
        cached["source"] = "offline_cached_baseline"
        cached["live"] = False
        return cached
