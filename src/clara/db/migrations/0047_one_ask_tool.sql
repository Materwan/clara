-- One question tool (DECISIONS.md, 2026-12-30): `ask` replaces `ask_questions` and `ask_person`, and may carry an action.
-- An ask with an action is an approval request with Clara's optional message.
ALTER TABLE approvals ADD COLUMN ask INTEGER NOT NULL DEFAULT 0;
ALTER TABLE approvals ADD COLUMN message TEXT NOT NULL DEFAULT '';

-- A mode's lines follow the tool. With the « Ask you » pack, the lines about `ask_person` become the ones of `ask` (a
-- line about `ask_questions` there was about chats, and would stop the runs asking); without it, the ones about
-- `ask_questions` do (those about `ask_person` counted for nothing).
DELETE FROM mode_verdicts WHERE tool IN ('ask_questions', 'ask_*')
    AND mode IN (SELECT mode FROM mode_packs WHERE pack = 'ask_person');
DELETE FROM mode_verdicts WHERE tool = 'ask_person'
    AND mode NOT IN (SELECT mode FROM mode_packs WHERE pack = 'ask_person');
UPDATE OR IGNORE mode_verdicts SET tool = 'ask' WHERE tool IN ('ask_questions', 'ask_person');
UPDATE OR IGNORE mode_verdicts SET tool = 'ask' WHERE tool = 'ask_*';
DELETE FROM mode_verdicts WHERE tool IN ('ask_questions', 'ask_person', 'ask_*');

UPDATE settings SET value = replace(replace(value, '"ask_questions"', '"ask"'), '"ask_person"', '"ask"')
    WHERE key = 'hidden_tools';
-- the message of a run names the tool (the daily note made at start): only the name written as code
UPDATE automations SET prompt = replace(prompt, '`ask_person`', '`ask`');
