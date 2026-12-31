import time
from collections.abc import Iterator
from concurrent import futures
from datetime import UTC, datetime

import grpc
import structlog

from grpc_platform.config import ServiceSettings
from grpc_platform.db.session import create_db_engine, create_session_factory
from grpc_platform.errors import DomainError
from grpc_platform.generated.platform.v1 import common_pb2, payments_pb2, payments_pb2_grpc
from grpc_platform.kafka.producer import KafkaEventProducer
from grpc_platform.services.health import attach_health_and_reflection
from grpc_platform.services.mappers import (
    CURRENCY_FROM_PROTO,
    CURRENCY_TO_PROTO,
    PAYMENT_STATUS_TO_PROTO,
)
from grpc_platform.services.payments.logic import PaymentsLogic
from grpc_platform.services.payments.repository import PaymentRecord, SqlPaymentRepository

logger = structlog.get_logger(__name__)


def payment_to_proto(record: PaymentRecord) -> payments_pb2.Payment:
    return payments_pb2.Payment(
        id=record.id,
        from_account_id=record.from_account_id,
        to_account_id=record.to_account_id,
        amount=common_pb2.Money(
            minor_units=record.amount_minor,
            currency=CURRENCY_TO_PROTO[record.currency],
        ),
        status=PAYMENT_STATUS_TO_PROTO[record.status],
        idempotency_key=record.idempotency_key,
        description=record.description,
        failure_reason=record.failure_reason,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


class PaymentsServicer(payments_pb2_grpc.PaymentsServiceServicer):
    def __init__(self, logic: PaymentsLogic, step_delay_ms: int = 120) -> None:
        self._logic = logic
        self._step_delay_s = max(step_delay_ms, 0) / 1000.0

    def CreatePayment(
        self,
        request: payments_pb2.CreatePaymentRequest,
        context: grpc.ServicerContext,
    ) -> payments_pb2.CreatePaymentResponse:
        try:
            currency = CURRENCY_FROM_PROTO.get(request.amount.currency, "")
            record = self._logic.create_payment(
                from_account_id=request.from_account_id,
                to_account_id=request.to_account_id,
                amount_minor=request.amount.minor_units,
                currency=currency,
                idempotency_key=request.idempotency_key,
                description=request.description,
            )
            return payments_pb2.CreatePaymentResponse(payment=payment_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def GetPayment(
        self,
        request: payments_pb2.GetPaymentRequest,
        context: grpc.ServicerContext,
    ) -> payments_pb2.GetPaymentResponse:
        try:
            record = self._logic.get_payment(request.payment_id)
            return payments_pb2.GetPaymentResponse(payment=payment_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def ListPayments(
        self,
        request: payments_pb2.ListPaymentsRequest,
        context: grpc.ServicerContext,
    ) -> payments_pb2.ListPaymentsResponse:
        try:
            records, total = self._logic.list_payments(
                account_id=request.account_id,
                limit=request.limit,
                offset=request.offset,
            )
            return payments_pb2.ListPaymentsResponse(
                payments=[payment_to_proto(r) for r in records],
                total=total,
            )
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def CancelPayment(
        self,
        request: payments_pb2.CancelPaymentRequest,
        context: grpc.ServicerContext,
    ) -> payments_pb2.CancelPaymentResponse:
        try:
            record = self._logic.cancel_payment(request.payment_id)
            return payments_pb2.CancelPaymentResponse(payment=payment_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def WatchPaymentStatus(
        self,
        request: payments_pb2.WatchPaymentStatusRequest,
        context: grpc.ServicerContext,
    ) -> Iterator[payments_pb2.PaymentStatusUpdate]:
        try:
            steps = self._logic.build_status_timeline(request.payment_id)
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

        for idx, (status, note) in enumerate(steps):
            if not context.is_active():
                break
            if idx > 0 and self._step_delay_s > 0:
                time.sleep(self._step_delay_s)
            yield payments_pb2.PaymentStatusUpdate(
                payment_id=request.payment_id,
                status=PAYMENT_STATUS_TO_PROTO[status],
                updated_at=datetime.now(UTC).isoformat(),
                note=note,
            )


def serve_payments(settings: ServiceSettings) -> None:
    engine = create_db_engine(settings.database_url)
    repo = SqlPaymentRepository(create_session_factory(engine))
    publisher = KafkaEventProducer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        topic=settings.kafka_payments_topic,
    )
    logic = PaymentsLogic(repo=repo, publisher=publisher)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=16))
    payments_pb2_grpc.add_PaymentsServiceServicer_to_server(
        PaymentsServicer(logic, step_delay_ms=settings.stream_step_delay_ms),
        server,
    )
    service_name = payments_pb2.DESCRIPTOR.services_by_name["PaymentsService"].full_name
    attach_health_and_reflection(server, [service_name])

    server.add_insecure_port(f"[::]:{settings.payments_port}")
    server.start()
    logger.info("payments_service_started", port=settings.payments_port)
    try:
        server.wait_for_termination()
    finally:
        publisher.close()
