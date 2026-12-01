import time

from fastapi.testclient import TestClient

from dronesec.api.app import create_app


def test_start_mission_and_give_feedback(make_rt):
    rt = make_rt("intrusion")
    with TestClient(create_app(rt)) as client:
        assert client.get("/api/status").json()["state"] == "IDLE"
        assert client.post("/api/missions/start", json={}).status_code == 200
        for _ in range(200):
            if not client.get("/api/status").json()["busy"]:
                break
            time.sleep(0.02)
        incidents = client.get("/api/incidents").json()
        assert incidents
        r = client.post(f"/api/incidents/{incidents[0]['id']}/feedback", json={"verdict": "confirmed"})
        assert r.status_code == 200 and r.json()["adaptations"]
        assert client.get("/api/plan").json()[1]["priority"] > 1.0


def test_estop_latches(make_rt):
    with TestClient(create_app(make_rt())) as client:
        client.post("/api/estop")
        assert client.get("/api/status").json()["estop_latched"]
        assert client.post("/api/missions/start", json={}).status_code == 409
        client.post("/api/estop/reset")
        assert not client.get("/api/status").json()["estop_latched"]
