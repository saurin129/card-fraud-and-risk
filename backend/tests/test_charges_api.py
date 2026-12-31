import csv
import io
import uuid

import psycopg
import pytest

CHARGE = {
    "transaction_time": "2026-12-05T18:42:00-06:00",
    "merchant_name": "Noodle House",
    "merchant_category": "restaurant",
    "purchase_amount": "28.50",
    "tip_amount": "5.00",
    "currency": "USD",
    "country": "US",
    "city": "Chicago",
    "entry_method": "chip",
}
HEADER = (
    "transaction_time,merchant_name,merchant_category,purchase_amount,tip_amount,service_charge,"
    "currency,country,city,entry_method,status\n"
)
ROW = "2026-12-06T10:00:00-06:00,Corner Pantry,grocery,20.00,,no,USD,US,Chicago,chip,posted\n"


@pytest.fixture(autouse=True)
def tidy(urls, seeded):
    """Remove whatever a test adds, so the others still see only the mock data."""
    yield
    with psycopg.connect(urls[0]) as owner:
        owner.execute("DELETE FROM transactions WHERE source <> 'seed'")
        owner.execute("DELETE FROM imports")
        owner.execute("DELETE FROM flag_reviews")
        owner.execute("DELETE FROM audit_log")
        owner.execute("UPDATE flags SET state = 'open'")
        owner.execute(
            "UPDATE transactions SET status = 'pending' "
            "WHERE id IN (SELECT transaction_id FROM flags)"
        )


def submit(client, key=None, **changes):
    headers = {"Idempotency-Key": key or str(uuid.uuid4())}
    return client.post("/api/charges", json=CHARGE | changes, headers=headers)


def upload(client, text):
    return client.post("/api/imports", content=text.encode())


FRAUD = {
    "purchase_amount": "2400",
    "tip_amount": "0",
    "merchant_name": "Bayside Electronics",
    "merchant_category": "electronics",
    "city": "Miami",
    "entry_method": "swipe",
}


def test_an_ordinary_charge_is_low_and_becomes_history(browser):
    result = submit(browser("maya.r"))
    assert result.status_code == 201
    charge = result.json()
    assert (charge["total_amount"], charge["status"], charge["flag"]) == ("33.50", "posted", None)
    assert charge["assessment"]["band"] == "low"
    assert charge["assessment"]["tip"]["outcome"] == "usual"


def test_a_suspicious_charge_is_flagged_with_plain_reasons(browser):
    client = browser("maya.r")
    submit(client)
    charge = submit(client, transaction_time="2026-12-05T20:20:00-05:00", **FRAUD).json()
    assert (charge["assessment"]["band"], charge["status"]) == ("high", "pending")
    assert charge["flag"]["state"] == "open"
    assert "too far to travel" in charge["assessment"]["reasons"][0]
    assert not {"signals", "base_fraud_score"} & charge["assessment"].keys()


def test_bank_risk_leaves_the_server_only_in_demo_mode(browser, app_settings, monkeypatch):
    client = browser("maya.r")
    charge = submit(client, **FRAUD).json()
    page = client.get("/api/transactions?limit=200").text
    assert "risk" not in str(charge) and "trigger" not in str(charge) and "risk" not in page
    monkeypatch.setattr(app_settings, "demo_show_risk", True)
    again = client.get(f"/api/assessments/{charge['assessment']['id']}").json()
    assert again["assessment"]["bank_risk"]["score"] > 0
    assert "risk" not in client.get("/api/transactions/export").text


def test_double_click_saves_one_charge(browser):
    client = browser("maya.r")
    before = client.get("/api/transactions").json()["total"]
    first, second = submit(client, "the-same-key"), submit(client, "the-same-key")
    assert first.json() == second.json()
    assert client.get("/api/transactions").json()["total"] == before + 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("transaction_time", "2026-12-05T18:42:00"),
        ("transaction_time", "2099-01-01T00:00:00Z"),
        ("transaction_time", "yesterday"),
        ("merchant_name", "  "),
        ("merchant_name", "paid with 4111 1111 1111 1111"),
        ("merchant_category", "weapons"),
        ("purchase_amount", "0"),
        ("purchase_amount", "-5"),
        ("purchase_amount", "1e5"),
        ("purchase_amount", "1.005"),
        ("purchase_amount", "9999999999999"),
        ("tip_amount", "lots"),
        ("currency", "XXX"),
        ("country", "ZZ"),
        ("city", "Atlantis"),
        ("city", ""),
        ("entry_method", "telepathy"),
    ],
)
def test_bad_input_names_the_field(browser, field, value):
    response = submit(browser("maya.r"), **{field: value})
    assert response.status_code == 422
    assert response.json()["detail"]["field"] == field


