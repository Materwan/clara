"""What more than one layer needs to know of the `conversations` table (memory/conversations.py owns the rest)."""

from __future__ import annotations

MAX_TITLE = 100
# The automation the conversation `c` belongs to: the one that owns it (the one its runs share), or the one whose run made it
# (one per run).
AUTOMATION_OF = (
    "COALESCE((SELECT a.id FROM automations a WHERE a.conversation_id = c.id),"
    " (SELECT r.automation_id FROM automation_runs r WHERE r.conversation_id = c.id ORDER BY r.id DESC LIMIT 1))"
)
