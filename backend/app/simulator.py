"""Explicitly labeled SIMULATED scenario generator for demo and testing."""

from datetime import datetime, timezone
import random
from typing import Any


SCENARIO_DESCRIPTIONS: dict[str, str] = {
    "normal": "Normal ambient baseline across Node 1 & Node 2 (Node 2 DHT11 SENSOR_OFFLINE)",
    "gas_spike": "Simulated methane (MQ-4) & flammable gas (MQ-2) surge across both nodes",
    "structural_vibration": "Simulated rock-vibration, strain shift, tilt & displacement change on Node 1",
    "sensor_fault": "Simulated ADC rail saturation (4095) and invalid DHT11 reading on Node 1",
    "critical_combined": "Simulated multi-domain gas + structural critical anomaly",
    "worker_sos": "Simulated Smart Helmet / Vest SOS (Worker Fall, Heart Rate Spike & SpO2 Drop)",
}


class TelemetrySimulator:
    """Generates bounded, reproducible simulated telemetry for both hardware nodes."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self.running: bool = False
        self.scenario: str = "normal"
        self.interval_seconds: float = 2.5
        self.ticks_generated: int = 0
        self._base_distance_cm = 185.0
        self._base_hx711 = 124500.0

    def _jitter(self, center: float, spread: float) -> float:
        return round(center + self._rng.uniform(-spread, spread), 2)

    def generate_pair(self, dht11_node2_active: bool = False) -> list[dict[str, Any]]:
        """Return one simulated telemetry payload for node_1 and one for node_2."""
        self.ticks_generated += 1
        now = datetime.now(timezone.utc)
        sc = self.scenario

        # Baseline normal values
        n1: dict[str, Any] = {
            "mq4_adc": round(self._jitter(620, 28)),
            "mq135_adc": round(self._jitter(540, 25)),
            "mq2_adc": round(self._jitter(580, 25)),
            "temp_c": self._jitter(28.5, 0.4),
            "humidity_pct": self._jitter(64.0, 1.5),
            "tilt_detected": False,
            "accel_x": self._jitter(0.02, 0.02),
            "accel_y": self._jitter(-0.01, 0.02),
            "accel_z": self._jitter(1.00, 0.02),
            "gyro_x": self._jitter(0.2, 0.5),
            "gyro_y": self._jitter(-0.1, 0.5),
            "gyro_z": self._jitter(0.0, 0.4),
            "piezo_adc": round(self._jitter(140, 18)),
            "hx711_raw": round(self._jitter(self._base_hx711, 220)),
            "distance_cm": self._jitter(self._base_distance_cm, 0.6),
            "led_state": False,
            "buzzer_state": False,
        }

        n2: dict[str, Any] = {
            "mq2_adc": round(self._jitter(560, 24)),
            "temp_c": self._jitter(27.8, 0.4) if dht11_node2_active else None,
            "humidity_pct": self._jitter(62.0, 1.4) if dht11_node2_active else None,
            "worker_hr_bpm": round(self._jitter(78, 4)),
            "worker_spo2_pct": self._jitter(98.2, 0.5),
            "worker_body_temp_c": self._jitter(36.8, 0.2),
            "worker_fall_detected": False,
            "worker_sos_active": False,
            "led_state": False,
            "buzzer_state": False,
        }

        if sc == "gas_spike":
            n1["mq4_adc"] = round(self._jitter(2150, 140))
            n1["mq135_adc"] = round(self._jitter(1680, 110))
            n1["mq2_adc"] = round(self._jitter(1950, 120))
            n1["led_state"] = True
            n2["mq2_adc"] = round(self._jitter(1820, 110))
            n2["worker_hr_bpm"] = round(self._jitter(112, 6))
            n2["worker_spo2_pct"] = self._jitter(94.1, 0.6)
            n2["led_state"] = True
        elif sc == "structural_vibration":
            n1["piezo_adc"] = round(self._jitter(2450, 280))
            n1["accel_x"] = self._jitter(0.48, 0.15)
            n1["accel_y"] = self._jitter(-0.36, 0.12)
            n1["accel_z"] = self._jitter(1.32, 0.14)
            n1["gyro_x"] = self._jitter(35.0, 12.0)
            n1["hx711_raw"] = round(self._jitter(self._base_hx711 + 14500, 600))
            n1["distance_cm"] = self._jitter(self._base_distance_cm - 14.5, 1.2)
            n1["tilt_detected"] = True
            n1["led_state"] = True
        elif sc == "sensor_fault":
            n1["mq4_adc"] = 4095
            n1["humidity_pct"] = 145.0  # Invalid physical value -> FAULT
        elif sc == "critical_combined":
            n1["mq4_adc"] = round(self._jitter(2850, 150))
            n1["mq2_adc"] = round(self._jitter(2600, 130))
            n1["piezo_adc"] = round(self._jitter(2900, 220))
            n1["hx711_raw"] = round(self._jitter(self._base_hx711 + 21000, 800))
            n1["distance_cm"] = self._jitter(self._base_distance_cm - 22.0, 1.5)
            n1["accel_x"] = self._jitter(0.65, 0.15)
            n1["tilt_detected"] = True
            n1["led_state"] = True
            n1["buzzer_state"] = True
            n2["mq2_adc"] = round(self._jitter(2400, 120))
            n2["worker_hr_bpm"] = round(self._jitter(136, 8))
            n2["worker_spo2_pct"] = self._jitter(90.5, 0.8)
            n2["led_state"] = True
            n2["buzzer_state"] = True
        elif sc == "worker_sos":
            n2["mq2_adc"] = round(self._jitter(1150, 80))
            n2["worker_hr_bpm"] = round(self._jitter(152, 7))
            n2["worker_spo2_pct"] = self._jitter(88.4, 0.9)
            n2["worker_body_temp_c"] = self._jitter(38.4, 0.3)
            n2["worker_fall_detected"] = True
            n2["worker_sos_active"] = True
            n2["led_state"] = True
            n2["buzzer_state"] = True

        return [
            {
                "node_id": "node_1",
                "timestamp": now,
                "is_simulated": True,
                "scenario": sc,
                "readings": n1,
            },
            {
                "node_id": "node_2",
                "timestamp": now,
                "is_simulated": True,
                "scenario": sc,
                "readings": n2,
            },
        ]
