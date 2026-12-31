from typing import Protocol

import structlog
from confluent_kafka import Producer

from grpc_platform.kafka.events import PaymentEvent

logger = structlog.get_logger(__name__)


class EventPublisher(Protocol):
    def publish(self, event: PaymentEvent) -> None: ...


class KafkaEventProducer:
    def __init__(self, bootstrap_servers: str, topic: str) -> None:
        self._topic = topic
        self._producer = Producer(
            {
                "bootstrap.servers": bootstrap_servers,
                "acks": "all",
                "retries": 3,
                "linger.ms": 5,
            }
        )

    def publish(self, event: PaymentEvent) -> None:
        payload = event.to_json_bytes()
        self._producer.produce(
            topic=self._topic,
            key=event.payment_id.encode("utf-8"),
            value=payload,
        )
        self._producer.flush(timeout=5.0)
        logger.info(
            "kafka_event_published",
            topic=self._topic,
            event_id=event.event_id,
            event_type=event.event_type,
            payment_id=event.payment_id,
        )

    def close(self) -> None:
        self._producer.flush(timeout=5.0)
