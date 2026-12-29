"""Read-only collection from the explicitly configured cluster."""

import json
import os
import subprocess
import time
from collections import defaultdict

from kubernetes import client, config

from .domain import Change, normalize


def api():
    if os.getenv("KUBECONFIG"):
        return config.new_client_from_config(
            config_file=os.environ["KUBECONFIG"], context=os.environ["KUBE_CONTEXT"]
        )
    if not os.getenv("KUBERNETES_SERVICE_HOST"):
        raise RuntimeError("No dedicated kubeconfig")
    config.load_incluster_config()
    return client.ApiClient()


def parent(item):
    return next(
        (o.name for o in item.metadata.owner_references or [] if o.controller), item.metadata.name
    )


def snapshot(cluster, previous):
    with api() as connection:
        core, apps = client.CoreV1Api(connection), client.AppsV1Api(connection)
        pods = core.list_pod_for_all_namespaces(_request_timeout=12).items
        deployments = apps.list_deployment_for_all_namespaces(_request_timeout=12).items
        replicas = apps.list_replica_set_for_all_namespaces(_request_timeout=12).items
    owners = {(r.metadata.namespace, r.metadata.name): parent(r) for r in replicas}
    restarts, counts, metadata = defaultdict(int), {}, {}
    for pod in pods:
        ns, uid, rs = pod.metadata.namespace, pod.metadata.uid, parent(pod)
        statuses = pod.status.container_statuses or []
        counts[uid] = sum(s.restart_count for s in statuses)
        restarts[ns, rs] += max(0, counts[uid] - previous.get(uid, 0))
        reasons = [s.state.waiting.reason for s in statuses if s.state and s.state.waiting]
        if counts[uid] >= 3 and any(
            s.last_state and s.last_state.terminated and s.last_state.terminated.exit_code
            for s in statuses
        ):
            reasons.append(f"Repeatedly restarting failed container ({counts[uid]} restarts)")
        metadata[ns, pod.metadata.name] = (owners.get((ns, rs), rs), uid, reasons)
    healthy = 0
    for d in deployments:
        healthy += int((d.status.available_replicas or 0) >= d.spec.replicas)
        metadata[d.metadata.namespace, d.metadata.name] = (d.metadata.name, d.metadata.uid, [])
    changes, templates = [], {}
    for r in sorted(replicas, key=lambda item: item.metadata.creation_timestamp):
        ns, rs = r.metadata.namespace, r.metadata.name
        name = parent(r)
        spec = r.spec.template.spec
        # Compare configuration locally without persisting environment values.
        template = (
            [
                (c.env, c.env_from, c.resources, c.readiness_probe, c.args, c.command)
                for c in spec.containers
            ],
            spec.volumes,
        )
        changed = templates.get((ns, name), template) != template
        templates[ns, name] = template
        desired = r.spec.replicas or 0
        available = min(1.0, (r.status.available_replicas or 0) / desired) if desired else 1.0
        changes.append(
            Change(
                name=name,
                namespace=ns,
                at=int(r.metadata.creation_timestamp.timestamp()),
                revision=(r.metadata.annotations or {}).get("deployment.kubernetes.io/revision", rs),
                image=spec.containers[0].image,
                config=changed,
                restarts=restarts[ns, rs],
                availability=available,
            )
        )
    args = ["k8sgpt", "analyze", "--output", "json", "--filter", "Pod,Deployment,ReplicaSet"]
    if os.getenv("KUBECONFIG"):
        args += ["--kubeconfig", os.environ["KUBECONFIG"], "--kubecontext", os.environ["KUBE_CONTEXT"]]
    output = subprocess.run(args, check=True, capture_output=True, text=True, timeout=60)
    raw = json.loads(output.stdout)
    if raw.get("errors"):
        raise ValueError("K8sGPT returned analyzer errors")
    at = int(time.time())
    recent = changes[-100:][::-1]
    findings = list(normalize(raw, cluster, at, recent, metadata))
    return findings, dict(
        at=at,
        counts=counts,
        healthy=healthy,
        total=len(deployments),
        changes=[c.model_dump() for c in recent],
    )
