from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index,
    Integer, Numeric, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "expenses_user"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    password: Mapped[str] = mapped_column(String(128))
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    date_joined: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    username: Mapped[str] = mapped_column(String(254), unique=True)
    first_name: Mapped[str] = mapped_column(String(150))
    last_name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(254), default="")


class Family(Base):
    __tablename__ = "expenses_family"
    __table_args__ = (Index("family_name_idx", "name"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FamilyMembership(Base):
    __tablename__ = "expenses_familymembership"
    __table_args__ = (
        CheckConstraint("role IN ('HEAD', 'MEMBER')", name="valid_membership_role"),
        Index("membership_family_role_idx", "family_id", "role"),
        Index("one_head_per_family", "family_id", unique=True, postgresql_where=text("role = 'HEAD'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("expenses_user.id", ondelete="CASCADE"), unique=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("expenses_family.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FamilyJoinRequest(Base):
    __tablename__ = "expenses_familyjoinrequest"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'APPROVED', 'REJECTED')", name="valid_join_status"),
        Index("pending_join_idx", "family_id", "status"),
        Index("one_pending_join_per_user", "user_id", unique=True, postgresql_where=text("status = 'PENDING'")),
        Index(
            "one_pending_family_request", "family_id", "user_id", unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("expenses_user.id", ondelete="CASCADE"))
    family_id: Mapped[int] = mapped_column(ForeignKey("expenses_family.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("expenses_user.id", ondelete="RESTRICT"))


class ExpenseCategory(Base):
    __tablename__ = "expenses_expensecategory"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    reporting_type: Mapped[str] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class ExpenseSubcategory(Base):
    __tablename__ = "expenses_expensesubcategory"
    __table_args__ = (UniqueConstraint("category_id", "name", name="unique_subcategory_per_category"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    category_id: Mapped[int] = mapped_column(ForeignKey("expenses_expensecategory.id", ondelete="RESTRICT"))


class PaymentMode(Base):
    __tablename__ = "expenses_paymentmode"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class Merchant(Base):
    """Maps the current Django OrderCategory lookup, exposed to the UI as Merchant."""
    __tablename__ = "expenses_ordercategory"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class Expense(Base):
    __tablename__ = "expenses_expense"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_expense_amount"),
        Index("expense_owner_date_idx", "owner_id", "expense_date"),
        Index("expense_category_date_idx", "category_id", "expense_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("expenses_user.id", ondelete="CASCADE"))
    category_id: Mapped[int] = mapped_column(ForeignKey("expenses_expensecategory.id", ondelete="RESTRICT"))
    subcategory_id: Mapped[int | None] = mapped_column(ForeignKey("expenses_expensesubcategory.id", ondelete="RESTRICT"))
    payment_mode_id: Mapped[int | None] = mapped_column(ForeignKey("expenses_paymentmode.id", ondelete="RESTRICT"))
    merchant_id: Mapped[int | None] = mapped_column("order_category_id", ForeignKey("expenses_ordercategory.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    expense_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppSession(Base):
    __tablename__ = "app_sessions"
    __table_args__ = (Index("app_sessions_expires_at_idx", "expires_at"),)

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("expenses_user.id", ondelete="CASCADE"))
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
