"""Phase 2 tests: PostgreSQL URL normalization, alert hysteresis & cooldown, and history downsampling."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.config import Settings
from app.database import build_engine
from app.notifier import dispatch_webhook
from tests.conftest import login_as


def test_database_url_portability_and_psycopg_driver():
    s_default = Settings(_env_file=None)
    assert s_default.database_url is None
    assert s_default.supabase_url is None
    assert s_default.supabase_publishable_key is None
    assert s_default.supabase_secret_key is None
    assert s_default.supabase_jwks_url is None

    s_empty = Settings(database_url="")
    assert s_empty.resolved_database_url() == "sqlite:///./core_cutters.db"

    s_pg_legacy = Settings(database_url="postgres://user:pass@db.example.com:5432/core")
    assert s_pg_legacy.resolved_database_url() == "postgresql+psycopg://user:pass@db.example.com:5432/core"

    s_supabase_pooler = Settings(
        _env_file=None,
        database_url="postgres://postgres.projref:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require",
    )
    assert (
        s_supabase_pooler.resolved_database_url()
        == "postgresql+psycopg://postgres.projref:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    )

    s_pg = Settings(database_url="postgresql://user:pass@db.example.com:5432/core")
    assert s_pg.resolved_database_url() == "postgresql+psycopg://user:pass@db.example.com:5432/core"

    pg_engine = build_engine(s_pg.resolved_database_url())
    assert pg_engine.dialect.name == "postgresql"
    assert pg_engine.dialect.driver == "psycopg"
    pg_engine.dispose()


def test_alert_hysteresis_and_cooldown_prevents_spam(client):
    operator_hdrs = login_as(client, "operator", "Operator@1234")
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")

    # Warm up 12 baseline packets for node_1
    base_ts = datetime.now(timezone.utc) - timedelta(minutes=5)
    for i in range(12):
        r = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_1",
                "is_simulated": False,
                "timestamp": (base_ts + timedelta(seconds=i * 3)).isoformat(),
                "readings": {
                    "mq4_adc": 620 + (i % 3) * 5,
                    "mq135_adc": 540 + (i % 2) * 4,
                    "mq2_adc": 580 + (i % 3) * 3,
                    "temp_c": 27.0,
                    "humidity_pct": 62.0,
                    "tilt_detected": False,
                    "accel_x": 0.01,
                    "accel_y": -0.01,
                    "accel_z": 1.0,
                    "gyro_x": 0.1,
                    "gyro_y": -0.1,
                    "gyro_z": 0.0,
                    "piezo_adc": 140 + (i % 4),
                    "hx711_raw": 124500 + (i % 5) * 10,
                    "distance_cm": 185.0 + (i % 2) * 0.2,
                },
            },
        )
        assert r.status_code == 201

    spike_readings = {
        "mq4_adc": 2650,
        "mq135_adc": 2200,
        "mq2_adc": 2400,
        "temp_c": 27.5,
        "humidity_pct": 63.0,
        "tilt_detected": False,
        "accel_x": 0.02,
        "accel_y": -0.02,
        "accel_z": 1.0,
        "gyro_x": 0.2,
        "gyro_y": -0.1,
        "gyro_z": 0.0,
        "piezo_adc": 145,
        "hx711_raw": 124520,
        "distance_cm": 185.1,
    }

    t1 = base_ts + timedelta(seconds=60)
    # 1st spike -> suppressed by 2-frame hysteresis
    r1 = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={"node_id": "node_1", "is_simulated": False, "timestamp": t1.isoformat(), "readings": spike_readings},
    )
    assert r1.status_code == 201
    assert r1.json()["risk_level"] == "CRITICAL"
    assert client.get("/api/v1/alerts", headers=viewer_hdrs).json() == []

    # 2nd consecutive spike -> alert created
    t2 = t1 + timedelta(seconds=5)
    r2 = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={"node_id": "node_1", "is_simulated": False, "timestamp": t2.isoformat(), "readings": spike_readings},
    )
    assert r2.status_code == 201
    alerts = client.get("/api/v1/alerts", headers=viewer_hdrs).json()
    assert len(alerts) == 1
    alert_id = alerts[0]["id"]

    # Resolve the alert, then send another spike 10s later -> suppressed by 60s cooldown
    assert (
        client.patch(
            f"/api/v1/alerts/{alert_id}",
            headers=operator_hdrs,
            json={"status": "RESOLVED", "resolution_note": "Ventilation boosted"},
        ).status_code
        == 200
    )
    t3 = t2 + timedelta(seconds=10)
    r3 = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Key": "core-cutters-dev-device-key"},
        json={"node_id": "node_1", "is_simulated": False, "timestamp": t3.isoformat(), "readings": spike_readings},
    )
    assert r3.status_code == 201
    assert len(client.get("/api/v1/alerts", headers=viewer_hdrs).json()) == 1

    # After 60s cooldown expires, consecutive spikes create a new alert
    t4 = t2 + timedelta(seconds=65)
    assert (
        client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={"node_id": "node_1", "is_simulated": False, "timestamp": t4.isoformat(), "readings": spike_readings},
        ).status_code
        == 201
    )
    assert len(client.get("/api/v1/alerts", headers=viewer_hdrs).json()) == 2


def test_webhook_cooldown_suppresses_rapid_duplicate_dispatch(monkeypatch):
    calls: list[str] = []

    class FakeResp:
        status_code = 200

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, **kwargs):
            calls.append(url)
            return FakeResp()

    monkeypatch.setattr("app.notifier.httpx.AsyncClient", FakeAsyncClient)

    cfg = {"enabled": True, "url": "https://ntfy.sh/test-topic", "format": "ntfy", "min_severity": "WARNING"}
    ok1, _ = asyncio.run(
        dispatch_webhook(
            cfg,
            title="Node 1 Critical",
            message="Gas elevated",
            severity="CRITICAL",
            node_id="node_1",
            is_simulated=False,
            org_id=1,
            metric_key="mq4_adc",
            cooldown_seconds=60,
        )
    )
    ok2, detail2 = asyncio.run(
        dispatch_webhook(
            cfg,
            title="Node 1 Critical",
            message="Gas elevated again",
            severity="CRITICAL",
            node_id="node_1",
            is_simulated=False,
            org_id=1,
            metric_key="mq4_adc",
            cooldown_seconds=60,
        )
    )
    assert ok1 is True
    assert ok2 is False
    assert "cooldown" in detail2
    assert len(calls) == 1


def test_historical_downsampling_buckets_long_ranges(client):
    viewer_hdrs = login_as(client, "viewer", "Viewer@1234")
    start = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)

    # Insert 6 packets spanning 2 hours (2 per 1m bucket at t=0s, t=20s, etc.)
    timestamps_and_vals = [
        (start, 500),
        (start + timedelta(seconds=20), 600),
        (start + timedelta(minutes=5), 700),
        (start + timedelta(minutes=5, seconds=20), 900),
        (start + timedelta(minutes=90), 550),
        (start + timedelta(minutes=90, seconds=20), 650),
    ]
    for ts, mq2 in timestamps_and_vals:
        r = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Key": "core-cutters-dev-device-key"},
            json={
                "node_id": "node_2",
                "is_simulated": False,
                "timestamp": ts.isoformat(),
                "readings": {"mq2_adc": mq2, "temp_c": None, "humidity_pct": None},
            },
        )
        assert r.status_code == 201

    raw_rows = client.get("/api/v1/telemetry/history?node_id=node_2&bucket=raw", headers=viewer_hdrs).json()
    assert len(raw_rows) == 6

    auto_rows = client.get("/api/v1/telemetry/history?node_id=node_2&hours=3&bucket=auto", headers=viewer_hdrs).json()
    assert len(auto_rows) == 3
    assert auto_rows[0]["readings"]["mq2_adc"] == 550.0
    assert auto_rows[1]["readings"]["mq2_adc"] == 800.0
    assert auto_rows[2]["readings"]["mq2_adc"] == 600.0
    assert auto_rows[0]["explainability"]["downsampled_bucket"] == "1m"
    assert auto_rows[0]["explainability"]["sample_count"] == 2

    hourly = client.get("/api/v1/telemetry/history?node_id=node_2&bucket=1h", headers=viewer_hdrs).json()
    assert len(hourly) == 2
    assert hourly[0]["explainability"]["downsampled_bucket"] == "1h"
