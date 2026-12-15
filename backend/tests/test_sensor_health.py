"""Tests for validation and per-sensor health classification."""

from datetime import datetime, timedelta, timezone

from app.sensor_health import DEFAULT_SENSOR_STATUS, evaluate_sensor_health


def _valid_node1_readings() -> dict:
    return {
        "mq4_adc": 620,
        "mq135_adc": 540,
        "mq2_adc": 580,
        "temp_c": 28.5,
        "humidity_pct": 63.0,
        "tilt_detected": False,
        "accel_x": 0.01,
        "accel_y": -0.02,
        "accel_z": 1.0,
        "gyro_x": 0.1,
        "gyro_y": -0.1,
        "gyro_z": 0.0,
        "piezo_adc": 140,
        "hx711_raw": 124500,
        "distance_cm": 185.0,
    }


def test_node1_all_sensors_good():
    now = datetime.now(timezone.utc)
    res = evaluate_sensor_health(
        node_id="node_1",
        readings=_valid_node1_readings(),
        sensor_config=DEFAULT_SENSOR_STATUS["node_1"],
        timestamp=now,
        now=now,
    )
    assert res["summary"]["counts"].get("GOOD") == 9
    assert res["summary"]["is_stale"] is False


def test_node2_dht11_not_installed_distinct_from_fault():
    now = datetime.now(timezone.utc)
    readings = {"mq2_adc": 560, "temp_c": None, "humidity_pct": None}
    res = evaluate_sensor_health(
        node_id="node_2",
        readings=readings,
        sensor_config=DEFAULT_SENSOR_STATUS["node_2"],
        timestamp=now,
        now=now,
    )
    assert res["sensors"]["mq2_adc"]["status"] == "GOOD"
    assert res["sensors"]["dht11"]["status"] == "NOT_INSTALLED"


def test_invalid_bounds_and_saturation_detected():
    now = datetime.now(timezone.utc)
    bad = _valid_node1_readings()
    bad["mq4_adc"] = 4095
    bad["humidity_pct"] = 145.0
    res = evaluate_sensor_health(
        node_id="node_1",
        readings=bad,
        sensor_config=DEFAULT_SENSOR_STATUS["node_1"],
        timestamp=now,
        now=now,
    )
    assert res["sensors"]["mq4_adc"]["status"] == "DEGRADED"
    assert res["sensors"]["dht11"]["status"] == "FAULT"


def test_stale_and_stuck_sensors_flagged():
    now = datetime.now(timezone.utc)
    old_ts = now - timedelta(seconds=120)
    readings = _valid_node1_readings()
    history = [_valid_node1_readings() for _ in range(5)]

    res = evaluate_sensor_health(
        node_id="node_1",
        readings=readings,
        sensor_config=DEFAULT_SENSOR_STATUS["node_1"],
        timestamp=old_ts,
        recent_readings=history,
        stale_seconds=45.0,
        stuck_window=6,
        now=now,
    )
    assert res["summary"]["is_stale"] is True
    assert res["sensors"]["mq4_adc"]["status"] == "DEGRADED"
    assert res["sensors"]["mpu6050"]["status"] == "STALE"


def test_backfilled_historical_samples_not_falsely_flagged_stale():
    now = datetime.now(timezone.utc)
    backfill_ts = now - timedelta(minutes=10)
    prev_ts = backfill_ts - timedelta(seconds=2.5)
    res_good = evaluate_sensor_health(
        node_id="node_1",
        readings=_valid_node1_readings(),
        sensor_config=DEFAULT_SENSOR_STATUS["node_1"],
        timestamp=backfill_ts,
        stale_seconds=45.0,
        now=now,
        is_backfilled=True,
        reference_timestamp=prev_ts,
    )
    assert res_good["summary"]["is_backfilled"] is True
    assert res_good["summary"]["is_stale"] is False
    assert res_good["summary"]["counts"].get("GOOD") == 9

    gap_ts = backfill_ts - timedelta(seconds=90)
    res_gap = evaluate_sensor_health(
        node_id="node_1",
        readings=_valid_node1_readings(),
        sensor_config=DEFAULT_SENSOR_STATUS["node_1"],
        timestamp=backfill_ts,
        stale_seconds=45.0,
        now=now,
        is_backfilled=True,
        reference_timestamp=gap_ts,
    )
    assert res_gap["summary"]["is_stale"] is True
