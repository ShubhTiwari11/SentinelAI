# SentinelAI

[![CI](https://github.com/ShubhTiwari11/SentinelAI/actions/workflows/ci.yml/badge.svg)](https://github.com/ShubhTiwari11/SentinelAI/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-33658a)
![Kubernetes](https://img.shields.io/badge/Kubernetes-kind-326ce5)
![FastAPI](https://img.shields.io/badge/FastAPI-API-00796b)
![XGBoost](https://img.shields.io/badge/XGBoost-learning_to_rank-99512f)
![React](https://img.shields.io/badge/React-TypeScript-16424b)

**ML-powered Kubernetes incident analyzer.** Start with a K8sGPT finding, inspect the revisions that preceded it, and compare the evidence with past resolutions. The console never executes a suggested fix.

![SentinelAI overview showing explicitly labelled synthetic replay](docs/screenshots/overview-1440.png)

| Investigation and evidence | Live integration checks |
|---|---|
| ![Retrieval report](docs/screenshots/investigation-1440.png) | ![Service checks](docs/screenshots/services.png) |

[Live lab dashboard](docs/screenshots/cluster.png) · [Model evaluation](docs/screenshots/model-1440.png) · [Mobile](docs/screenshots/overview-390.png)

## Run a local demonstration

Use Python 3.12, Node.js 22.12+ and npm. On Apple Silicon install `libomp` if absent. No cloud account or cluster is needed for replay.

```sh
git clone https://github.com/ShubhTiwari11/SentinelAI.git
cd SentinelAI
make setup
make run
```

Open [the console](http://127.0.0.1:8000) or [OpenAPI](http://127.0.0.1:8000/docs). Select a severity, open an incident, inspect ranked changes and choose **Generate report**. In replay mode **Scan cluster** advances a synthetic fixture. A resolution note becomes searchable for later incidents. Set `STATE_DIR` to a fresh directory to start a separate replay.

## Full lab and Kubernetes deployment

Also install Docker with Compose, kind, kubectl and K8sGPT 0.4.41. The commands use a new single-node `sentinel-lab` cluster. `make lab` refuses to reuse an existing cluster or kubeconfig. The injector and deployer check the lab kubeconfig and node identity before writes.

```sh
make lab
make simulate                              # six bounded faults and a healthy control
.venv/bin/python -m sentinel.lab --series   # optional: roll out healthy revisions before faults
make full                                  # Compose, including monitoring
make deploy-kind                           # run API, dashboard and worker inside kind
kubectl --kubeconfig state/lab.yaml --context kind-sentinel-lab -n sentinelai port-forward svc/sentinelai 18081:8000
```

| Target | URL |
|---|---|
| Kubernetes Service via port-forward | http://127.0.0.1:18081 |
| Compose console and component checks | http://127.0.0.1:18080 · http://127.0.0.1:18080/api/health |
| Monitoring | [Grafana](http://127.0.0.1:3000/d/sentinelai) · [Prometheus](http://127.0.0.1:19090) |

Run the fault injections once per lab; use `--capture` to observe again without injecting. `make full` generates local passwords in the ignored `.env` and uses persistent volumes. Retain this file for restarts. The Kubernetes deployment reuses the lab's PostgreSQL, Redis and Kafka containers with a separate database, cache index, topic and group. Rerun `make deploy-kind` after replacing data containers to refresh addresses. Fault workloads are intentionally unhealthy; check the `sentinelai` namespace separately.

## Architecture and original work

```mermaid
flowchart LR
  K[kind] -->|JSON diagnostics| G[K8sGPT]
  K -->|Pods and ReplicaSets| P[Kubernetes Python client]
  G --> C[Collector and normalizer]
  P --> C
  C --> Q[Kafka] --> W[Consumer group]
  W -->|Failed retries| D[Dead letters]
  W <--> R[Redis]
  W --> S[(PostgreSQL + pgvector)]
  S <--> A[FastAPI]
  F[Synthetic replay] --> L[(SQLite)] <--> A
  A <--> M[XGBoost / Isolation Forest]
  M --> T[MLflow experiments]
  A <--> H[LangChain retrieval] --> B[Optional Gemini]
  A --> UI[React console]
  W --> PM[Prometheus]
  A --> PM --> GR[Grafana]
```

- **Evidence and change correlation:** SentinelAI joins upstream K8sGPT JSON with owner references, revision metadata, template differences, restart deltas and availability. It scans once per minute and on demand. The browser refreshes every ten seconds.
- **Incident processing:** a consumer group writes normalized events with SQL uniqueness, then caches committed IDs. Redis failures fall back to SQL. Offsets commit in batches after persistence or acknowledged dead-letter delivery. Replay JSONL with `.venv/bin/python -m sentinel.stream --publish FILE` against the local broker.
- **Investigation:** XGBoost ranks changes, while Isolation Forest flags outliers only for sufficiently varied snapshots. The report retrieves earlier, resolved cases in the same cluster using signed 512-dimensional word/bigram hash embeddings and cosine similarity. SQLite uses NumPy; PostgreSQL uses pgvector.
- **Optional AI:** export `GEMINI_API_KEY` for local Python or set it in `.env` for Compose. The SDK receives evidence and retrieved records. Missing keys, provider errors and invalid citation references fall back to local reporting. The lab Kubernetes deployment defaults to local retrieval. Citation checks validate reference IDs, not factual correctness.

See [upstream integrations and license notices](THIRD_PARTY.md). The web build emits `/THIRD_PARTY_NOTICES.txt`.

## Evaluation

| Data | Method | Top-1 | Top-3 | MRR | NDCG@5 |
|---|---|---:|---:|---:|---:|
| Synthetic holdout (200) | XGBoost v2 | 68.0% | 93.5% | .8101 | .8563 |
| | Owner rule | 62.5% | 89.5% | .7686 | .8159 |
| | Recency | 31.0% | 77.0% | .5572 | .6408 |
| Controlled kind (12) | XGBoost v2 | 100% | 100% | 1.0000 | 1.0000 |
| | Owner rule | 100% | 100% | 1.0000 | 1.0000 |
| | Recency | 8.3% | 33.3% | .2973 | .2983 |

**Synthetic evaluation:** seed 442, 800 independent episodes, eight changes each. The simulator creates rollouts, latent faults, detection delays and noisy telemetry before sampling an alert. A downstream symptom can surface on another workload. The first 600 complete incidents train the model; the last 200 are held out chronologically with disjoint change windows. The target, ID, resolution, candidate position and raw text are excluded. The rule prioritizes exact workload, then namespace, then recency. Metrics use one relevant revision per incident. [Raw ranks](benchmarks/ranking.json) · [Original audit inputs](benchmarks/original/).

The original 84.5% Top-1 result reproduced, but its generator chose a target before drawing its features. It is retained for audit only. The replacement simulation still reflects assumptions about fault delays, service relationships and noisy telemetry.

**Kubernetes evaluation:** [initial deployment](benchmarks/kind.json) and [staggered revision](benchmarks/kind-series.json) captures come from actual K8sGPT scans of injected lab failures. [Rescoring](benchmarks/kind-evaluation.json) uses the injected namespace, deployment and revision, ignoring prior predictions. The first trial has timestamp ties. Each fault affects its own workload. The rule ties the model here; these 12 cases do not establish a production advantage.

**Limitations:** these are ranking results on a simulator and 12 controlled, single-fault trials, not accuracy of root-cause diagnosis: the labelled culprit is known from injection. Multi-fault cascades, label noise, delayed findings and non-deployment causes are not covered. Results use one fixed seed without repeated-seed error bars. On the kind trials the ownership rule matches XGBoost, so no additional model benefit is demonstrated there.

To recompute the held-out ranking metrics without starting a server (this prints the metrics and trains into a temporary state directory):

```sh
STATE_DIR=$(mktemp -d) .venv/bin/python -m sentinel.model
```

## Testing and measurement

```sh
make test          # pytest, TypeScript, production build and desktop/mobile Playwright
make benchmark     # requires replay on :8000; rewrites ranking, kind-evaluation and light results
make integration   # requires dedicated Compose lab; stops/restarts its worker and runs full benchmark
```

Playwright uses local Chrome, or Chromium on CI. MLflow logs training metrics and artifacts to local SQLite or `MLFLOW_TRACKING_URI`. The benchmark warms up each operation, measures three rounds of 200 unique writes plus duplicates, 500 ranking calls and 40 HTTP requests per endpoint. Kafka uses three timed 100-event bursts after a warm-up burst. Visibility includes producer startup, queueing and SQL observation at ~10 ms intervals. The retrieval check uses 64 queries, eight reworded symptom templates without category labels, and 120 synthetic prior resolutions. Relevance means matching category.

| Local lab measurement | Replay (SQLite) | Compose (PostgreSQL + Redis) |
|---|---:|---:|
| Unique writes/s | 2,055 | 300 |
| Write p95 | 0.81 ms | 5.92 ms |
| Ranking p95 | 0.08 ms | 0.12 ms |
| Duplicate suppression | 600/600 | 600/600 |
| Kafka end-to-end events/s | — | 135.5 |
| Retrieval Hit@1 / Precision@3 | 75.0% / 71.9% | 76.6% / 72.4% |

Raw measurements: [replay](benchmarks/light.json) · [Compose](benchmarks/full.json). Response sizes differ. This is a local single-client benchmark, not a throughput guarantee.

## Operational limits

Designed for a trusted local lab. No user authentication, tenant isolation or high availability is provided. Keep endpoints private. The ranker considers at most 100 recent ReplicaSets. Reports suggest hypotheses, and an operator records resolution. History search is lexical and requires earlier resolved incidents. Synthetic replay, kind fault injection and live production telemetry are different data sources.
