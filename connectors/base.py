"""Connector interface.

Every connector turns a normalised CallOutcome into a record in some business
tool (a sheet, a CRM lead, a helpdesk ticket). Add a new tool by subclassing
Connector and registering it in connectors/router.py.
"""
from dataclasses import asdict, dataclass, field


@dataclass
class CallOutcome:
    call_id: str
    event: str                      # e.g. call_postprocessing, human_transfer_failed
    timestamp: str
    customer_phone: str = ""
    customer_name: str = ""
    loan_id: str = ""
    disposition: str = ""           # promise_to_pay / paid_already / dispute / callback / no_answer / transferred ...
    summary: str = ""
    duration_s: float | None = None
    needs_human: bool = False
    extracted: dict = field(default_factory=dict)

    def as_row(self) -> dict:
        row = asdict(self)
        row["extracted"] = ", ".join(f"{k}={v}" for k, v in self.extracted.items())
        return row


class Connector:
    name = "base"

    def is_configured(self) -> bool:
        """Return True only when the env vars this connector needs are present."""
        raise NotImplementedError

    def push(self, outcome: CallOutcome) -> str:
        """Write the outcome to the target system and return a reference (row number, ticket id...)."""
        raise NotImplementedError
