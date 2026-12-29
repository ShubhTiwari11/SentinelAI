"""Repeatable single-client timings with raw measurements, no external cluster mutations."""

import argparse
import json
import os
import platform
import statistics
import tempfile
import time
import uuid
from pathlib import Path
from random import Random

import httpx
import numpy as np
from sqlalchemy import func, select

from .fixtures import example
from .model import model, rank, train
from .store import Store, incidents

REDIS = "redis://127.0.0.1:16379"


def lab_db():
    from sqlalchemy.engine import URL

    password = os.getenv("SENTINEL_DB_PASSWORD")
    if not password:
        password = next(
            line.split("=", 1)[1]
            for line in Path(".env").read_text().splitlines()
            if line.startswith("SENTINEL_DB_PASSWORD=")
        )
    return Store(
        URL.create(
            "postgresql+psycopg",
            username="sentinel",
            password=password,
            host="127.0.0.1",
            port=15432,
            database="sentinel",
        ),
        REDIS,
    )


def latency(samples):
    return {
        "p50_ms": float(np.percentile(samples, 50)),
        "p95_ms": float(np.percentile(samples, 95)),
        "samples_ms": samples,
    }


def timed(fn, n, warmup=10):
    times = []
    for i in range(n + warmup):
        start = time.perf_counter_ns()
        fn(i)
        if i >= warmup:
            times.append((time.perf_counter_ns() - start) / 1e6)
    return latency(times)


def retrieval(db, cluster):
    rng = Random(100)
    archive = [
        example(rng, 1600000000 + i * 3600, cluster, rng.randrange(16), i % 8, True)[0]
        for i in range(120)
    ]
    db.seed(archive)
    # Independent wording; remove category from the query, use it only as the relevance label.
    symptoms = [
        "OOMKilled after memory limit reached",
        "failed to pull image: registry denied",
        "last exit code 2, restarting container",
        "GET /ready failed with 500",
        "key missing in ConfigMap",
        "no nodes match affinity",
        "rollout stalled with unavailable replicas",
        "grace period expired during pod deletion",
    ]
    samples = []
    for i in range(64):
        e, _ = example(rng, 1700000000 + i, cluster, rng.randrange(16), i % 8)
        label = e.category
        e.category = ""
        e.evidence = [symptoms[i % 8]]
        matches = [m["category"] for m in db.nearest(e)]
        samples.append(dict(label=label, matches=matches))
    return dict(
        hit_at_1=statistics.mean(int(s["label"] in s["matches"][:1]) for s in samples),
        precision_at_3=statistics.mean(s["matches"].count(s["label"]) / 3 for s in samples),
        samples=samples,
    )


def kafka_batch(db, cluster, items):
    from .stream import publish

    start = time.perf_counter()
    publish(items)
    visible = []
    with db.db.connect() as conn:
        query = select(func.count()).select_from(incidents).where(incidents.c.cluster == cluster)
        while len(visible) < len(items):
            seen = conn.scalar(query)
            visible.extend([(time.perf_counter() - start) * 1000] * (seen - len(visible)))
            if seen == len(items):
                break
            if time.perf_counter() - start > 60:
                raise TimeoutError("Pending worker persistence")
            time.sleep(0.01)
    return len(items) / (time.perf_counter() - start), visible


def run(db, full, url):
    rng = Random(500)
    prefix = f"bench-{uuid.uuid4().hex[:8]}"
    result = {
        "host": platform.platform(),
        "mode": "PostgreSQL+Redis" if full else "SQLite",
        "api_url": url,
        "time": int(time.time()),
        "warmups": 10,
        "rounds": [],
    }
    for j in range(3):
        rows = [
            example(rng, 1600000000 + i, prefix + str(j), rng.randrange(16), rng.randrange(8))[0]
            for i in range(210)
        ]

        def save(i):
            if not db.save(rows[i]):
                raise RuntimeError("Unique benchmark event was not inserted")

        timings = timed(save, 200)
        duplicate = []
        repeats = timed(lambda i: duplicate.append(not db.save(rows[i])), 200)
        timings.update(
            events_per_second=1000 / statistics.mean(timings["samples_ms"]),
            duplicate_rate=statistics.mean(duplicate[10:]),
            duplicates=repeats,
        )
        result["rounds"].append(timings)
    result["write"] = latency([t for r in result["rounds"] for t in r["samples_ms"]])
    result["events_per_second"] = 1000 / statistics.mean(result["write"]["samples_ms"])
    result["inference"] = timed(lambda i: rank(rows[i % len(rows)]), 500)
    result["retrieval"] = retrieval(db, prefix + "-archive")
    with httpx.Client(base_url=url) as client:
        result["api"] = {
            route: timed(lambda i: client.get(route).raise_for_status(), 40)
            for route in ["/api/dashboard", "/api/incidents"]
        }
    if full:
        rates = []
        visibility = []
        for i in range(4):
            group = prefix + "-stream" + str(i)
            batch = [example(rng, 1660000000 + n, group, n % 16, n % 8)[0] for n in range(100)]
            rate, samples = kafka_batch(db, group, batch)
            rates.append(rate)
            if i:
                visibility.extend(samples)
        result["batch_visibility"] = latency(visibility)
        result["kafka"] = {
            "warmup_eps": rates[0],
            "batch_100_eps": rates[1:],
            "aggregate_eps": statistics.harmonic_mean(rates[1:]),
        }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--full", action="store_true")
    args = p.parse_args()
    out = Path("benchmarks")
    out.mkdir(exist_ok=True)
    if not args.full:
        (out / "ranking.json").write_text(json.dumps(train(track=True), indent=2))
        from .lab import evaluate_captures

        (out / "kind-evaluation.json").write_text(json.dumps(evaluate_captures(model()), indent=2))
    with tempfile.TemporaryDirectory() as tmp:
        db = lab_db() if args.full else Store(f"sqlite:///{tmp}/bench.db")
        if not args.full:
            db.init()
        raw = run(db, args.full, "http://127.0.0.1:" + ("18080" if args.full else "8000"))
    (out / ("full.json" if args.full else "light.json")).write_text(json.dumps(raw, indent=2))
    print(raw["mode"], raw["events_per_second"], raw.get("kafka"))
    for k, v in {"write": raw["write"], "inference": raw["inference"], **raw["api"]}.items():
        print(k, v["p50_ms"], v["p95_ms"])
    print("retrieval", raw["retrieval"]["hit_at_1"], raw["retrieval"]["precision_at_3"])
