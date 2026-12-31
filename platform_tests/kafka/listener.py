import time
import uuid
from collections.abc import Callable

from confluent_kafka import Consumer, KafkaError

from grpc_platform.kafka.events import PaymentEvent


class KafkaEventListener:
    """Polls a Kafka topic until a PaymentEvent matching the predicate arrives."""

    def __init__(self, bootstrap_servers: str, topic: str) -> None:
        self._topic = topic
        self._consumer = Consumer(
            {
                "bootstrap.servers": bootstrap_servers,
                "group.id": f"test-listener-{uuid.uuid4().hex[:10]}",
                "auto.offset.reset": "earliest",
                "enable.auto.commit": False,
            }
        )
        self._consumer.subscribe([topic])
        self._buffer: list[PaymentEvent] = []

    def wait_for_event(
        self,
        predicate: Callable[[PaymentEvent], bool],
        timeout: float = 15.0,
        description: str = "matching kafka event",
    ) -> PaymentEvent:
        for evt in self._buffer:
            if predicate(evt):
                return evt

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.05, min(0.5, deadline - time.monotonic()))
            msg = self._consumer.poll(timeout=remaining)
            if msg is None:
                continue
            err = msg.error()
            if err is not None:
                if err.code() == KafkaError._PARTITION_EOF:
                    continue
                continue
            raw = msg.value()
            if raw is None:
                continue
            evt = PaymentEvent.from_json_bytes(raw)
            self._buffer.append(evt)
            if predicate(evt):
                return evt

        raise TimeoutError(
            f"Timed out after {timeout:.1f}s waiting for {description} on topic '{self._topic}' "
            f"(observed {len(self._buffer)} events)"
        )

    def wait_for_payment_event(
        self,
        payment_id: str,
        event_type: str = "payment.completed",
        timeout: float = 15.0,
    ) -> PaymentEvent:
        return self.wait_for_event(
            predicate=lambda e: e.payment_id == payment_id and e.event_type == event_type,
            timeout=timeout,
            description=f"{event_type} for payment {payment_id}",
        )

    def close(self) -> None:
        self._consumer.close()
