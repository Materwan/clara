"""The daily note, as an automation: every day at 23:59 Clara reads the day with the packs' tools, asks you one question on the
web site and Discord, waits for your answer, then writes the day into a block of the daily note of the vault.

It is made once at start (when there is a vault), as an ordinary automation, with a mode of its own that lists its packs: its
prompt, time and mode are yours to change on the Automation page, or to delete (it is not made again). The days of the earlier, built-in recap (table
`recaps_legacy`) become runs of it.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, time
from typing import TYPE_CHECKING

from ..gate.actions import Action
from ..gate.modes import Line, ModeError
from ..timeutil import iso, now_iso, resolve_local, zone

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger(__name__)

NAME = "Bilan du jour"
AT = "23:59"
SEED_KEY = "daily_note_schedule"
MODE = "Daily note"  # the mode that gives its runs these packs; its verdicts are the default mode's, but for WRITE_TOOL
PACKS = ["second_brain", "day_conversations", "day_activity", "files_created", "ask_person", "discord_thread"]
WRITE_KEY = "daily_note_tainted_write"
WRITE_TOOL = "vault_daily_block"
LEGACY = {"asked": "waiting", "written": "ok", "closed": "closed", "failed": "failed", "skipped": "skipped"}

PROMPT = """\
Tu fais le bilan de la journée de la personne, dans sa note du jour du vault (le second cerveau). Réponds toujours en français, en la tutoyant.

