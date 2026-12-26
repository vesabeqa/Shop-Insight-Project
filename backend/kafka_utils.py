import os
import time

from confluent_kafka import KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
TOPIC = os.getenv("SALES_TOPIC", "sales-events")


def ensure_topic(log) -> None:
    """Wait until Kafka answers, then create the topic if it is missing."""
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})

    while True:
        try:
            metadata = admin.list_topics(timeout=10)
            break
        except KafkaException as exc:
            log.warning("Kafka is not ready (%s). Retrying in 5 seconds", exc)
            time.sleep(5)

    topic = metadata.topics.get(TOPIC)
    if topic is not None and topic.error is None:
        return

    futures = admin.create_topics(
        [NewTopic(TOPIC, num_partitions=1, replication_factor=1)]
    )
    for future in futures.values():
        try:
            future.result()
            log.info("Topic '%s' created", TOPIC)
        except KafkaException as exc:
            log.info("Topic '%s': %s", TOPIC, exc)  # already exists is fine