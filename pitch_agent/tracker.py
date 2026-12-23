"""Stage 8: Google Sheets tracking (gspread + in-memory fake, formula-injection safe)."""

from __future__ import annotations

from typing import Any, Protocol

from pitch_agent.config import Settings
from pitch_agent.models import PitchRecord

TRACKING_HEADERS = [
    "pitch_id",
    "url",
    "niche",
    "business_name",
    "top_3_gaps",
    "demo_link",
    "status",
    "reply_status",
    "created_at",
    "updated_at",
]

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_cell(val: Any) -> str:
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in FORMULA_PREFIXES:
        return "'" + s
    return s


def build_tracking_row(record: PitchRecord) -> list[str]:
    gaps_text = " | ".join(f"{g.title} ({g.evidence_url})" for g in record.top_gaps)
    return [
        sanitize_cell(record.pitch_id),
        sanitize_cell(record.url),
        sanitize_cell(record.niche),
        sanitize_cell(record.business_name),
        sanitize_cell(gaps_text),
        sanitize_cell(record.demo_url),
        sanitize_cell(record.status),
        sanitize_cell(record.reply_status),
        sanitize_cell(record.created_at),
        sanitize_cell(record.updated_at),
    ]


class SheetsTracker(Protocol):
    def upsert_pitch(self, record: PitchRecord) -> None: ...
    def get_rows(self) -> list[list[str]]: ...


class InMemorySheetsTracker:
    def __init__(self) -> None:
        self.rows: list[list[str]] = [list(TRACKING_HEADERS)]

    def upsert_pitch(self, record: PitchRecord) -> None:
        row = build_tracking_row(record)
        for idx in range(1, len(self.rows)):
            if self.rows[idx] and self.rows[idx][0] == record.pitch_id:
                self.rows[idx] = row
                return
        self.rows.append(row)

    def get_rows(self) -> list[list[str]]:
        return [list(r) for r in self.rows]


class GSpreadSheetsTracker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._ws = None

    def _get_ws(self):
        if self._ws is None:
            import gspread

            sa = self.settings.resolve_path(self.settings.google_service_account_json)
            gc = gspread.service_account(filename=str(sa))
            ss = gc.open_by_key(self.settings.google_sheet_id)
            try:
                ws = ss.worksheet(self.settings.tracking_sheet_name)
            except gspread.WorksheetNotFound:
                ws = ss.add_worksheet(title=self.settings.tracking_sheet_name, rows=1000, cols=len(TRACKING_HEADERS) + 2)
            if ws.row_values(1) != TRACKING_HEADERS:
                ws.update("A1", [TRACKING_HEADERS], value_input_option="RAW")
            self._ws = ws
        return self._ws

    def upsert_pitch(self, record: PitchRecord) -> None:
        ws = self._get_ws()
        row = build_tracking_row(record)
        col_a = ws.col_values(1)
        for idx, val in enumerate(col_a[1:], start=2):
            if val == record.pitch_id:
                ws.update(f"A{idx}", [row], value_input_option="RAW")
                return
        ws.append_row(row, value_input_option="RAW")

    def get_rows(self) -> list[list[str]]:
        return self._get_ws().get_all_values()


def create_tracker(settings: Settings) -> SheetsTracker:
    sa = settings.resolve_path(settings.google_service_account_json)
    if (
        settings.google_sheet_id
        and not settings.google_sheet_id.startswith("your_")
        and sa.exists()
    ):
        return GSpreadSheetsTracker(settings)
    return InMemorySheetsTracker()
