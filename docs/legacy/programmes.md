# Programmes from the previous app (kept for a later feature)

The previous app recorded **programmes** (activities run at a centre) with their facilitators. OPELSS v2
has no programmes feature yet, so they were not imported. Everything needed to bring them back is kept:

* the data: `instance/legacy/programmes.json` (git-ignored, written by `scripts/import_legacy.py`) and
  the full backup in `instance/legacy/opelss-db-*.dump` / `.sql`;
* the structure: below.

## Old table structure

`programmes`

| Column | Type | Notes |
| --- | --- | --- |
| id | integer, PK | |
| title | varchar(200), required | |
| objective | text, required | |
| target_audience | varchar(200), required | |
| attendance_count | integer, required, default 0 | number of people who attended |
| activities_done | text, required | |
| date | date, required | |
| start_time / end_time | time, required | |
| lab_id | integer -> labs.id, required | the centre where it ran |
| created_by | integer -> users.id, required | |
| created_at | timestamp | SAST, naive |

`programme_facilitators` (many-to-many)

| Column | Type |
| --- | --- |
| programme_id | integer -> programmes.id, PK |
| user_id | integer -> users.id, PK |

## Bringing them back

`programmes.json` contains:

* `programmes` and `programme_facilitators`: the rows as they were;
* `labs`: old lab id -> new site name and `site_id`;
* `users`: old user id -> new user name and `user_id` (accounts that were not carried over are missing);
* `reassign_records`: old user ids whose records were moved to another old user id.

A future programmes model would map `lab_id` -> `site_id`, `created_by` and facilitators -> `user_id`
through these tables (apply `reassign_records` first), and keep `date`, times, `attendance_count` and
the text fields unchanged.
