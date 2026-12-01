"""Cron scheduler: fire content-free triggers for due automations (PLAN.md F-100,
F-062, F-084; ADR-009, ADR-016).

For every enabled automation whose next_run has passed: optionally email each household
member a generic nudge (the server cannot read the rule, so the mail says only that
something on the household's schedule is due), stamp last_run, and advance next_run by
whole intervals until it is in the future. Clients materialize the actual encrypted
content when they next open (F-101); this script never creates content.

Cron example (see DEPLOYMENT.md): */15 * * * *  python scripts/cron_scheduler.py
"""

import os
import smtplib
import sqlite3
import ssl
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage


def _send_nudge(to: str) -> None:
    host = os.environ.get("SMTP_HOST", "")
    sender = os.environ.get("SMTP_FROM", "")
    if not host or not sender:
        print(f"smtp not configured; would have nudged {to}")
        return
    msg = EmailMessage()
    msg["From"] = f"{os.environ.get('SMTP_FROM_NAME', 'Nook')} <{sender}>"
    msg["To"] = to
    msg["Subject"] = "A scheduled task is due in your household"
    msg.set_content(
        "Something on your household's schedule is due. Open Nook to see it; this email "
        "cannot say more because the server cannot read your household's content.\n"
    )
    port = int(os.environ.get("SMTP_PORT", "465"))
    use_ssl = os.environ.get("SMTP_USE_SSL", "true").strip().lower() in {"1", "true", "yes"}
    username = os.environ.get("SMTP_USERNAME", "")
    # Mirror app/email/_send: login only when creds exist; timeout so the cron cannot hang.
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=10) as s:
            if username:
                s.login(username, os.environ.get("SMTP_PASSWORD", ""))
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=10) as s:
            s.starttls(context=ssl.create_default_context())
            if username:
                s.login(username, os.environ.get("SMTP_PASSWORD", ""))
            s.send_message(msg)


def main(argv=None) -> int:
    db_path = os.environ.get("DATABASE_PATH", "")
    if not db_path:
        print("DATABASE_PATH must be set", file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    fired = 0
    nudged = 0
    try:
        due = conn.execute(
            "SELECT id, household_id, interval_seconds, next_run, remind FROM automations "
            "WHERE enabled = 1 AND deleted_at IS NULL AND next_run <= ?",
            (now_iso,),
        ).fetchall()
        for row in due:
            # Advance by whole intervals until next_run is in the future, so a scheduler
            # outage does not cause a burst of stale reminders. One malformed row must
            # never abort the rest of the batch.
            try:
                next_run = datetime.fromisoformat(row["next_run"].replace("Z", "+00:00"))
                if next_run.tzinfo is None:
                    next_run = next_run.replace(tzinfo=timezone.utc)
                interval = timedelta(seconds=row["interval_seconds"])
                while next_run <= now:
                    next_run += interval
            except (ValueError, TypeError, OverflowError) as exc:
                print(f"skipping automation {row['id']}: bad schedule ({exc})", file=sys.stderr)
                continue
            conn.execute(
                "UPDATE automations SET last_run = ?, next_run = ?, updated_at = ? " "WHERE id = ?",
                (now_iso, next_run.isoformat(), now_iso, row["id"]),
            )
            fired += 1
            if row["remind"]:
                members = conn.execute(
                    "SELECT u.email FROM household_members hm JOIN users u ON u.id = hm.user_id "
                    "WHERE hm.household_id = ? AND hm.status = 'active'",
                    (row["household_id"],),
                ).fetchall()
                for member in members:
                    try:
                        _send_nudge(member["email"])
                        nudged += 1
                    except Exception as exc:  # noqa: BLE001 - cron must not die mid-batch
                        print(f"nudge failed for a member: {exc}", file=sys.stderr)
        conn.commit()
    finally:
        conn.close()
    print(f"automations fired: {fired}; reminders sent: {nudged}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
