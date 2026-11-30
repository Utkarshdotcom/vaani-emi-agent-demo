"""Google Sheets connector: one row per call, for small lenders who run collections from a sheet.

Setup:
  1. Create a Google Cloud service account, enable the Sheets API, download its JSON key.
  2. Share the target sheet with the service account's email (Editor).
  3. Set GOOGLE_SERVICE_ACCOUNT_JSON (path to the key) and GOOGLE_SHEET_ID.
Requires: pip install gspread
"""
import os

from connectors.base import CallOutcome, Connector
from connectors.csv_local import COLUMNS


class GoogleSheetsConnector(Connector):
    name = "google_sheets"

    def __init__(self):
        self.key_path = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
        self.sheet_id = os.getenv("GOOGLE_SHEET_ID")
        self.tab = os.getenv("GOOGLE_SHEET_TAB", "Call outcomes")
        self._ws = None

    def is_configured(self) -> bool:
        return bool(self.key_path and self.sheet_id)

    def _worksheet(self):
        if self._ws is None:
            import gspread  # imported lazily so the kit runs without it
            client = gspread.service_account(filename=self.key_path)
            sheet = client.open_by_key(self.sheet_id)
            try:
                self._ws = sheet.worksheet(self.tab)
            except gspread.WorksheetNotFound:
                self._ws = sheet.add_worksheet(self.tab, rows=1000, cols=len(COLUMNS))
                self._ws.append_row(COLUMNS)
        return self._ws

    def push(self, outcome: CallOutcome) -> str:
        row = outcome.as_row()
        values = ["" if row.get(c) is None else str(row.get(c)) for c in COLUMNS]
        result = self._worksheet().append_row(values, value_input_option="USER_ENTERED")
        return result.get("updates", {}).get("updatedRange", "appended")