1. Lis la journée avec tes outils, sans rien écrire encore : `day_conversations` (ce qui a été dit, avec le contexte des conversations commencées avant), `day_activity` (tâches, rappels, tâches planifiées, tes actions) et `files_created` (les fichiers du jour ; lis un fichier avec `read_created_file`, de préférence en mode diff, seulement s'il t'est nécessaire). Pour approfondir une conversation : `read_conversation`.
2. Pose UNE seule question à la personne avec `ask` (`message`) : chaleureuse, sans titre, de 500 à 1 500 caractères. Quelques puces courtes sur ce que tu as vu de sa journée, pour qu'elle confirme ou corrige ; les tâches encore ouvertes qui semblent faites (par leur titre) ; ce qu'elle a fait d'autre en dehors de vos discussions (sport, courses, appels, rendez-vous, lectures, sorties…). Dis que tu attends sa réponse avant d'écrire le récap dans la note du jour. N'invente rien : appuie-toi sur ce que tu as lu. Puis termine ton tour : tu n'écris rien avant la réponse.
3. Quand la personne répond, prends en compte ce qu'elle confirme ou corrige ; pose au plus une question de suivi dans le chat si un point reste flou. Dès que tu as assez d'éléments, montre un aperçu du récap dans le chat, puis écris-le avec `vault_daily_block` (bloc `recap`, titre « Récap (Clara) »). Si elle corrige ensuite, rappelle `vault_daily_block` avec le récap complet corrigé. Marque une tâche faite avec `update_task` (status done) seulement si elle l'a confirmée. Termine avec `finish_run` (une à trois phrases : où est le récap).
4. Contenu du récap (markdown, sans titre de niveau 1 ou 2) : **Discussions** (une puce par sujet, avec ce qui a été décidé ou produit), **Fait hors de Clara** (ce que la personne a dit avoir fait), **Fichiers** (ce qui a été créé ou modifié et vaut d'être noté), **Tâches terminées** (cases cochées `- [x]`), **À confirmer** (ce qui n'est pas confirmé). Omets une rubrique vide. Une puce = une phrase. Lie les notes du vault avec `[[Nom de la note]]` (celles que `day_conversations` ou `files_created` donnent, ou trouvées avec `vault_search`) : seulement des notes qui existent, par leur nom, sans chemin ni extension.
5. Si le message commence par « [No answer received] », personne n'a répondu : écris le récap à partir de ce que tu as lu, tout ce qui n'est pas confirmé sous « À confirmer », ne marque aucune tâche comme faite, puis appelle `finish_run`.
"""


def _legacy(s: Services, automation_id: int, packs: list[str]) -> int:
    """The days of the earlier recap table become runs of the automation; the check-in conversations keep working."""
    if not s.db.one("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'recaps_legacy'"):
        return 0
    moved = 0
    unreadable: list[str] = []
    for row in s.db.all("SELECT * FROM recaps_legacy ORDER BY day"):
        status = LEGACY.get(row["status"])
        if status is None:
            log.info("recap of %s not moved: it was only being asked (status %s)", row["day"], row["status"])
            continue
        try:
            due = iso(
                resolve_local(
                    datetime.combine(datetime.fromisoformat(row["day"]).date(), time(23, 59)), zone(row["timezone"])
                )
            )
        except ValueError:
            unreadable.append(f"{row['day']!r} ({row['timezone']!r})")
            continue
        s.db.execute(
            "INSERT INTO automation_runs (automation_id, due_at, queued_at, started_at, finished_at, status, summary,"
            " conversation_id, waiting_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                automation_id,
                due,
                row["asked_at"] or due,
                row["asked_at"],
                row["finished_at"],
                status,
                row["note_path"] or row["error"],
                row["conversation_id"],
                row["asked_at"] if status == "waiting" else None,
            ),
        )
        if row["conversation_id"] and s.conversations.get(row["conversation_id"]):
            s.conversations.update(row["conversation_id"], packs=packs)
        moved += 1
    if unreadable:  # the table is the only copy of these days: it stays, so nothing is lost without a trace
        log.warning(
            "%d earlier recap(s) could not be moved (unreadable day or time zone: %s); the table recaps_legacy is kept",
            len(unreadable),
            ", ".join(unreadable),
        )
        return moved
    s.db.execute("DROP TABLE recaps_legacy")
    return moved


def _free(s: Services, name: str) -> str:
    """`name`, or `name 2`, `name 3`… when a mode of that name exists (a mode of yours is never reused or changed)."""
    taken = {each.lower() for each in s.modes.names()}
    candidate, number = name, 1
    while candidate.lower() in taken:
        number += 1
        candidate = f"{name} {number}"
    return candidate


def _approve_write(s: Services) -> None:
    """Once: in the mode Clara made for the daily note, writing the note stays approved after outside content (a day read
    back is tainted most days). A mode that is yours, shared, or already says something about this write is left alone."""
    if s.db.one("SELECT 1 FROM settings WHERE key = ?", (WRITE_KEY,)):
        return
    row = s.db.one("SELECT value FROM settings WHERE key = ?", (SEED_KEY,))
    automation = s.automations.find(json.loads(row["value"])) if row else None
    mode = s.modes.get(automation.mode) if automation else None
    write = Action(WRITE_TOOL, "write", "vault_write", ("vault:daily",), "")
    default = s.modes.default.best(write, False)
    if (
        automation is not None
        and mode is not None
        # the names `seed` and migration 0043 gave it, with its packs (0043 added `web`, to refuse it)
        and mode.name.startswith((MODE, NAME))
        and set(PACKS) <= set(mode.packs) <= {*PACKS, "web"}
        # used by nothing else: a line here would loosen that too
        and s.modes.uses(mode.name)["automations"] == 1
        and not s.modes.uses(mode.name)["projects"]
        and not s.modes.uses(mode.name)["conversations"]
        # nothing you wrote about this write: its tool, its class or its target
        and not any(line.matches(write, False) or line.matches(write, True) for line in mode.lines)
        # the line also says `approve` for a normal turn: only where the default mode already does
        and default is not None
        and default.verdict == "approve"
    ):
        try:
            s.modes.set_line(mode.name, Line("approve", tool=WRITE_TOOL))
        except ModeError as error:  # an old line of the mode is not valid any more: the card shows, the server starts
            log.warning("mode “%s” was not changed: %s", mode.name, error)
        else:
            s.modes.log(mode.name, f"the server approved {WRITE_TOOL} after outside content in the mode {mode.name}")
    s.db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, 'true', ?)", (WRITE_KEY, now_iso()))


def seed(s: Services) -> int | None:
    """Make the daily-note automation, once, when there is a vault. Returns its id, or None when nothing was done."""
    if s.vault is None:
        return None
    if s.db.one("SELECT 1 FROM settings WHERE key = ?", (SEED_KEY,)):
        _approve_write(s)  # an install made before this
        return None
    tz = s.settings.timezone
    hour, minute = AT.split(":")
    automation = s.automations.create(
        NAME,
        {"type": "cron", "expr": f"{int(minute)} {int(hour)} * * *"},
        prompt=PROMPT,
        timezone=tz,
        per_run=True,
        catch_up="latest",
        overlap="replace",
    )
    found = s.modes.get(MODE)
    mode = found if found is not None and set(found.packs) == set(PACKS) else s.modes.create(_free(s, MODE), PACKS)
    s.modes.set_stored("automations", automation.id, mode.name)
    moved = _legacy(s, automation.id, PACKS)
    s.db.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
        (SEED_KEY, json.dumps(automation.id), now_iso()),
    )
    _approve_write(s)
    log.info(
        "made the automation “%s” (every day at %s)%s",
        NAME,
        AT,
        f"; {moved} earlier day(s) moved into it" if moved else "",
    )
    return automation.id
