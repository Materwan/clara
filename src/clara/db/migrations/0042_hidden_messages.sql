-- Schema version 42: hidden messages (DECISIONS.md, « Background work: Clara resumes when an approval ends (2026-12-01) »). When what a turn
-- waits for ends (an approval is answered; later, a sub agent reports), the server resumes Clara with what ended as the context of the
-- resume. That context is a user row Clara reads in her prompt, on this turn and the next ones, but no client shows it: it is not a message
-- of the owner's. Every message list (the API, the Discord mirror, the tools that read other conversations) leaves out `hidden = 1`.
ALTER TABLE messages ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0;
