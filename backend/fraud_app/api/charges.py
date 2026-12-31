from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from fraud_app import csv_files
from fraud_app.api.deps import Cardholder, Services, SignedIn, Svc, User, database_for
from fraud_app.charge_input import BadInput, parse_charge
from fraud_app.db.charges import (
    add_history,
    all_charges,
    check_charge,
    lock_person,
    normal_charges,
)
from fraud_app.db.views import SELECT, amount, charge_json, local_time, one_charge, tip_json
from fraud_app.scoring import rules
from fraud_app.scoring.models import CATEGORIES, ENTRY_METHODS
from fraud_app.scoring.money import CURRENCIES
from fraud_app.scoring.places import all_places
from fraud_app.scoring.tips import check_tip_against

router = APIRouter(prefix="/api")

AGENT_REVIEWS_PER_FILE = 20

Text = Annotated[str, Field(max_length=200)]


class NewCharge(BaseModel):
    """Amounts are text, such as "45.00", so no cents are lost to rounding."""

    transaction_time: Text
    merchant_name: Text
    merchant_category: Text
    purchase_amount: Text
    tip_amount: Text = "0"
    service_charge_included: bool = False
    currency: Text
    country: Text
    city: Text = ""
    entry_method: Text


@router.get("/reference")
def reference(user: SignedIn) -> dict[str, Any]:
    """Choices for the charge form."""
    return {
        "categories": CATEGORIES,
        "entry_methods": ENTRY_METHODS,
        "currencies": [
            {"code": code, "decimal_places": places} for code, (places, _) in CURRENCIES.items()
        ],
        "cities": [
            {"country": p.country, "city": p.city, "time_zone": p.time_zone}
            for p in all_places().values()
        ],
    }


@router.post("/charges", status_code=201)
def submit_charge(
    body: NewCharge,
    services: Svc,
    user: Cardholder,
    idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9-]{8,64}$")],
) -> dict[str, Any]:
    services.limits.use(f"charges:{user.id}", 30, 60)
    try:
        charge = parse_charge(**body.model_dump())
    except BadInput as error:
        raise HTTPException(422, {"field": error.field, "message": str(error)}) from error
    key = f"form:{idempotency_key}"
    with database_for(services, user) as db:
        # A second click sends the same key, saves nothing and gets the first answer again.
        agents_from = None if services.settings.agents == "off" else 0
        check_charge(db, user.id, charge, source="form", dedupe_key=key, agents_from=agents_from)
        saved = db.execute(
            "SELECT id FROM transactions WHERE user_id = %s AND dedupe_key = %s", [user.id, key]
        ).fetchone()
        return one_charge(db, saved["id"], analyst=False)


class TipQuestion(BaseModel):
    merchant_category: Text
    purchase_amount: Text
    tip_amount: Text
    service_charge_included: bool = False
    currency: Text


@router.post("/tips/check")
def tip_check(body: TipQuestion, services: Svc, user: Cardholder) -> dict[str, Any]:
    """Check a tip while it is still being typed, so a mistake is caught before paying.
    Saves nothing."""
    services.limits.use(f"tips:{user.id}", 120, 60)
    try:
        # Only the amounts and category matter here. The rest are valid placeholders.
        charge = parse_charge(
            **body.model_dump(),
            transaction_time=datetime.now(UTC).isoformat(timespec="seconds"),
            merchant_name="Tip check",
            country=user.row["home_country"],
            city="",
            entry_method="online",
        )
    except BadInput as error:
        raise HTTPException(422, {"field": error.field, "message": str(error)}) from error
    with database_for(services, user) as db:
        history = normal_charges(db, user.id, charge.occurred_at)
    return tip_json(vars(check_tip_against(charge, history)), charge.currency)


