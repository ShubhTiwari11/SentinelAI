import os
import time
from pathlib import Path

import numpy as np
from langchain_core.embeddings import Embeddings
from pgvector.sqlalchemy import Vector
from prometheus_client import Counter, Histogram
from redis import Redis, RedisError
from sklearn.feature_extraction.text import HashingVectorizer
from sqlalchemy import (
    JSON,
    Column,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    create_engine,
    event,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .domain import Incident

DIM = 512
metadata = MetaData()
incidents = Table(
    "incidents",
    metadata,
    Column("id", String, primary_key=True),
    Column("cluster", String, index=True, nullable=False),
    Column("at", Integer, index=True, nullable=False),
    Column("status", String, nullable=False),
    Column("resolved", Integer),
    Column("payload", JSON, nullable=False),
    Column("embedding", Vector(DIM).with_variant(LargeBinary(), "sqlite"), nullable=False),
)
signals = Table(
    "signals", metadata, Column("name", String, primary_key=True), Column("data", JSON, nullable=False)
)
events = Counter("sentinel_events", "Incident writes by outcome", ["outcome"])
duration = Histogram("sentinel_processing_seconds", "Synchronous incident persistence")


class LocalEmbeddings(Embeddings):
    """Stateless, offline lexical embeddings with no fitting on test cases."""

    vectorizer = HashingVectorizer(n_features=DIM, ngram_range=(1, 2), dtype=np.float32)

    def embed_documents(self, texts):
        return self.vectorizer.transform(texts).toarray().tolist()

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def query(e):
    return " ".join([e.category, e.resource, e.namespace, *e.evidence])


encoder = LocalEmbeddings()


class Store:
    def __init__(self, url=None, redis_url=None):
        directory = Path(os.getenv("STATE_DIR", "state"))
        directory.mkdir(parents=True, exist_ok=True)
        self.db = create_engine(
            url or os.getenv("DATABASE_URL") or f"sqlite:///{directory}/sentinel.db", pool_pre_ping=True
        )
        self.pg = self.db.dialect.name == "postgresql"
        self.insert = pg_insert if self.pg else sqlite_insert
        self.cache = (
            Redis.from_url(redis_url, socket_timeout=0.3, socket_connect_timeout=0.3, retry_on_error=[])
            if redis_url
            else None
        )
        if not self.pg:

            @event.listens_for(self.db, "connect")
            def wal(db, _):
                db.execute("PRAGMA journal_mode=WAL")

    def init(self):
        with self.db.begin() as conn:
            if self.pg:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            metadata.create_all(conn)

    def signal(self, name, data):
        with self.db.begin() as conn:
            conn.execute(
                self.insert(signals)
                .values(name=name, data=data)
                .on_conflict_do_update(index_elements=["name"], set_={"data": data})
            )

    def get_signal(self, name, default=None):
        with self.db.connect() as conn:
            return conn.scalar(select(signals.c.data).where(signals.c.name == name)) or default

    def record(self, e):
        embedding = encoder.embed_query(query(e))
        return dict(
            id=e.id,
            cluster=e.cluster,
            at=e.at,
            status=e.status,
            resolved=e.resolved,
            payload=e.model_dump(mode="json"),
            embedding=embedding if self.pg else np.asarray(embedding, dtype="f").tobytes(),
        )

    def seed(self, examples):
        with self.db.begin() as conn:
            conn.execute(
                self.insert(incidents).on_conflict_do_nothing(), [self.record(e) for e in examples]
            )

    @duration.time()
    def save(self, e):
        key = f"sentinel:committed:{e.id}"
        if self.cache:
            try:
                if self.cache.exists(key):
                    events.labels("redis_duplicate").inc()
                    return False
            except RedisError:
                events.labels("cache_error").inc()
        # The unique constraint arbitrates races; never cache before commit.
        with self.db.begin() as conn:
            created = conn.scalar(
                self.insert(incidents)
                .values(**self.record(e))
                .on_conflict_do_nothing()
                .returning(incidents.c.id)
            )
        if self.cache:
            try:
                self.cache.set(key, "1", ex=3600)
            except RedisError:
                events.labels("cache_error").inc()
        events.labels("stored" if created else "sql_duplicate").inc()
        return bool(created)

    def get(self, key):
        with self.db.connect() as conn:
            data = conn.scalar(select(incidents.c.payload).where(incidents.c.id == key))
        return Incident.model_validate(data) if data else None

    def transition(self, key, status, note):
        e = self.get(key)
        if not e or e.status == "Resolved":
            return None
        previous = e.status
        e.status = status
        if status == "Resolved":
            e.resolved = int(time.time())
            e.resolution = note
        with self.db.begin() as conn:
            updated = conn.execute(
                update(incidents)
                .where(incidents.c.id == key, incidents.c.status == previous)
                .values(payload=e.model_dump(), status=status, resolved=e.resolved)
            )
        return e if updated.rowcount else None

    def rows(self, cluster, since=0, summary=False):
        payload = incidents.c.payload
        if summary and self.pg:
            from sqlalchemy.dialects.postgresql import JSONB, array

            payload = payload.cast(JSONB).op("-")(array(["changes", "evidence", "resolution"]))
        q = select(payload).where(
            incidents.c.cluster == cluster,
            (incidents.c.at >= since)
            | (incidents.c.resolved >= since)
            | (incidents.c.status != "Resolved"),
        )
        with self.db.connect() as conn:
            return list(conn.scalars(q.order_by(incidents.c.at.desc())))

    def nearest(self, e, k=3):
        vec = np.asarray(encoder.embed_query(query(e)), dtype="f")
        c = incidents.c
        stmt = select(c.payload).where(
            c.cluster == e.cluster, c.status == "Resolved", c.resolved < e.at, c.id != e.id
        )
        with self.db.connect() as conn:
            if self.pg:
                distance = c.embedding.cosine_distance(vec)
                result = [
                    (1 - d, p)
                    for p, d in conn.execute(
                        stmt.add_columns(distance).order_by(distance, c.at.desc()).limit(k)
                    )
                ]
            else:
                result = [
                    (float(np.frombuffer(b, dtype="f") @ vec), p)
                    for p, b in conn.execute(stmt.add_columns(c.embedding).order_by(c.at.desc()))
                ]
                result.sort(key=lambda x: -x[0])
        return [
            {
                **{field: p[field] for field in ("id", "category", "resource", "at", "resolution")},
                "similarity": min(1.0, score),
            }
            for score, p in result[:k]
            if score > 0.12
        ]


store = Store(redis_url=os.getenv("REDIS_URL"))
