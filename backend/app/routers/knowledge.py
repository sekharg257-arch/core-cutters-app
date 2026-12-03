"""Knowledge Hub: sensor references, official MediaWiki API lookup, and GitHub links."""

from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
import httpx

from ..models import User
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/knowledge", tags=["Knowledge Hub"])

CURATED_DOCS = [
    {
        "id": "node1-spec",
        "category": "Hardware",
        "title": "Node 1 — Full Underground Structural & Gas Node",
        "summary": "ESP32 controller with MQ-4 (CH4), MQ-135 (air quality), MQ-2 (flammable gas), DHT11, SW-520D tilt switch, MPU6050 6-axis IMU, piezoelectric disc, HX711 load-cell ADC, ultrasonic sensor, LED, and buzzer.",
        "notes": "MQ sensors output raw ADC counts (0–4095) and require physical gas calibration before reporting ppm.",
    },
    {
        "id": "node2-spec",
        "category": "Hardware",
        "title": "Node 2 — Environmental Monitoring Node (DHT11 Offline Handling)",
        "summary": "ESP32 controller with MQ-2, DHT11, LED, and buzzer. Missing DHT11 is reported explicitly as SENSOR_OFFLINE without fabricated readings.",
        "notes": "Once replacement DHT11 is installed, toggle dht11 from SENSOR_OFFLINE to ACTIVE in Hardware & Config.",
    },
    {
        "id": "rpi5-gateway",
        "category": "Architecture",
        "title": "Central Gateway — Raspberry Pi 5 Offline-First Edge",
        "summary": "Receives ESP32 JSON packets via Wi-Fi HTTP or Serial/LoRa bridge (gateway/rpi5_serial_bridge.py), buffers packets locally in SQLite when offline, and syncs to the cloud API.",
        "notes": "Duplicate packets are ignored via packet_seq idempotency.",
    },
    {
        "id": "ml-ensemble",
        "category": "ML & Safety",
        "title": "Multi-Sensor Anomaly Ensemble & Safety Disclaimer",
        "summary": "Combines NumPy Isolation Forest, PCA Correlation Residual, and Temporal Rate-of-Change Modified Z-Score across healthy active channels.",
        "notes": "Research & monitoring prototype only; never certified for life-safety decisions and cannot predict exact mine collapse timing.",
    },
]

EXTERNAL_RESOURCES = [
    {
        "title": "Espressif ESP32 Official Documentation",
        "url": "https://docs.espressif.com/projects/esp-idf/en/latest/esp32/",
        "source": "Espressif Systems",
    },
    {
        "title": "Raspberry Pi 5 Hardware & Linux Documentation",
        "url": "https://www.raspberrypi.com/documentation/computers/raspberry-pi-5.html",
        "source": "Raspberry Pi Ltd",
    },
    {
        "title": "FastAPI Official Documentation",
        "url": "https://fastapi.tiangolo.com/",
        "source": "FastAPI",
    },
    {
        "title": "Wikipedia MediaWiki REST API",
        "url": "https://en.wikipedia.org/api/rest_v1/",
        "source": "Wikimedia Foundation",
    },
]


@router.get("/docs")
def get_knowledge_docs(_: User = Depends(get_current_user)):
    return {
        "curated": CURATED_DOCS,
        "external_links": EXTERNAL_RESOURCES,
        "disclaimer": "Educational and engineering reference links only — not certified mine safety guidance.",
    }


@router.get("/wikipedia")
async def search_wikipedia_summary(
    topic: str = Query(min_length=2, max_length=100),
    _: User = Depends(get_current_user),
):
    """Fetch a short cited summary via the official Wikipedia MediaWiki REST API."""
    encoded = quote(topic.strip().replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded}"
    retrieved_at = datetime.now(timezone.utc).isoformat()
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(
                url,
                headers={"User-Agent": "CORE-CUTTERS-KnowledgeHub/2.0 (Educational Engineering App)"},
            )
        if resp.status_code == 200:
            data = resp.json()
            return {
                "found": True,
                "title": data.get("title", topic),
                "summary": data.get("extract", ""),
                "source_url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
                "source": "Wikipedia (MediaWiki REST API)",
                "retrieved_at": retrieved_at,
                "disclaimer": "General reference summary from Wikipedia; verify against certified mining standards.",
            }
        return {
            "found": False,
            "title": topic,
            "summary": f"No exact Wikipedia summary page found (HTTP {resp.status_code}).",
            "source_url": f"https://en.wikipedia.org/wiki/Special:Search?search={quote(topic.strip())}",
            "source": "Wikipedia",
            "retrieved_at": retrieved_at,
            "disclaimer": "General reference only.",
        }
    except Exception:
        return {
            "found": False,
            "title": topic,
            "summary": "Wikipedia API is currently unreachable from this network/environment.",
            "source_url": f"https://en.wikipedia.org/wiki/Special:Search?search={quote(topic.strip())}",
            "source": "Wikipedia",
            "retrieved_at": retrieved_at,
            "disclaimer": "Offline fallback — connect internet to fetch live Wikipedia summaries.",
        }
