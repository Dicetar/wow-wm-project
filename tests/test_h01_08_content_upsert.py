from __future__ import annotations

import re
import unittest
from pathlib import Path
from typing import Any

from wm.config import Settings
from wm.content.live_upsert import (
    CONTENT_UPSERT_TABLES,
    SPELL_REFRESH_TABLES,
    ContentUpsertClient,
    ContentUpsertRequest,
    content_upsert_receipt,
    request_live_content_upsert,
    request_live_spell_refresh,
)


class FakeLane:
    """Stands in for the world DB and the ALE consumer: every submitted request ends in `status`."""

    def __init__(self, statuses: dict[str, str] | None = None) -> None:
        self.statuses = statuses or {}
        self.submitted: list[tuple[str, str, int]] = []

    def submit(self, *, idempotency_key: str, table: str, entry: int, **_kwargs: Any) -> ContentUpsertRequest:
        self.submitted.append((idempotency_key, table, entry))
        return ContentUpsertRequest(
            request_id=len(self.submitted),
            idempotency_key=idempotency_key,
            table=table,
            entry=entry,
            status=self.statuses.get(table, "done"),
            result_text=None if self.statuses.get(table, "done") == "done" else "spell 946900 is not loaded",
        )

    def wait(self, *, request_id: int, **_kwargs: Any) -> ContentUpsertRequest:
        _key, table, entry = self.submitted[request_id - 1]
        status = self.statuses.get(table, "done")
        return ContentUpsertRequest(
            request_id=request_id,
            idempotency_key=_key,
            table=table,
            entry=entry,
            status=status,
            result_text=None if status == "done" else "spell 946900 is not loaded",
        )


class RecordingMysql:
    def __init__(self) -> None:
        self.sql: list[str] = []

    def query(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.sql.append(kwargs["sql"])
        if kwargs["sql"].startswith("INSERT"):
            return [{"RequestID": 7}]
        return [{
            "RequestID": 7, "IdempotencyKey": "k'ey", "TableName": "item_template", "Entry": 810001,
            "Status": "pending", "ResultText": None, "CreatedBy": "wm.content",
            "CreatedAt": "2026-12-03 10:00:00", "ClaimedAt": None, "ProcessedAt": None,
        }]


class ContentUpsertLaneTests(unittest.TestCase):
    def test_submit_is_typed_and_escaped(self) -> None:
        mysql = RecordingMysql()
        lane = ContentUpsertClient(client=mysql, settings=Settings())  # type: ignore[arg-type]
        request = lane.submit(idempotency_key="k'ey", table="item_template", entry=810001)
        self.assertEqual(request.request_id, 7)
        insert = mysql.sql[0]
        self.assertIn("INSERT INTO wm_content_upsert_request", insert)
        self.assertIn("'k''ey'", insert)
        self.assertIn("'item_template', 810001", insert)
        self.assertIn("Status = IF(Status IN ('failed', 'expired', 'uncertain'), 'pending', Status)", insert)

    def test_submit_refuses_unknown_tables_and_bad_entries(self) -> None:
        lane = ContentUpsertClient(client=RecordingMysql(), settings=Settings())  # type: ignore[arg-type]
        for table, entry in (("spell_dbc", 1), ("item_template;DROP TABLE x", 1), ("item_template", 0),
                             ("item_template", "810001"), ("item_template", True)):
            with self.subTest(table=table, entry=entry):
                with self.assertRaises(ValueError):
                    lane.submit(idempotency_key="k", table=table, entry=entry)  # type: ignore[arg-type]

    def test_receipts_are_ok_only_when_done(self) -> None:
        for status, outcome, ok in (
            ("done", "applied", True),
            ("failed", "failed", False),
            ("expired", "expired", False),
            ("uncertain", "uncertain", False),
            ("pending", "uncertain", False),
            ("claimed", "uncertain", False),
        ):
            with self.subTest(status=status):
                receipt = content_upsert_receipt(ContentUpsertRequest(
                    request_id=1, idempotency_key="k", table="item_template", entry=810001, status=status))
                self.assertEqual((receipt["outcome"], receipt["ok"]), (outcome, ok))

    def test_dry_run_submits_nothing(self) -> None:
        lane = FakeLane()
        receipt = request_live_content_upsert(client=None, settings=Settings(), mode="dry-run",  # type: ignore[arg-type]
                                              table="item_template", entry=810001, upsert_client=lane)  # type: ignore[arg-type]
        self.assertTrue(receipt["ok"])
        self.assertEqual(lane.submitted, [])

    def test_spell_refresh_covers_links_then_procs(self) -> None:
        lane = FakeLane()
        receipt = request_live_spell_refresh(client=None, settings=Settings(), mode="apply",  # type: ignore[arg-type]
                                             spell_entry=946900, operation="spell.publish", version="v1",
                                             upsert_client=lane)  # type: ignore[arg-type]
        self.assertTrue(receipt["ok"])
        self.assertEqual([table for _key, table, _entry in lane.submitted], list(SPELL_REFRESH_TABLES))
        self.assertTrue(all(key.startswith("wm.spell.publish:") for key, _table, _entry in lane.submitted))

    def test_spell_refresh_stops_and_fails_on_the_first_failure(self) -> None:
        lane = FakeLane(statuses={"spell_linked_spell": "failed"})
        receipt = request_live_spell_refresh(client=None, settings=Settings(), mode="apply",  # type: ignore[arg-type]
                                             spell_entry=946900, operation="spell.rollback", upsert_client=lane)  # type: ignore[arg-type]
        self.assertFalse(receipt["ok"])
        self.assertEqual(len(lane.submitted), 1)
        self.assertEqual(receipt["error"], "spell 946900 is not loaded")


class ContentUpsertServerSideTests(unittest.TestCase):
    def test_schema_enum_matches_the_client_tables(self) -> None:
        sql = Path("sql/bootstrap/wm_content_upsert.sql").read_text(encoding="utf-8")
        enum = re.search(r"`TableName` ENUM\(([^)]*)\)", sql)
        self.assertIsNotNone(enum)
        self.assertEqual(tuple(re.findall(r"'([a-z_]+)'", enum.group(1))), CONTENT_UPSERT_TABLES)

    def test_ale_consumer_is_deferred_typed_and_builds_sql_from_integers_only(self) -> None:
        lua = Path("ale_scripts/wm_content_upsert.lua").read_text(encoding="utf-8")
        allowed = re.search(r"local ALLOWED = \{(.*?)\}", lua, re.S)
        self.assertIsNotNone(allowed)
        self.assertEqual(tuple(re.findall(r"(\w+) = true", allowed.group(1))), CONTENT_UPSERT_TABLES)
        # Runs from ALE's global event processor (after the map update), never from a hook.
        self.assertIn("CreateLuaEvent(tick, POLL_MS, 0)", lua)
        self.assertNotIn("RegisterPlayerEvent", lua)
        self.assertIn("pcall(rw_native_apply, table_name, entry)", lua)
        # The table name and entry read from a request never reach a SQL string.
        for statement in re.findall(r'string\.format\(\s*(".*?")', lua, re.S):
            self.assertNotIn("table_name", statement)
        self.assertNotIn(".. table_name", lua.split("local function process_one")[1].split("ALLOWED[table_name]")[0])


if __name__ == "__main__":
    unittest.main()
