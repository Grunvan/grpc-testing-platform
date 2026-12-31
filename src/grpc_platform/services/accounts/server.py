from concurrent import futures

import grpc
import structlog

from grpc_platform.config import ServiceSettings
from grpc_platform.db.session import create_db_engine, create_session_factory
from grpc_platform.errors import DomainError
from grpc_platform.generated.platform.v1 import accounts_pb2, accounts_pb2_grpc, common_pb2
from grpc_platform.services.accounts.logic import AccountsLogic
from grpc_platform.services.accounts.repository import AccountRecord, SqlAccountRepository
from grpc_platform.services.health import attach_health_and_reflection
from grpc_platform.services.mappers import (
    ACCOUNT_STATUS_FROM_PROTO,
    ACCOUNT_STATUS_TO_PROTO,
    CURRENCY_FROM_PROTO,
    CURRENCY_TO_PROTO,
)

logger = structlog.get_logger(__name__)


def account_to_proto(record: AccountRecord) -> accounts_pb2.Account:
    return accounts_pb2.Account(
        id=record.id,
        email=record.email,
        full_name=record.full_name,
        balance=common_pb2.Money(
            minor_units=record.balance_minor,
            currency=CURRENCY_TO_PROTO[record.currency],
        ),
        status=ACCOUNT_STATUS_TO_PROTO[record.status],
        created_at=record.created_at.isoformat(),
    )


class AccountsServicer(accounts_pb2_grpc.AccountsServiceServicer):
    def __init__(self, logic: AccountsLogic) -> None:
        self._logic = logic

    def CreateAccount(
        self,
        request: accounts_pb2.CreateAccountRequest,
        context: grpc.ServicerContext,
    ) -> accounts_pb2.CreateAccountResponse:
        try:
            currency = CURRENCY_FROM_PROTO.get(request.initial_balance.currency, "")
            record = self._logic.create_account(
                email=request.email,
                full_name=request.full_name,
                initial_balance_minor=request.initial_balance.minor_units,
                currency=currency,
            )
            return accounts_pb2.CreateAccountResponse(account=account_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def GetAccount(
        self,
        request: accounts_pb2.GetAccountRequest,
        context: grpc.ServicerContext,
    ) -> accounts_pb2.GetAccountResponse:
        try:
            record = self._logic.get_account(request.account_id)
            return accounts_pb2.GetAccountResponse(account=account_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def ListAccounts(
        self,
        request: accounts_pb2.ListAccountsRequest,
        context: grpc.ServicerContext,
    ) -> accounts_pb2.ListAccountsResponse:
        try:
            currency_filter = (
                CURRENCY_FROM_PROTO.get(request.currency_filter)
                if request.currency_filter != common_pb2.CURRENCY_UNSPECIFIED
                else None
            )
            records, total = self._logic.list_accounts(
                limit=request.limit,
                offset=request.offset,
                currency=currency_filter,
            )
            return accounts_pb2.ListAccountsResponse(
                accounts=[account_to_proto(r) for r in records],
                total=total,
            )
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def AdjustBalance(
        self,
        request: accounts_pb2.AdjustBalanceRequest,
        context: grpc.ServicerContext,
    ) -> accounts_pb2.AdjustBalanceResponse:
        try:
            currency = CURRENCY_FROM_PROTO.get(request.currency, "")
            record = self._logic.adjust_balance(
                account_id=request.account_id,
                delta_minor=request.delta_minor_units,
                currency=currency,
            )
            return accounts_pb2.AdjustBalanceResponse(account=account_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise

    def UpdateAccountStatus(
        self,
        request: accounts_pb2.UpdateAccountStatusRequest,
        context: grpc.ServicerContext,
    ) -> accounts_pb2.UpdateAccountStatusResponse:
        try:
            status = ACCOUNT_STATUS_FROM_PROTO.get(request.status, "")
            record = self._logic.update_status(request.account_id, status)
            return accounts_pb2.UpdateAccountStatusResponse(account=account_to_proto(record))
        except DomainError as exc:
            context.abort(exc.grpc_code, exc.message)
            raise


def serve_accounts(settings: ServiceSettings) -> None:
    engine = create_db_engine(settings.database_url)
    repo = SqlAccountRepository(create_session_factory(engine))
    logic = AccountsLogic(repo)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    accounts_pb2_grpc.add_AccountsServiceServicer_to_server(AccountsServicer(logic), server)
    service_name = accounts_pb2.DESCRIPTOR.services_by_name["AccountsService"].full_name
    attach_health_and_reflection(server, [service_name])

    server.add_insecure_port(f"[::]:{settings.accounts_port}")
    server.start()
    logger.info("accounts_service_started", port=settings.accounts_port)
    server.wait_for_termination()
