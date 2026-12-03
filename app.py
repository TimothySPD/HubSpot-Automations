"""Pick your counts, seed, and output folder, then create the CSVs."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from generator import (
    DEFAULT_CONTACTS,
    DEFAULT_DEALS,
    DEFAULT_DESTINATION,
    DEFAULT_SEED,
    export_data,
    parse_count,
)


class GeneratorApp(ttk.Frame):
    def __init__(self, root: tk.Tk) -> None:
        super().__init__(root, padding=20)
        self.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        root.title("Synthetic HubSpot Data Generator")
        root.minsize(530, 270)

        self.deals = tk.StringVar(value=str(DEFAULT_DEALS))
        self.contacts = tk.StringVar(value=str(DEFAULT_CONTACTS))
        self.seed = tk.StringVar(value=str(DEFAULT_SEED))
        self.include_errors = tk.BooleanVar(value=False)
        self.destination = tk.StringVar(value=str(DEFAULT_DESTINATION.absolute()))
        self.status = tk.StringVar()

        fields = (("Deals", self.deals), ("Contacts", self.contacts), ("Random seed", self.seed))
        for row, (label, variable) in enumerate(fields):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
            ttk.Entry(self, textvariable=variable, width=14).grid(row=row, column=1, sticky="w")

        ttk.Checkbutton(
            self, text="Include deliberate errors", variable=self.include_errors,
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 12))
        ttk.Label(self, text="Destination folder").grid(row=4, column=0, sticky="w", padx=(0, 12))
        ttk.Entry(self, textvariable=self.destination).grid(row=4, column=1, sticky="ew")
        ttk.Button(self, text="Browse", command=self.browse).grid(row=4, column=2, padx=(8, 0))

        ttk.Button(self, text="Create", command=self.create).grid(row=5, column=2, pady=(16, 8))
        ttk.Label(self, textvariable=self.status, wraplength=485).grid(
            row=6, column=0, columnspan=3, sticky="w",
        )

    def browse(self) -> None:
        current = Path(self.destination.get()).expanduser()
        folder = filedialog.askdirectory(parent=self, initialdir=current if current.is_dir() else Path.cwd())
        if folder:
            self.destination.set(folder)

    def create(self) -> None:
        counts = []
        for label, value in (("Deals", self.deals.get()), ("Contacts", self.contacts.get())):
            try:
                counts.append(parse_count(value))
            except ValueError:
                self.status.set(f"{label} must be a nonnegative whole number.")
                return
        try:
            seed = int(self.seed.get())
        except ValueError:
            self.status.set("Random seed must be a whole number.")
            return
        destination = self.destination.get().strip()
        if not destination:
            self.status.set("Choose a destination folder.")
            return

        deal_count, contact_count = counts
        try:
            folder = export_data(
                destination, deal_count=deal_count, contact_count=contact_count, seed=seed,
                include_errors=self.include_errors.get(),
            )
        except (OSError, ValueError) as error:
            self.status.set(f"Could not create the export. {error}")
            return
        self.status.set(f"Created four CSVs in\n{folder}")


if __name__ == "__main__":
    root = tk.Tk()
    GeneratorApp(root)
    root.mainloop()
