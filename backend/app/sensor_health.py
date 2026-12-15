"""Validation and per-sensor health classification engine."""

from datetime import datetime, timezone
import math
from typing import Any


# Canonical hardware specification per node.
NODE_SENSORS: dict[str, list[str]] = {
    "node_1": [
        "mq4_adc",
        "mq135_adc",
        "mq2_adc",
        "dht11",
        "sw520d_tilt",
        "mpu6050",
        "piezo_adc",
        "hx711_raw",
        "ultrasonic_cm",
        "led_state",
        "buzzer_state",
    ],
    "node_2": [
        "mq2_adc",
        "dht11",
        "led_state",
        "buzzer_state",
    ],
}

# Physical sanity bounds (outside = FAULT)
PHYSICAL_BOUNDS: dict[str, tuple[float, float]] = {
    "mq4_adc": (0.0, 4095.0),
    "mq135_adc": (0.0, 4095.0),
    "mq2_adc": (0.0, 4095.0),
    "piezo_adc": (0.0, 4095.0),
    "temp_c": (-20.0, 60.0),
    "humidity_pct": (0.0, 100.0),
    "distance_cm": (2.0, 450.0),
    "hx711_raw": (-8388608.0, 8388607.0),
    "accel_x": (-16.0, 16.0),
    "accel_y": (-16.0, 16.0),
    "accel_z": (-16.0, 16.0),
    "gyro_x": (-2000.0, 2000.0),
    "gyro_y": (-2000.0, 2000.0),
    "gyro_z": (-2000.0, 2000.0),
    "ch4_ppm": (0.0, 100000.0),
    "co_ppm": (0.0, 5000.0),
    "h2s_ppm": (0.0, 1000.0),
    "o2_pct": (0.0, 30.0),
    "displacement_mm": (0.0, 5000.0),
    "temperature_c": (-20.0, 60.0),
    "pressure_hpa": (300.0, 1200.0),
    "tilt_deg": (-180.0, 180.0),
    "heart_rate_bpm": (25.0, 250.0),
    "spo2_pct": (40.0, 100.0),
    "body_temp_c": (25.0, 45.0),
}

# Default sensor operating states matching current physical inventory
DEFAULT_SENSOR_STATUS: dict[str, dict[str, str]] = {
    "node_1": {
        "mq4_adc": "ACTIVE",
        "mq135_adc": "ACTIVE",
        "mq2_adc": "ACTIVE",
        "dht11": "ACTIVE",
        "sw520d_tilt": "ACTIVE",
        "mpu6050": "ACTIVE",
        "piezo_adc": "ACTIVE",
        "hx711_raw": "ACTIVE",
        "ultrasonic_cm": "ACTIVE",
    },
    "node_2": {
        "mq2_adc": "ACTIVE",
        "dht11": "NOT_INSTALLED",
    },
    "wearable_hri": {
        "mq2_adc": "ACTIVE",
        "heart_rate_bpm": "ACTIVE",
        "spo2_pct": "ACTIVE",
        "body_temp_c": "ACTIVE",
        "mpu6050": "ACTIVE",
    },
}

DEFAULT_THRESHOLDS: dict[str, float] = {
    "warning_zscore": 3.5,
    "critical_zscore": 6.0,
    "warning_anomaly_score": 60.0,
    "critical_anomaly_score": 80.0,
    "stale_seconds": 45.0,
    "stuck_window": 6.0,
}


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _check_bounds(key: str, val: Any) -> tuple[str, str | None]:
    if val is None:
        return "FAULT", f"{key} is NULL while sensor is marked ACTIVE"
    if not _is_finite_number(val):
        return "FAULT", f"{key} is non-numeric or NaN/Inf ({val!r})"
    num = float(val)
    lo, hi = PHYSICAL_BOUNDS[key]
    if num < lo or num > hi:
        return "FAULT", f"{key}={num} outside physical bounds [{lo}, {hi}]"

    # Sensor-specific operational warnings
    if key in {"mq4_adc", "mq135_adc", "mq2_adc", "piezo_adc"} and num in {0.0, 4095.0}:
        return "DEGRADED", f"{key}={int(num)} saturated at ADC rail"
    if key == "temp_c" and (num < 0.0 or num > 50.0):
        return "DEGRADED", f"DHT11 temp_c={num} outside rated accuracy [0, 50] C"
    if key == "humidity_pct" and (num < 20.0 or num > 80.0):
        return "DEGRADED", f"DHT11 humidity_pct={num} outside rated accuracy [20, 80]%"
    return "GOOD", None


