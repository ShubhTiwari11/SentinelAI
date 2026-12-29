import argparse
import logging
import os
import time
from pathlib import Path

from confluent_kafka import Consumer, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic
from prometheus_client import Counter, start_http_server

from .domain import Incident
from .store import store

TOPIC = os.getenv("KAFKA_TOPIC", "sentinel.incidents.v1")
DLQ = TOPIC + ".dead"
BROKERS = os.getenv("KAFKA_BROKERS", "127.0.0.1:19092")
CONFIG = {"bootstrap.servers": BROKERS}
failures = Counter("sentinel_dead_letters", "Failed records acknowledged by Kafka", ["reason"])


def provision():
    admin = AdminClient(CONFIG)
    existing = admin.list_topics(timeout=10).topics
    missing = [NewTopic(topic, 3, 1) for topic in (TOPIC, DLQ) if topic not in existing]
    if not missing:
        return
    for future in admin.create_topics(missing).values():
        future.result(timeout=15)


def producer():
    return Producer({**CONFIG, "enable.idempotence": True, "message.timeout.ms": 10000})


def publish(events, topic=TOPIC):
    p, errors = producer(), []
    for e in events:
        p.produce(
            topic,
            key=e.id,
            value=e.model_dump_json(),
            on_delivery=lambda err, _: errors.append(err) if err else None,
        )
        p.poll(0)
    if p.flush(12) or errors:
        raise RuntimeError(f"Kafka delivery failed: {errors}")


def handle(value, persist, dead, delay=time.sleep):
    for attempt in range(3):
        try:
            return persist(Incident.model_validate_json(value))
        except Exception as exc:
            if attempt == 2:
                return dead(value, type(exc).__name__)
            delay(0.25 * 2**attempt)


def dead_letter(value, reason):
    p, errors = producer(), []
    p.produce(
        DLQ,
        value=value,
        headers={"error": reason},
        on_delivery=lambda err, _: errors.append(err) if err else None,
    )
    if p.flush(12) or errors:
        raise RuntimeError("Dead letter not acknowledged")
    failures.labels(reason).inc()


def consume(group):
    consumer = Consumer(
        {
            **CONFIG,
            "group.id": group,
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([TOPIC])
    last = 0
    try:
        while True:
            batch = consumer.consume(num_messages=50, timeout=0.15)
            if time.time() - last > 5:
                store.signal("worker", int(time.time()))
                if consumer.assignment():
                    Path("/tmp/worker-ready").touch()
                last = time.time()
            for msg in batch:
                if msg.error():
                    raise KafkaException(msg.error())
                handle(msg.value(), store.save, dead_letter)
                consumer.store_offsets(message=msg)
            # One synchronous group commit per batch. A crash before it replays
            # only durable, idempotent writes (or acknowledged dead letters).
            if batch:
                consumer.commit(asynchronous=False)
    finally:
        consumer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", default=os.getenv("KAFKA_GROUP", "sentinel-writers"))
    parser.add_argument("--publish", type=Path, help="Replay normalized incident JSONL")
    options = parser.parse_args()
    provision()
    if options.publish:
        publish(Incident.model_validate_json(line) for line in options.publish.read_text().splitlines())
    else:
        start_http_server(9101)
        while True:
            try:
                consume(options.group)
            except Exception:
                logging.exception("Worker disconnected; resuming committed offsets")
                time.sleep(3)
