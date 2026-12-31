import threading
from collections.abc import Callable

import structlog
from confluent_kafka import Consumer, KafkaError

from grpc_platform.kafka.events import PaymentEvent

logger = structlog.get_logger(__name__)


class KafkaEventConsumer:
    def __init__(
        self,
        bootstrap_servers: str,
        topic: str,
        group_id: str,
        handler: Callable[[PaymentEvent], None],
    ) -> None:
        self._topic = topic
        self._handler = handler
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._consumer = Consumer(
            {
                "bootstrap.servers": bootstrap_servers,
                "group.id": group_id,
                "auto.offset.reset": "earliest",
                "enable.auto.commit": False,
            }
        )

    def start(self) -> None:
        self._consumer.subscribe([self._topic])
        self._thread = threading.Thread(target=self._run, name="kafka-consumer", daemon=True)
        self._thread.start()
        logger.info("kafka_consumer_started", topic=self._topic)

    def _run(self) -> None:
        try:
            while not self._stop_event.is_set():
                msg = self._consumer.poll(timeout=0.5)
                if msg is None:
                    continue
                err = msg.error()
                if err is not None:
                    if err.code() != KafkaError._PARTITION_EOF:
                        logger.warning("kafka_poll_error", error=str(err))
                    continue
                raw = msg.value()
                if raw is None:
                    continue
                try:
                    event = PaymentEvent.from_json_bytes(raw)
                    self._handler(event)
                    self._consumer.commit(message=msg, asynchronous=False)
                except Exception as exc:
                    logger.error("kafka_message_processing_failed", error=str(exc))
        finally:
            self._consumer.close()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