def _is_stuck(key: str, current_val: float, recent_readings: list[dict[str, Any]], window: int) -> bool:
    if len(recent_readings) < window - 1:
        return False
    prev_vals = []
    for rec in recent_readings[-(window - 1):]:
        v = rec.get(key)
        if not _is_finite_number(v):
            return False
        prev_vals.append(float(v))
    return all(abs(v - current_val) < 1e-9 for v in prev_vals)


def _page_hinkley_drift(values: list[float], delta: float = 10.0, threshold: float = 180.0) -> bool:
    """Detect gradual monotonic baseline drift on MQ gas sensors without flagging fast spikes."""
    if len(values) < 10:
        return False
    diffs = [abs(b - a) for a, b in zip(values[:-1], values[1:])]
    if not diffs or max(diffs) >= 80.0:
        return False
    if (values[-1] - values[0]) < 45.0:
        return False

    mean_v = 0.0
    cum = 0.0
    min_cum = 0.0
    max_ph = 0.0
    for idx, x in enumerate(values, start=1):
        mean_v += (x - mean_v) / idx
        cum += x - mean_v - delta
        if cum < min_cum:
            min_cum = cum
        ph = cum - min_cum
        if ph > max_ph:
            max_ph = ph
    return max_ph > threshold


def evaluate_sensor_health(
    node_id: str,
    readings: dict[str, Any],
    sensor_config: dict[str, str],
    timestamp: datetime,
    recent_readings: list[dict[str, Any]] | None = None,
    stale_seconds: float = 45.0,
    stuck_window: int = 6,
    now: datetime | None = None,
    is_backfilled: bool = False,
    reference_timestamp: datetime | None = None,
) -> dict[str, Any]:
    """Validate readings and assign per-sensor health states without fabricating missing data."""
    recent_readings = recent_readings or []
    now_utc = now or datetime.now(timezone.utc)
    ts_utc = timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=timezone.utc)
    wall_age_sec = (now_utc - ts_utc).total_seconds()
    if is_backfilled:
        if reference_timestamp is not None:
            ref_utc = reference_timestamp if reference_timestamp.tzinfo else reference_timestamp.replace(tzinfo=timezone.utc)
            age_sec = max(0.0, abs((ts_utc - ref_utc).total_seconds()))
            is_stale = age_sec > stale_seconds
        else:
            age_sec = 0.0
            is_stale = False
    else:
        age_sec = wall_age_sec
        is_stale = age_sec > stale_seconds

    sensors_health: dict[str, dict[str, Any]] = {}
    is_structural = (
        node_id == "node_1"
        or "mq4_adc" in sensor_config
        or "mpu6050" in sensor_config
        or "piezo_adc" in sensor_config
    )

    def record(sensor_name: str, status: str, reasons: list[str]) -> None:
        if is_stale and status != "SENSOR_OFFLINE":
            reasons = [*reasons, f"Sample timestamp is stale ({age_sec:.1f}s old)"]
            if status == "GOOD":
                status = "STALE"
        sensors_health[sensor_name] = {"status": status, "reasons": reasons}

    def configured_state(sensor_name: str) -> str | None:
        configured = sensor_config.get(sensor_name)
        if configured in {"SENSOR_OFFLINE", "NOT_INSTALLED", "NOT_CALIBRATED"}:
            return configured
        return None

    # Check scalar analog/numeric sensors
    scalar_map: list[tuple[str, str]] = [("mq2_adc", "mq2_adc")]
    if is_structural:
        scalar_map.extend([
            ("mq4_adc", "mq4_adc"),
            ("mq135_adc", "mq135_adc"),
            ("piezo_adc", "piezo_adc"),
            ("hx711_raw", "hx711_raw"),
            ("ultrasonic_cm", "distance_cm"),
        ])

    for sensor_name, field_key in scalar_map:
        configured = configured_state(sensor_name)
        if configured is not None:
            record(sensor_name, configured, [f"Configured as {configured}"])
            continue
        val = readings.get(field_key)
        st, reason = _check_bounds(field_key, val)
        reasons = [reason] if reason else []
        if st == "GOOD" and _is_stuck(field_key, float(val), recent_readings, int(stuck_window)):
            st = "DEGRADED"
            reasons.append(f"{field_key} constant across {int(stuck_window)} consecutive samples")
        if st == "GOOD" and field_key in {"mq2_adc", "mq4_adc", "mq135_adc"}:
            series = [
                float(r[field_key])
                for r in recent_readings
                if _is_finite_number(r.get(field_key))
            ] + [float(val)]
            if _page_hinkley_drift(series[-25:]):
                st = "RECALIBRATION_DUE"
                reasons.append(
                    f"Page-Hinkley baseline drift detected on {field_key}; clean-air recalibration due"
                )
        record(sensor_name, st, reasons)

    # Check DHT11 (temp_c + humidity_pct)
    dht_configured = configured_state("dht11")
    if dht_configured is not None:
        record("dht11", dht_configured, [f"DHT11 configured as {dht_configured}"])
    else:
        t_st, t_reason = _check_bounds("temp_c", readings.get("temp_c"))
        h_st, h_reason = _check_bounds("humidity_pct", readings.get("humidity_pct"))
        reasons = [r for r in (t_reason, h_reason) if r]
        if "FAULT" in (t_st, h_st):
            record("dht11", "FAULT", reasons)
        elif "DEGRADED" in (t_st, h_st):
            record("dht11", "DEGRADED", reasons)
        else:
            record("dht11", "GOOD", [])

    # Structural multi-axis / digital sensors
    if is_structural:
        # SW-520D tilt switch
        configured = configured_state("sw520d_tilt")
        if configured is not None:
            record("sw520d_tilt", configured, [f"Configured as {configured}"])
        else:
            tilt = readings.get("tilt_detected")
            if isinstance(tilt, bool) or tilt in (0, 1):
                record("sw520d_tilt", "GOOD", [])
            else:
                record("sw520d_tilt", "FAULT", [f"Invalid tilt_detected value: {tilt!r}"])

        # MPU6050 6-axis IMU
        configured = configured_state("mpu6050")
        if configured is not None:
            record("mpu6050", configured, [f"Configured as {configured}"])
        else:
            imu_keys = ("accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z")
            imu_reasons: list[str] = []
            imu_status = "GOOD"
            for ik in imu_keys:
                st, r = _check_bounds(ik, readings.get(ik))
                if r:
                    imu_reasons.append(r)
                if st == "FAULT":
                    imu_status = "FAULT"
                elif st == "DEGRADED" and imu_status == "GOOD":
                    imu_status = "DEGRADED"
            record("mpu6050", imu_status, imu_reasons)

        # Physics cross-sensor fault check: high IMU vibration + flat-zero piezo => PIEZO_DISCONNECTED
        if (
            configured_state("piezo_adc") is None
            and configured_state("mpu6050") is None
            and _is_finite_number(readings.get("piezo_adc"))
            and float(readings["piezo_adc"]) == 0.0
            and all(_is_finite_number(readings.get(k)) for k in ("accel_x", "accel_y", "accel_z"))
        ):
            ax, ay, az = float(readings["accel_x"]), float(readings["accel_y"]), float(readings["accel_z"])
            accel_mag = math.sqrt(ax * ax + ay * ay + az * az)
            if abs(accel_mag - 1.0) >= 0.25:
                record(
                    "piezo_adc",
                    "PIEZO_DISCONNECTED",
                    [
                        f"Cross-sensor physics check: IMU vibration deviation {abs(accel_mag - 1.0):.2f}g "
                        f"with piezo_adc=0 suggests disconnected piezo lead rather than true microseismic quiet"
                    ],
                )

    counts: dict[str, int] = {}
    for info in sensors_health.values():
        s = info["status"]
        counts[s] = counts.get(s, 0) + 1

    return {
        "sensors": sensors_health,
        "summary": {
            "total": len(sensors_health),
            "counts": counts,
            "is_stale": is_stale,
            "is_backfilled": is_backfilled,
            "age_seconds": round(max(0.0, age_sec), 2),
        },
    }