def test_yen_has_no_decimals_and_online_needs_no_city(browser):
    client = browser("maya.r")
    online = {"entry_method": "online", "city": ""}
    yen = submit(client, currency="JPY", country="JP", purchase_amount="3000", tip_amount="0",
                 **online)  # fmt: skip
    assert (yen.json()["purchase_amount"], yen.json()["total_usd"]) == ("3000", "20.10")
    assert submit(client, currency="JPY", purchase_amount="10.5").status_code == 422


# One person must never reach another's data, by any route.
def test_other_peoples_records_do_not_exist(browser):
    maya, luis = browser("maya.r"), browser("luis.m")
    theirs = submit(luis, entry_method="online", city="").json()
    assert maya.get(f"/api/assessments/{theirs['assessment']['id']}").status_code == 404
    listed = maya.get("/api/transactions?username=luis.m&limit=200").json()
    assert listed == {"total": 0, "items": []}
    assert "FreshCart" not in maya.get("/api/transactions/export").text

    file_id = upload(luis, HEADER + ROW).json()["id"]
    for call in (
        maya.get(f"/api/imports/{file_id}"),
        maya.get(f"/api/imports/{file_id}/errors"),
        maya.post(f"/api/imports/{file_id}/confirm"),
    ):
        assert call.status_code == 404


def test_every_private_page_needs_sign_in(browser):
    visitor = browser()
    for path in ("me", "reference", "transactions", "transactions/export", "assessments/1",
                 "imports/1", "imports/sample", "analyst/flags", "analyst/flags/1"):  # fmt: skip
        assert visitor.get(f"/api/{path}").status_code == 401, path
    assert submit(visitor).status_code == 401
    assert upload(visitor, HEADER + ROW).status_code == 401


def test_cardholders_cannot_use_analyst_pages(browser, urls):
    client = browser("luis.m")
    with psycopg.connect(urls[0]) as owner:
        flag = owner.execute("SELECT max(id) FROM flags").fetchone()[0]
    assert client.get("/api/analyst/flags").status_code == 404
    assert client.get(f"/api/analyst/flags/{flag}").status_code == 404
    body = {"decision": "cleared", "note": "It was me"}
    assert client.post(f"/api/analyst/flags/{flag}/decision", json=body).status_code == 404


def test_analyst_queue_case_and_decision(browser, urls):
    analyst = browser("analyst.demo")
    queue = analyst.get("/api/analyst/flags").json()
    scores = [item["assessment"]["bank_risk"]["score"] for item in queue["items"]]
    assert queue["total"] == 4 and scores == sorted(scores, reverse=True)
    maya_only = analyst.get("/api/analyst/flags?username=maya.r").json()["items"]
    flag = maya_only[0]["flag"]["id"]

    case = analyst.get(f"/api/analyst/flags/{flag}").json()
    codes = {s["code"] for s in case["charge"]["assessment"]["signals"]}
    assert codes == {"F1", "F3", "F4", "F5", "F7"}
    assert len(case["recent"]) == 20 and case["reviews"] == []
    assert {r["username"] for r in case["recent"]} == {"maya.r"}

    url = f"/api/analyst/flags/{flag}/decision"
    assert analyst.post(url, json={"decision": "cleared", "note": "  "}).status_code == 422
    assert analyst.post(url, json={"decision": "cleared", "note": "Called her"}).status_code == 204
    maya = browser("maya.r")
    seen = maya.get("/api/transactions?flagged=true").json()["items"][0]
    assert (seen["flag"]["state"], seen["status"]) == ("cleared", "posted")
    assert "Called her" not in maya.get(f"/api/assessments/{seen['assessment']['id']}").text

    # A changed mind takes the charge out of history again, and both decisions are kept.
    again = {"decision": "confirmed", "note": "She called back"}
    assert analyst.post(url, json=again).status_code == 204
    case = analyst.get(f"/api/analyst/flags/{flag}").json()
    assert [r["decision"] for r in case["reviews"]] == ["cleared", "confirmed"]
    assert case["charge"]["status"] == "pending"
    with psycopg.connect(urls[0]) as owner:
        assert owner.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 2
    assert analyst.post("/api/analyst/flags/999999/decision", json=again).status_code == 404


def test_analyst_cannot_add_charges_or_files(browser):
    analyst = browser("analyst.demo")
    assert submit(analyst).status_code == 403
    assert upload(analyst, HEADER + ROW).status_code == 403


def test_filters(browser):
    client = browser("luis.m")
    flagged = client.get("/api/transactions?flagged=true&band=high").json()
    assert flagged["total"] == 3
    assert client.get("/api/transactions?search=freshcart&limit=1").json()["total"] > 5
    assert client.get("/api/transactions?search=%25").json()["total"] == 0
    assert client.get("/api/transactions?limit=201").status_code == 422


