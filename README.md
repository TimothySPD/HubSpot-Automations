# Synthetic HubSpot Data Generator

I built this as the first project in my Sales Operations portfolio. I wanted a set of HubSpot-style exports I could use to practice pipeline reporting and see what happens when a deal shows up on more than one row.

Everything is made up, right down to the contact names. The email addresses all use `example.com`. It runs on your device without a HubSpot account or API key.

## Run it on your device

You'll need Python 3.12. Open a terminal in this project folder and run the first command to create a virtual environment.

```sh
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Then install the dependencies and start the app.

```sh
python -m pip install -r requirements.txt
python app.py
```

The desktop app uses Tkinter. If the window won't open, try `python -m tkinter` to check that it's installed. On Ubuntu, the system Python package for it is `python3-tk`.

The app starts with **500 deals**, **1,000 contacts**, and a **seed of 42**. You can change either count to zero. Use **Browse** to pick a destination or stick with the default `exports/` folder. Click **Create** and the app will show you the path to the new folder with all four CSVs.

Leave **Include deliberate errors** unchecked for a clean export. Turn it on when you want some missing and conflicting amounts to work through.

### Run it from the terminal

The CLI uses the same defaults and prints the path to the new folder. You can use it without Tkinter or a desktop.

```sh
python generator.py
python generator.py --deals 10 --contacts 20 --seed 42 --include-errors --destination exports
python generator.py --help
```

Use the same counts, seed, and error setting to get the same CSVs with the same Python and dependency versions. Each run gets its own folder. I used a fixed starting date so the data won't change just because you run it on a different day.

## What's in the export?

| File | What you'll find |
| --- | --- |
| `deals.csv` | One row per deal with its ID, name, pipeline, stage, amount, create date, close date, owner, and associated contact IDs separated by semicolons. Open deals have a projected close date. |
| `contacts.csv` | One row per contact with an ID, fictional name, unique email, owner, lifecycle stage, and create date. |
| `pipeline_detail.csv` | One row per deal and contact pair. If a deal has no contacts, it still gets a row with a blank contact ID. A deal with three contacts can show the same amount three times. |
| `ground_truth.csv` | One row per deal with the amount it should contribute to open pipeline, any issue in the detail, and how much repeated rows can overstate the total. |

Amounts are in whole US dollars, and dates look like `2025-01-15`. Empty files still have headers.

I count each deal ID once for open pipeline. **Closed Won** and **Closed Lost** both contribute $0. Here's how to read the `Issue` column in ground truth.

- `ok` means the deal is closed or has one detail row with a usable amount.
- `repeated_amount` means an open deal's amount shows up on more than one row. Multiply the deal amount by the number of extra rows to see how much a straight sum would overstate it.
- `missing_amount` means the open deal's detail amounts are blank.
- `conflicting_amount` means the same open deal has different amounts across its detail rows.

When errors are on, the generator looks for an open deal with at least two contacts and changes one of its amounts. It also blanks the amounts on an available open deal, preferably one with a single detail row. When both issues fit, they go on separate deals. A small export might only have room for one of the two cases. For both cases, ground truth leaves the repeated-amount impact blank and still shows the clean expected amount. The deal and contact CSVs stay clean either way.

## Five deals you can check by hand

I included a [five-deal example](fixtures/five_deals/) with clean deal records and deliberate errors in the detail.

| Deal ID | Clean amount | What you see in the detail | How I'd count it |
| --- | ---: | --- | --- |
| 100001 | $25,000 | $25,000 on three contact rows | Count it once. Adding all three rows overstates the total by $50,000. |
| 100002 | $25,000 | $25,000 on a row with no contact | Count it separately. It has its own deal ID. |
| 100003 | $30,000 | $30,000 and $31,000 | Review the conflicting amounts. |
| 100004 | $18,000 | Blank | Review the missing amount. |
| 100005 | $40,000 | $40,000 | Leave it out of open pipeline because it already closed won. |

The clean open pipeline comes to **$98,000**. From the detail, I can confidently report **$50,000** across two deals. Two more need review.

## Run the tests

```sh
python -m unittest discover -s tests -v
```

The tests cover both error settings, default and custom counts, empty exports, valid contact links, repeatable output, the CLI, and the totals above. You can run them without opening the app.
