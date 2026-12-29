import json
import logging
import os
import shutil
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from random import Random
from threading import Event, Lock, Thread
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import text

from .domain import Change
from .fixtures import example, replay
from .model import STATE, anomalies, model, rank
from .reports import investigate
from .store import store

FULL = os.getenv("MODE") == "full"
CLUSTERS = [os.getenv("CLUSTER", "sentinel-lab")] if FULL else ["prod-us-east-1", "staging-eu-west-1"]
lock = Lock()


def collect(cluster):
    from .kube import snapshot
    from .stream import publish

    with lock:
        previous = store.get_signal("snapshot", {})
        findings, snap = snapshot(cluster, previous.get("counts", {}))
        # Continuous symptoms retain their first event ID, even across time windows.
        episodes = {}
        for e in findings:
            fingerprint = "/".join((e.namespace, e.kind, e.resource, e.category))
            e.id = previous.get("episodes", {}).get(fingerprint, e.id)
            episodes[fingerprint] = e.id
        snap["episodes"] = episodes
        if findings:
            publish(findings)
        snap["anomalies"] = anomalies([Change(**c) for c in snap["changes"]])
        store.signal("snapshot", snap)
        return len(findings)


def monitor(stop):
    while not stop.is_set():
        try:
            collect(CLUSTERS[0])
        except Exception:
            logging.exception("Scan failed")
        stop.wait(60)


@asynccontextmanager
async def lifespan(_):
    if not store.pg:
        store.init()
    model()
    stop = Event()
    if FULL:
        Thread(target=monitor, args=(stop,), daemon=True).start()
    elif not store.get_signal("replay"):
        at = int(time.time())
        store.seed(replay(at))
        store.signal("replay", at)
    yield
    stop.set()


app = FastAPI(title="SentinelAI", lifespan=lifespan)


def check(cluster):
    if cluster not in CLUSTERS:
        raise HTTPException(404, "Unknown cluster")
    return cluster


def find(key):
    incident = store.get(key)
    if not incident:
        raise HTTPException(404, "Incident not found")
    return incident


def brief(e):
    return {k: v for k, v in e.items() if k not in {"changes", "evidence", "resolution"}}


@lru_cache(maxsize=8)
def replay_outliers(snapshot):
    return anomalies([Change(**c) for c in json.loads(snapshot)])


@app.get("/api/dashboard")
def dashboard(cluster: str = CLUSTERS[0], hours: int = Query(24, ge=1, le=168)):
    now = int(time.time())
    start = now - hours * 3600
    rows = store.rows(check(cluster), start, summary=FULL)
    active = [brief(e) for e in rows if e["status"] != "Resolved"]
    resolved = [e for e in rows if (e["resolved"] or 0) >= start]
    intervals = 24 if hours <= 24 else 28
    series = []
    for i in range(intervals):
        before = start + i * (now - start) // intervals
        t = start + (i + 1) * (now - start) // intervals
        open_at = [r for r in rows if r["at"] <= t and (not r["resolved"] or r["resolved"] > t)]
        closed = [r for r in resolved if (before if i else start - 1) < r["resolved"] <= t]
        series.append(
            dict(
                time=t,
                detected=sum((before if i else start - 1) < r["at"] <= t for r in rows),
                active=len(open_at),
                critical=sum(r["severity"] == "Critical" for r in open_at),
                resolved=len(closed),
                duration=round(sum(r["resolved"] - r["at"] for r in closed) / max(1, len(closed))),
            )
        )
    snap = store.get_signal("snapshot", {}) if FULL else {}
    if FULL:
        changes = snap.get("changes", [])
        abnormal = snap.get("anomalies", [])
    else:
        changes = sorted(
            [c for r in rows for c in r["changes"] if c["at"] >= start], key=lambda c: -c["at"]
        )[:50]
        abnormal = replay_outliers(json.dumps(changes))
    activity = sorted(
        [
            dict(**brief(e), when=when, action=action)
            for e in rows
            for action, when in (("Detected", e["at"]), ("Resolved", e["resolved"]))
            if when and when >= start
        ],
        key=lambda x: -x["when"],
    )[:6]
    return dict(
        clusters=CLUSTERS,
        cluster=cluster,
        replay=not FULL,
        now=now,
        series=series,
        active=active,
        resolved=len(resolved),
        changes=changes[:6],
        anomalies=abnormal,
        duration=round(sum(r["resolved"] - r["at"] for r in resolved) / max(1, len(resolved))),
        health=(
            "Awaiting scan"
            if FULL and now - snap.get("at", 0) >= 150
            else "Degraded"
            if active or snap.get("total") != snap.get("healthy")
            else "Healthy"
        ),
        snapshot={k: snap[k] for k in ["healthy", "total", "at"] if k in snap},
        activity=activity,
    )


