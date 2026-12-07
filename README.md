# OPELSS

Flask app for the UNISA College of Education ODeL Acceleration Unit: support hubs, e-learning labs and HQ.

- **Students** (no login): track escalated enquiries, sign the visitor register at a hub, see micro-teaching slots, and book / change / cancel a booking (confirmed with an e-mailed one-time PIN).
- **Staff** (login): assets & facility faults, asset loan requests, visitors, micro-teaching slots and attendance marking, enquiries, events & campaigns with approvals, tasks, clock in / out and timesheets, exports to Excel / CSV, and role / user permissions.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # then fill in SECRET_KEY and DATABASE_URI
$env:FLASK_APP = "run.py"
flask db upgrade
flask init-system        # creates permissions, default roles, the HQ site and the default admin account
python run.py
```

`flask init-system` asks for the admin e-mail and password. Run it again any time to reset the admin password. Add `--reset-role-permissions` to put the default permissions back on the six built-in roles.

After upgrading the code, run `flask db upgrade` and `flask sync-permissions` (adds any new permission codes).

## First steps as admin

1. **Sites & hubs**: add every support hub, lab, teacher centre and regional office. Set its GPS point (stand inside the building and press *Use my current location*) and the login radius (default 200 m).
2. **Roles & permissions**: review the six default roles. Every action in the app is a permission. Give permissions to a role, or to one account on its *Staff accounts* page.
   - `scope.all_sites`: see every site's data (HQ). Without it, a user only sees their own site.
   - `permissions.grant`: hand out permissions the user holds themself. `permissions.delegate`: also hand out the right to grant.
3. **Staff accounts**: create accounts. A temporary password is shown once; the person must change it when they first log in.

## Rules built in

| Area | Rule |
| --- | --- |
| Login | Roles with *login location check* (Intern: Support Hub / Lab / Centre) can only log in, clock in and clock out within their site's radius. Refused attempts are written to the audit log. |
| Attendance | Clocking out before 15:45 needs a reason. Interns download their monthly timesheet (this or any earlier month) as Excel / CSV. |
| Assets | Records who created, last updated and verified each asset, with dates, photo, tag and serial number, plus a full history. Only roles with `assets.delete` (HQ by default) can delete. |
| Asset requests | Only *available*, working assets can be requested. Approval puts the asset *on loan*. Equipment booked for an event is *booked* and can't be requested until it is returned. |
| Micro-teaching | One booking per student number. After being marked absent, a student can choose a new date / venue 3 times; HQ (`bookings.override`) can grant extra chances. Every change is in the booking history. Lab interns only see bookings at their own site. |
| Enquiries | Hub staff can edit or delete an enquiry only while it is *open*. Once HQ assigns it, it is locked. Each status change is time-stamped and kept in the timeline the student sees. |
| Events | Plans go draft → awaiting approval → approved / declined (with a comment) → in progress → completed. |

## E-mail

No mail provider is set up yet: the student OTP e-mails are printed in the server console (`MAIL_BACKEND=console`). To send real e-mail, implement `send_email` in `app/services/mailer.py`.

## Notes

- Uploaded files are stored in `instance/uploads/` (not committed) and are only served to logged-in staff.
- The location check relies on the browser's GPS reading, which a determined user can fake. It also only works over HTTPS (or on localhost).