def test_upload_preview_then_confirm(browser):
    client = browser("maya.r")
    before = client.get("/api/transactions").json()["total"]
    text = (
        HEADER + ROW + ROW  # two genuine identical purchases
        + ROW.replace("20.00", "abc")
        + ROW.replace("posted", "pending").replace("Corner Pantry", "Pilsen Grill")
    )  # fmt: skip
    preview = upload(client, text).json()
    assert (preview["posted_rows"], preview["pending_rows"], preview["rejected_rows"]) == (2, 1, 1)
    assert preview["errors"][0]["line"] == 4
    assert client.get("/api/transactions").json()["total"] == before
    assert "abc" in client.get(f"/api/imports/{preview['id']}/errors").text

    done = client.post(f"/api/imports/{preview['id']}/confirm").json()
    assert (done["state"], done["added_rows"], done["already_present"]) == ("done", 3, 0)
    assert client.post(f"/api/imports/{preview['id']}/confirm").json() == done
    assert client.get("/api/transactions").json()["total"] == before + 3
    checked = client.get("/api/transactions?search=pilsen&since=2026-12-06T00:00:00Z").json()
    assert checked["items"][0]["assessment"]["fraud_score"] == 0

    again = upload(client, text).json()
    result = client.post(f"/api/imports/{again['id']}/confirm").json()
    assert (result["added_rows"], result["already_present"]) == (0, 3)


def test_a_download_can_be_uploaded_again_without_copies(browser):
    client = browser("maya.r")
    submit(client, merchant_name="=HYPERLINK(evil)")
    text = client.get("/api/transactions/export").text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["merchant_name"] == "'=HYPERLINK(evil)"
    assert rows[0]["fraud_score"] == "0" and rows[-1]["fraud_score"] == ""
    preview = upload(client, text).json()
    assert preview["rejected_rows"] == 0
    result = client.post(f"/api/imports/{preview['id']}/confirm").json()
    assert (result["added_rows"], result["already_present"]) == (0, len(rows))


def test_sample_file_is_valid(browser):
    client = browser("maya.r")
    preview = upload(client, client.get("/api/imports/sample").text).json()
    assert (preview["posted_rows"], preview["pending_rows"], preview["rejected_rows"]) == (2, 1, 0)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "missing"),
        ("a,b\n1,2\n", "missing"),
        (HEADER, "no rows"),
        (HEADER + ROW.replace("Corner Pantry", "4111-1111-1111-1111"), "card number"),
        (HEADER + ROW * 5001, "5,000 rows"),
        (HEADER + ROW.replace("posted", "pending") * 51, "most is 50"),
        (HEADER + '"unclosed', "could not be read"),
        (HEADER + ROW + "\0", "not look like"),
    ],
)
def test_bad_files_are_refused(browser, text, message):
    response = upload(browser("maya.r"), text)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_wrong_encoding_and_oversize(browser):
    client = browser("maya.r")
    latin = (HEADER + ROW.replace("Pantry", "Café")).encode("latin-1")
    assert client.post("/api/imports", content=latin).status_code == 422
    assert client.post("/api/imports", content=b"x" * (5 * 1024 * 1024 + 1)).status_code == 413


def test_a_run_of_charges_does_not_make_itself_look_normal(browser):
    client = browser("maya.r")
    abroad = {"country": "CA", "city": "Toronto", "tip_amount": "0"}
    results = [
        submit(client, transaction_time=f"2026-12-{day}T12:00:00-05:00", **abroad).json()
        for day in ("06", "07", "08")
    ]
    new_country = "You have not used your card in this country before."
    # The second is exactly a day after the first, so the first does not count yet.
    seen = [new_country in r["assessment"]["reasons"] for r in results]
    assert [r["status"] for r in results] == ["posted"] * 3
    assert seen == [True, True, False]


def test_every_signal_has_a_sentence(urls, seeded):
    from fraud_app.explain import reason

    with psycopg.connect(urls[0]) as owner:
        rows = owner.execute("SELECT code, evidence FROM assessment_signals").fetchall()
    assert {code for code, _ in rows} >= {"F1", "F2", "F3", "F4", "F5", "F7", "F8", "F9", "F11"}
    assert all(reason(code, evidence).endswith(".") for code, evidence in rows)


def test_a_tip_can_be_checked_before_paying(browser):
    client = browser("priya.s")
    before = client.get("/api/transactions").json()["total"]
    question = {"merchant_category": "restaurant", "purchase_amount": "45", "currency": "USD"}
    slip = client.post("/api/tips/check", json=question | {"tip_amount": "90"}).json()
    assert (slip["outcome"], slip["usual_from_history"]) == ("likely_mistake", True)
    assert 7 < float(slip["suggested_amount"]) < 9
    usual = client.post("/api/tips/check", json=question | {"tip_amount": "8"}).json()
    assert (usual["outcome"], usual["suggested_amount"]) == ("usual", None)
    twice = question | {"tip_amount": "8", "service_charge_included": True}
    assert client.post("/api/tips/check", json=twice).json()["outcome"] == "already_included"
    assert client.post("/api/tips/check", json=question | {"tip_amount": "x"}).status_code == 422
    assert client.get("/api/transactions").json()["total"] == before
    assert browser().post("/api/tips/check", json=question).status_code == 401
