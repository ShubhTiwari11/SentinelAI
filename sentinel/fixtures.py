"""Deterministic simulated snapshots; separate random streams for replay and ranking."""

from random import Random

from .domain import RULES, Change, Incident, identifier

WORKLOADS = [
    ("payments-api", "payments"),
    ("checkout-service", "storefront"),
    ("order-worker", "orders"),
    ("auth-service", "identity"),
    ("inventory-sync", "inventory"),
    ("cart-service", "storefront"),
    ("email-worker", "messaging"),
    ("catalog-api", "storefront"),
    ("redis-cache", "platform"),
    ("edge-gateway", "platform"),
    ("shipping-api", "orders"),
    ("ad-service", "storefront"),
    ("billing-worker", "payments"),
    ("session-store", "identity"),
    ("metrics-agent", "platform"),
    ("notification-api", "messaging"),
]
SYMPTOMS = [
    "OOMKilled: container exceeded its memory limit of 512Mi",
    "Failed to pull image: manifest unknown, retrying with back-off",
    "Back-off restarting failed container; last exit code 1",
    "Readiness probe failed: HTTP GET /ready returned 503",
    "CreateContainerConfigError: missing key DEPLOY_ENV in ConfigMap",
    "FailedScheduling: no nodes matched pod affinity constraints",
    "ProgressDeadlineExceeded: rollout has unavailable replicas",
    "Pod termination exceeded the grace period",
]
FIXES = [
    "Reverted the worker concurrency increase and verified memory stabilized.",
    "Pinned the previously published image digest and verified image pulls.",
    "Restored the missing DEPLOY_ENV variable and confirmed stable restart counts.",
    "Corrected the probe port to match the HTTP listener.",
    "Restored the missing key in the namespaced ConfigMap.",
    "Corrected the workload node selector to match the available pool.",
    "Restored the last available ReplicaSet and verified rollout completion.",
    "Adjusted the shutdown hook timeout to allow graceful termination.",
]


def episode(rng: Random, at: int):
    """Simulate rollouts and noisy observations before selecting any alert.

    A latent fault may cause an alert after a delay. Several changes can alert;
    only alerts first seen during the last ten minutes are sampled.
    """
    while True:
        changes, alerts = [], []
        workloads = rng.sample(WORKLOADS, 5)
        revisions = {w: rng.randrange(5, 70) for w in workloads}
        for age in sorted(rng.sample(range(1, 4801), 8), reverse=True):
            name, space = workload = rng.choice(workloads)
            revisions[workload] += 1
            version = revisions[workload]
            config = rng.random() < 0.35
            symptom = rng.randrange(len(RULES))
            delay = rng.expovariate(1 / 900)
            fault = rng.random() < 0.25
            if fault and delay <= age < delay + 600:
                alerts.append((len(changes), symptom))
            # Background failures and missing signals affect all changes alike.
            impaired = rng.random() < (0.65 if fault and age >= delay else 0.18)
            changes.append(
                Change(
                    name=name,
                    namespace=space,
                    at=at - age,
                    revision=str(version),
                    image=f"{name}:2.{version}.0",
                    config=config,
                    restarts=rng.randrange(1, 14) if impaired and rng.random() < 0.55 else 0,
                    availability=rng.choice([0, 0.33, 0.66]) if impaired else 1,
                )
            )
        if alerts:
            break
    target, category = rng.choice(alerts)
    origin = changes[target]
    # A downstream symptom need not be on the originating service.
    observed = (origin.name, origin.namespace) if rng.random() < 0.75 else rng.choice(workloads)
    return changes, target, category, observed


def example(rng: Random, at, cluster, index=None, category=None, resolved=False):
    changes, target, symptom, observed = episode(rng, at)
    if index is not None:
        # Only the dashboard replay requests particular display workloads.
        requested = WORKLOADS[index]
        for c in changes:
            workload = (c.name, c.namespace)
            if workload in (requested, observed):
                c.name, c.namespace = requested if workload == observed else observed
                c.image = f"{c.name}:2.{c.revision}.0"
        observed = requested
    category = symptom if category is None else category
    name, ns = observed
    key = list(RULES)[category]
    return Incident(
        id=identifier(cluster, at, index, key),
        cluster=cluster,
        namespace=ns,
        resource=name,
        kind="Deployment" if category == 6 else "Pod",
        evidence=[SYMPTOMS[category]],
        category=key,
        severity=RULES[key][1],
        status="Resolved" if resolved else "Open",
        source="Replay",
        resolved=at + rng.randint(45, 1800) if resolved else None,
        resolution=FIXES[category] if resolved else "",
        at=at,
        changes=changes,
    ), target


def replay(now):
    rng = Random(92)
    for cluster, scale in [("prod-us-east-1", 1), ("staging-eu-west-1", 0.5)]:
        for h, count in enumerate(
            [5, 7, 4, 8, 12, 6, 3, 4, 6, 9, 4, 2, 5, 7, 3, 2, 4, 5, 3, 1, 4, 6, 3, 2] + [2] * 144
        ):
            for _ in range(round(count * scale)):
                incident, _ = example(
                    rng,
                    now - h * 3600 - rng.randint(1, 3599),
                    cluster,
                    rng.randrange(16),
                    rng.randrange(8),
                    True,
                )
                if incident.resolved <= now:
                    yield incident
        for i, (minutes, category) in enumerate(
            zip([2, 8, 14, 23, 38, 54, 78, 95, 160, 215, 278, 312], [2, 1, 0, 3, 5, 4, 7, 6, 3, 5, 7, 1])
        ):
            if i >= 12 * scale:
                break
            incident, _ = example(rng, now - minutes * 60, cluster, i, category)
            if i in (1, 3, 5):
                incident.status = "Investigating"
            yield incident
