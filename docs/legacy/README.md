# Moving data from the previous OPELSS app

The previous app (repository `opelss_temp`, live at opelss.vercel.app until the switch) kept its data in
the Azure PostgreSQL database `opelss-db`. `scripts/import_legacy.py` converts that data into this app's
tables once, at switch-over. The old database is only read, never changed, and stays as a fallback.

## Steps

1. **Back up** the old database (`pg_dump`, custom format and plain `INSERT` statements) into
   `instance/legacy/` (git-ignored).
2. **Create the new database** on the same server and run `flask db upgrade` against it.
3. **Import:**
   `python scripts/import_legacy.py --mapping instance/legacy/mapping.json`
   (add `--dry-run` to convert and roll back). The script refuses to run if the target already has users
   or is the old database. Everything is one transaction.
4. Point the app's `DATABASE_URI` at the new database.

The old connection string is read from `LEGACY_DATABASE_URL` (environment or `instance/azure.env`).
The mapping file is private: it holds the account-specific decisions (regions of each centre, role
overrides, accounts not carried over).

## What is converted

| Old table | New table(s) | Rules |
| --- | --- | --- |
| `provinces`, `labs` | `regions`, `sites` | Regions come from the mapping file (UNISA regions). The lab named in `hq_lab` becomes the HQ site (no region); every other lab becomes a centre in its region. Coordinates and radius are kept; the province becomes the province code. |
| `users` | `users` (+ `profiles.staff_number`) | Role from the old role name, or a per-account override. Password hashes are copied as they are (same scrypt format), so people keep their passwords. E-mails are lower-cased. Accounts listed in `skip_user_ids` are not carried over. |
| `assets` | `assets`, `asset_history`, `fault_reports` | All marked **no visible tag** (the old app had no tag numbers); users add the tag later. Old category + name decide the new category (e.g. chair, table, laptop). Status: Working Fine -> good, Slow -> fair, Urgent Repair -> damaged **plus an open fault report** (high), Missing/Stolen -> missing. The old status and fault text are kept in the notes. |
| `visitors` | `visitors` | Educator / UNISA Student / Learner (-> high-school learner) / Other. The free-text purpose is mapped by keyword (application, micro-teaching, training, ...) and kept in full as the purpose detail. The old app recorded the date only, so the time in is 00:00. SACE and ID numbers are **not** carried over. |
| `enquiries` | `enquiries`, `enquiry_updates` | The old tracking number stays the reference, so students can still track with it (with their student number). Status dates become timeline entries; escalated enquiries get high priority. |
| `attendance_logs` | `attendance_records` | Clock-in / out times, locations and early-leave reasons. Records of skipped accounts are dropped. (`attendance_audits` was empty.) |
| `activity_logs` | `audit_logs` | Kept as `legacy.<entity>.<action>` entries with the original time and who did it. Also used to date assets and to find who logged each enquiry. |
| `programmes`, `programme_facilitators` | — | **Not imported.** Exported to `instance/legacy/programmes.json`. See [programmes.md](programmes.md). |
| `announcements` | — | Dropped (no announcements feature). |
| `alembic_version` | — | Not needed. |

`reassign_records` in the mapping moves records *created by* a skipped account (assets, log entries) to
another account. Uploaded files: the old app stored them on Vercel's temporary disk, so there are none
to move.
