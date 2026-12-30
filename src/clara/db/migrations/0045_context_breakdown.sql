-- What filled the context of the last reply (JSON: model, window, total, the five parts, the tool and skill names),
-- written with context_tokens. Empty: no reply since this column exists.
ALTER TABLE conversations ADD COLUMN context_breakdown TEXT NOT NULL DEFAULT '';
