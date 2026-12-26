-- A run started by an event marks its conversation since 0027; the runs made before it are marked now, so that the history
-- tools judge them right. Every run with events counts, a source you trust too (over-marking is accepted).
INSERT OR IGNORE INTO conversation_taint (conversation_id, source, at)
SELECT r.conversation_id, 'started by an event', strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')
FROM automation_runs r JOIN conversations c ON c.id = r.conversation_id
WHERE r.event_ids != '[]';
