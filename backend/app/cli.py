import argparse
import asyncio
import getpass
from datetime import datetime, timezone

from sqlalchemy import delete, select

from .db import SessionLocal, engine
from .models import AppSession, ExpenseCategory, ExpenseSubcategory, Merchant, PaymentMode, User
from .security import hash_password


async def seed_options() -> None:
    async with SessionLocal() as db:
        async with db.begin():
            expense = await db.scalar(
                select(ExpenseCategory)
                .where(ExpenseCategory.reporting_type == "EXPENSE")
                .order_by(ExpenseCategory.id)
            )
            if expense is None:
                expense = ExpenseCategory(name="Expense", reporting_type="EXPENSE", active=True, display_order=1)
                db.add(expense)
                await db.flush()
            savings = await db.scalar(
                select(ExpenseCategory)
                .where(ExpenseCategory.reporting_type == "SAVINGS")
                .order_by(ExpenseCategory.id)
            )
            if savings is None:
                savings = ExpenseCategory(name="Savings", reporting_type="SAVINGS", active=True, display_order=2)
                db.add(savings)
                await db.flush()
            for name, order in (("Food", 1), ("Entertainment", 2), ("Grocery", 3), ("Games", 4)):
                exists = await db.scalar(select(ExpenseSubcategory.id).where(
                    ExpenseSubcategory.category_id == expense.id, ExpenseSubcategory.name == name
                ))
                if exists is None:
                    db.add(ExpenseSubcategory(category_id=expense.id, name=name, display_order=order, active=True))
            for name, order in (("UPI", 1), ("Credit Card", 2), ("Bank Transfer", 3), ("Cash", 4)):
                exists = await db.scalar(select(PaymentMode.id).where(PaymentMode.name == name))
                if exists is None:
                    db.add(PaymentMode(name=name, display_order=order, active=True))
            for name, order in (("Amazon", 1), ("Flipkart", 2), ("Swiggy", 3), ("InstaMart", 4), ("Stock Market", 5)):
                exists = await db.scalar(select(Merchant.id).where(Merchant.name == name))
                if exists is None:
                    db.add(Merchant(name=name, display_order=order, active=True))
    print("Default options seeded without changing existing options.")


async def set_password(username: str) -> None:
    first = getpass.getpass("New password: ")
    second = getpass.getpass("Confirm password: ")
    if first != second or len(first) < 8 or first.isdigit():
        raise SystemExit("Passwords must match, contain at least 8 characters, and not be entirely numeric.")
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.username == username))
        if user is None:
            raise SystemExit("User ID not found.")
        user.password = hash_password(first)
        await db.commit()
    print("Password updated.")


async def bootstrap_admin(username: str) -> None:
    if input(f"Type {username!r} to grant the first administrator role: ") != username:
        raise SystemExit("Confirmation did not match; no changes were made.")
    async with SessionLocal() as db:
        existing_admin = await db.scalar(select(User.id).where(
            User.is_active.is_(True),
            (User.is_staff.is_(True) | User.is_superuser.is_(True)),
        ).limit(1))
        if existing_admin is not None:
            raise SystemExit("An active administrator already exists; bootstrap is one-time.")
        user = await db.scalar(select(User).where(User.username == username))
        if user is None:
            raise SystemExit("User ID not found.")
        user.is_staff = True
        user.is_superuser = True
        await db.commit()
    print("First administrator enabled.")


async def cleanup_sessions() -> None:
    async with SessionLocal() as db:
        result = await db.execute(delete(AppSession).where(AppSession.expires_at <= datetime.now(timezone.utc)))
        await db.commit()
        print(f"Removed {result.rowcount or 0} expired sessions.")


async def run(command: str, username: str | None) -> None:
    try:
        if command == "seed-options":
            await seed_options()
        elif command == "set-password" and username:
            await set_password(username)
        elif command == "bootstrap-admin" and username:
            await bootstrap_admin(username)
        elif command == "cleanup-sessions":
            await cleanup_sessions()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Expense Tracker maintenance commands")
    parser.add_argument("command", choices=("seed-options", "set-password", "bootstrap-admin", "cleanup-sessions"))
    parser.add_argument("--username")
    args = parser.parse_args()
    if args.command in {"set-password", "bootstrap-admin"} and not args.username:
        parser.error(f"{args.command} requires --username")
    asyncio.run(run(args.command, args.username))


if __name__ == "__main__":
    main()
