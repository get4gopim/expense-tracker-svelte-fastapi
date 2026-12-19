import calendar
import secrets
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db
from .dependencies import (
    CSRF_COOKIE, SESSION_COOKIE, clear_auth_cookies, csrf_protect, get_current_user,
    get_family_membership, get_optional_user, require_family_membership,
    session_expiry, set_auth_cookies,
)
from .models import (
    AppSession, Expense, ExpenseCategory, ExpenseSubcategory, Family, FamilyJoinRequest,
    FamilyMembership, Merchant, PaymentMode, User,
)
from .schemas import ExpensePayload, FamilyCreatePayload, LoginPayload, LookupPayload, RegisterPayload
from .security import hash_password, new_session_values, verify_password

router = APIRouter(prefix="/api")
settings = get_settings()


def local_today() -> date:
    return datetime.now(ZoneInfo(settings.time_zone)).date()


def month_range(year: int | None, month: int | None) -> tuple[date, date]:
    today = local_today()
    year = year or today.year
    month = month or today.month
    try:
        selected = date(year, month, 1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Choose a valid month and year.") from exc
    if selected > date(today.year, today.month, 1):
        selected = date(today.year, today.month, 1)
    return selected, date(selected.year, selected.month, calendar.monthrange(selected.year, selected.month)[1])


def amount_text(value: Decimal | None) -> str:
    return format(value or Decimal("0"), ".2f")


async def new_login_session(db: AsyncSession, user_id: int) -> tuple[str, str]:
    session_id, csrf_token = new_session_values()
    db.add(AppSession(
        session_id=session_id,
        user_id=user_id,
        csrf_token=csrf_token,
        expires_at=session_expiry(),
    ))
    await db.commit()
    return session_id, csrf_token


async def membership_payload(db: AsyncSession, user_id: int) -> dict[str, Any] | None:
    result = await db.execute(
        select(FamilyMembership, Family)
        .join(Family, Family.id == FamilyMembership.family_id)
        .where(FamilyMembership.user_id == user_id)
    )
    row = result.first()
    if row:
        membership, family = row
        return {"role": membership.role, "family": {"id": family.id, "name": family.name}}
    request_row = await db.scalar(
        select(FamilyJoinRequest)
        .where(FamilyJoinRequest.user_id == user_id)
        .order_by(FamilyJoinRequest.requested_at.desc())
        .limit(1)
    )
    if request_row:
        family = await db.get(Family, request_row.family_id)
        return {
            "role": None,
            "family": {"id": family.id, "name": family.name} if family else None,
            "request_status": request_row.status,
        }
    return None


def user_payload(user: User, membership: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "membership": membership,
    }


async def create_auth_session(response: Response, db: AsyncSession, user: User) -> dict[str, Any]:
    session_id, csrf_token = await new_login_session(db, user.id)
    set_auth_cookies(response, session_id, csrf_token)
    membership = await membership_payload(db, user.id)
    return user_payload(user, membership)


@router.get("/csrf")
async def csrf_token(
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    session_id = request.cookies.get(SESSION_COOKIE)
    session_row = getattr(request.state, "app_session", None)
    if user is not None and session_row is not None:
        token = session_row.csrf_token
        response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=settings.secure_cookies, samesite="lax", path="/")
    else:
        token = secrets.token_urlsafe(32)
        if session_id:
            response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax")
    response.set_cookie(CSRF_COOKIE, token, httponly=False, secure=settings.secure_cookies, samesite="lax", path="/")
    return {"csrf_token": token}


@router.post("/auth/register", dependencies=[Depends(csrf_protect)])
async def register(payload: RegisterPayload, response: Response, db: AsyncSession = Depends(get_db)):
    existing = await db.scalar(select(User.id).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(status_code=409, detail="That User ID is already in use.")
    user = User(
        username=payload.username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=str(payload.email).casefold() if payload.email else "",
        password=hash_password(payload.password),
        is_active=True,
        is_staff=False,
        is_superuser=False,
        date_joined=datetime.now(timezone.utc),
    )
    db.add(user)
    try:
        await db.flush()
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="That User ID is already in use.") from exc
    return {"user": await create_auth_session(response, db, user)}


@router.post("/auth/login", dependencies=[Depends(csrf_protect)])
async def login(payload: LoginPayload, response: Response, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.username == payload.username))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User ID or password is incorrect.")
    valid, needs_rehash = verify_password(payload.password, user.password)
    if not valid:
        raise HTTPException(status_code=401, detail="User ID or password is incorrect.")
    user.last_login = datetime.now(timezone.utc)
    if needs_rehash:
        user.password = hash_password(payload.password)
    await db.commit()
    return {"user": await create_auth_session(response, db, user)}


