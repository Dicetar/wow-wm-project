from __future__ import annotations

import hashlib
from typing import Any

from wm.config import Settings
from wm.db.mysql_cli import MysqlCliClient
from wm.launcher import resolve_player_guid
from wm.sources.native_bridge.actions import content_upsert_receipt


def content_idempotency_key(*, operation: str, table: str, entry: int, version: str | None = None) -> str:
    version_hash = hashlib.sha256(version.encode("utf-8")).hexdigest()[:16] if version else "base"
    return f"wm.{operation}:{table}:{int(entry)}:{version_hash}"


def request_live_content_upsert(
    *,
    client: MysqlCliClient,
    settings: Settings,
    mode: str,
    table: str,
    entry: int,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    if mode != "apply":
        return {
            "ok": True,
            "outcome": "dry-run",
            "status": "dry-run",
            "table": table,
            "entry": int(entry),
        }

    player_guid = resolve_player_guid()
    if player_guid is None:
        return {
            "ok": False,
            "outcome": "rejected",
            "status": "rejected",
            "error": "player_guid_unavailable",
            "table": table,
            "entry": int(entry),
        }

    client_bridge = None
    try:
        from wm.sources.native_bridge.actions import NativeBridgeActionClient

        client_bridge = NativeBridgeActionClient(client=client, settings=settings)
        request = client_bridge.submit_and_wait_content_upsert(
            idempotency_key=idempotency_key or f"wm.content_upsert:{table}:{int(entry)}",
            player_guid=int(player_guid),
            table=table,
            entry=int(entry),
        )
        receipt = content_upsert_receipt(request)
        receipt["table"] = table
        receipt["entry"] = int(entry)
        receipt["player_guid"] = int(player_guid)
        return receipt
    except (RuntimeError, ValueError) as exc:
        return {
            "ok": False,
            "outcome": "failed",
            "status": "failed",
            "error": str(exc),
            "table": table,
            "entry": int(entry),
            "player_guid": int(player_guid),
        }
