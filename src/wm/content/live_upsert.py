"""H01-08: make a published row live through RustWrath's rw_native upsert, with no restart.

The lane is a typed request table in the world DB (`sql/bootstrap/wm_content_upsert.sql`).
WM inserts one row (a table name from a fixed list, a positive entry) and waits for the ALE
consumer (`ale_scripts/wm_content_upsert.lua`) to write the outcome. The consumer runs inside
the worldserver's ALE world-update slot and calls `rw_native_apply`, which also sends the
`RWNATIVE` client notice. No SQL, GM command or Lua text travels in a request.

Outcomes follow WM's rule: `ok` only after the server reported the row applied (`done`).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import time
from typing import Any

from wm.config import Settings
from wm.db.mysql_cli import MysqlCliClient
from wm.events.store import _sql_string


# Tables the ALE consumer accepts; the request table's ENUM is the same list.
CONTENT_UPSERT_TABLES = ("item_template", "spell_proc", "spell_linked_spell")
# A shell spell's live behaviour is its linked-spell and proc rows; both are refreshed.
SPELL_REFRESH_TABLES = ("spell_linked_spell", "spell_proc")
TERMINAL_STATUSES = {"done", "failed", "expired", "uncertain"}
# One poll interval on the server (1 s) plus a whole-table reload; generous on purpose.
DEFAULT_WAIT_SECONDS = 20.0
DEFAULT_EXPIRES_SECONDS = 60


@dataclass(slots=True)
class ContentUpsertRequest:
    request_id: int
    idempotency_key: str
    table: str
    entry: int
    status: str
    result_text: str | None = None
    created_by: str = "wm"
    created_at: str | None = None
    claimed_at: str | None = None
    processed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def content_idempotency_key(*, operation: str, table: str, entry: int, version: str | None = None) -> str:
    version_hash = hashlib.sha256(version.encode("utf-8")).hexdigest()[:16] if version else "base"
    return f"wm.{operation}:{table}:{int(entry)}:{version_hash}"


def _validate(table: str, entry: int) -> None:
    if table not in CONTENT_UPSERT_TABLES:
        raise ValueError(f"Unsupported content upsert table: {table}")
    if isinstance(entry, bool) or not isinstance(entry, int) or entry <= 0:
        raise ValueError("Content upsert entry must be a positive integer")


_SELECT = (
    "SELECT RequestID, IdempotencyKey, TableName, Entry, Status, ResultText, CreatedBy, "
    "CreatedAt, ClaimedAt, ProcessedAt FROM wm_content_upsert_request "
)


def _row_to_request(row: dict[str, Any]) -> ContentUpsertRequest:
    def text(key: str) -> str | None:
        value = row.get(key)
        return None if value in (None, "", "NULL") else str(value)

    return ContentUpsertRequest(
        request_id=int(row["RequestID"]),
        idempotency_key=str(row["IdempotencyKey"]),
        table=str(row["TableName"]),
        entry=int(row["Entry"]),
        status=str(row["Status"]),
        result_text=text("ResultText"),
        created_by=str(row.get("CreatedBy") or "wm"),
        created_at=text("CreatedAt"),
        claimed_at=text("ClaimedAt"),
        processed_at=text("ProcessedAt"),
    )


class ContentUpsertClient:
    def __init__(self, *, client: MysqlCliClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def submit(
        self,
        *,
        idempotency_key: str,
        table: str,
        entry: int,
        created_by: str = "wm.content",
        expires_seconds: int = DEFAULT_EXPIRES_SECONDS,
    ) -> ContentUpsertRequest:
        _validate(table, entry)
        rows = self._query(
            "INSERT INTO wm_content_upsert_request (IdempotencyKey, TableName, Entry, CreatedBy, ExpiresAt) VALUES ("
            f"{_sql_string(idempotency_key)}, {_sql_string(table)}, {int(entry)}, {_sql_string(created_by)}, "
            f"DATE_ADD(NOW(), INTERVAL {int(expires_seconds)} SECOND)"
            ") ON DUPLICATE KEY UPDATE RequestID = LAST_INSERT_ID(RequestID), "
            # A failed, expired or uncertain attempt is re-armed (Status is assigned last, so the other
            # assignments still see the old value); done or in-flight rows are left alone.
            f"ExpiresAt = IF(Status IN ('failed', 'expired', 'uncertain'), DATE_ADD(NOW(), INTERVAL {int(expires_seconds)} SECOND), ExpiresAt), "
            "ResultText = IF(Status IN ('failed', 'expired', 'uncertain'), NULL, ResultText), "
            "ProcessedAt = IF(Status IN ('failed', 'expired', 'uncertain'), NULL, ProcessedAt), "
            "Status = IF(Status IN ('failed', 'expired', 'uncertain'), 'pending', Status); "
            "SELECT LAST_INSERT_ID() AS RequestID"
        )
        request_id = int(rows[0]["RequestID"]) if rows else 0
        request = self.get(request_id=request_id) if request_id > 0 else None
        if request is None:
            request = self.get_by_idempotency_key(idempotency_key=idempotency_key)
        if request is None:
            raise RuntimeError("Content upsert request was not created and no duplicate row was found.")
        if request.table != table or request.entry != int(entry):
            raise ValueError("Content upsert idempotency key belongs to a different table or entry.")
        return request

    def get(self, *, request_id: int) -> ContentUpsertRequest | None:
        rows = self._query(_SELECT + f"WHERE RequestID = {int(request_id)}")
        return _row_to_request(rows[0]) if rows else None

    def get_by_idempotency_key(self, *, idempotency_key: str) -> ContentUpsertRequest | None:
        rows = self._query(_SELECT + f"WHERE IdempotencyKey = {_sql_string(idempotency_key)} LIMIT 1")
        return _row_to_request(rows[0]) if rows else None

    def wait(self, *, request_id: int, timeout_seconds: float | None = None, poll_seconds: float | None = None) -> ContentUpsertRequest:
        timeout = DEFAULT_WAIT_SECONDS if timeout_seconds is None else float(timeout_seconds)
        interval = self.settings.native_bridge_action_poll_seconds if poll_seconds is None else float(poll_seconds)
        deadline = time.monotonic() + timeout
        last = self.get(request_id=request_id)
        while last is not None and last.status not in TERMINAL_STATUSES and time.monotonic() < deadline:
            time.sleep(max(interval, 0.05))
            last = self.get(request_id=request_id)
        if last is None:
            raise RuntimeError(f"Content upsert request {request_id} disappeared.")
        return last

    def _query(self, sql: str) -> list[dict[str, Any]]:
        return self.client.query(
            host=self.settings.world_db_host,
            port=self.settings.world_db_port,
            user=self.settings.world_db_user,
            password=self.settings.world_db_password,
            database=self.settings.world_db_name,
            sql=sql,
        )


def content_upsert_receipt(request: ContentUpsertRequest) -> dict[str, Any]:
    """The publish outcome. Anything but `done` is not applied; a request still pending or
    claimed when the wait ends is `uncertain` (the server may still apply it)."""
    status = request.status
    if status == "done":
        outcome, ok = "applied", True
    elif status in {"failed", "expired"}:
        outcome, ok = status, False
    else:
        outcome, ok = "uncertain", False
    return {
        "ok": ok,
        "outcome": outcome,
        "status": status,
        "table": request.table,
        "entry": request.entry,
        "request": request.to_dict(),
        "error": None if ok else (request.result_text or outcome),
    }


def request_live_content_upsert(
    *,
    client: MysqlCliClient,
    settings: Settings,
    mode: str,
    table: str,
    entry: int,
    idempotency_key: str | None = None,
    upsert_client: ContentUpsertClient | None = None,
) -> dict[str, Any]:
    if mode != "apply":
        return {"ok": True, "outcome": "dry-run", "status": "dry-run", "table": table, "entry": int(entry)}
    try:
        lane = upsert_client or ContentUpsertClient(client=client, settings=settings)
        request = lane.submit(
            idempotency_key=idempotency_key or content_idempotency_key(operation="content_upsert", table=table, entry=entry),
            table=table,
            entry=int(entry),
        )
        return content_upsert_receipt(lane.wait(request_id=request.request_id))
    except (RuntimeError, ValueError) as exc:
        return {"ok": False, "outcome": "failed", "status": "failed", "error": str(exc), "table": table, "entry": int(entry)}


def request_live_spell_refresh(
    *,
    client: MysqlCliClient,
    settings: Settings,
    mode: str,
    spell_entry: int,
    operation: str,
    version: str | None = None,
    upsert_client: ContentUpsertClient | None = None,
) -> dict[str, Any]:
    """Refresh a loaded spell's `spell_linked_spell` and `spell_proc` rows (WM's spell publish and
    rollback write exactly those). `ok` only when both refreshes report `done`."""
    steps = []
    for table in SPELL_REFRESH_TABLES:
        steps.append(
            request_live_content_upsert(
                client=client,
                settings=settings,
                mode=mode,
                table=table,
                entry=int(spell_entry),
                idempotency_key=content_idempotency_key(operation=operation, table=table, entry=spell_entry, version=version),
                upsert_client=upsert_client,
            )
        )
        if not steps[-1].get("ok"):
            break
    ok = len(steps) == len(SPELL_REFRESH_TABLES) and all(step.get("ok") for step in steps)
    failed = next((step for step in steps if not step.get("ok")), None)
    return {
        "ok": ok,
        "outcome": steps[-1].get("outcome") if steps else "failed",
        "status": "dry-run" if mode != "apply" else ("done" if ok else (failed or {}).get("status", "failed")),
        "entry": int(spell_entry),
        "steps": steps,
        "error": None if ok else (failed or {}).get("error"),
    }