@router.post("/auth/logout", dependencies=[Depends(csrf_protect)])
async def logout(
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    session_row = getattr(request.state, "app_session", None)
    if session_row is not None:
        await db.execute(delete(AppSession).where(AppSession.session_id == session_row.session_id))
        await db.commit()
    clear_auth_cookies(response)
    return {"ok": True}


@router.get("/auth/me")
async def current_user(user: User | None = Depends(get_optional_user), db: AsyncSession = Depends(get_db)):
    if user is None:
        return {"user": None}
    return {"user": user_payload(user, await membership_payload(db, user.id))}


@router.get("/family/link")
async def family_link_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    membership = await get_family_membership(user.id, db)
    if membership:
        return {"linked": True, "membership": await membership_payload(db, user.id)}
    status_row = await db.scalar(
        select(FamilyJoinRequest)
        .where(FamilyJoinRequest.user_id == user.id)
        .order_by(FamilyJoinRequest.requested_at.desc())
        .limit(1)
    )
    status = status_row.status if status_row else None
    return {
        "linked": False,
        "request_status": status,
        "family_name": (await db.get(Family, status_row.family_id)).name if status_row and await db.get(Family, status_row.family_id) else None,
    }


@router.get("/family/search")
async def family_search(q: str = Query(default="", max_length=150), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    term = q.strip()
    if len(term) < 4:
        return {"families": []}
    memberships = await db.scalar(select(FamilyMembership.id).where(FamilyMembership.user_id == user.id))
    if memberships is not None:
        return {"families": []}
    rows = (await db.scalars(
        select(Family).where(Family.name.ilike(f"%{term}%")).order_by(Family.name).limit(10)
    )).all()
    return {"families": [{"id": row.id, "name": row.name} for row in rows]}


@router.post("/family/create", dependencies=[Depends(csrf_protect)])
async def family_create(payload: FamilyCreatePayload, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if await get_family_membership(user.id, db):
        raise HTTPException(status_code=409, detail="Your account is already linked to a family.")
    family = Family(name=payload.name, created_at=datetime.now(timezone.utc))
    db.add(family)
    try:
        await db.flush()
        db.add(FamilyMembership(user_id=user.id, family_id=family.id, role="HEAD", joined_at=datetime.now(timezone.utc)))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A family membership could not be created.") from exc
    return {"membership": {"role": "HEAD", "family": {"id": family.id, "name": family.name}}}


@router.post("/family/requests/{family_id}", dependencies=[Depends(csrf_protect)])
async def family_request(family_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if await get_family_membership(user.id, db):
        raise HTTPException(status_code=409, detail="Your account is already linked to a family.")
    family = await db.get(Family, family_id)
    if family is None:
        raise HTTPException(status_code=404, detail="Family not found.")
    pending = await db.scalar(select(FamilyJoinRequest.id).where(
        FamilyJoinRequest.user_id == user.id, FamilyJoinRequest.status == "PENDING"
    ))
    if pending:
        raise HTTPException(status_code=409, detail="You already have a pending family request.")
    row = FamilyJoinRequest(
        user_id=user.id,
        family_id=family_id,
        status="PENDING",
        requested_at=datetime.now(timezone.utc),
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A request is already pending.") from exc
    return {"request_status": "PENDING"}


@router.get("/family/requests")
async def family_requests(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    membership = await get_family_membership(user.id, db)
    if membership is None or membership.role != "HEAD":
        raise HTTPException(status_code=403, detail="Only a family head can view requests.")
    result = await db.execute(
        select(FamilyJoinRequest, User)
        .join(User, User.id == FamilyJoinRequest.user_id)
        .where(FamilyJoinRequest.family_id == membership.family_id, FamilyJoinRequest.status == "PENDING")
        .order_by(FamilyJoinRequest.requested_at)
    )
    return {"requests": [
        {
            "id": join_request.id,
            "username": requester.username,
            "name": f"{requester.first_name} {requester.last_name}".strip(),
            "requested_at": join_request.requested_at,
        }
        for join_request, requester in result.all()
    ]}


@router.post("/family/requests/{request_id}/{decision}", dependencies=[Depends(csrf_protect)])
async def decide_family_request(
    request_id: int,
    decision: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await get_family_membership(user.id, db)
    if membership is None or membership.role != "HEAD":
        raise HTTPException(status_code=403, detail="Only a family head can decide requests.")
    if decision not in ("approve", "reject"):
        raise HTTPException(status_code=404, detail="Decision not found.")
    join_request = await db.scalar(
        select(FamilyJoinRequest)
        .where(
            FamilyJoinRequest.id == request_id,
            FamilyJoinRequest.family_id == membership.family_id,
            FamilyJoinRequest.status == "PENDING",
        )
        .with_for_update()
    )
    if join_request is None:
        raise HTTPException(status_code=404, detail="Pending request not found.")
    try:
        join_request.status = "APPROVED" if decision == "approve" else "REJECTED"
        join_request.decided_at = datetime.now(timezone.utc)
        join_request.decided_by_id = user.id
        if decision == "approve":
            existing = await db.scalar(select(FamilyMembership.id).where(FamilyMembership.user_id == join_request.user_id))
            if existing:
                await db.rollback()
                raise HTTPException(status_code=409, detail="This user is already linked to a family.")
            db.add(FamilyMembership(
                user_id=join_request.user_id,
                family_id=membership.family_id,
                role="MEMBER",
                joined_at=datetime.now(timezone.utc),
            ))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="The request conflicts with an existing membership.") from exc
    return {"request_status": join_request.status}


async def active_lookup(db: AsyncSession, model, item_id: int, label: str):
    item = await db.get(model, item_id)
    if item is None or not item.active:
        raise HTTPException(status_code=422, detail=f"Choose an active {label}.")
    return item


@router.get("/options")
async def get_options(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    category_rows = (await db.scalars(select(ExpenseCategory).where(ExpenseCategory.active.is_(True)).order_by(
        ExpenseCategory.display_order, ExpenseCategory.name
    ))).all()
    subcategory_rows = (await db.scalars(select(ExpenseSubcategory).where(ExpenseSubcategory.active.is_(True)).order_by(
        ExpenseSubcategory.display_order, ExpenseSubcategory.name
    ))).all()
    payment_rows = (await db.scalars(select(PaymentMode).where(PaymentMode.active.is_(True)).order_by(
        PaymentMode.display_order, PaymentMode.name
    ))).all()
    merchant_rows = (await db.scalars(select(Merchant).where(Merchant.active.is_(True)).order_by(
        Merchant.display_order, Merchant.name
    ))).all()
    return {
        "categories": [{"id": row.id, "name": row.name, "reporting_type": row.reporting_type} for row in category_rows],
        "subcategories": [{"id": row.id, "name": row.name, "category_id": row.category_id} for row in subcategory_rows],
        "payment_modes": [{"id": row.id, "name": row.name} for row in payment_rows],
        "merchants": [{"id": row.id, "name": row.name} for row in merchant_rows],
        "currency": settings.currency,
        "currency_symbol": settings.currency_symbol,
    }


def require_expense_access(membership):
    if membership is None:
        raise HTTPException(status_code=403, detail="Link your account to a family first.")


async def expense_row_payloads(db: AsyncSession, rows: list[Expense]) -> list[dict[str, Any]]:
    if not rows:
        return []
    row_ids = [row.id for row in rows]
    result = await db.execute(
        select(
            Expense,
            ExpenseCategory.name,
            ExpenseCategory.reporting_type,
            ExpenseSubcategory.name,
            PaymentMode.name,
            Merchant.name,
        )
        .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
        .outerjoin(ExpenseSubcategory, ExpenseSubcategory.id == Expense.subcategory_id)
        .outerjoin(PaymentMode, PaymentMode.id == Expense.payment_mode_id)
        .outerjoin(Merchant, Merchant.id == Expense.merchant_id)
        .where(Expense.id.in_(row_ids))
    )
    payload_by_id = {
        row.id: {
            "id": row.id,
            "amount": amount_text(row.amount),
            "expense_date": row.expense_date.isoformat(),
            "category_id": row.category_id,
            "category_name": category_name,
            "reporting_type": reporting_type,
            "subcategory_id": row.subcategory_id,
            "subcategory_name": subcategory_name,
            "payment_mode_id": row.payment_mode_id,
            "payment_mode_name": payment_name,
            "merchant_id": row.merchant_id,
            "merchant_name": merchant_name,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row, category_name, reporting_type, subcategory_name, payment_name, merchant_name in result.all()
    }
    return [payload_by_id[row.id] for row in rows]


async def expense_row_payload(db: AsyncSession, row: Expense) -> dict[str, Any]:
    return (await expense_row_payloads(db, [row]))[0]


@router.get("/expenses")
async def list_expenses(
    day: date | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    selected_day = day or local_today()
    where_clause = and_(Expense.owner_id == user.id, Expense.expense_date == selected_day)
    total = await db.scalar(select(func.count()).select_from(Expense).where(where_clause)) or 0
    rows = (await db.scalars(
        select(Expense)
        .where(where_clause)
        .order_by(Expense.created_at.desc(), Expense.id.desc())
        .offset(offset)
        .limit(limit)
    )).all()
    payloads = await expense_row_payloads(db, list(rows))
    totals = {"EXPENSE": Decimal("0"), "SAVINGS": Decimal("0")}
    totals_rows = await db.execute(
        select(ExpenseCategory.reporting_type, func.sum(Expense.amount))
        .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
        .where(where_clause)
        .group_by(ExpenseCategory.reporting_type)
    )
    for reporting_type, amount in totals_rows.all():
        if reporting_type in totals:
            totals[reporting_type] = amount
    return {
        "date": selected_day.isoformat(),
        "expenses": payloads,
        "totals": {key.lower(): amount_text(value) for key, value in totals.items()},
        "offset": offset,
        "limit": limit,
        "total": total,
    }


async def validate_expense_payload(db: AsyncSession, payload: ExpensePayload) -> ExpenseCategory:
    category = await active_lookup(db, ExpenseCategory, payload.category_id, "type")
    if category.reporting_type not in {"EXPENSE", "SAVINGS"}:
        raise HTTPException(status_code=422, detail="Choose a valid record type.")
    if payload.subcategory_id:
        subcategory = await active_lookup(db, ExpenseSubcategory, payload.subcategory_id, "sub-category")
        if subcategory.category_id != category.id:
            raise HTTPException(status_code=422, detail="Sub-category must belong to the selected type.")
    if payload.payment_mode_id:
        await active_lookup(db, PaymentMode, payload.payment_mode_id, "payment mode")
    if payload.merchant_id:
        await active_lookup(db, Merchant, payload.merchant_id, "merchant")
    return category


def expense_values(payload: ExpensePayload, user_id: int) -> dict[str, Any]:
    return {
        "owner_id": user_id,
        "category_id": payload.category_id,
        "subcategory_id": payload.subcategory_id,
        "payment_mode_id": payload.payment_mode_id,
        "merchant_id": payload.merchant_id,
        "amount": payload.amount,
        "expense_date": payload.expense_date,
    }


@router.post("/expenses", dependencies=[Depends(csrf_protect)])
async def create_expense(
    payload: ExpensePayload,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    await validate_expense_payload(db, payload)
    now = datetime.now(timezone.utc)
    row = Expense(**expense_values(payload, user.id), created_at=now, updated_at=now)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"expense": await expense_row_payload(db, row)}


async def owned_expense(db: AsyncSession, expense_id: int, user_id: int) -> Expense:
    row = await db.scalar(select(Expense).where(Expense.id == expense_id, Expense.owner_id == user_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Expense not found.")
    return row


@router.get("/expenses/{expense_id}")
async def get_expense(
    expense_id: int,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    row = await owned_expense(db, expense_id, user.id)
    return {"expense": await expense_row_payload(db, row)}


@router.put("/expenses/{expense_id}", dependencies=[Depends(csrf_protect)])
async def update_expense(
    expense_id: int,
    payload: ExpensePayload,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    row = await owned_expense(db, expense_id, user.id)
    await validate_expense_payload(db, payload)
    for key, value in expense_values(payload, user.id).items():
        if key != "owner_id":
            setattr(row, key, value)
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(row)
    return {"expense": await expense_row_payload(db, row)}


@router.delete("/expenses/{expense_id}", dependencies=[Depends(csrf_protect)])
async def delete_expense(
    expense_id: int,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    row = await owned_expense(db, expense_id, user.id)
    await db.delete(row)
    await db.commit()
    return {"ok": True}


async def chart_values(db: AsyncSession, owner_ids: list[int], start: date, end: date):
    rows = await db.execute(
        select(Expense.owner_id, Expense.expense_date, ExpenseCategory.reporting_type, func.sum(Expense.amount))
        .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
        .where(
            Expense.owner_id.in_(owner_ids),
            Expense.expense_date >= start,
            Expense.expense_date <= end,
        )
        .group_by(Expense.owner_id, Expense.expense_date, ExpenseCategory.reporting_type)
    )
    return rows.all()


def grouped_days(rows, owner_id: int, start: date, end: date):
    by_day: dict[date, dict[str, Decimal]] = {}
    cursor = start
    while cursor <= end:
        by_day[cursor] = {"EXPENSE": Decimal("0"), "SAVINGS": Decimal("0")}
        cursor = date.fromordinal(cursor.toordinal() + 1)
    for row_owner_id, expense_day, reporting_type, amount in rows:
        if row_owner_id == owner_id and expense_day in by_day and reporting_type in by_day[expense_day]:
            by_day[expense_day][reporting_type] += amount
    return [
        {"date": day.isoformat(), "expense": amount_text(values["EXPENSE"]), "savings": amount_text(values["SAVINGS"])}
        for day, values in by_day.items()
    ]


async def subcategory_totals(db: AsyncSession, owner_ids: list[int], start: date, end: date):
    rows = await db.execute(
        select(ExpenseSubcategory.name, func.sum(Expense.amount))
        .outerjoin(ExpenseSubcategory, ExpenseSubcategory.id == Expense.subcategory_id)
        .where(Expense.owner_id.in_(owner_ids), Expense.expense_date >= start, Expense.expense_date <= end)
        .group_by(ExpenseSubcategory.name)
        .order_by(func.sum(Expense.amount).desc())
    )
    return [{"name": name or "Uncategorized", "total": amount_text(total)} for name, total in rows.all()]


async def daily_totals_for_user(db: AsyncSession, owner_id: int, day: date):
    rows = await chart_values(db, [owner_id], day, day)
    values = {"EXPENSE": Decimal("0"), "SAVINGS": Decimal("0")}
    for _, _, reporting_type, amount in rows:
        if reporting_type in values:
            values[reporting_type] += amount
    return {"expense": amount_text(values["EXPENSE"]), "savings": amount_text(values["SAVINGS"])}


@router.get("/dashboard/user")
async def user_dashboard(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    require_expense_access(membership)
    start, end = month_range(year, month)
    today = local_today()
    monthly_rows = await chart_values(db, [user.id], start, end)
    today_rows = await chart_values(db, [user.id], today, today)
    return {
        "year": start.year,
        "month": start.month,
        "today_date": today.isoformat(),
        "month_days": grouped_days(monthly_rows, user.id, start, end),
        "today": await daily_totals_for_user(db, user.id, today),
        "month_subcategories": await subcategory_totals(db, [user.id], start, end),
        "today_subcategories": await subcategory_totals(db, [user.id], today, today),
    }


@router.get("/dashboard/family")
async def family_dashboard(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(get_current_user),
    membership: FamilyMembership = Depends(require_family_membership),
    db: AsyncSession = Depends(get_db),
):
    if membership.role != "HEAD":
        raise HTTPException(status_code=403, detail="Only a family head can view this dashboard.")
    start, end = month_range(year, month)
    result = await db.execute(
        select(FamilyMembership, User)
        .join(User, User.id == FamilyMembership.user_id)
        .where(FamilyMembership.family_id == membership.family_id)
        .order_by(FamilyMembership.joined_at, User.id)
    )
    members = result.all()
    member_ids = [member.id for _, member in members]
    chart_rows = await chart_values(db, member_ids, start, end) if member_ids else []
    totals_rows = await db.execute(
        select(Expense.owner_id, func.sum(Expense.amount))
        .where(Expense.owner_id.in_(member_ids), Expense.expense_date >= start, Expense.expense_date <= end)
        .group_by(Expense.owner_id)
    ) if member_ids else None
    totals_by_id = {owner_id: amount for owner_id, amount in totals_rows.all()} if totals_rows else {}
    member_data = []
    for _, member in members:
        name = f"{member.first_name} {member.last_name}".strip() or member.username
        member_data.append({
            "id": member.id,
            "name": name,
            "total": amount_text(totals_by_id.get(member.id)),
            "days": grouped_days(chart_rows, member.id, start, end),
        })
    return {"year": start.year, "month": start.month, "members": member_data}


def is_admin(user: User) -> bool:
    return bool(user.is_active and (user.is_staff or user.is_superuser))


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user


LOOKUP_MODELS = {
    "categories": ExpenseCategory,
    "subcategories": ExpenseSubcategory,
    "payment-modes": PaymentMode,
    "merchants": Merchant,
}


@router.get("/admin/lookups")
async def admin_lookups(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    data: dict[str, list[dict[str, Any]]] = {}
    for key, model in LOOKUP_MODELS.items():
        rows = (await db.scalars(select(model).order_by(model.display_order, model.name))).all()
        data[key] = [
            {
                "id": row.id,
                "name": row.name,
                "active": row.active,
                "display_order": row.display_order,
                **({"reporting_type": row.reporting_type} if isinstance(row, ExpenseCategory) else {}),
                **({"category_id": row.category_id} if isinstance(row, ExpenseSubcategory) else {}),
            }
            for row in rows
        ]
    return data


@router.post("/admin/lookups/subcategories", dependencies=[Depends(csrf_protect)])
async def admin_create_subcategory(
    payload: LookupPayload,
    category_id: int = Query(gt=0),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    category = await db.get(ExpenseCategory, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Parent type not found.")
    row = ExpenseSubcategory(
        name=payload.name, active=payload.active,
        display_order=payload.display_order, category_id=category_id,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A sub-category with that name already exists for this type.") from exc
    return {"id": row.id, "name": row.name, "category_id": row.category_id, "active": row.active}


@router.put("/admin/lookups/subcategories/{item_id}", dependencies=[Depends(csrf_protect)])
async def admin_update_subcategory(
    item_id: int,
    payload: LookupPayload,
    category_id: int = Query(gt=0),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(ExpenseSubcategory, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Sub-category not found.")
    if await db.get(ExpenseCategory, category_id) is None:
        raise HTTPException(status_code=404, detail="Parent type not found.")
    if row.category_id != category_id:
        used = await db.scalar(select(Expense.id).where(Expense.subcategory_id == row.id).limit(1))
        if used is not None:
            raise HTTPException(status_code=409, detail="The parent of a sub-category used by expenses cannot change.")
    row.name = payload.name
    row.active = payload.active
    row.display_order = payload.display_order
    row.category_id = category_id
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A sub-category with that name already exists for this type.") from exc
    return {"id": row.id, "name": row.name, "category_id": row.category_id, "active": row.active}


@router.post("/admin/lookups/{kind}", dependencies=[Depends(csrf_protect)])
async def admin_create_lookup(
    kind: str,
    payload: LookupPayload,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    model = LOOKUP_MODELS.get(kind)
    if model is None or kind == "subcategories":
        raise HTTPException(status_code=404, detail="Lookup type not found.")
    values = {"name": payload.name, "active": payload.active, "display_order": payload.display_order}
    if model is ExpenseCategory:
        if payload.reporting_type is None:
            raise HTTPException(status_code=422, detail="A stable reporting type is required.")
        values["reporting_type"] = payload.reporting_type
    row = model(**values)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A lookup with that name already exists.") from exc
    return {"id": row.id, "name": row.name, "active": row.active, "display_order": row.display_order}


@router.put("/admin/lookups/{kind}/{item_id}", dependencies=[Depends(csrf_protect)])
async def admin_update_lookup(
    kind: str,
    item_id: int,
    payload: LookupPayload,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    model = LOOKUP_MODELS.get(kind)
    if model is None or kind == "subcategories":
        raise HTTPException(status_code=404, detail="Lookup type not found.")
    row = await db.get(model, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Lookup option not found.")
    if model is ExpenseCategory:
        if payload.reporting_type is None:
            raise HTTPException(status_code=422, detail="A stable reporting type is required.")
        if row.reporting_type != payload.reporting_type:
            used = await db.scalar(select(Expense.id).where(Expense.category_id == row.id).limit(1))
            if used is not None:
                raise HTTPException(status_code=409, detail="The reporting type of a category used by expenses cannot change.")
        if row.active and not payload.active:
            other_active = await db.scalar(select(ExpenseCategory.id).where(
                ExpenseCategory.reporting_type == row.reporting_type,
                ExpenseCategory.active.is_(True),
                ExpenseCategory.id != row.id,
            ).limit(1))
            if other_active is None:
                raise HTTPException(status_code=409, detail="Keep at least one active category for each reporting type.")
    row.name = payload.name
    row.active = payload.active
    row.display_order = payload.display_order
    if model is ExpenseCategory:
        row.reporting_type = payload.reporting_type
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A lookup with that name already exists.") from exc
    return {"id": row.id, "name": row.name, "active": row.active, "display_order": row.display_order}


@router.get("/admin/expenses")
async def admin_expenses(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    total = await db.scalar(select(func.count()).select_from(Expense)) or 0
    rows = (await db.scalars(
        select(Expense).order_by(Expense.expense_date.desc(), Expense.id.desc()).offset(offset).limit(limit)
    )).all()
    payloads = await expense_row_payloads(db, list(rows))
    for payload, row in zip(payloads, rows, strict=True):
        payload["owner_id"] = row.owner_id
    return {"expenses": payloads, "offset": offset, "limit": limit, "total": total}


@router.get("/configuration")
async def public_configuration():
    return {
        "currency": settings.currency,
        "currency_symbol": settings.currency_symbol,
        "time_zone": settings.time_zone,
        "today": local_today().isoformat(),
    }


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/ready")
async def readiness(db: AsyncSession = Depends(get_db)):
    try:
        await db.scalar(select(1))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc
    return {"status": "ready", "database": "connected"}