@router.get("/assessments/{assessment_id}")
def assessment(assessment_id: int, services: Svc, user: SignedIn) -> dict[str, Any]:
    with database_for(services, user) as db:
        row = db.execute(
            "SELECT transaction_id FROM assessments WHERE id = %s", [assessment_id]
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Not Found")
        return one_charge(db, row["transaction_id"], analyst=user.is_analyst)


class Filters(BaseModel):
    search: Annotated[str, Field(max_length=100)] = ""
    band: Literal["low", "review", "high"] | None = None
    status: Literal["posted", "pending"] | None = None
    flagged: bool | None = None
    since: datetime | None = None
    until: datetime | None = None
    username: Annotated[str, Field(max_length=20)] | None = None  # for the analyst

    def where(self) -> tuple[str, dict[str, Any]]:
        parts = ["true"]
        if self.search:
            parts.append("strpos(lower(t.merchant_name), lower(%(search)s)) > 0")
        if self.band:
            parts.append("a.fraud_band = %(band)s")
        if self.status:
            parts.append("t.status = %(status)s")
        if self.flagged is not None:
            parts.append("(f.id IS NOT NULL) = %(flagged)s")
        if self.since:
            parts.append("t.occurred_at >= %(since)s")
        if self.until:
            parts.append("t.occurred_at < %(until)s")
        if self.username:
            parts.append("u.username = %(username)s")
        return " WHERE " + " AND ".join(parts), self.model_dump()


class PagedFilters(Filters):
    limit: Annotated[int, Field(ge=1, le=200)] = 50
    offset: Annotated[int, Field(ge=0, le=1_000_000)] = 0


NEWEST_FIRST = " ORDER BY t.occurred_at DESC, t.id DESC"


@router.get("/transactions")
def transactions(
    filters: Annotated[PagedFilters, Query()], services: Svc, user: SignedIn
) -> dict[str, Any]:
    where, values = filters.where()
    with database_for(services, user) as db:
        rows = db.execute(
            SELECT + where + NEWEST_FIRST + " LIMIT %(limit)s OFFSET %(offset)s", values
        ).fetchall()
        total = db.execute(
            f"SELECT count(*) AS n FROM ({SELECT + where}) AS found",  # noqa: S608
            values,
        ).fetchone()["n"]
    items = [charge_json(row, analyst=user.is_analyst) for row in rows]
    return {"total": total, "items": items}


def _csv(name: str, lines) -> StreamingResponse:
    return StreamingResponse(
        lines,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/transactions/export")
def export(filters: Annotated[Filters, Query()], services: Svc, user: SignedIn):
    where, values = filters.where()
    with database_for(services, user) as db:
        rows = db.execute(SELECT + where + NEWEST_FIRST, values).fetchall()
    extra = ["fraud_score", "fraud_band", "tip_result"]
    if user.is_analyst:  # risk is left out for cardholders even in demo mode
        extra += ["username", "risk_score"]

    def cells(row: dict[str, Any]) -> list[Any]:
        currency = row["currency"]
        shown = [
            *(local_time(row), row["merchant_name"], row["merchant_category"]),
            *(amount(row["purchase_minor"], currency), amount(row["tip_minor"], currency)),
            *("yes" if row["service_charge_included"] else "no", currency, row["country"]),
            *(row["city"], row["entry_method"], row["status"], row["final_fraud"]),
            *(row["fraud_band"], (row["tip_result"] or {}).get("outcome")),
        ]
        return [*shown, row["username"], row["risk_score"]] if user.is_analyst else shown

    lines = csv_files.write([*csv_files.COLUMNS, *extra], map(cells, rows))
    return _csv("transactions.csv", lines)


@router.get("/imports/sample")
def sample(user: SignedIn) -> PlainTextResponse:
    return PlainTextResponse(
        csv_files.SAMPLE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sample.csv"'},
    )


def _import_json(row: dict[str, Any]) -> dict[str, Any]:
    errors = [{k: v for k, v in e.items() if k != "cells"} for e in row["row_errors"][:200]]
    return {"id": row["id"], "state": row["state"], **row["summary"], "errors": errors}


def _save_upload(services: Services, user: User, body: bytes) -> dict[str, Any]:
    services.limits.use(f"imports:{user.id}", 20, 3600)
    try:
        text = csv_files.decode(body)
        parsed = csv_files.parse(text)
    except csv_files.BadFile as error:
        raise HTTPException(422, str(error)) from error
    pending = sum(row.status == "pending" for row in parsed.rows)
    summary = {
        "posted_rows": len(parsed.rows) - pending,
        "pending_rows": pending,
        "rejected_rows": len(parsed.errors),
    }
    with database_for(services, user) as db:
        # Only the newest unconfirmed upload matters, and old text should not pile up.
        db.execute("DELETE FROM imports WHERE state = 'preview'")
        row = db.execute(
            "INSERT INTO imports (user_id, csv_text, summary, row_errors) "
            "VALUES (%s, %s, %s, %s) RETURNING *",
            [user.id, text, Jsonb(summary), Jsonb(parsed.errors)],
        ).fetchone()
    return _import_json(row)


@router.post("/imports", status_code=201)
async def upload(request: Request, services: Svc, user: Cardholder) -> dict[str, Any]:
    """The request body is the CSV file itself. Nothing is added until it is confirmed."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > csv_files.MAX_BYTES:
            raise HTTPException(413, "The file is larger than 5 MB.")
    return await run_in_threadpool(_save_upload, services, user, bytes(body))


def _find_import(db, import_id: int, *, lock: bool = False) -> dict[str, Any]:
    query = "SELECT * FROM imports WHERE id = %s"
    if lock:
        query += " FOR UPDATE"
    row = db.execute(query, [import_id]).fetchone()
    if row is None:
        raise HTTPException(404, "Not Found")
    return row


@router.get("/imports/{import_id}")
def get_import(import_id: int, services: Svc, user: SignedIn) -> dict[str, Any]:
    with database_for(services, user) as db:
        return _import_json(_find_import(db, import_id))


@router.get("/imports/{import_id}/errors")
def import_errors(import_id: int, services: Svc, user: SignedIn):
    """Rejected rows with the reason, to fix and upload again."""
    with database_for(services, user) as db:
        errors = _find_import(db, import_id)["row_errors"]
    rows = ([e["line"], e["field"], e["message"], *e["cells"]] for e in errors)
    return _csv("rejected-rows.csv", csv_files.write(["line", "problem_in", "reason"], rows))


@router.post("/imports/{import_id}/confirm")
def confirm_import(import_id: int, services: Svc, user: Cardholder) -> dict[str, Any]:
    with database_for(services, user) as db:
        row = _find_import(db, import_id, lock=True)
        if row["state"] == "preview":
            parsed = csv_files.parse(row["csv_text"])
            lock_person(db, user.id)
            new = csv_files.only_new(parsed.rows, all_charges(db, user.id))
            keyed = [(f"csv:{r.identity}:{r.occurrence}", r) for r in new]
            posted = [(key, r.charge) for key, r in keyed if r.status == "posted"]
            pending = [(key, r.charge) for key, r in keyed if r.status == "pending"]
            if posted:
                add_history(db, user.id, posted, "csv")
            reviews = 0 if services.settings.agents == "off" else AGENT_REVIEWS_PER_FILE
            for key, charge in sorted(pending, key=lambda item: item[1].occurred_at):
                agents_from = rules.REVIEW_FROM if reviews else None
                checked = check_charge(
                    db, user.id, charge, source="csv", dedupe_key=key, agents_from=agents_from
                )
                if reviews and checked and checked[1].fraud_score >= rules.REVIEW_FROM:
                    reviews -= 1
            result = {"added_rows": len(new), "already_present": len(parsed.rows) - len(new)}
            row = db.execute(
                "UPDATE imports SET state = 'done', csv_text = NULL, summary = summary || %s "
                "WHERE id = %s RETURNING *",
                [Jsonb(result), import_id],
            ).fetchone()
        return _import_json(row)
