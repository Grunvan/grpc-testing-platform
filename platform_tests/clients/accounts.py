import grpc

from grpc_platform.generated.platform.v1 import accounts_pb2, accounts_pb2_grpc, common_pb2
from platform_tests.clients.interceptor import AllureGrpcInterceptor

CURRENCY_MAP: dict[str, common_pb2.Currency] = {
    "RUB": common_pb2.CURRENCY_RUB,
    "USD": common_pb2.CURRENCY_USD,
    "EUR": common_pb2.CURRENCY_EUR,
}

STATUS_MAP: dict[str, accounts_pb2.AccountStatus] = {
    "ACTIVE": accounts_pb2.ACCOUNT_STATUS_ACTIVE,
    "FROZEN": accounts_pb2.ACCOUNT_STATUS_FROZEN,
}


class AccountsClient:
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
        self._stub = accounts_pb2_grpc.AccountsServiceStub(self._channel)

    def create_account(
        self,
        email: str,
        full_name: str,
        initial_balance_minor: int = 0,
        currency: str = "RUB",
        metadata: list[tuple[str, str]] | None = None,
    ) -> accounts_pb2.Account:
        req = accounts_pb2.CreateAccountRequest(
            email=email,
            full_name=full_name,
            initial_balance=common_pb2.Money(
                minor_units=initial_balance_minor,
                currency=CURRENCY_MAP.get(currency, common_pb2.CURRENCY_UNSPECIFIED),
            ),
        )
        resp = self._stub.CreateAccount(req, timeout=self._timeout, metadata=metadata)
        return resp.account

    def get_account(
        self,
        account_id: str,
        metadata: list[tuple[str, str]] | None = None,
    ) -> accounts_pb2.Account:
        req = accounts_pb2.GetAccountRequest(account_id=account_id)
        resp = self._stub.GetAccount(req, timeout=self._timeout, metadata=metadata)
        return resp.account

    def list_accounts(
        self,
        limit: int = 20,
        offset: int = 0,
        currency: str | None = None,
    ) -> accounts_pb2.ListAccountsResponse:
        req = accounts_pb2.ListAccountsRequest(
            limit=limit,
            offset=offset,
            currency_filter=(
                CURRENCY_MAP.get(currency, common_pb2.CURRENCY_UNSPECIFIED)
                if currency is not None
                else common_pb2.CURRENCY_UNSPECIFIED
            ),
        )
        return self._stub.ListAccounts(req, timeout=self._timeout)

    def adjust_balance(
        self,
        account_id: str,
        delta_minor: int,
        currency: str = "RUB",
    ) -> accounts_pb2.Account:
        req = accounts_pb2.AdjustBalanceRequest(
            account_id=account_id,
            delta_minor_units=delta_minor,
            currency=CURRENCY_MAP.get(currency, common_pb2.CURRENCY_UNSPECIFIED),
        )
        resp = self._stub.AdjustBalance(req, timeout=self._timeout)
        return resp.account

    def update_status(self, account_id: str, status: str) -> accounts_pb2.Account:
        req = accounts_pb2.UpdateAccountStatusRequest(
            account_id=account_id,
            status=STATUS_MAP.get(status, accounts_pb2.ACCOUNT_STATUS_UNSPECIFIED),
        )
        resp = self._stub.UpdateAccountStatus(req, timeout=self._timeout)
        return resp.account

    def close(self) -> None:
        self._raw_channel.close()
