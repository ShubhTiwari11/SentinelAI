"""Run only against the disposable SentinelAI Compose stack, with its own broker and db."""

import os
import shutil
import subprocess
import time
import uuid
from random import Random

import httpx
import pytest
from confluent_kafka import Consumer

from sentinel.benchmark import lab_db
from sentinel.fixtures import example
from sentinel.stream import CONFIG, DLQ, TOPIC, producer, publish

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("SENTINEL_LAB") != "1", reason="requires isolated compose lab"),
]


def until(fn, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := fn():
            return value
        time.sleep(0.25)
    pytest.fail("Timed out waiting for service")


def test_health_and_scan():
    with httpx.Client(base_url="http://127.0.0.1:18080", timeout=80) as api:
        assert api.get("/api/ready").json()["ready"]
        scan = api.post("/api/scan")
        assert scan.status_code == 200, scan.text

        def health():
            states = api.get("/api/health").json()
            return states if all(v == "Healthy" for v in states.values()) else None

        states = until(health)
        assert "Kubernetes" in states
        required = {
            "CrashLoopBackOff",
            "ImagePullBackOff",
            "Readiness probe failed",
            "Failed deployment",
        }

        def complete():
            rows = api.get("/api/incidents").json()
            return rows if required.issubset({r["category"] for r in rows}) else None

        rows = until(complete, 90)
        assert all(r["source"] == "K8sGPT" for r in rows)
        assert api.get("/api/incidents/" + rows[0]["id"] + "/rankings").json()


def test_kafka_replay_redis_and_pgvector():
    db = lab_db()
    cluster = "integration-" + uuid.uuid4().hex
    e, _ = example(Random(44), 1700000000, cluster, 2, 1, True)
    publish([e, e])
    until(lambda: db.get(e.id))
    until(lambda: db.cache.exists("sentinel:committed:" + e.id))
    publish([e])
    q, _ = example(Random(1), 1700010000, cluster, 2, 1)
    assert db.nearest(q)[0]["similarity"] > 0.99
    assert len(db.rows(cluster)) == 1


def test_dead_letter_delivery():
    payload = uuid.uuid4().hex.encode()
    p = producer()
    p.produce(TOPIC, value=payload)
    assert not p.flush(10)
    c = Consumer({**CONFIG, "group.id": "verify-" + uuid.uuid4().hex, "auto.offset.reset": "earliest"})
    c.subscribe([DLQ])

    def received():
        msg = c.poll(1)
        return msg and not msg.error() and msg.value() == payload

    try:
        until(received)
    finally:
        c.close()


def test_worker_recovery():
    compose = ["docker-compose"] if shutil.which("docker-compose") else ["docker", "compose"]
    db = lab_db()
    e, _ = example(Random(61), 1700000000, "recovery-" + uuid.uuid4().hex, 3, 2)
    subprocess.run([*compose, "stop", "-t", "5", "worker"], check=True)
    try:
        publish([e, e])
        assert db.get(e.id) is None
    finally:
        subprocess.run([*compose, "start", "worker"], check=True)
    assert until(lambda: db.get(e.id)) == e
    assert len(db.rows(e.cluster)) == 1


def test_monitoring():
    assert httpx.get("http://127.0.0.1:3000/api/dashboards/uid/sentinelai").is_success

    def healthy():
        targets = httpx.get("http://127.0.0.1:19090/api/v1/targets").json()["data"]["activeTargets"]
        return len(targets) == 2 and all(t["health"] == "up" for t in targets)

    until(healthy)
