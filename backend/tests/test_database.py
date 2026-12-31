from datetime import timedelta

import psycopg
import pytest
from conftest import DAY

from fraud_app.db.charges import check_charge, load_context
from fraud_app.db.migrate import migrate
from fraud_app.db.session import acting_as
from fraud_app.seed.__main__ import seed
from fraud_app.seed.generate import demos, make_history

TABLES = ("transactions", "assessments", "assessment_signals", "bank_risk", "flags")

LAST_RESULT = """
    SELECT t.id, a.final_fraud, a.fraud_band, a.confidence, a.tip_result->>'outcome' AS tip,
           r.risk_score, f.trigger, f.state,
           (SELECT array_agg(code) FROM assessment_signals s WHERE s.assessment_id = a.id) AS codes
    FROM transactions t JOIN assessments a ON a.transaction_id = t.id
    JOIN bank_risk r ON r.assessment_id = a.id
    LEFT JOIN flags f ON f.transaction_id = t.id
    WHERE t.user_id = %s ORDER BY t.occurred_at DESC LIMIT 1
"""


@pytest.mark.parametrize(
    ("username", "band", "confidence", "tip", "trigger", "codes"),
    [
        ("maya.r", "high", "high", "no_tip", "both", {"F1", "F3", "F4", "F5", "F7"}),
        ("devon.k", "low", "high", "no_tip", None, {"F4", "F9"}),
        ("priya.s", "low", "high", "likely_mistake", None, {"F11"}),
        ("luis.m", "high", "high", "no_tip", "both", {"F1", "F2", "F7", "F8"}),
        ("hana.o", "review", "low", "no_tip", None, {"F7"}),
    ],
)
def test_the_five_demo_charges(urls, seeded, username, band, confidence, tip, trigger, codes):
    with acting_as(urls[1], seeded["analyst.demo"]) as db:
        row = db.execute(LAST_RESULT, [seeded[username]]).fetchone()
    assert (row["fraud_band"], row["confidence"], row["tip"]) == (band, confidence, tip)
    assert (row["trigger"], set(row["codes"])) == (trigger, codes)


def count(db, table):
    return db.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608


def test_running_setup_again_changes_nothing(urls, seeded):
    assert migrate(*urls) == []
    assert not seed(*urls, DAY)


def test_history_survives_the_database_unchanged(urls, seeded):
    user = seeded["devon.k"]
    with acting_as(urls[1], user) as db:
        last = db.execute("SELECT max(id) AS id FROM transactions").fetchone()["id"]
        saved = load_context(db, user, last).history
    expected = make_history(
        next(d.person for d in demos(DAY) if d.person.username == "devon.k"), DAY
    )
    assert [(t.occurred_at, t.occurred_at.hour, t.purchase_minor) for t in saved] == [
        (t.occurred_at, t.occurred_at.hour, t.purchase_minor) for t in expected
    ]


def test_nobody_set_means_nothing_visible(urls, seeded):
    with psycopg.connect(urls[1]) as db:
        for table in ("users", *TABLES):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0  # noqa: S608


def test_cardholders_see_only_their_own_rows(urls, seeded):
    with acting_as(urls[1], seeded["maya.r"], show_risk=True) as db:
        assert {r["username"] for r in db.execute("SELECT username FROM users")} == {"maya.r"}
        owners = db.execute("SELECT DISTINCT user_id FROM transactions").fetchall()
        assert [r["user_id"] for r in owners] == [seeded["maya.r"]]
        assert [count(db, t) for t in TABLES[1:]] == [1, 5, 1, 1]
        with pytest.raises(LookupError):
            load_context(db, seeded["luis.m"], 1)


def test_risk_is_hidden_from_cardholders_unless_demo_mode_is_on(urls, seeded):
    with acting_as(urls[1], seeded["maya.r"]) as db:
        assert count(db, "bank_risk") == 0
    with acting_as(urls[1], seeded["maya.r"], show_risk=True) as db:
        assert count(db, "bank_risk") == 1


def test_a_risk_only_flag_is_hidden_but_still_counts_in_scoring(urls, seeded):
    user = seeded["priya.s"]
    with acting_as(urls[1], user) as db:
        charge = db.execute("SELECT max(id) AS id FROM transactions").fetchone()["id"]
        db.execute(
            "INSERT INTO flags (transaction_id, trigger, reason_codes) VALUES (%s, 'risk', '{}')",
            [charge],
        )
        assert count(db, "flags") == 0
        later = demos(DAY + timedelta(days=1))[2].charges[0]
        _, result = check_charge(db, user, later, source="form", dedupe_key="later")
        assert result.risk.parts["prior_flags"] == 5
        db.rollback()


def test_analyst_sees_everyone_but_cannot_change_the_evidence(urls, seeded):
    with acting_as(urls[1], seeded["analyst.demo"]) as db:
        assert count(db, "users") == 6
        owners = db.execute("SELECT count(DISTINCT user_id) AS n FROM transactions").fetchone()
        assert owners["n"] == 5
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            charge = demos(DAY)[0].charges[0]
            check_charge(db, seeded["analyst.demo"], charge, source="form", dedupe_key="x")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE transactions SET purchase_minor = 1",
        "DELETE FROM transactions",
        "UPDATE users SET role = 'analyst'",
        "UPDATE flags SET state = 'cleared'",
    ],
)
def test_cardholders_cannot_change_or_delete(urls, seeded, statement):
    with (
        acting_as(urls[1], seeded["maya.r"]) as db,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        db.execute(statement)


def test_cannot_add_a_charge_to_someone_else(urls, seeded):
    with (
        acting_as(urls[1], seeded["maya.r"]) as db,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        check_charge(db, seeded["luis.m"], demos(DAY)[0].charges[0], source="form", dedupe_key="x")


def test_the_same_key_is_saved_once(urls, seeded):
    with acting_as(urls[1], seeded["maya.r"]) as db:
        charge = demos(DAY)[0].charges[0]
        args = {"source": "form", "dedupe_key": "same"}
        assert check_charge(db, seeded["maya.r"], charge, **args)
        assert check_charge(db, seeded["maya.r"], charge, **args) is None
        db.rollback()


def test_flagged_charges_stay_out_of_history_until_cleared(urls, seeded):
    user = seeded["luis.m"]
    with psycopg.connect(urls[0]) as owner:
        flagged = owner.execute(
            "SELECT f.transaction_id FROM flags f JOIN transactions t ON t.id = f.transaction_id "
            "WHERE t.user_id = %s ORDER BY t.occurred_at LIMIT 1",
            [user],
        ).fetchone()[0]
        last = owner.execute(
            "SELECT id FROM transactions WHERE user_id = %s ORDER BY occurred_at DESC, id DESC",
            [user],
        ).fetchone()[0]

    def sizes(state):
        with psycopg.connect(urls[0]) as owner:
            owner.execute("UPDATE transactions SET status = 'posted' WHERE id = %s", [flagged])
            owner.execute("UPDATE flags SET state = %s WHERE transaction_id = %s", [state, flagged])
        with acting_as(urls[1], user) as db:
            context = load_context(db, user, last)
        return len(context.history), context.prior_flags, len(context.recent)

    try:
        history, prior, recent = sizes("open")
        assert sizes("cleared") == (history + 1, prior - 1, recent)
        assert sizes("confirmed") == (history, prior, recent - 1)
    finally:
        sizes("open")
        with psycopg.connect(urls[0]) as owner:
            owner.execute("UPDATE transactions SET status = 'pending' WHERE id = %s", [flagged])
