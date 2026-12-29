# Upstream software

| Project | Use | License |
|---|---|---|
| [K8sGPT](https://github.com/k8sgpt-ai/k8sgpt/tree/v0.4.41) | Official CLI, JSON analyzer output. Release binary and license installed in the image. | Apache-2.0 |
| [Kubernetes Python](https://github.com/kubernetes-client/python) | Official AppsV1 / CoreV1 APIs | Apache-2.0 |
| [HolmesGPT](https://github.com/HolmesGPT/holmesgpt/tree/master/tests/llm/fixtures/test_ask_holmes/09_crashpod) | Failure scenario adapted from missing `DEPLOY_ENV` experiment. Reimplemented with Python client and isolated namespace. | Apache-2.0 |
| [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo) | Inspiration for cart, email pressure, readiness and payment simulations | Apache-2.0 |
| [Full Stack FastAPI Template](https://github.com/fastapi/full-stack-fastapi-template) | Reference for same-origin Vite deployment, Compose and Playwright | MIT |
| [Confluent Kafka](https://github.com/confluentinc/confluent-kafka-python), [pgvector](https://github.com/pgvector/pgvector-python) | Clients for messaging and vector search | Apache-2.0, MIT |
| [FastAPI](https://github.com/fastapi/fastapi), [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy), [Psycopg](https://github.com/psycopg/psycopg), [redis-py](https://github.com/redis/redis-py) | API and persistence | MIT, MIT, LGPL-3.0-only, MIT |
| [XGBoost](https://github.com/dmlc/xgboost), [scikit-learn](https://github.com/scikit-learn/scikit-learn), [MLflow](https://github.com/mlflow/mlflow) | Ranking, outlier detection and experiment tracking | Apache-2.0, BSD-3-Clause, Apache-2.0 |
| [LangChain](https://github.com/langchain-ai/langchain), [Google Gen AI SDK](https://github.com/googleapis/python-genai) | Embeddings interface, retrieval and optional report generation | MIT, Apache-2.0 |
| [TanStack Table](https://github.com/TanStack/table), [Recharts](https://github.com/recharts/recharts), [Lucide](https://github.com/lucide-icons/lucide), [Plex](https://github.com/IBM/plex) | UI primitives, charts, icons, fonts | MIT, MIT, ISC/MIT, OFL-1.1 |

[Apache 2.0 text](docs/Apache-2.0.txt). The missing environment variable scenario was modified to run under `sentinel/lab.py` instead of the upstream test harness; no upstream application source is vendored. Backend packages retain their distribution notices. The frontend build collects production dependency licenses into `/THIRD_PARTY_NOTICES.txt`, including IBM Plex (IBM Corp.) and Lucide (Lucide Contributors and Cole Bemis). Images are referenced from upstream registries. No upstream incident labels or pretrained model weights are bundled; see `benchmarks/` for generated and observed data.
