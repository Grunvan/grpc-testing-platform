from grpc_platform.generated.platform.v1 import (
    accounts_pb2,
    common_pb2,
    notifications_pb2,
    payments_pb2,
)

CURRENCY_FROM_PROTO: dict[int, str] = {
    common_pb2.CURRENCY_RUB: "RUB",
    common_pb2.CURRENCY_USD: "USD",
    common_pb2.CURRENCY_EUR: "EUR",
}
CURRENCY_TO_PROTO: dict[str, common_pb2.Currency] = {
    "RUB": common_pb2.CURRENCY_RUB,
    "USD": common_pb2.CURRENCY_USD,
    "EUR": common_pb2.CURRENCY_EUR,
}

ACCOUNT_STATUS_FROM_PROTO: dict[int, str] = {
    accounts_pb2.ACCOUNT_STATUS_ACTIVE: "ACTIVE",
    accounts_pb2.ACCOUNT_STATUS_FROZEN: "FROZEN",
}
ACCOUNT_STATUS_TO_PROTO: dict[str, accounts_pb2.AccountStatus] = {
    "ACTIVE": accounts_pb2.ACCOUNT_STATUS_ACTIVE,
    "FROZEN": accounts_pb2.ACCOUNT_STATUS_FROZEN,
}

PAYMENT_STATUS_TO_PROTO: dict[str, payments_pb2.PaymentStatus] = {
    "PENDING": payments_pb2.PAYMENT_STATUS_PENDING,
    "PROCESSING": payments_pb2.PAYMENT_STATUS_PROCESSING,
    "COMPLETED": payments_pb2.PAYMENT_STATUS_COMPLETED,
    "FAILED": payments_pb2.PAYMENT_STATUS_FAILED,
    "CANCELLED": payments_pb2.PAYMENT_STATUS_CANCELLED,
}

NOTIFICATION_TYPE_TO_PROTO: dict[str, notifications_pb2.NotificationType] = {
    "PAYMENT_CREATED": notifications_pb2.NOTIFICATION_TYPE_PAYMENT_CREATED,
    "PAYMENT_COMPLETED": notifications_pb2.NOTIFICATION_TYPE_PAYMENT_COMPLETED,
    "PAYMENT_FAILED": notifications_pb2.NOTIFICATION_TYPE_PAYMENT_FAILED,
}
