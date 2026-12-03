import json

import pytest

from gateway_service import GatewayConfig, SQLiteOutbox, sync_once, validate_topic_packet


@pytest.fixture
def config():
    return GatewayConfig(
        organisation_id="org-1",
        site_id="site-1",
        gateway_id="gateway-1",
        mqtt_host="localhost",
        mqtt_port=8883,
        mqtt_username="node",
        mqtt_password="secret",
        mqtt_ca_file="ca.pem",
        cloud_url="https://example.invalid",
        cloud_key="key",
        database_path="outbox.sqlite3",
    )


def packet(message_id="message-0001"):
    return {
        "message_id": message_id,
        "node_id": "node_1",
        "packet_seq": 1,
        "timestamp": "2026-12-03T08:00:00+00:00",
        "firmware_version": "test",
        "readings": {"mq4_adc": 100},
    }


def test_topic_identity_and_packet_node_are_validated(config):
    topic = "core-cutters/org-1/site-1/gateway-1/node_1/telemetry"
    assert validate_topic_packet(topic, json.dumps(packet()).encode(), config)["node_id"] == "node_1"
    with pytest.raises(ValueError, match="identity"):
        validate_topic_packet(
            "core-cutters/org-2/site-1/gateway-1/node_1/telemetry",
            json.dumps(packet()).encode(),
            config,
        )
    with pytest.raises(ValueError, match="does not match"):
        validate_topic_packet(
            topic.replace("node_1", "node_2"),
            json.dumps(packet()).encode(),
            config,
        )


def test_outbox_persists_until_ack_and_deduplicates(tmp_path):
    db_path = str(tmp_path / "outbox.sqlite3")
    outbox = SQLiteOutbox(db_path)
    assert outbox.enqueue(packet()) is True
    assert outbox.enqueue(packet()) is False
    assert outbox.count() == 1

    assert sync_once(outbox, lambda _batch: (503, {})) == 0
    assert outbox.count() == 1
    outbox.close()

    restarted = SQLiteOutbox(db_path)
    assert restarted.count() == 1
    assert sync_once(restarted, lambda _batch: (200, {"accepted": 1, "duplicates": 0})) == 1
    assert restarted.count() == 0
    restarted.close()


def test_outbox_rejects_reused_message_id_with_different_payload(tmp_path):
    outbox = SQLiteOutbox(str(tmp_path / "outbox.sqlite3"))
    outbox.enqueue(packet())
    altered = packet()
    altered["readings"]["mq4_adc"] = 101
    with pytest.raises(ValueError, match="reused"):
        outbox.enqueue(altered)
    outbox.close()
