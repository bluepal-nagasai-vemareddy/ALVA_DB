"""
fix_future_statuses.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ONE-TIME FIX SCRIPT

Problem:  Future-dated appointments were incorrectly saved with
          state = COMPLETED or NO_SHOW.

Fix:      Any appointment whose date_time is in the future AND
          whose state is COMPLETED or NO_SHOW is reset to CONFIRMED.

Usage:
    python fix_future_statuses.py              # dry-run (shows what will change)
    python fix_future_statuses.py --apply      # actually writes to DB
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

import sys
import os
from datetime import datetime
from dotenv import load_dotenv
import mysql.connector

load_dotenv()

# ── DB connection (same as your db.py) ──────────────────────
def get_connection():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST"),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD"),
        database=os.getenv("MYSQL_DB"),
    )


# ── Main fix ─────────────────────────────────────────────────
def fix_future_statuses(apply: bool = False):
    now = datetime.now()
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Find all future appointments that are wrongly COMPLETED or NO_SHOW
    cursor.execute("""
        SELECT id, name, email, service, date_time, state
        FROM appointments
        WHERE date_time > %s
          AND state IN ('COMPLETED', 'NO_SHOW')
        ORDER BY date_time ASC
    """, (now,))

    rows = cursor.fetchall()

    if not rows:
        print("✅  No bad records found — nothing to fix.")
        cursor.close()
        conn.close()
        return

    print(f"\n{'DRY RUN — no changes written' if not apply else '⚡ APPLYING FIXES TO DATABASE'}")
    print("─" * 72)
    print(f"{'ID':<6} {'Name':<20} {'Date & Time':<22} {'Old State':<12} → New State")
    print("─" * 72)

    ids_to_fix = []
    for r in rows:
        dt_str = str(r["date_time"])
        print(f"#{r['id']:<5} {str(r['name']):<20} {dt_str:<22} {r['state']:<12} → CONFIRMED")
        ids_to_fix.append(r["id"])

    print("─" * 72)
    print(f"Total: {len(ids_to_fix)} appointment(s) will be reset to CONFIRMED")

    if not apply:
        print("\n⚠️  DRY RUN — no changes made.")
        print("    Run with  --apply  to write to the database:\n")
        print("        python fix_future_statuses.py --apply\n")
        cursor.close()
        conn.close()
        return

    # Apply the fix
    fmt = ",".join(["%s"] * len(ids_to_fix))
    cursor.execute(f"""
        UPDATE appointments
        SET state = 'CONFIRMED'
        WHERE id IN ({fmt})
    """, tuple(ids_to_fix))

    conn.commit()
    print(f"\n✅  Done — {cursor.rowcount} record(s) updated to CONFIRMED.")

    cursor.close()
    conn.close()


if __name__ == "__main__":
    apply_flag = "--apply" in sys.argv
    fix_future_statuses(apply=apply_flag)