"""Read uploaded CSV files and write downloads."""

import csv
import hashlib
import io
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC
from typing import Any

from fraud_app.charge_input import BadInput, looks_like_card_number, parse_charge
from fraud_app.scoring.models import Transaction

COLUMNS = (
    "transaction_time",
    "merchant_name",
    "merchant_category",
    "purchase_amount",
    "tip_amount",
    "service_charge",
    "currency",
    "country",
    "city",
    "entry_method",
    "status",
)
OPTIONAL = {"tip_amount", "service_charge", "city", "status"}
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_PENDING = 50  # each is scored during the request, which AWS cuts off after 30 seconds

SAMPLE = (
    ",".join(COLUMNS) + "\n"
    "2026-11-03T18:42:00-06:00,Noodle House,restaurant,28.50,5.00,no,USD,US,Chicago,chip,posted\n"
    "2026-11-04T09:15:00-06:00,FreshCart Online,grocery,61.20,,no,USD,US,,online,posted\n"
    "2026-11-05T13:05:00-06:00,Circuit Corner,electronics,349.00,,no,USD,US,Chicago,chip,pending\n"
)


class BadFile(ValueError):
    """The whole file is refused. The message is safe to show."""


@dataclass
class Row:
    line: int
    status: str
    identity: str  # the same for identical purchases
    occurrence: int  # 1 for the first identical purchase in the file, 2 for the next
    charge: Transaction


@dataclass
class Parsed:
    rows: list[Row] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)


def decode(body: bytes) -> str:
    if len(body) > MAX_BYTES:
        raise BadFile("The file is larger than 5 MB.")
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise BadFile("Save the file as CSV UTF-8 and try again.") from error
    if "\0" in text:
        raise BadFile("This does not look like a CSV file.")
    return text


def _unescape(cell: str) -> str:
    """Undo what _escape did, so a downloaded file can be uploaded again."""
    cell = cell.strip()
    return cell[1:] if cell[:1] == "'" and cell[1:2] in tuple("=+-@") else cell


def identity_of(t: Transaction) -> str:
    parts = (
        t.occurred_at.astimezone(UTC).isoformat(),
        t.merchant_key,
        t.merchant_category,
        t.purchase_minor,
        t.tip_minor,
        t.service_charge_included,
        t.currency,
        t.country,
        t.city,
        t.entry_method,
    )
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def _parse_row(cells: dict[str, str]) -> tuple[str, Transaction]:
    status = cells.get("status", "").lower() or "posted"
    if status not in ("posted", "pending"):
        raise BadInput("status", "Use posted or pending.")
    service = cells.get("service_charge", "").lower() or "no"
    if service not in ("yes", "no"):
        raise BadInput("service_charge", "Use yes or no.")
    return status, parse_charge(
        transaction_time=cells["transaction_time"],
        merchant_name=cells["merchant_name"],
        merchant_category=cells["merchant_category"].lower(),
        purchase_amount=cells["purchase_amount"],
        tip_amount=cells.get("tip_amount", ""),
        service_charge_included=service == "yes",
        currency=cells["currency"].upper(),
        country=cells["country"].upper(),
        city=cells.get("city", ""),
        entry_method=cells["entry_method"].lower(),
    )


def parse(text: str) -> Parsed:
    if looks_like_card_number(text):
        raise BadFile("The file seems to contain a card number. Remove it and try again.")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    result = Parsed()
    seen: Counter[str] = Counter()
    try:
        header = [name.strip().lower() for name in next(reader, [])]
        missing = [c for c in COLUMNS if c not in OPTIONAL and c not in header]
        if missing:
            raise BadFile(f"These columns are missing: {', '.join(missing)}.")
        if len(set(header)) != len(header):
            raise BadFile("A column name appears twice.")
        count = 0
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            count += 1
            if count > MAX_ROWS:
                raise BadFile(f"The file has more than {MAX_ROWS:,} rows.")
            line = reader.line_num
            try:
                if len(cells) != len(header):
                    raise BadInput("row", f"Expected {len(header)} cells, found {len(cells)}.")
                named = dict(zip(header, map(_unescape, cells), strict=True))
                status, charge = _parse_row(named)
            except BadInput as error:
                result.errors.append(
                    {"line": line, "field": error.field, "message": str(error), "cells": cells}
                )
                continue
            identity = identity_of(charge)
            seen[identity] += 1
            result.rows.append(Row(line, status, identity, seen[identity], charge))
    except csv.Error as error:
        raise BadFile(f"The file could not be read near line {reader.line_num}.") from error
    if not result.rows and not result.errors:
        raise BadFile("The file has no rows.")
    pending = sum(row.status == "pending" for row in result.rows)
    if pending > MAX_PENDING:
        raise BadFile(f"The file has {pending} pending rows. The most is {MAX_PENDING}.")
    return result


def only_new(rows: Iterable[Row], existing: Iterable[Transaction]) -> list[Row]:
    """Leave out purchases the person already has, however they were added. Two genuine
    identical purchases in one file are both kept."""
    have = Counter(map(identity_of, existing))
    return [row for row in rows if row.occurrence > have[row.identity]]


def _escape(cell: Any) -> str:
    """Stop spreadsheets from running a cell as a formula."""
    text = "" if cell is None else str(cell)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") and text else text


def write(header: Iterable[str], rows: Iterable[Iterable[Any]]) -> Iterator[str]:
    for row in (header, *rows):
        line = io.StringIO()
        csv.writer(line, lineterminator="\r\n").writerow([_escape(cell) for cell in row])
        yield line.getvalue()
