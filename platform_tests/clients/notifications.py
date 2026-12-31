import grpc

from grpc_platform.generated.platform.v1 import notifications_pb2, notifications_pb2_grpc
from platform_tests.clients.interceptor import AllureGrpcInterceptor


class NotificationsClient:
    def __init__(
        self,
        address: str,
        timeout: float = 5.0,
        interceptor: AllureGrpcInterceptor | None = None,
    ) -> None:
        self._timeout = timeout
        self._raw_channel = grpc.insecure_channel(address)
        self.interceptor = interceptor or AllureGrpcInterceptor()
        self._channel = grpc.intercept_channel(self._raw_channel, self.interceptor)
        self._stub = notifications_pb2_grpc.NotificationsServiceStub(self._channel)

    def list_notifications(
        self,
        account_id: str,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> notifications_pb2.ListNotificationsResponse:
        req = notifications_pb2.ListNotificationsRequest(
            account_id=account_id,
            unread_only=unread_only,
            limit=limit,
            offset=offset,
        )
        return self._stub.ListNotifications(req, timeout=self._timeout)

    def mark_as_read(self, notification_id: str) -> notifications_pb2.Notification:
        req = notifications_pb2.MarkAsReadRequest(notification_id=notification_id)
        resp = self._stub.MarkAsRead(req, timeout=self._timeout)
        return resp.notification

    def get_unread_count(self, account_id: str) -> int:
        req = notifications_pb2.GetUnreadCountRequest(account_id=account_id)
        resp = self._stub.GetUnreadCount(req, timeout=self._timeout)
        return resp.count

    def close(self) -> None:
        self._raw_channel.close()
