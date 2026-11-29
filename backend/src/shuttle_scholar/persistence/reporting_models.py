from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from shuttle_scholar.persistence.models import Base, UTCDateTime


class ExpenseRecord(Base):
    __tablename__ = "expenses"
    __table_args__ = (
        ForeignKeyConstraint(["lesson_id", "business_id"], ["lessons.id", "lessons.business_id"]),
        UniqueConstraint("business_id", "request_key", name="expense_request"),
        CheckConstraint(
            "amount_minor > 0 AND amount_minor <= 9007199254740991", name="expense_amount"
        ),
        CheckConstraint("version > 0", name="expense_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    month: Mapped[str] = mapped_column(String(7))
    lesson_id: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(120))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_reversed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=lambda: datetime.now(UTC))

    __mapper_args__ = {"version_id_col": version}
