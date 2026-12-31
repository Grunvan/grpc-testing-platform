from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from grpc_platform.db.models import AccountModel, NotificationModel, PaymentModel
from grpc_platform.db.session import create_db_engine, create_session_factory


class DatabaseHelper:
    def __init__(self, database_url: str) -> None:
        self._engine = create_db_engine(database_url)
        self._session_factory: sessionmaker[Session] = create_session_factory(self._engine)

    def get_account(self, account_id: str) -> AccountModel | None:
        with self._session_factory() as session:
            return session.get(AccountModel, account_id)

    def get_payment(self, payment_id: str) -> PaymentModel | None:
        with self._session_factory() as session:
            return session.get(PaymentModel, payment_id)

    def count_payments_by_idempotency_key(self, key: str) -> int:
        with self._session_factory() as session:
            stmt = (
                select(func.count())
                .select_from(PaymentModel)
                .where(PaymentModel.idempotency_key == key)
            )
            return int(session.scalar(stmt) or 0)

    def get_notifications_for_payment(self, payment_id: str) -> list[NotificationModel]:
        with self._session_factory() as session:
            stmt = select(NotificationModel).where(NotificationModel.payment_id == payment_id)
            return list(session.scalars(stmt).all())

    def assert_account_balance(self, account_id: str, expected_minor: int) -> AccountModel:
        account = self.get_account(account_id)
        assert account is not None, f"Account {account_id} not found in DB"
        assert account.balance_minor == expected_minor, (
            f"Account {account_id} balance mismatch: "
            f"expected {expected_minor}, actual {account.balance_minor}"
        )
        return account

    def assert_payment_status(self, payment_id: str, expected_status: str) -> PaymentModel:
        payment = self.get_payment(payment_id)
        assert payment is not None, f"Payment {payment_id} not found in DB"
        assert payment.status == expected_status, (
            f"Payment {payment_id} status mismatch: "
            f"expected {expected_status}, actual {payment.status}"
        )
        return payment

    def close(self) -> None:
        self._engine.dispose()
