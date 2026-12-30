-- When you read a notification, one state for all your devices (DECISIONS.md, 2026-12-30). What exists now counts as read.
ALTER TABLE events ADD COLUMN read_at TEXT;
UPDATE events SET read_at = created_at;
