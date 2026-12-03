"""Make a set of synthetic HubSpot-style CSVs."""

import argparse
import random
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Sequence

import pandas as pd
from faker import Faker

DEFAULT_DEALS = 500
DEFAULT_CONTACTS = 1000
DEFAULT_SEED = 42
DEFAULT_DESTINATION = Path("exports")

OPEN_STAGES = (
    "Appointment Scheduled", "Qualified to Buy", "Presentation Scheduled",
    "Decision Maker Bought-In", "Contract Sent",
)
CLOSED_STAGES = ("Closed Won", "Closed Lost")
OWNERS = ("Avery Quinn", "Jordan Vale", "Morgan Reed", "Riley Hart")
LIFECYCLE_STAGES = ("Lead", "Marketing Qualified Lead", "Sales Qualified Lead", "Customer")
BASE_DATE = date(2025, 1, 1)

DEAL_COLUMNS = (
    "Record ID", "Deal Name", "Pipeline", "Deal Stage", "Amount",
    "Create Date", "Close Date", "Deal Owner", "Associated Contact IDs",
)
CONTACT_COLUMNS = (
    "Record ID", "First Name", "Last Name", "Email", "Contact Owner",
    "Lifecycle Stage", "Create Date",
)
DETAIL_COLUMNS = ("Deal Record ID", *DEAL_COLUMNS[1:-1], "Contact Record ID")
TRUTH_COLUMNS = (
    "Deal Record ID", "Expected Open Pipeline Amount", "Issue",
    "Repeated Amount Impact",
)


@dataclass(frozen=True)
class Deal:
    record_id: int
    name: str
    stage: str
    amount: int
    created: date
    close: date
    owner: str
    contact_ids: tuple[int, ...]

    @property
    def is_open(self) -> bool:
        return self.stage not in CLOSED_STAGES

    def fields(self) -> tuple:
        return (
            self.record_id, self.name, "Sales Pipeline", self.stage,
            self.amount, self.created, self.close, self.owner,
        )


def parse_count(value: str) -> int:
    """Read a whole-number count from the app or terminal. Zero is fine."""
    value = value.strip()
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("Enter a nonnegative whole number.")
    return int(value)


def make_records(deal_count: int, contact_count: int, seed: int) -> tuple[list[Deal], list[tuple]]:
    rng = random.Random(seed)
    fake = Faker("en_US")
    fake.seed_instance(seed)

    contacts = [
        (
            contact_id, fake.first_name(), fake.last_name(),
            f"contact-{contact_id}@example.com", rng.choice(OWNERS),
            rng.choice(LIFECYCLE_STAGES), BASE_DATE + timedelta(days=rng.randrange(365)),
        )
        for contact_id in range(1, contact_count + 1)
    ]

    contact_ids = range(1, contact_count + 1)
    deals = []
    for index in range(deal_count):
        created = BASE_DATE + timedelta(days=rng.randrange(365))
        # Start with open deals so small exports can show both errors
        # when there are enough contacts.
        if index < 2:
            stage = rng.choice(OPEN_STAGES)
            association_count = min(contact_count, 2 - index)
        else:
            stage = rng.choice(OPEN_STAGES + CLOSED_STAGES)
            association_count = rng.randint(0, min(3, contact_count))
        deals.append(
            Deal(
                record_id=100_001 + index,
                name=f"Opportunity {index + 1} - {fake.color_name()}",
                stage=stage,
                amount=rng.randrange(1_000, 100_001, 250),
                created=created,
                close=created + timedelta(days=rng.randint(7, 120)),
                owner=rng.choice(OWNERS),
                contact_ids=tuple(sorted(rng.sample(contact_ids, association_count))),
            )
        )
    return deals, contacts


def make_tables(
    deals: Sequence[Deal], contacts: Sequence[tuple], *, include_errors: bool = False,
) -> dict[str, pd.DataFrame]:
    """Build the four exports and keep any deliberate errors in the detail."""
    open_deals = [deal for deal in deals if deal.is_open]
    conflict = missing = None
    if include_errors:
        conflict = next((deal for deal in open_deals if len(deal.contact_ids) >= 2), None)
        missing_candidates = [deal for deal in open_deals if deal is not conflict]
        missing = next((deal for deal in missing_candidates if len(deal.contact_ids) <= 1), None)
        if missing is None and missing_candidates:
            missing = missing_candidates[0]

    deal_rows = []
    detail_rows = []
    truth_rows = []
    for deal in deals:
        fields = deal.fields()
        deal_rows.append((*fields, ";".join(map(str, deal.contact_ids))))
        associated_ids = deal.contact_ids or (None,)
        amounts = [deal.amount] * len(associated_ids)
        impact = 0
        issue = "ok"
        if deal is conflict:
            amounts[-1] += 1_000
            issue, impact = "conflicting_amount", None
        elif deal is missing:
            amounts = [None] * len(associated_ids)
            issue, impact = "missing_amount", None
        elif deal.is_open and len(associated_ids) > 1:
            issue = "repeated_amount"
            impact = deal.amount * (len(associated_ids) - 1)

        for contact_id, amount in zip(associated_ids, amounts):
            detail_rows.append((*fields[:4], amount, *fields[5:], contact_id))
        truth_rows.append((deal.record_id, deal.amount if deal.is_open else 0, issue, impact))

    detail = pd.DataFrame(detail_rows, columns=DETAIL_COLUMNS, dtype=object)
    for column in ("Amount", "Contact Record ID"):
        detail[column] = detail[column].astype("Int64")
    truth = pd.DataFrame(truth_rows, columns=TRUTH_COLUMNS, dtype=object)
    truth["Repeated Amount Impact"] = truth["Repeated Amount Impact"].astype("Int64")
    return {
        "deals.csv": pd.DataFrame(deal_rows, columns=DEAL_COLUMNS),
        "contacts.csv": pd.DataFrame(contacts, columns=CONTACT_COLUMNS),
        "pipeline_detail.csv": detail,
        "ground_truth.csv": truth,
    }


def export_data(
    destination: str | Path = DEFAULT_DESTINATION,
    *,
    deal_count: int = DEFAULT_DEALS,
    contact_count: int = DEFAULT_CONTACTS,
    seed: int = DEFAULT_SEED,
    include_errors: bool = False,
) -> Path:
    """Save the four CSVs in a new folder and return its full path."""
    for label, count in (("Deals", deal_count), ("Contacts", contact_count)):
        if type(count) is not int or count < 0:
            raise ValueError(f"{label} must be a nonnegative whole number.")
    if type(seed) is not int:
        raise ValueError("Random seed must be a whole number.")

    deals, contacts = make_records(deal_count, contact_count, seed)
    tables = make_tables(deals, contacts, include_errors=include_errors)
    destination = Path(destination).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="hubspot-export-", dir=destination))
    try:
        for filename, table in tables.items():
            table.to_csv(folder / filename, index=False, lineterminator="\n")
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deals", type=parse_count, default=DEFAULT_DEALS)
    parser.add_argument("--contacts", type=parse_count, default=DEFAULT_CONTACTS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--include-errors", action="store_true")
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    args = parser.parse_args(argv)
    try:
        folder = export_data(
            args.destination, deal_count=args.deals, contact_count=args.contacts,
            seed=args.seed, include_errors=args.include_errors,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(folder)


if __name__ == "__main__":
    main()
