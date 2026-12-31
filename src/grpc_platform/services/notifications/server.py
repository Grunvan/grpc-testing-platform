from concurrent import futures

import grpc
import structlog

from grpc_platform.config import ServiceSettings
from grpc_platform.db.session import create_db_engine, create_session_factory
from grpc_platform.errors import DomainError
from grpc_platform.generated.platform.v1 import notifications_pb2, notifications_pb2_grpc
from grpc_platform.kafka.consumer import KafkaEventConsumer
from grpc_platform.services.health import attach_health_and_reflection
from grpc_platform.services.mappers import NOTIFICATION_TYPE_TO_PROTO
from grpc_platform.services.notifications.logic import NotificationsLogic
from grpc_platform.services.notifications.repository import (
    NotificationRecord,
    SqlNotificationRepository,
)

logger = structlog.get_logger(__name__)


def notification_to_proto(record: NotificationRecord) -> notifications_pb2.Notification:
    return notifications_pb2.Notification(
        id=record.id,
        event_id=record.event_id,
        account_id=record.account_id,
        payment_id=record.payment_id,
        type=NOTIFICATION_TYPE_TO_PROTO[record.notification_type],
        message=record.message,
        is_read=record.is_read,
        created_at=record.created_at.isoformat(),
    )


class NotificationsServicer(notifications_pb2_grpc.NotificationsServiceServicer):
    def __init__(self, logic: NotificationsLogic) -> None:
        self._logic = logic

    def ListNotifications(
        self,
        request: notifications_pb2.ListNotificationsRequest,
        context: grpc.ServicerContext,
    ) -> notifications_pb2.ListNotificationsResponse:
        try:
            records, total = self._logic.list_notifications(
                account_id=request.account_id,
                unread_only=request.unread_only,
                limit=request.limit,
                offset=request.offset,
            )
            return notifications_pb2.ListNotificationsResponse(
                notifications=[notification_to_proto(r) for r in records],
                total=total,
            )
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def MarkAsRead(
        self,
        request: notifications_pb2.MarkAsReadRequest,
        context: grpc.ServicerContext,
    ) -> notifications_pb2.MarkAsReadResponse:
        try:
            record = self._logic.mark_as_read(request.notification_id)
            return notifications_pb2.MarkAsReadResponse(notification=notification_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def GetUnreadCount(
        self,
        request: notifications_pb2.GetUnreadCountRequest,
        context: grpc.ServicerContext,
    ) -> notifications_pb2.GetUnreadCountResponse:
        try:
            count = self._logic.get_unread_count(request.account_id)
            return notifications_pb2.GetUnreadCountResponse(count=count)
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise


def serve_notifications(settings: ServiceSettings) -> None:
    engine = create_db_engine(settings.database_url)
    repo = SqlNotificationRepository(create_session_factory(engine))
    logic = NotificationsLogic(repo)

    consumer = KafkaEventConsumer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        topic=settings.kafka_payments_topic,
        group_id=settings.kafka_notifications_group,
        handler=lambda evt: _consume_event(logic, evt),
    )
    consumer.start()

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    notifications_pb2_grpc.add_NotificationsServiceServicer_to_server(
        NotificationsServicer(logic), server
    )
    service_name = notifications_pb2.DESCRIPTOR.services_by_name["NotificationsService"].full_name
    attach_health_and_reflection(server, [service_name])

    server.add_insecure_port(f"[::]:{settings.notifications_port}")
    server.start()
    logger.info("notifications_service_started", port=settings.notifications_port)
    try:
        server.wait_for_termination()
    finally:
        consumer.stop()


def _consume_event(logic: NotificationsLogic, evt: object) -> None:
    from grpc_platform.kafka.events import PaymentEvent

    if isinstance(evt, PaymentEvent):
        created = logic.handle_payment_event(evt)
        logger.info("notifications_persisted", event_id=evt.event_id, count=len(created))
