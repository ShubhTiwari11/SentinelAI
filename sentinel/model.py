import json
import os
from functools import lru_cache
from pathlib import Path
from random import Random

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from xgboost import XGBRanker

from .domain import RULES
from .fixtures import example

STATE = Path(os.getenv("STATE_DIR", "state")).resolve()
STATE.mkdir(exist_ok=True, parents=True)
VERSION = "rank-v2"
SEED = 442


def features(event):
    return [
        [
            np.log1p(max(0, event.at - c.at)),
            int(event.namespace == c.namespace),
            int((event.namespace, event.resource) == (c.namespace, c.name)),
            int(c.config),
            c.restarts,
            c.availability,
            *(int(event.category == label) for label in RULES),
        ]
        for c in event.changes
    ]


def dataset():
    rng = Random(SEED)
    examples = [example(rng, 1750000000 + i * 5000, "experiment") for i in range(800)]
    return examples[:600], examples[600:]


def baseline(e, method):
    def priority(c):
        if method == "recency":
            return c.at
        return (c.namespace == e.namespace and c.name == e.resource, c.namespace == e.namespace, c.at)

    return sorted(range(len(e.changes)), key=lambda i: priority(e.changes[i]), reverse=True)


def measure(ranker, cases):
    positions = {"xgboost": [], "recency": [], "rule": []}
    for e, target in cases:
        scores = ranker.predict(np.asarray(features(e)))
        positions["xgboost"].append(np.argsort(-scores, kind="stable").tolist().index(target) + 1)
        for method in ("recency", "rule"):
            positions[method].append(baseline(e, method).index(target) + 1)
    return {"positions": positions, **{k: evaluate(v) for k, v in positions.items()}}


def evaluate(ranks):
    ranks = np.asarray(ranks)
    return dict(
        top1=float(np.mean(ranks == 1)),
        top3=float(np.mean(ranks <= 3)),
        mrr=float(np.mean(1 / ranks)),
        ndcg5=float(np.mean((ranks <= 5) / np.log2(1 + ranks))),
    )


def train(track=False):
    training, test = dataset()
    x = pd.DataFrame([row for e, _ in training for row in features(e)])
    y = np.array([int(i == target) for e, target in training for i in range(len(e.changes))])
    ranker = XGBRanker(
        objective="rank:ndcg",
        n_estimators=45,
        max_depth=4,
        learning_rate=0.11,
        n_jobs=1,
        random_state=SEED,
    )
    ranker.fit(x.to_numpy(), y, group=[len(e.changes) for e, _ in training])
    if {e.id for e, _ in training} & {e.id for e, _ in test} or max(e.at for e, _ in training) >= min(
        c.at for e, _ in test for c in e.changes
    ):
        raise ValueError("Training and evaluation windows overlap")
    report = dict(
        version=VERSION,
        seed=SEED,
        train=len(training),
        test=len(test),
        data="Synthetic · 8 changes per incident",
        **measure(ranker, test),
    )
    ranker.save_model(STATE / f"{VERSION}.json")
    (STATE / "performance.json").write_text(json.dumps(report, indent=2))
    if track:
        import mlflow

        mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{STATE}/mlflow.db"))
        mlflow.set_experiment("sentinel-ranking")
        with mlflow.start_run(run_name=VERSION):
            mlflow.log_params({k: report[k] for k in ["version", "seed", "train", "test", "data"]})
            for method in report["positions"]:
                mlflow.log_metrics({f"{method}_{k}": v for k, v in report[method].items()})
            for path in [STATE / f"{VERSION}.json", STATE / "performance.json"]:
                mlflow.log_artifact(str(path))
    return report


@lru_cache
def model():
    if not (STATE / "performance.json").exists() or not (STATE / f"{VERSION}.json").exists():
        train()
    ranker = XGBRanker(n_jobs=1)
    ranker.load_model(STATE / f"{VERSION}.json")
    return ranker


def rank(e):
    if not e.changes:
        return []
    scores = model().predict(np.array(features(e)))
    return [
        {**e.changes[i].model_dump(), "score": float(scores[i])}
        for i in np.argsort(-scores, kind="stable")
    ]


def anomalies(changes):
    """Only score against a sufficiently varied cluster snapshot."""
    matrix = np.asarray([[c.restarts, c.availability] for c in changes])
    if len(matrix) < 20 or len(np.unique(matrix, axis=0)) < 4:
        return []
    flags = IsolationForest(random_state=SEED, n_estimators=50, contamination=0.05).fit_predict(matrix)
    return [c.model_dump() for c, flag in zip(changes, flags) if flag == -1]


if __name__ == "__main__":
    print({k: v for k, v in train(True).items() if k != "positions"})
