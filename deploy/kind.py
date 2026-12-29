"""Deploy only to the lab bound to state/lab.yaml. Reuse its Compose data services."""

import json
import os
import subprocess
from pathlib import Path

import yaml

LAB = "sentinel-lab"
os.environ["KUBECONFIG"] = str(Path("state/lab.yaml").resolve())
KUBE = ["kubectl", "--context", "kind-" + LAB]


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def apply(obj):
    subprocess.run(
        [*KUBE, "apply", "--server-side", "-f", "-"], input=json.dumps(obj), text=True, check=True
    )


def main():
    config = yaml.safe_load(Path("state/lab.yaml").read_text())
    if config != yaml.safe_load(output("kind", "get", "kubeconfig", "--name", LAB)):
        raise RuntimeError("Refusing mismatched kind kubeconfig")
    if output(*KUBE, "get", "nodes", "-o", "name") != "node/sentinel-lab-control-plane":
        raise RuntimeError("Unexpected lab nodes")
    # Resolve only this Compose project's services. Kafka advertises 'kafka:9092'.
    aliases = []
    for name in ("db", "redis", "kafka"):
        cid = output("docker", "compose", "ps", "-q", name)
        if not cid:
            raise RuntimeError("Start the SentinelAI Compose stack first")
        inspect = ["docker", "inspect", "-f", "{{json .NetworkSettings.Networks}}", cid]
        if "kind" not in json.loads(output(*inspect)):
            subprocess.run(["docker", "network", "connect", "kind", cid], check=True)
        address = json.loads(output(*inspect))["kind"]["IPAddress"]
        aliases.append({"ip": address, "hostnames": [name]})
    image = output("docker", "image", "inspect", "-f", "{{.Id}}", "sentinelai:local")
    subprocess.run(["kind", "load", "docker-image", "sentinelai:local", "--name", LAB], check=True)
    namespace, *resources = yaml.safe_load_all(Path("deploy/kubernetes.yaml").read_text())
    apply(namespace)
    # The lab uses an independent database, cache index, topic and group. No
    # secrets are passed as CLI arguments or written to generated manifests.
    psql = ["docker", "compose", "exec", "-T", "db", "psql", "-U", "sentinel", "-v", "ON_ERROR_STOP=1"]
    if not output(*psql, "-Atc", "SELECT 1 FROM pg_database WHERE datname='sentinel_kind'"):
        subprocess.run([*psql, "-c", "CREATE DATABASE sentinel_kind"], check=True)
    from sqlalchemy.engine import URL

    password = os.getenv("SENTINEL_DB_PASSWORD") or next(
        x.split("=", 1)[1]
        for x in Path(".env").read_text().splitlines()
        if x.startswith("SENTINEL_DB_PASSWORD=")
    )
    url = URL.create(
        "postgresql+psycopg", username="sentinel", password=password, host="db", database="sentinel_kind"
    )
    apply(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "sentinelai-env", "namespace": "sentinelai"},
            "stringData": {
                "DATABASE_URL": url.render_as_string(hide_password=False),
                "KAFKA_BROKERS": "kafka:9092",
                "KAFKA_GROUP": "sentinel-kind",
                "KAFKA_TOPIC": "sentinel.kind.v1",
                "REDIS_URL": "redis://redis:6379/2",
            },
        }
    )
    for resource in resources:
        if resource["kind"] == "Deployment":
            template = resource["spec"]["template"]
            template["spec"]["hostAliases"] = aliases
            template["metadata"]["annotations"] = {"sentinelai/image": image}
        apply(resource)
    subprocess.run(
        [*KUBE, "-n", "sentinelai", "rollout", "status", "deployment/sentinelai", "--timeout=240s"],
        check=True,
    )


if __name__ == "__main__":
    main()
