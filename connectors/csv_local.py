"""Always-on fallback: append every outcome to a local CSV. Useful for demos and tests."""
import csv
import os
from pathlib import Path

from connectors.base import CallOutcome, Connector

COLUMNS = ["timestamp", "call_id", "event", "customer_name", "customer_phone", "loan_id",
           "disposition", "needs_human", "duration_s", "summary", "extracted"]


class LocalCSVConnector(Connector):
    name = "csv"

    def __init__(self, path: str | None = None):
        self.path = Path(path or os.getenv("OUTCOMES_CSV", "call_outcomes.csv"))

    def is_configured(self) -> bool:
        return True

    def push(self, outcome: CallOutcome) -> str:
        new_file = not self.path.exists()
        row = outcome.as_row()
        with self.path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            writer.writerow(row)
        return str(self.path)
