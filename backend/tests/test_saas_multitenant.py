"""Tests for multi-organization isolation, email/8-char login, registration, reset, and dedup."""

from tests.conftest import login_as


def test_email_registration_8char_generator_and_login_methods(client):
    # 1. Self-service register with email (like king@mine.com)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "King Mining",
            "email": "king@mine.com",
            "organization_name": "King Coal Corp",
            "password": "KingPassword123",
        },
    )
    assert reg.status_code == 201, reg.text
    reg_data = reg.json()
    assert reg_data["user"]["email"] == "king@mine.com"
    assert len(reg_data["user"]["user_code"]) == 8
    assert reg_data["organization"]["name"] == "King Coal Corp"
    org2_id = reg_data["user"]["org_id"]
    assert org2_id != 1

    # 2. Login via Email
    email_login = client.post(
        "/api/v1/auth/login",
        json={"username": "king@mine.com", "password": "KingPassword123"},
    )
    assert email_login.status_code == 200

    # 3. Admin generates 8-char User ID + 8-char Password
    org2_hdrs = {"Authorization": f"Bearer {reg_data['access_token']}"}
    gen = client.post(
        "/api/v1/auth/users/generate",
        headers=org2_hdrs,
        json={"full_name": "Friend Tester", "email": "friend@mine.com", "role": "operator"},
    )
    assert gen.status_code == 201, gen.text
    gen_data = gen.json()
    uid8 = gen_data["generated_user_id"]
    pwd8 = gen_data["generated_password"]
    assert len(uid8) == 8
    assert len(pwd8) == 8

    # Login using the 8-char User ID & 8-char Password
    code_login = client.post("/api/v1/auth/login", json={"username": uid8, "password": pwd8})
    assert code_login.status_code == 200
    assert code_login.json()["user"]["role"] == "operator"

    # 4. Change password & Forgot/Reset password flow
    chg = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {code_login.json()['access_token']}"},
        json={"current_password": pwd8, "new_password": "NewStrongPass99"},
    )
    assert chg.status_code == 200
    assert (
        client.post("/api/v1/auth/login", json={"username": uid8, "password": "NewStrongPass99"}).status_code
        == 200
    )

    forgot = client.post("/api/v1/auth/forgot-password", json={"identifier": "friend@mine.com"})
    assert forgot.status_code == 200
    reset_tok = forgot.json().get("dev_reset_token")
    assert reset_tok
    rst = client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "ResetPassword88"},
    )
    assert rst.status_code == 200
    assert (
        client.post("/api/v1/auth/login", json={"username": "friend@mine.com", "password": "ResetPassword88"}).status_code
        == 200
    )


def test_organization_tenant_isolation_and_packet_deduplication(client):
    org1_admin = login_as(client, "admin", "Admin@1234")
    # Trigger pulse in Org 1
    assert client.post("/api/v1/telemetry/simulator/pulse", headers=org1_admin).status_code == 200
    assert len(client.get("/api/v1/nodes", headers=org1_admin).json()) == 2

    # Register separate Org 2
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Tenant Two",
            "email": "org2@mine.com",
            "organization_name": "Org Two Mines",
            "password": "TenantTwoPass1",
        },
    ).json()
    org2_hdrs = {"Authorization": f"Bearer {reg['access_token']}"}

    # Org 2 MUST NOT see Org 1's nodes, telemetry, alerts, users, or audit logs
    assert client.get("/api/v1/nodes", headers=org2_hdrs).json() == []
    assert client.get("/api/v1/telemetry/history", headers=org2_hdrs).json() == []
    assert client.get("/api/v1/alerts", headers=org2_hdrs).json() == []
    assert len(client.get("/api/v1/auth/users", headers=org2_hdrs).json()) == 1
    assert client.get("/api/v1/nodes/node_1", headers=org2_hdrs).status_code in (404, 405)

    # Org 2 creates a site & provisions its own node
    site = client.post(
        "/api/v1/sites",
        headers=org2_hdrs,
        json={"name": "Shaft West", "location": "Sector 4", "description": "Deep drift"},
    )
    assert site.status_code == 201
    node = client.post(
        "/api/v1/nodes",
        headers=org2_hdrs,
        json={
            "node_id": "org2_n1",
            "site_id": site.json()["id"],
            "name": "Org2 Node 1",
            "location_label": "West Shaft",
            "profile": "environmental_gas",
        },
    )
    assert node.status_code == 201

    # Duplicate packet protection (packet_seq=42 sent twice)
    pkt = {
        "node_id": "org2_n1",
        "packet_seq": 42,
        "is_simulated": False,
        "firmware_version": "v2.1.0",
        "readings": {"mq2_adc": 510, "temp_c": 25.0, "humidity_pct": 55.0},
    }
    r1 = client.post("/api/v1/telemetry/ingest", headers={"X-Device-Key": "core-cutters-dev-device-key"}, json=pkt)
    r2 = client.post("/api/v1/telemetry/ingest", headers={"X-Device-Key": "core-cutters-dev-device-key"}, json=pkt)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]

    # Org 1 still cannot see Org 2's node or telemetry
    org1_nodes = [n["node_id"] for n in client.get("/api/v1/nodes", headers=org1_admin).json()]
    assert "org2_n1" not in org1_nodes

    # Knowledge Hub docs reachable
    docs = client.get("/api/v1/knowledge/docs", headers=org2_hdrs)
    assert docs.status_code == 200
    assert len(docs.json()["curated"]) >= 4
