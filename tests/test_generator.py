import csv
import subprocess
import sys
import unittest
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from generator import (
    CLOSED_STAGES,
    CONTACT_COLUMNS,
    DEAL_COLUMNS,
    DETAIL_COLUMNS,
    TRUTH_COLUMNS,
    export_data,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "five_deals"
SCHEMAS = {
    "deals.csv": DEAL_COLUMNS,
    "contacts.csv": CONTACT_COLUMNS,
    "pipeline_detail.csv": DETAIL_COLUMNS,
    "ground_truth.csv": TRUTH_COLUMNS,
}


def read_csv(folder, name):
    with (folder / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        destination = TemporaryDirectory()
        self.addCleanup(destination.cleanup)
        self.destination = Path(destination.name)

    def export(self, deals=8, contacts=6, **kwargs):
        return export_data(self.destination, deal_count=deals, contact_count=contacts, **kwargs)

    def test_reproducibility_and_unique_folders(self):
        for include_errors in (False, True):
            with self.subTest(include_errors=include_errors):
                first = self.export(seed=42, include_errors=include_errors)
                second = self.export(seed=42, include_errors=include_errors)
                other_seed = self.export(seed=43, include_errors=include_errors)
                self.assertNotEqual(first, second)
                self.assertEqual(first.parent, self.destination.resolve())
                self.assertEqual({file.name for file in first.iterdir()}, SCHEMAS.keys())
                for name in SCHEMAS:
                    self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
                self.assertNotEqual((first / "deals.csv").read_bytes(), (other_seed / "deals.csv").read_bytes())

    def test_default_counts(self):
        folder = export_data(self.destination)
        self.assertEqual(len(read_csv(folder, "deals.csv")), 500)
        self.assertEqual(len(read_csv(folder, "contacts.csv")), 1000)

    def test_custom_counts_and_valid_associations(self):
        folder = self.export(deals=29, contacts=11)
        self.assert_associations(folder, 29, 11)
        self.assert_associations(FIXTURE, 5, 4)

    def assert_associations(self, folder, deal_count, contact_count):
        deals = read_csv(folder, "deals.csv")
        contacts = read_csv(folder, "contacts.csv")
        detail = read_csv(folder, "pipeline_detail.csv")
        self.assertEqual(len(deals), deal_count)
        self.assertEqual(len(contacts), contact_count)
        self.assertEqual(len({row["Record ID"] for row in deals}), deal_count)
        contact_ids = {row["Record ID"] for row in contacts}
        self.assertEqual(len(contact_ids), contact_count)
        emails = {row["Email"] for row in contacts}
        self.assertEqual(len(emails), contact_count)
        self.assertTrue(all(email.endswith("@example.com") for email in emails))

        associations = defaultdict(list)
        for row in detail:
            contact_id = row["Contact Record ID"]
            if contact_id:
                self.assertIn(contact_id, contact_ids)
            associations[row["Deal Record ID"]].append(contact_id)
        self.assertEqual(associations.keys(), {deal["Record ID"] for deal in deals})
        for deal in deals:
            expected = deal["Associated Contact IDs"].split(";")
            actual = associations[deal["Record ID"]]
            self.assertEqual(len(actual), len(set(actual)))
            self.assertCountEqual(actual, expected)

    def test_zero_counts_preserve_headers_and_unassociated_deals(self):
        for deals, contacts in ((0, 0), (0, 3), (3, 0)):
            for include_errors in (False, True):
                with self.subTest(deals=deals, contacts=contacts, include_errors=include_errors):
                    folder = self.export(deals, contacts, include_errors=include_errors)
                    self.assert_associations(folder, deals, contacts)
                    for name, columns in SCHEMAS.items():
                        with (folder / name).open(encoding="utf-8", newline="") as file:
                            self.assertEqual(next(csv.reader(file)), list(columns))
                    self.assertEqual(len(read_csv(folder, "pipeline_detail.csv")), deals)
                    self.assertEqual(len(read_csv(folder, "ground_truth.csv")), deals)

    def test_error_modes_keep_entities_clean(self):
        clean = self.export()
        dirty = self.export(include_errors=True)
        for name in ("deals.csv", "contacts.csv"):
            self.assertEqual((clean / name).read_bytes(), (dirty / name).read_bytes())

        clean_detail = read_csv(clean, "pipeline_detail.csv")
        dirty_detail = read_csv(dirty, "pipeline_detail.csv")
        deals = {row["Record ID"]: row for row in read_csv(clean, "deals.csv")}
        changed_amounts = defaultdict(set)
        detail_counts = defaultdict(int)
        for clean_row, dirty_row in zip(clean_detail, dirty_detail, strict=True):
            deal_id = clean_row["Deal Record ID"]
            clean_amount = deals[deal_id]["Amount"]
            self.assertEqual(clean_row["Amount"], clean_amount)
            dirty_amount = dirty_row.pop("Amount")
            self.assertEqual(dirty_row, {k: v for k, v in clean_row.items() if k != "Amount"})
            changed_amounts[deal_id].add(dirty_amount)
            detail_counts[deal_id] += 1

        clean_truth = read_csv(clean, "ground_truth.csv")
        dirty_truth = read_csv(dirty, "ground_truth.csv")
        self.assertEqual({row["Issue"] for row in clean_truth}, {"ok", "repeated_amount"})
        self.assertEqual(
            {row["Issue"] for row in dirty_truth if row["Issue"].endswith("_amount")},
            {"missing_amount", "conflicting_amount", "repeated_amount"},
        )
        self.assertEqual(len(clean_truth), len(deals))
        for clean_row, dirty_row in zip(clean_truth, dirty_truth, strict=True):
            deal_id = clean_row["Deal Record ID"]
            self.assertEqual(dirty_row["Deal Record ID"], deal_id)
            deal = deals[deal_id]
            expected = deal["Amount"] if deal["Deal Stage"] not in CLOSED_STAGES else "0"
            self.assertEqual(clean_row["Expected Open Pipeline Amount"], expected)
            impact = int(expected) * (detail_counts[deal_id] - 1)
            self.assertEqual(clean_row["Repeated Amount Impact"], str(impact))
            self.assertEqual(dirty_row["Expected Open Pipeline Amount"], expected)
            if dirty_row["Issue"] == "missing_amount":
                self.assertEqual(changed_amounts[deal_id], {""})
                self.assertEqual(dirty_row["Repeated Amount Impact"], "")
            elif dirty_row["Issue"] == "conflicting_amount":
                self.assertEqual(len(changed_amounts[deal_id]), 2)
                self.assertIn(deal["Amount"], changed_amounts[deal_id])
                self.assertNotIn("", changed_amounts[deal_id])
                self.assertEqual(dirty_row["Repeated Amount Impact"], "")
            else:
                self.assertEqual(changed_amounts[deal_id], {deal["Amount"]})
                self.assertEqual(dirty_row, clean_row)

    def test_small_exports_only_inject_supported_errors(self):
        for deals, contacts, expected in (
            (1, 0, {"missing_amount"}),
            (1, 1, {"missing_amount"}),
            (1, 2, {"conflicting_amount"}),
            (2, 1, {"ok", "missing_amount"}),
            (2, 2, {"conflicting_amount", "missing_amount"}),
        ):
            with self.subTest(deals=deals, contacts=contacts):
                folder = self.export(deals, contacts, include_errors=True)
                self.assertEqual({row["Issue"] for row in read_csv(folder, "ground_truth.csv")}, expected)

    def test_invalid_counts_are_rejected(self):
        for key in ("deal_count", "contact_count"):
            for count in (-1, 1.5, True, "2"):
                with self.subTest(key=key, count=count), self.assertRaises(ValueError):
                    export_data(self.destination, **{key: count})
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_cli_writes_export_and_reports_path(self):
        command = [sys.executable, "generator.py", "--destination", str(self.destination)]
        output = subprocess.run(
            [*command, "--deals", "2", "--contacts", "0", "--seed", "-9", "--include-errors"],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        folder = Path(output.stdout.strip())
        self.assert_associations(folder, 2, 0)
        self.assertIn("missing_amount", {row["Issue"] for row in read_csv(folder, "ground_truth.csv")})
        for invalid in ("-1", "1.5"):
            with self.subTest(invalid=invalid):
                rejected = subprocess.run(
                    [*command, "--deals", invalid], cwd=ROOT, capture_output=True, text=True,
                )
                self.assertEqual(rejected.returncode, 2)
        self.assertEqual(list(self.destination.iterdir()), [folder])


class FiveDealFixtureTests(unittest.TestCase):
    def test_hand_calculated_totals(self):
        first, second, conflict, missing, closed = ("100001", "100002", "100003", "100004", "100005")
        deals = read_csv(FIXTURE, "deals.csv")
        self.assertEqual(
            {row["Record ID"]: int(row["Amount"]) for row in deals},
            {first: 25_000, second: 25_000, conflict: 30_000, missing: 18_000, closed: 40_000},
        )
        self.assertEqual(next(row["Deal Stage"] for row in deals if row["Record ID"] == closed), "Closed Won")
        clean_total = sum(int(row["Amount"]) for row in deals if row["Deal Stage"] not in CLOSED_STAGES)
        self.assertEqual(clean_total, 98_000)

        open_detail = defaultdict(list)
        for row in read_csv(FIXTURE, "pipeline_detail.csv"):
            if row["Deal Stage"] not in CLOSED_STAGES:
                open_detail[row["Deal Record ID"]].append(row["Amount"])
        self.assertEqual(dict(open_detail), {
            first: ["25000", "25000", "25000"], second: ["25000"],
            conflict: ["30000", "31000"], missing: [""],
        })
        confidently_reportable = {
            deal_id: int(amounts[0]) for deal_id, amounts in open_detail.items()
            if all(amounts) and len(set(amounts)) == 1
        }
        self.assertEqual(confidently_reportable, {first: 25_000, second: 25_000})
        self.assertEqual(sum(confidently_reportable.values()), 50_000)
        self.assertEqual(open_detail.keys() - confidently_reportable.keys(), {conflict, missing})

        truth = {row["Deal Record ID"]: row for row in read_csv(FIXTURE, "ground_truth.csv")}
        self.assertEqual(sum(int(row["Expected Open Pipeline Amount"]) for row in truth.values()), clean_total)
        self.assertEqual(truth[first]["Issue"], "repeated_amount")
        self.assertEqual(truth[first]["Repeated Amount Impact"], "50000")
        self.assertEqual(truth[conflict]["Issue"], "conflicting_amount")
        self.assertEqual(truth[missing]["Issue"], "missing_amount")
        self.assertEqual(truth[conflict]["Repeated Amount Impact"], "")
        self.assertEqual(truth[missing]["Repeated Amount Impact"], "")
        self.assertEqual(truth[closed]["Expected Open Pipeline Amount"], "0")
