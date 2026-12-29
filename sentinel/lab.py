"""Inject bounded failures on the disposable kind cluster and export observed labels."""

import json
import os
import subprocess
import time
from pathlib import Path

from .domain import Incident
from .kube import api, client, snapshot
from .model import VERSION, evaluate, measure, rank

NS = "sentinel-faults"
CONTEXT = "kind-sentinel-lab"
FAULTS = {
    "payment-worker": {"args": ['test -n "$DEPLOY_ENV" || exit 1']},
    "catalog": {"image": "busybox:sentinel-missing-1"},
    "checkout": {"readinessProbe": {"exec": {"command": ["false"]}, "periodSeconds": 3}},
    "email": {"resources": {"requests": {"memory": "1000Gi"}}},
    "cart": {"envFrom": [{"configMapRef": {"name": "missing-settings"}}]},
    "shipping": {"nodeSelector": {"sentinel-unavailable": "true"}},
    "control": {},
}


def evaluate_captures(ranker):
    """Re-score the observed revisions without trusting previously stored ranks."""
    cases = []
    for filename, namespace, revision in [
        ("kind.json", "sentinel-faults", "1"),
        ("kind-series.json", "sentinel-series", "2"),
    ]:
        seen = set()
        for row in json.loads((Path("benchmarks") / filename).read_text())["labels"]:
            event = Incident.model_validate(row["incident"])
            if event.source != "K8sGPT" or event.namespace != namespace or row["label"] in seen:
                raise ValueError("Unexpected observation")
            seen.add(row["label"])
            (target,) = [
                i
                for i, c in enumerate(event.changes)
                if (c.namespace, c.name, c.revision) == (namespace, row["label"], revision)
            ]
            cases.append((event, target))
        if seen != {name for name, fault in FAULTS.items() if fault}:
            raise ValueError(f"Incomplete experiment: {filename}")
    return {"version": VERSION, "ids": [e.id for e, _ in cases], **measure(ranker, cases)}


def simulate(series=False):
    config = Path("state/lab.yaml").resolve()
    os.environ.update(KUBECONFIG=str(config), KUBE_CONTEXT=CONTEXT)
    # Verify the exact newly created kind API endpoint and CA before writing.
    current = subprocess.check_output(["kind", "get", "kubeconfig", "--name", "sentinel-lab"])
    import yaml

    if yaml.safe_load(current) != yaml.safe_load(config.read_bytes()):
        raise RuntimeError("Unexpected kind configuration")
    with api() as conn:
        nodes = client.CoreV1Api(conn).list_node().items
        if [n.metadata.name for n in nodes] != ["sentinel-lab-control-plane"]:
            raise RuntimeError("Not the isolated lab")
        apps = client.AppsV1Api(conn)
        if series:
            client.CoreV1Api(conn).create_namespace({"metadata": {"name": NS}})
        for name, fault in FAULTS.items():
            labels = {"app": name}
            pod = {
                "containers": [
                    {
                        "name": "service",
                        "image": "busybox:1.36",
                        "command": ["sh", "-c"],
                        "args": ["sleep 86400"],
                        **{k: v for k, v in fault.items() if k != "nodeSelector"},
                    }
                ]
            }
            if "nodeSelector" in fault:
                pod["nodeSelector"] = fault["nodeSelector"]
            apps.create_namespaced_deployment(
                NS,
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {"name": name},
                    "spec": {
                        "replicas": 1,
                        "progressDeadlineSeconds": 30,
                        "selector": {"matchLabels": labels},
                        "template": {
                            "metadata": {"labels": labels},
                            "spec": (
                                {
                                    "containers": [
                                        {
                                            "name": "service",
                                            "image": "busybox:1.36",
                                            "command": ["sh", "-c"],
                                            "args": ["sleep 86400"],
                                        }
                                    ]
                                }
                                if series
                                else pod
                            ),
                        },
                    },
                },
            )
            if series and fault:
                # Observe an available revision before introducing the labelled change.
                for _ in range(60):
                    if apps.read_namespaced_deployment(name, NS).status.available_replicas:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError(f"{name} failed to establish a healthy baseline")
                apps.patch_namespaced_deployment(name, NS, {"spec": {"template": {"spec": pod}}})
                time.sleep(2)


def capture(series=False):
    os.environ.update(KUBECONFIG=str(Path("state/lab.yaml").resolve()), KUBE_CONTEXT=CONTEXT)
    findings, _ = snapshot("sentinel-lab", {})
    labels = []
    for e in findings:
        if e.namespace != NS or not FAULTS.get(e.resource) or e.kind != "Pod":
            continue
        revision = "2" if series else "1"
        record = {"incident": e.model_dump(), "label": e.resource, "revision": revision}
        for method, order in [
            ("xgboost", rank(e)),
            ("recency", sorted([c.model_dump() for c in e.changes], key=lambda c: -c["at"])),
        ]:
            record[method] = next(
                i + 1
                for i, c in enumerate(order)
                if c["namespace"] == NS and c["name"] == e.resource and c["revision"] == revision
            )
        labels.append(record)
    if not labels:
        raise RuntimeError("No labelled findings")
    report = {"labels": labels, **{m: evaluate([r[m] for r in labels]) for m in ("xgboost", "recency")}}
    Path("benchmarks/kind-series.json" if series else "benchmarks/kind.json").write_text(
        json.dumps(report, indent=2)
    )
    print([r["incident"]["category"] for r in labels], report["xgboost"], report["recency"])


if __name__ == "__main__":
    import sys

    series = "--series" in sys.argv
    if series:
        NS = "sentinel-series"
    if "--capture" not in sys.argv:
        simulate(series)
        time.sleep(80)
    capture(series)
