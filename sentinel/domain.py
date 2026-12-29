import hashlib
from typing import Literal

from pydantic import BaseModel, Field


class Change(BaseModel):
    name: str
    namespace: str
    at: int
    revision: str
    image: str
    config: bool
    restarts: int = Field(ge=0)
    availability: float = Field(ge=0, le=1)


class Incident(BaseModel):
    id: str
    cluster: str
    namespace: str
    resource: str
    kind: str
    category: str
    severity: Literal["Critical", "High", "Medium", "Low"]
    evidence: list[str] = Field(min_length=1)
    at: int
    changes: list[Change]
    status: Literal["Open", "Investigating", "Resolved"] = "Open"
    resolved: int | None = None
    resolution: str = ""
    source: Literal["Replay", "K8sGPT"]


# Match specific symptoms before their broader Kubernetes reasons.
RULES = {
    "Resource exhaustion": (
        "oomkilled|out of memory|insufficient|memorypressure|exceeded quota",
        "Critical",
        "Check limits, requests and node pressure against recent usage. Review memory growth before resizing.",
    ),
    "ImagePullBackOff": (
        "imagepull|pull image|pulling image|errimage",
        "High",
        "Verify the image digest exists and check registry access and imagePullSecrets in this namespace.",
    ),
    "CrashLoopBackOff": (
        "crashloop|restarting failed|back-off restarting",
        "Critical",
        "Compare previous container logs, exit codes and environment with the last healthy revision. Review rollback if correlated.",
    ),
    "Readiness probe failed": (
        "readiness|not ready|unready",
        "Medium",
        "Check probe paths, ports, dependency health and startup time against probe thresholds.",
    ),
    "Configuration error": (
        "config|secret|mountvolume",
        "High",
        "Compare referenced Secret and ConfigMap keys with the pod template and verify volume mounts.",
    ),
    "Pending pod": (
        "pending|unschedulable|failedscheduling|nodes are available",
        "Medium",
        "Review scheduler events, node capacity, affinity rules and taints.",
    ),
    "Failed deployment": (
        "deployment|replica|progressdeadline",
        "High",
        "Inspect rollout conditions and unavailable replicas. Compare the pod template with the previous revision.",
    ),
    "Pod warning": (".", "Low", "Review the object events and recent changes before taking action."),
}


def identifier(*parts):
    return "INC-" + hashlib.sha256(str(parts).encode()).hexdigest()[:12].upper()


def normalize(payload, cluster, at, changes, metadata):
    import re

    if not isinstance(payload, dict) or "results" not in payload:
        raise ValueError("Invalid K8sGPT output")
    for row in payload["results"] or []:
        name = row["name"]
        ns, _, resource = name.rpartition("/")
        ns = ns or "default"
        owner, uid, extra = metadata.get((ns, resource), (resource, name, []))
        errors = [err.get("Text") or err.get("text") for err in row["error"]]
        evidence = list(dict.fromkeys(filter(None, errors + extra)))
        if not evidence:
            continue
        text = " ".join(evidence + [row["kind"]])
        category = next(k for k, (pattern, *_) in RULES.items() if re.search(pattern, text, re.I))
        yield Incident(
            id=identifier(cluster, ns, uid, category, at),
            namespace=ns,
            resource=owner,
            kind=row["kind"],
            cluster=cluster,
            category=category,
            severity=RULES[category][1],
            at=at,
            source="K8sGPT",
            evidence=evidence,
            changes=[c for c in changes if c.at <= at],
        )
