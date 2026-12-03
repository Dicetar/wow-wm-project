-- H01-08: WM's typed request lane for live content upserts (world DB).
--
-- WM writes one row per request: a table name from a fixed list and a positive integer entry.
-- The ALE script wm_content_upsert.lua claims pending rows from ALE's world-update slot, calls
-- the RustWrath rw_native bridge (rw_native_apply), and writes the outcome back. No SQL, GM
-- command or Lua text travels in a request; the ALE side builds its statements from the integer
-- RequestID and Entry only.
--
-- Apply to the world DB (acore_world) as an explicit operator step, like the other bootstrap
-- files. Hotpatch-safe: no server restart; the ALE script reloads with .reload ALE.

CREATE TABLE IF NOT EXISTS `wm_content_upsert_request` (
    `RequestID` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    `IdempotencyKey` VARCHAR(191) NOT NULL,
    `TableName` ENUM('item_template', 'spell_proc', 'spell_linked_spell') NOT NULL,
    `Entry` INT UNSIGNED NOT NULL,
    `Status` ENUM('pending', 'claimed', 'done', 'failed', 'expired', 'uncertain') NOT NULL DEFAULT 'pending',
    `ResultText` VARCHAR(255) NULL DEFAULT NULL,
    `CreatedBy` VARCHAR(64) NOT NULL DEFAULT 'wm',
    `CreatedAt` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `ExpiresAt` TIMESTAMP NULL DEFAULT NULL,
    `ClaimedAt` TIMESTAMP NULL DEFAULT NULL,
    `ProcessedAt` TIMESTAMP NULL DEFAULT NULL,
    PRIMARY KEY (`RequestID`),
    UNIQUE KEY `uk_wm_content_upsert_idempotency` (`IdempotencyKey`),
    KEY `idx_wm_content_upsert_status` (`Status`, `RequestID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='WM live content upsert requests (H01-08)';
