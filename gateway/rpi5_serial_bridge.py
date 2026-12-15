"""Raspberry Pi 5 Offline-First Serial/LoRa-to-Cloud Gateway Bridge for CORE CUTTERS.

Reads newline-delimited JSON packets from an attached USB/UART receiver,
assigns monotonic packet_seq IDs, buffers unsent packets in local SQLite when
internet connectivity drops, and automatically drains the buffer on reconnect.

Usage:
    pip install pyserial httpx
    export CORE_CUTTERS_API_URL="https://your-cloud-url.example"
    export CORE_CUTTERS_DEVICE_KEY="cc_dev_..."
    python rpi5_serial_bridge.py --port /dev/ttyUSB0
"""

import argparse
import json
import logging
import os
import sqlite3
import sys
import time

import httpx

LOG = logging.getLogger("core_cutters.serial_bridge")


def _init_buffer_db(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_packets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payload_json TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    con.commit()
    return con


def _enqueue(con: sqlite3.Connection, packet: dict) -> None:
    con.execute(
        "INSERT INTO pending_packets (payload_json, created_at) VALUES (?, ?)",
        (json.dumps(packet), time.time()),
    )
    con.commit()


def build_tdma_sync_beacon(
    beacon_seq: int,
    superframe_ms: int = 2000,
    gateway_id: str = "rpi5-gw-01",
) -> str:
    """Build newline-delimited SYNC_BEACON frame so battery ESP32 nodes share one TDMA clock."""
    payload = {
        "type": "SYNC_BEACON",
        "gateway_id": gateway_id,
        "beacon_seq": int(beacon_seq),
        "epoch_ms": int(time.time() * 1000),
        "superframe_ms": int(superframe_ms),
        "slots": {"node_1": [0, 450], "node_2": [500, 950], "wearable": [1000, 1900]},
    }
    return json.dumps(payload, separators=(",", ":")) + "\n"


def _drain_buffer(con: sqlite3.Connection, client: httpx.Client, ingest_url: str, device_key: str) -> None:
    rows = con.execute("SELECT id, payload_json FROM pending_packets ORDER BY id ASC LIMIT 50").fetchall()
    for row_id, payload_json in rows:
        try:
            resp = client.post(
                ingest_url,
                content=payload_json,
                headers={"Content-Type": "application/json", "X-Device-Key": device_key},
            )
            if 200 <= resp.status_code < 300:
                con.execute("DELETE FROM pending_packets WHERE id = ?", (row_id,))
                con.commit()
            elif resp.status_code == 422:
                LOG.warning("Dropping malformed buffered packet id=%s (HTTP 422): %s", row_id, resp.text[:200])
                con.execute("DELETE FROM pending_packets WHERE id = ?", (row_id,))
                con.commit()
            elif resp.status_code in (401, 403):
                LOG.error(
                    "Buffered packet upload rejected (HTTP %s). Verify CORE_CUTTERS_DEVICE_KEY is valid and scoped to this site/node; keeping packet id=%s queued.",
                    resp.status_code,
                    row_id,
                )
                break
            else:
                LOG.warning("Deferred buffer drain on HTTP %s; keeping packet id=%s queued.", resp.status_code, row_id)
                break
        except Exception as exc:
            LOG.warning("Network error while draining buffer (%s); keeping packet id=%s queued.", exc, row_id)
            break


def send_or_buffer_packet(
    con: sqlite3.Connection,
    client: httpx.Client,
    ingest_url: str,
    device_key: str,
    packet: dict,
) -> int | None:
    """Send a single packet with X-Device-Key auth, buffering locally on transient/auth failures."""
    try:
        resp = client.post(
            ingest_url,
            json=packet,
            headers={"X-Device-Key": device_key},
        )
        if resp.status_code in (401, 403):
            LOG.error(
                "Telemetry rejected (HTTP %s) for node=%s. Check CORE_CUTTERS_DEVICE_KEY; buffering locally.",
                resp.status_code,
                packet.get("node_id"),
            )
            _enqueue(con, packet)
        elif resp.status_code >= 500 or resp.status_code == 429:
            LOG.warning("Server returned HTTP %s for node=%s; buffering locally.", resp.status_code, packet.get("node_id"))
            _enqueue(con, packet)
        return resp.status_code
    except Exception as exc:
        LOG.warning("Offline/network error (%s) for node=%s; buffered locally.", exc, packet.get("node_id"))
        _enqueue(con, packet)
        return None


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(description="CORE CUTTERS Offline-First Serial Gateway Bridge")
    parser.add_argument("--port", default="/dev/ttyUSB0", help="Serial port (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate")
    parser.add_argument(
        "--url",
        default=os.getenv("CORE_CUTTERS_API_URL", "http://127.0.0.1:8000"),
        help="Cloud or local FastAPI base URL (env: CORE_CUTTERS_API_URL)",
    )
    parser.add_argument("--buffer-db", default="rpi5_offline_buffer.db", help="Local SQLite offline buffer path")
    parser.add_argument(
        "--device-key",
        default=os.getenv("CORE_CUTTERS_DEVICE_KEY") or os.getenv("DEVICE_API_KEY", ""),
        help="X-Device-Key header value (env: CORE_CUTTERS_DEVICE_KEY)",
    )
    args = parser.parse_args()

    if not args.device_key:
        LOG.error("CORE_CUTTERS_DEVICE_KEY (or --device-key) is required for X-Device-Key authentication.")
        sys.exit(1)

    try:
        import serial  # type: ignore
    except ImportError:
        print("pyserial not installed. Run: pip install pyserial", file=sys.stderr)
        sys.exit(1)

    ingest_url = f"{args.url.rstrip('/')}/api/v1/telemetry/ingest"
    con = _init_buffer_db(args.buffer_db)
    seq = int(time.time())
    beacon_seq = 0
    last_beacon_at = 0.0
    beacon_interval_s = float(os.getenv("TDMA_BEACON_INTERVAL_SECONDS", "10.0"))
    LOG.info("Listening on %s @ %s -> %s (offline buffer: %s)", args.port, args.baud, ingest_url, args.buffer_db)

    with serial.Serial(args.port, args.baud, timeout=1) as ser, httpx.Client(timeout=5.0) as client:
        while True:
            now_mono = time.monotonic()
            if (now_mono - last_beacon_at) >= beacon_interval_s:
                beacon_seq += 1
                try:
                    ser.write(build_tdma_sync_beacon(beacon_seq).encode("utf-8"))
                except Exception as exc:
                    LOG.debug("Sync beacon write skipped: %s", exc)
                last_beacon_at = now_mono
            _drain_buffer(con, client, ingest_url, args.device_key)
            raw = ser.readline().decode("utf-8", errors="ignore").strip()
            if not raw or not raw.startswith("{"):
                continue
            try:
                packet = json.loads(raw)
                seq += 1
                packet.setdefault("packet_seq", seq)
                status_code = send_or_buffer_packet(con, client, ingest_url, args.device_key, packet)
                if status_code is not None:
                    LOG.info("[%s seq=%s] -> HTTP %s", packet.get("node_id"), seq, status_code)
            except Exception as exc:
                LOG.error("Parse error: %s", exc)
                time.sleep(0.2)


if __name__ == "__main__":
    main()