@app.get("/api/incidents")
def listing(
    cluster: str = CLUSTERS[0], q: str = "", namespace: str = "", status: str = "", severity: str = ""
):
    return [
        brief(e)
        for e in store.rows(check(cluster), summary=True)
        if (not namespace or namespace == e["namespace"])
        and (not status or status == e["status"])
        and (not severity or severity == e["severity"])
        and q.lower() in " ".join(e[k] for k in ("resource", "id", "namespace", "category")).lower()
    ]


@app.get("/api/incidents/{key}")
def detail(key: str):
    return find(key)


class Transition(BaseModel):
    status: Literal["Investigating", "Resolved"]
    resolution: str = Field("", max_length=2000)


@app.patch("/api/incidents/{key}")
def transition(key: str, body: Transition):
    if body.status == "Resolved" and not body.resolution.strip():
        raise HTTPException(422, "Resolution note required")
    e = store.transition(key, body.status, body.resolution)
    if not e:
        raise HTTPException(409, "Incident missing or already updated")
    return e


@app.get("/api/live")
def live():
    return {"live": True}


@app.get("/api/incidents/{key}/rankings")
def rankings(key: str):
    return rank(find(key))


@app.get("/api/incidents/{key}/history")
def history(key: str):
    return store.nearest(find(key))


@app.post("/api/incidents/{key}/investigate")
def report(key: str):
    return investigate(find(key), store)


@app.post("/api/scan")
def scan(cluster: str = CLUSTERS[0]):
    check(cluster)
    if FULL:
        try:
            return {"message": f"{collect(cluster)} findings sent to Kafka"}
        except Exception as exc:
            logging.exception("Collection failed")
            raise HTTPException(503, "Scan failed. Check system health.") from exc
    with lock:
        index = store.get_signal("index:" + cluster, 0)
        e, _ = example(Random(index), int(time.time()), cluster, (index + 12) % 16, index % 8)
        stored = store.save(e)
        store.signal("index:" + cluster, index + 1)
        return {"message": f"Replayed {e.category}" if stored else "Duplicate suppressed", "id": e.id}


@app.get("/api/model")
def performance():
    return json.loads((STATE / "performance.json").read_text())


@app.get("/api/ready")
def ready():
    with store.db.connect() as conn:
        conn.execute(text("SELECT 1 FROM incidents LIMIT 1"))
    return {"ready": True}


@app.get("/api/health")
def health():
    def probe(fn):
        try:
            return "Healthy" if fn() else "Unavailable"
        except Exception:
            return "Unavailable"

    services = {
        name: "Disabled"
        for name in ["Kafka", "Redis", "PostgreSQL", "Kubernetes", "K8sGPT", "Backend worker"]
    }
    services["PostgreSQL" if store.pg else "SQLite"] = probe(ready)
    services["FastAPI"] = "Healthy"
    if FULL:
        from .kube import api, client
        from .stream import CONFIG, TOPIC, AdminClient

        def ping():
            with api() as conn:
                return client.VersionApi(conn).get_code(_request_timeout=3)

        services.update(
            {
                "Redis": probe(lambda: store.cache.ping()),
                "Kafka": probe(lambda: TOPIC in AdminClient(CONFIG).list_topics(timeout=3).topics),
                "Kubernetes": probe(ping),
                "K8sGPT": probe(
                    lambda: (
                        shutil.which("k8sgpt")
                        and time.time() - store.get_signal("snapshot", {}).get("at", 0) < 150
                    )
                ),
                "Backend worker": probe(lambda: time.time() - store.get_signal("worker", 0) < 20),
            }
        )
    return services


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


if Path("web/dist").is_dir():
    app.mount("/", StaticFiles(directory="web/dist", html=True))
