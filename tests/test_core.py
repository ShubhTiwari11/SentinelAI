import json
from random import Random

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
from sqlalchemy import func, select

from sentinel import api, model
from sentinel.domain import normalize
from sentinel.fixtures import example
from sentinel.reports import Advice, validate_citations
from sentinel.store import Store, incidents
from sentinel.stream import handle


@pytest.fixture
def db(tmp_path):
    store = Store(f"sqlite:///{tmp_path}/test.db")
    store.init()
    yield store
    store.db.dispose()


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr(api, "store", db)
    monkeypatch.setattr(api, "FULL", False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(api.app) as app:
        yield app


@pytest.mark.parametrize(
    "text,category",
    [
        ("Back-off restarting failed container", "CrashLoopBackOff"),
        ("ErrImagePull", "ImagePullBackOff"),
        ("ProgressDeadlineExceeded", "Failed deployment"),
        ("Insufficient cpu", "Resource exhaustion"),
        ("0/3 nodes are available", "Pending pod"),
        ("CreateContainerConfigError", "Configuration error"),
        ("Readiness probe failed: timeout", "Readiness probe failed"),
    ],
)
def test_diagnostic(text, category):
    payload = {"results": [{"kind": "Pod", "name": "shop/cart-94", "error": [{"Text": text}]}]}
    (e,) = normalize(payload, "test", 711, [], {("shop", "cart-94"): ("cart", "uid", [])})
    assert (e.resource, e.namespace, e.category, e.evidence) == ("cart", "shop", category, [text])


def test_invalid_payload():
    with pytest.raises(ValueError):
        list(normalize({}, "test", 1, [], {}))
    assert not list(normalize({"results": None}, "test", 1, [], {}))


def test_save_fallback_and_persistence(db):
    class Down:
        def exists(self, key):
            raise ConnectionError()

        def set(self, *args, **kwargs):
            raise ConnectionError()

    db.cache = Down()
    e, _ = example(Random(2), 1234, "test", 1, 1)
    assert db.save(e)
    assert not db.save(e)
    db.db.dispose()
    assert db.get(e.id) == e
    with db.db.connect() as c:
        assert c.scalar(select(func.count()).select_from(incidents)) == 1


def test_processing_retries_and_dlq(db):
    e, _ = example(Random(4), 1234, "test", 1, 1)
    attempts = []

    def flaky(event):
        attempts.append(event.id)
        if len(attempts) < 3:
            raise RuntimeError
        return db.save(event)

    dead = []

    def failed(value, reason):
        dead.append((value, reason))

    assert handle(e.model_dump_json(), flaky, failed, lambda _: None)
    assert len(attempts) == 3 and not dead
    assert not handle(e.model_dump_json(), db.save, failed)
    handle(b"{", db.save, failed, lambda _: None)
    assert dead == [(b"{", "ValidationError")]


def test_history_excludes_future_and_cross_cluster(db):
    rng = Random(23)
    current, _ = example(rng, 9000, "a", 1, 1)
    prior, _ = example(rng, 4000, "a", 1, 1, True)
    db.seed(
        [prior, current, example(rng, 10000, "a", 1, 1, True)[0], example(rng, 3000, "b", 1, 1, True)[0]]
    )
    result = db.nearest(current)
    assert [x["id"] for x in result] == [prior.id] and result[0]["similarity"] > 0.99


def test_holdout_and_ranking(tmp_path, monkeypatch):
    train, test = model.dataset()
    assert not set(e.id for e, _ in train).intersection(e.id for e, _ in test)
    assert max(e.at for e, _ in train) < min(c.at for e, _ in test for c in e.changes)
    assert len({e.id for e, _ in train + test}) == len(train) + len(test)
    monkeypatch.setattr(model, "STATE", tmp_path)
    model.model.cache_clear()
    result = model.train()
    for method in ("xgboost", "recency", "rule"):
        assert len(result["positions"][method]) == len(test)
        assert result[method] == model.evaluate(result["positions"][method])
    assert result["xgboost"]["top1"] > result["rule"]["top1"] > result["recency"]["top1"]
    assert result["xgboost"]["mrr"] > result["recency"]["mrr"]
    for (e, label), position in zip(test[:15], result["positions"]["xgboost"]):
        ordered = model.rank(e)
        assert {k: v for k, v in ordered[position - 1].items() if k != "score"} == e.changes[
            label
        ].model_dump()
        assert [c["score"] for c in ordered] == sorted([c["score"] for c in ordered], reverse=True)
    assert model.evaluate([1, 2, 4, 8])["top3"] == 0.5
    model.model.cache_clear()


def test_features_exclude_post_incident_metadata():
    e, _ = example(Random(123), 10000, "test")
    changed = e.model_copy(deep=True)
    changed.id = "INC-CHANGED"
    changed.status = "Resolved"
    changed.resolved = 12000
    changed.evidence = ["See postmortem"]
    changed.resolution = "Restored revision 42"
    for c in changed.changes:
        c.revision = "42"
        c.image = "recovered"
    assert model.features(e) == model.features(changed)
    changed.changes.reverse()
    assert model.features(changed) == model.features(e)[::-1]


def test_citation_guard():
    advice = Advice(summary="Observed issue", cause="Possible cause [E1]", resolution="Inspect [E1]")
    validate_citations(advice, ["[E1] event"], [])
    for invalid in ["Check [E2]", "No reference", "Compare INC-ABC [E1]"]:
        advice.resolution = invalid
        with pytest.raises(ValueError):
            validate_citations(advice, ["[E1] event"], [])


def test_dashboard_and_filters(client):
    d = client.get("/api/dashboard").json()
    assert d["replay"] and len(d["active"]) == 12
    assert sum(x["resolved"] for x in d["series"]) == d["resolved"]
    rows = client.get(
        "/api/incidents", params=dict(namespace="payments", severity="Critical", q="api", status="Open")
    ).json()
    assert len(rows) == 1 and rows[0]["resource"] == "payments-api"
    assert client.get("/api/ready").json()["ready"]
    assert client.get("/api/health").json()["SQLite"] == "Healthy"
    assert client.get("/api/model").json()["test"] > 0
    assert "sentinel_events" in client.get("/metrics").text
    week = client.get("/api/dashboard?hours=73").json()
    assert week["series"][-1]["time"] == week["now"]


def test_workflow(client):
    event = client.post("/api/scan").json()
    url = "/api/incidents/" + event["id"]
    assert client.get(url).json()["source"] == "Replay"
    assert len(client.get(url + "/rankings").json()) == 8
    report = client.post(url + "/investigate").json()
    assert report["method"] == "Local retrieval" and report["evidence"]
    assert report["matches"] == client.get(url + "/history").json() and report["matches"]
    assert client.patch(url, json={"status": "Investigating"}).json()["status"] == "Investigating"
    assert client.patch(url, json={"status": "Resolved"}).status_code == 422
    assert client.patch(url, json={"status": "Resolved", "resolution": "Restored limits"}).json()[
        "resolved"
    ]
    assert client.patch(url, json={"status": "Investigating"}).status_code == 409


def test_errors(client):
    assert client.get("/api/dashboard?hours=-1").status_code == 422
    assert client.get("/api/incidents/missing").status_code == 404
    assert client.post("/api/scan?cluster=other").status_code == 404


def test_lab_snapshot():
    import pathlib

    capture = json.loads(pathlib.Path("benchmarks/kind.json").read_text())
    assert len({r["label"] for r in capture["labels"]}) == 6
    assert all(r["incident"]["source"] == "K8sGPT" for r in capture["labels"])
