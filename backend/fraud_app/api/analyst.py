from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from fraud_app.api.deps import Analyst, Svc, database_for
from fraud_app.db.views import SELECT, charge_json, one_charge

router = APIRouter(prefix="/api/analyst")

RECENT = 20


class FlagFilters(BaseModel):
    state: Literal["open", "cleared", "confirmed"] | None = "open"
    trigger: Literal["fraud", "risk", "both"] | None = None
    username: Annotated[str, Field(max_length=20)] | None = None
    limit: Annotated[int, Field(ge=1, le=200)] = 50
    offset: Annotated[int, Field(ge=0, le=1_000_000)] = 0


class Decision(BaseModel):
    decision: Literal["cleared", "confirmed"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


@router.get("/flags")
def flags(filters: Annotated[FlagFilters, Query()], services: Svc, user: Analyst) -> dict[str, Any]:
    """Highest bank risk first."""
    where = " WHERE f.id IS NOT NULL"
    columns = {"state": "f.state", "trigger": "f.trigger", "username": "u.username"}
    for name, column in columns.items():
        if getattr(filters, name):
            where += f" AND {column} = %({name})s"
    values = filters.model_dump()
    with database_for(services, user) as db:
        rows = db.execute(
            SELECT + where + " ORDER BY r.risk_score DESC, a.final_fraud DESC, t.id "
            "LIMIT %(limit)s OFFSET %(offset)s",
            values,
        ).fetchall()
        total = db.execute(
            f"SELECT count(*) AS n FROM ({SELECT + where}) AS found",  # noqa: S608
            values,
        ).fetchone()["n"]
    return {"total": total, "items": [charge_json(row, analyst=True) for row in rows]}


@router.get("/flags/{flag_id}")
def case(flag_id: int, services: Svc, user: Analyst) -> dict[str, Any]:
    with database_for(services, user) as db:
        flag = db.execute(
            "SELECT f.transaction_id, t.user_id, t.occurred_at FROM flags f "
            "JOIN transactions t ON t.id = f.transaction_id WHERE f.id = %s",
            [flag_id],
        ).fetchone()
        if flag is None:
            raise HTTPException(404, "Not Found")
        reviews = db.execute(
            "SELECT v.decision, v.note, v.at, u.username AS reviewer FROM flag_reviews v "
            "JOIN users u ON u.id = v.reviewer WHERE v.flag_id = %s ORDER BY v.id",
            [flag_id],
        ).fetchall()
        recent = db.execute(
            SELECT + " WHERE t.user_id = %s AND (t.occurred_at, t.id) < (%s, %s) "
            "ORDER BY t.occurred_at DESC, t.id DESC LIMIT %s",
            [flag["user_id"], flag["occurred_at"], flag["transaction_id"], RECENT],
        ).fetchall()
        return {
            "charge": one_charge(db, flag["transaction_id"], analyst=True),
            "reviews": reviews,
            "recent": [charge_json(row, analyst=True) for row in recent],
        }


@router.post("/flags/{flag_id}/decision", status_code=204)
def decide(flag_id: int, body: Decision, services: Svc, user: Analyst) -> None:
    with database_for(services, user) as db:
        found = db.execute(
            "SELECT app_review_flag(%s, %s, %s) AS found", [flag_id, body.decision, body.note]
        ).fetchone()["found"]
    if not found:
        raise HTTPException(404, "Not Found")
