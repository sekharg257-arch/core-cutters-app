"""MQTT-to-cloud gateway with a durable SQLite outbox."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Callable


LOG = logging.getLogger("core_cutters.gateway")


def build_tdma_sync_beacon(
    gateway_id: str,
    beacon_seq: int,
    superframe_ms: int = 2000,
) -> dict:
    """Construct a periodic LoRa/MQTT TDMA synchronization beacon payload."""
    return {
        "type": "SYNC_BEACON",
        "gateway_id": gateway_id,
        "beacon_seq": int(beacon_seq),
        "epoch_ms": int(time.time() * 1000),
        "superframe_ms": int(superframe_ms),
        "slots": {"node_1": [0, 450], "node_2": [500, 950], "wearable": [1000, 1900]},
    }


@dataclass(frozen=True)
class GatewayConfig:
    organisation_id: str
    site_id: str
    gateway_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    mqtt_ca_file: str
    cloud_url: str
    cloud_key: str
    database_path: str
    device_key: str = ""
    batch_size: int = 50
    sync_interval_seconds: float = 5.0
    heartbeat_interval_seconds: float = 30.0

    @classmethod
    def from_env(cls) -> "GatewayConfig":
        required = (
            "ORGANISATION_ID", "SITE_ID", "GATEWAY_ID", "MQTT_HOST",
            "MQTT_USERNAME", "MQTT_PASSWORD", "MQTT_CA_FILE",
        )
        missing = [key for key in required if not os.getenv(key)]
        cloud_url = os.getenv("CORE_CUTTERS_API_URL") or os.getenv("CLOUD_URL")
        if not cloud_url:
            missing.append("CORE_CUTTERS_API_URL")
        device_key = (
            os.getenv("CORE_CUTTERS_DEVICE_KEY")
            or os.getenv("DEVICE_API_KEY")
            or ""
        )
        cloud_key = os.getenv("GATEWAY_CLOUD_KEY") or device_key
        if not cloud_key:
            missing.append("CORE_CUTTERS_DEVICE_KEY")
        if missing:
            raise RuntimeError(f"Missing required gateway configuration: {', '.join(missing)}")
        return cls(
            organisation_id=os.environ["ORGANISATION_ID"],
            site_id=os.environ["SITE_ID"],
            gateway_id=os.environ["GATEWAY_ID"],
            mqtt_host=os.environ["MQTT_HOST"],
            mqtt_port=int(os.getenv("MQTT_PORT", "8883")),
            mqtt_username=os.environ["MQTT_USERNAME"],
            mqtt_password=os.environ["MQTT_PASSWORD"],
            mqtt_ca_file=os.environ["MQTT_CA_FILE"],
            cloud_url=cloud_url.rstrip("/"),
            cloud_key=cloud_key,
            device_key=device_key,
            database_path=os.getenv("OUTBOX_DB", "/var/lib/core-cutters-gateway/outbox.sqlite3"),
            batch_size=int(os.getenv("BATCH_SIZE", "50")),
            sync_interval_seconds=float(os.getenv("SYNC_INTERVAL_SECONDS", "5")),
            heartbeat_interval_seconds=float(os.getenv("HEARTBEAT_INTERVAL_SECONDS", "30")),
        )


class SQLiteOutbox:
    """Durably stores telemetry until the cloud acknowledges the batch."""

    def __init__(self, path: str) -> None:
        db_path = Path(path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._connection = sqlite3.connect(str(db_path), timeout=30, check_same_thread=False)
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=FULL")
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetry_outbox (
                message_id TEXT PRIMARY KEY,
                node_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                queued_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rejected_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                payload BLOB NOT NULL,
                reason TEXT NOT NULL,
                rejected_at TEXT NOT NULL
            )
            """
        )
        self._connection.commit()

    def enqueue(self, packet: dict) -> bool:
        message_id = packet["message_id"]
        payload_json = json.dumps(packet, separators=(",", ":"), sort_keys=True, allow_nan=False)
        with self._lock:
            existing = self._connection.execute(
                "SELECT payload_json FROM telemetry_outbox WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            if existing is not None:
                if existing[0] != payload_json:
                    raise ValueError(f"Message ID {message_id} was reused with different telemetry.")
                return False
            self._connection.execute(
                """
                INSERT INTO telemetry_outbox (message_id, node_id, payload_json, queued_at)
                VALUES (?, ?, ?, ?)
                """,
                (message_id, packet["node_id"], payload_json, datetime.now().astimezone().isoformat()),
            )
            self._connection.commit()
        return True

    def pending(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT message_id, payload_json FROM telemetry_outbox ORDER BY queued_at, message_id LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"message_id": message_id, "packet": json.loads(payload)} for message_id, payload in rows]

    def mark_attempted(self, message_ids: list[str]) -> None:
        if not message_ids:
            return
        placeholders = ",".join("?" for _ in message_ids)
        with self._lock:
            self._connection.execute(
                f"UPDATE telemetry_outbox SET attempts = attempts + 1 WHERE message_id IN ({placeholders})",
                message_ids,
            )
            self._connection.commit()

    def acknowledge(self, message_ids: list[str]) -> None:
        if not message_ids:
            return
        placeholders = ",".join("?" for _ in message_ids)
        with self._lock:
            self._connection.execute(
                f"DELETE FROM telemetry_outbox WHERE message_id IN ({placeholders})",
                message_ids,
            )
            self._connection.commit()

    def count(self) -> int:
        with self._lock:
            return int(self._connection.execute("SELECT COUNT(*) FROM telemetry_outbox").fetchone()[0])

    def reject(self, topic: str, payload: bytes, reason: str) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO rejected_messages (topic, payload, reason, rejected_at) VALUES (?, ?, ?, ?)",
                (topic, payload, reason[:500], datetime.now().astimezone().isoformat()),
            )
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def validate_topic_packet(topic: str, payload: bytes, config: GatewayConfig) -> dict:
    parts = topic.split("/")
    if len(parts) != 6 or parts[0] != "core-cutters" or parts[5] != "telemetry":
        raise ValueError("Unexpected MQTT telemetry topic.")
    if parts[1:4] != [config.organisation_id, config.site_id, config.gateway_id]:
        raise ValueError("MQTT topic does not match this gateway's configured tenant/site identity.")
    try:
        packet = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Telemetry payload is not valid UTF-8 JSON.") from exc
    if not isinstance(packet, dict):
        raise ValueError("Telemetry payload must be a JSON object.")
    required = ("message_id", "node_id", "packet_seq", "timestamp", "firmware_version", "readings")
    if any(key not in packet for key in required):
        raise ValueError("Telemetry packet is missing a required field.")
    if "node_type" in packet and packet["node_type"] not in ("tunnel", "wearable"):
        raise ValueError("node_type must be 'tunnel' or 'wearable'.")
    if packet["node_id"] != parts[4]:
        raise ValueError("MQTT topic node does not match the packet node_id.")
    if not isinstance(packet["readings"], dict):
        raise ValueError("readings must be a JSON object.")
    if not isinstance(packet["packet_seq"], int) or isinstance(packet["packet_seq"], bool) or packet["packet_seq"] < 0:
        raise ValueError("packet_seq must be a non-negative integer.")
    if not isinstance(packet["message_id"], str) or not 8 <= len(packet["message_id"]) <= 64:
        raise ValueError("message_id must contain 8 to 64 characters.")
    if not isinstance(packet["timestamp"], str):
        raise ValueError("timestamp must be an ISO-8601 string.")
    timestamp = datetime.fromisoformat(packet["timestamp"].replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        raise ValueError("timestamp must include a timezone.")
    return packet


def sync_once(
    outbox: SQLiteOutbox,
    post_batch: Callable[[list[dict]], tuple[int, dict]],
    batch_size: int = 50,
) -> int:
    queued = outbox.pending(batch_size)
    if not queued:
        return 0
    packets = [item["packet"] for item in queued]
    ids = [item["message_id"] for item in queued]
    outbox.mark_attempted(ids)
    status_code, response = post_batch(packets)
    if status_code in (401, 403):
        LOG.error(
            "Cloud telemetry authentication/authorization failed (HTTP %s). Verify CORE_CUTTERS_DEVICE_KEY / gateway credentials and site scope; retaining %s packets in SQLite outbox.",
            status_code,
            len(ids),
        )
        return 0
    if status_code < 200 or status_code >= 300:
        LOG.error("Cloud batch sync failed with HTTP %s; retaining %s packets.", status_code, len(ids))
        return 0
    if response.get("accepted", 0) + response.get("duplicates", 0) != len(ids):
        raise RuntimeError("Cloud response does not account for every outbox message; retaining batch.")
    outbox.acknowledge(ids)
    return len(ids)


def poll_and_ack_commands(
    http_client,
    cloud_url: str,
    device_key: str,
    executor=None,
) -> list[dict]:
    """Fetch pending downlink commands via X-Device-Key, execute locally, and acknowledge."""
    if not device_key:
        return []
    headers = {"X-Device-Key": device_key}
    resp = http_client.get(f"{cloud_url.rstrip('/')}/api/v1/devices/commands/pending", headers=headers)
    if resp.status_code in (401, 403):
        LOG.error("Downlink command poll rejected (HTTP %s); check CORE_CUTTERS_DEVICE_KEY.", resp.status_code)
        return []
    if not resp.is_success:
        LOG.warning("Downlink command poll failed with HTTP %s.", resp.status_code)
        return []

    cmds = resp.json()
    if not isinstance(cmds, list):
        return []
    acked: list[dict] = []
    for cmd in cmds:
        cmd_id = cmd.get("id")
        if cmd_id is None:
            continue
        if executor is not None:
            executor(cmd)
        else:
            cmd_name = str(cmd.get("command") or "").upper()
            hri_mode = "HRI_WEARABLE_FEEDBACK" if cmd_name in {
                "EVACUATE_BUZZER",
                "LED_STROBE_WARN",
                "ACK_SOS_RESCUE_DISPATCHED",
                "SAFE_ALL_CLEAR",
            } else "RELAY_ACTUATION"
            LOG.info(
                "Executing %s downlink command #%s [%s] for node=%s via LoRa gateway",
                hri_mode,
                cmd_id,
                cmd_name,
                cmd.get("node_id"),
            )
        ack_resp = http_client.post(
            f"{cloud_url.rstrip('/')}/api/v1/devices/commands/{cmd_id}/ack",
            headers=headers,
            json={"status": "ACKED"},
        )
        if ack_resp.is_success:
            acked.append(ack_resp.json())
    return acked


def run() -> None:
    try:
        import httpx
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise RuntimeError("Install gateway dependencies with: python -m pip install -r requirements.txt") from exc

    config = GatewayConfig.from_env()
    outbox = SQLiteOutbox(config.database_path)
    endpoint = f"{config.cloud_url}/api/v1/gateways/{config.gateway_id}"
    ingest_url = f"{config.cloud_url}/api/v1/telemetry/ingest"
    headers = {"X-Gateway-Key": config.cloud_key}
    device_headers = {"X-Device-Key": config.device_key} if config.device_key else {}
    http = httpx.Client(timeout=10)

    def post_batch(packets: list[dict]) -> tuple[int, dict]:
        if config.device_key:
            accepted = 0
            for pkt in packets:
                resp = http.post(ingest_url, headers=device_headers, json=pkt)
                if not resp.is_success:
                    return resp.status_code, {}
                accepted += 1
            return 200, {"accepted": accepted, "duplicates": 0}

        response = http.post(f"{endpoint}/telemetry/batch", headers=headers, json={"packets": packets})
        if response.is_success:
            return response.status_code, response.json()
        return response.status_code, {}

    def heartbeat() -> None:
        if config.device_key:
            response = http.get(f"{config.cloud_url}/health")
            response.raise_for_status()
            return
        response = http.post(f"{endpoint}/heartbeat", headers=headers, json={"status": "ONLINE"})
        response.raise_for_status()

    def on_connect(client, _userdata, _flags, reason_code, _properties=None):
        if reason_code != 0:
            LOG.error("MQTT connection refused: %s", reason_code)
            return
        topic = (
            f"core-cutters/{config.organisation_id}/{config.site_id}/"
            f"{config.gateway_id}/+/telemetry"
        )
        client.subscribe(topic, qos=1)
        LOG.info("Subscribed to %s", topic)

    def on_message(client, _userdata, message):
        try:
            packet = validate_topic_packet(message.topic, message.payload, config)
            inserted = outbox.enqueue(packet)
            client.ack(message.mid, message.qos)
            LOG.info("Queued node=%s message=%s new=%s pending=%s",
                     packet["node_id"], packet["message_id"], inserted, outbox.count())
        except (ValueError, KeyError) as exc:
            outbox.reject(message.topic, message.payload, str(exc))
            client.ack(message.mid, message.qos)
            LOG.error("Rejected MQTT message on %s: %s", message.topic, exc)
        except Exception:
            LOG.exception("Could not durably store MQTT message on %s; it was not acknowledged.", message.topic)

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"core-cutters-{config.gateway_id}",
        manual_ack=True,
    )
    client.username_pw_set(config.mqtt_username, config.mqtt_password)
    client.tls_set(ca_certs=config.mqtt_ca_file)
    client.reconnect_delay_set(min_delay=1, max_delay=60)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(config.mqtt_host, config.mqtt_port, keepalive=60)
    client.loop_start()

    last_heartbeat = 0.0
    beacon_seq = 0
    try:
        while True:
            try:
                synced = sync_once(outbox, post_batch, config.batch_size)
                if synced:
                    LOG.info("Synchronized %s buffered packet(s).", synced)
                if config.device_key:
                    poll_and_ack_commands(http, config.cloud_url, config.device_key)
                now = time.monotonic()
                if now - last_heartbeat >= config.heartbeat_interval_seconds:
                    heartbeat()
                    beacon_seq += 1
                    beacon_topic = (
                        f"core-cutters/{config.organisation_id}/{config.site_id}/"
                        f"{config.gateway_id}/beacon"
                    )
                    client.publish(
                        beacon_topic,
                        json.dumps(build_tdma_sync_beacon(config.gateway_id, beacon_seq)),
                        qos=0,
                    )
                    last_heartbeat = now
            except Exception:
                LOG.exception("Gateway sync/heartbeat operation failed; buffered records are retained.")
            time.sleep(config.sync_interval_seconds)
    finally:
        client.loop_stop()
        client.disconnect()
        http.close()
        outbox.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run()
