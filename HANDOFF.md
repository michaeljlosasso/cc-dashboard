# Contact Center Dashboard: Full Handoff

**Last updated:** Dec 16, 2026, at the end of a very long build chat.
**Owner:** Michael "Manny" LoSasso, LL Media (michael@llmedia.info).

Read this whole file before touching anything. It covers how to get set up, how the dashboard works, every pay rule, what is admin-only, the QA scoring job, and what is still open.

---

## 0. How Manny works (read first)

- **Short, bulleted answers.** No long paragraphs. He'll say "didn't read, brother" if you write an essay.
- He vents to you like you're one of the guys in the office. You don't need to be formal, and you don't need to scold him. But be straight with him on facts, even when the facts aren't what he wants (example: the Keller address error really was our setter's fault).
- He calls Jonathan Pineda "JJ" or "John." He calls you "my man" or "brother."
- He decides pay. You report facts. You never suggest giving a buyer an appointment for free (see the `ll-media-sales-doctrine` skill).
- Every change you make: **deploy, verify with both logins, commit, push, and add a line to TODO.md** in the same turn.
- When you draft something he'll send (Slack, email), load the `my-writing-style` skill and hand it over in one plain-text code block.
  - Slack messages are short and casual: no greeting line, no sign-off.
  - He flagged "quick one" as British. Use US phrasing.

---

## 1. What this is

- **Live:** https://cc-dashboard.michael-5fa.workers.dev
- **Repo:** `michaeljlosasso/cc-dashboard` (main branch)
- **What it does:** the LL.Media Contact Center dashboard. Setter payroll (sets, sits, commission, spiffs), VICIdial hours with break, dispo and dead time, every appointment with QA scores, demos and sales, goals, and an owner-only Payouts tab.
- **Who uses it:**
  - **Agents (setters):**
    - Jonathan Pineda (VICIdial user 2002)
    - Felix Delgado (2004)
    - Bernardo Ortuno (2007)
    - Oscar Chavez (2008)
    - Other users in `vicidial_users` (2006 Horacio, 2009 Andres, 2010 David Linda) are not active setters.
    - 2001 is Manny; he's excluded from payroll.
  - **Admins:** Manny, and his contact center admin (uses the admin login).

### Logins

- Two passcodes on one login screen, stored as Worker secrets:
  - `DASH_PASSCODE` gives the agent view.
  - `ADMIN_PASSCODE` gives the admin view.
- **Get the passcodes from Manny.** Never write them in chat, files or commits.
- The cookie is an HttpOnly SHA-256 token derived from the passcode, so **the server decides admin vs agent, never the browser.**
- **View as agent** (added Dec 14):
  - An eye icon sits next to the ADMIN tag, bottom left.
  - It sets an HttpOnly `cc_view=agent` cookie for 2 hours. The Worker then treats the request as a plain agent session everywhere.
  - A purple "Agent view" pill appears at the top right, with "Back to admin."
  - It can only lower access: agent logins get 403 on `/api/view-as`.

---

## 2. Getting set up in a fresh session

The cloud environment gets **reset** every few days: the repo, the tokens and the installed packages disappear. Expect it, and rebuild like this.

### 2a. Tokens

- Manny's credentials live on his Mac in `~/Desktop/Claude/Tokens/`. Stage what you need with `mcp__remote-devices__device_stage_files`:
  - `BQ_JSON_1.json`: GCP service account `manus-bq-readonly@ll-media-project`. Despite the name, it can **write** to BigQuery and run Cloud Run, Cloud Build and Secret Manager.
  - `cloudflare_token.txt`: Cloudflare API token.
  - `github_claude_token.rtf`: GitHub fine-grained PAT.
- Staged files land in `/mnt/user-data/uploads/Tokens/`.
- **Never print a token.** Never commit one.

### 2b. Clone and push (the GitHub proxy needs a header)

```bash
TOKEN=$(sed -n 's/.*\(github_pat_[A-Za-z0-9_]*\).*/\1/p' /mnt/user-data/uploads/Tokens/github_claude_token.rtf)
B=$(printf 'x-access-token:%s' "$TOKEN" | base64 -w0)
git -c http.extraHeader="Authorization: Basic ${B}" clone https://x@github.com/michaeljlosasso/cc-dashboard.git
# always fetch before you work, push, or deploy (other chats push here too):
git -c http.extraHeader="Authorization: Basic ${B}" fetch https://x@github.com/michaeljlosasso/cc-dashboard.git main:refs/remotes/origin/main --force
git -c http.extraHeader="Authorization: Basic ${B}" push https://x@github.com/michaeljlosasso/cc-dashboard.git HEAD:main
```

- The `x@` username is required.
- It must be `Basic base64(x-access-token:TOKEN)`. Bearer doesn't work, and credentials in the URL don't work.
- Commit as `git -c user.name=Claude -c user.email=noreply@anthropic.com commit ...`. Use the attribution trailer the session's system reminder gives you.
- The `github-push` skill covers all of this too.

### 2c. Deploy the Worker

```bash
export CLOUDFLARE_API_TOKEN=$(tr -d '\n ' < /mnt/user-data/uploads/Tokens/cloudflare_token.txt)
export CLOUDFLARE_ACCOUNT_ID=5fae18315616c9ecfd8f06baa13d3e10
npx -y wrangler deploy
```

- **Always `git fetch` first.** A deploy ships whatever is in your working copy. Once, a deploy from a stale copy wiped another chat's fix.
- Cloudflare takes up to about 30 seconds to roll out. For a minute after a deploy, some requests can still hit the old version.

### 2d. BigQuery from Python

```bash
pip install -q google-cloud-bigquery --break-system-packages
```

```python
from google.cloud import bigquery
c = bigquery.Client.from_service_account_json('/mnt/user-data/uploads/Tokens/BQ_JSON_1.json', project='ll-media-project')
```

- The read-only BigQuery connector (`mcp__Google_Cloud_BigQuery__execute_sql_readonly`, projectId `ll-media-project`) also works with no setup.
- **`AT` is a reserved word.** Never alias a column `at` (use `cat`, `bat`, `at_et`).
- Correlated subqueries against other tables fail. Use joins.

### 2e. gcloud (for the QA job)

```bash
export CLOUDSDK_CONFIG=<scratchpad>/gcloud
gcloud auth activate-service-account --key-file=/mnt/user-data/uploads/Tokens/BQ_JSON_1.json
env -u CLOUDSDK_AUTH_ACCESS_TOKEN gcloud --project ll-media-project run jobs describe vicidial-appointment-qa --region us-central1
```

### 2f. Verify like a user (Playwright is preinstalled)

```js
const { chromium } = require('playwright');
const B = 'https://cc-dashboard.michael-5fa.workers.dev';
const p = await (await (await chromium.launch()).newContext()).newPage();
await p.goto(B + '/login');
await p.evaluate(async (pc) => { await fetch('/api/login', { method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({ passcode: pc }) }); }, PASSCODE);
const d = await p.evaluate(async () => (await fetch('/api/data?refresh=1')).json());   // ?refresh=1 skips the 2-min edge cache
```

- **Check every visible change with both logins.** Agents must never get admin-only data or text.
- For admin-only widget controls, also set `sessionStorage.cc_admin_pc = "session"` before opening a widget page directly.

---

## 3. Repo map

| Path | What |
|---|---|
| `src/index.js` | The Worker. Login/session, every SQL query, `buildPayload()`, all `/api/*` endpoints, the edge cache, and the owner Payouts math |
| `public/index.html` | The shell: sidebar (`NAV_SECTIONS`), top bar, iframe routing, URL-hash tab memory, footer (gear, ADMIN tag, view-as eye, sign out) |
| `public/login.html` | Login page |
| `public/widgets/payroll/` | **Commission** tab |
| `public/widgets/hours/` | **Hours** tab |
| `public/widgets/spiffs/` | **Spiffs** tab |
| `public/widgets/goals/` | **Goals** tab |
| `public/widgets/appointments/` | **Appointments** tab (the biggest widget) |
| `public/widgets/payouts/` | **Payouts** (owner only) |
| `public/widgets/shared/spiff-rules.js` | Shared pay rules: `payableRows`, `spiffRows`, `evaluate`, `windowFor`, `stackFor`. The Worker imports this same file. Cache-busted with `?v=20261201` in payroll and spiffs |
| `qa-job/` | Snapshot of the Cloud Run QA scorer source: `main.py`, `qa_scorer.py`, `address_check.py`, rubrics, `Dockerfile`. Also `transcription/` |
| `TODO.md` | The change log. Newest at the bottom. Add a line for every change |
| `README.md` | Old architecture notes (partly outdated; this file wins) |

---

## 4. How the data flows

- `GET /api/data` → `buildPayload(env, admin)`. It runs about 20 BigQuery queries in parallel and returns one JSON payload.
- **Edge cache:**
  - The cache lasts **2 minutes** (`CACHE_SECONDS = 120`). Admin and agent payloads are cached **separately** (`/api/data?role=admin` vs `/api/data`).
  - Every admin POST calls `bustDataCache()`.
  - **The cache is per Cloudflare location.** After you write straight to BigQuery (not through an endpoint), another location can serve stale data for up to 2 minutes. Use `?refresh=1` or wait. Re-saving through the endpoint busts the cache where you are.
- **Appointment rows:** `[booked_date, agent_user, campaign, first, last, city, state, sold, phone, email, appt_at, lead_id, booked_at]`. A transfer is `/transfer/i` on the campaign.
- **Appointments** are affiliate-212 leads in `leads.leads_get_all`.
  - **Setter attribution:** `leads.appt_setter_map` first (the Make feed plus a CSV backfill), then a VICIdial phone match (APPTBK preferred, nearest in time).
  - Leadspedia `createdOn` is Eastern wall-clock time.
- **Junk filter** (`JUNK_LEAD_SQL`):
  - test phones and test names
  - leads listed in `leads.cc_appt_exclude`
  - and (since Dec 11) **any lead with first name `elocal`** (see section 9)

### Payload keys

| Key | Who gets it | What |
|---|---|---|
| `appts`, `agents`, `meta`, `config` | everyone | |
| `hours` `[user, d, paid_hrs, calls, adjusted, logged_hrs, note, brk_cut, dispo_cut]` | everyone | `paid_hrs` is already capped. **The cuts are 0 for agents** |
| `breaks` `[user, d, code, hrs, max_min, n]` | everyone | codes LUNCH / BRK / ADMIN / OTHER |
| `dispo` `[user, d, dispo_h, dead_h, calls, long_dispo, dispo_2m, short_call_long_dispo, dead_1m]` | everyone | |
| `spiffs`, `spiff_windows` | everyone | |
| `appt_qa`, `qa_edit` | everyone | credit/home scores + quotes |
| `appt_addr` | everyone | address check |
| `sold` | everyone | lead IDs with a sale (Sale column) |
| `no_pay`, `no_spiff`, `out_territory`, `complaints`, `comments` | everyone | ID lists so agent pay math matches |
| `break_cap`, `spiff_types`, `qa_edit_note`, `no_pay_reason`, `no_pay_note`, `out_territory_note`, `appt_sms`, `appt_demo` | **admin only** | |

---

## 5. The tabs

### Commission (`payroll`)

- Sets, sits, commission and spiffs by Friday payday.
- Uses `SpiffRules.payableRows` (minus no-pay and out-of-territory), then `spiffRows` (minus no-spiff) for spiff math.

### Hours

- **Daily login hours per agent** (paid hours: caps and manual adjustments already applied).
- **Click a name** (or Expand all) for one row per code per day: Lunch, Break, Admin, Other, Dispo, Dead. Hovering a line tints it.
  - Red at: lunch over 60m (5m grace), break over 50m, dispo over 45m, dead over 15m (5m grace).
- **Admin only:**
  - capped days show red and underlined, with a tooltip explaining the cut
  - "−X.Xh not paid" under the total
  - a **Not paid** line in the drill-down
  - the note "breaks past 50m and dispo past 45m a day aren't paid"
  - Agents see the same paid hours with **no** wording about unpaid time. Manny was explicit about this.
- **Breaks card:** paused time by code, and break %.
- **Dispo & Dead card:** calls, dispo hrs, avg dispo per call, **dispo per day** (minutes per day worked), dispos 2m+ (hover shows the 30s+ count and how many came after calls under 60s), dead hrs, dead 1m+, and dispo+dead %.
- **+ Adjust Hours** (admin): `leads.cc_hours_adjust`, one row per user per day.
  - `set` = pay exactly this. It overrides the caps.
  - `add` = add on top.

### Spiffs

- Spiff windows by week, with the payout per window. Admin can turn a window on or off.
- Saved spiff types live in `leads.cc_spiff_types` (e.g. `same-next-5`).

### Goals

- Weekly and monthly appointment targets.

### Appointments

- **Columns in order:**
  1. Booked
  2. Setter
  3. Lead (with Dupe / Manual / No pay / No spiff / Review tags)
  4. Same / Next
  5. Credit
  6. Homeowner
  7. **Correct Address**
  8. **Correct Phone**, **Pre Close**, **Call Close**: admin only; placeholders since Dec 15, all dashes
  9. Territory
  10. Complaint
  11. Demo (admin)
  12. Sale (everyone; the row turns green)
  13. Channel (admin; SMS vs Call)
  14. Phone, Email, Campaign, Location
- **Filters:** column-header funnel filters (Credit, Homeowner, Address, Territory, Same/Next, Sale, Lead: dupes + comments), plus week, agent, contractor, complaint, red flags and channel dropdowns.
- **Drawer** (click a row):
  - booking details and Call QA lines with quotes
  - flags (territory, complaint, **Pay**: no pay / no spiff editor)
  - comments
  - **admins** get a wide two-column drawer with the call transcript or text thread, quote jump, and next/previous
- **Admin edits in the drawer:**
  - QA override (`leads.cc_qa_override`)
  - territory (`leads.cc_territory_override`)
  - complaint (`leads.cc_complaint_flag`)
  - **No pay / No spiff** (`leads.cc_pay_exclude`, scope `all` | `spiff`)
- Export CSV.

### Payouts (owner only)

- What everyone makes. The Worker computes it with the same shared spiff rules. Never visible to agents.

### Tools (links, not built here)

- Zips, Crazy Callers, Call Finder, and Lookup (Reverse Lookup / DataZapp).
- Lookup uses the widget-pass handshake in `public/index.html`.
- **Each DataZapp lookup costs money.** Only run one when Manny asks.

---

## 6. Pay rules

Shared code is in `spiff-rules.js` plus `SQL_HOURS` in the Worker.

- **Sets:** $5 per appointment booked in the previous Mon–Sun week, paid Friday. eLocal transfers **do** pay the set.
- **Sits:** $5 × round(60% of appointments from two weeks ago).
- **Hourly:** $5/hr on VICIdial login time, paid **Monday** for the previous week.
  - Login time = talk + wait + pause + dispo + dead, capped at the day's first-to-last span.
  - Days are `DATE(event_time)` (UTC).
- **Commission:** first Friday on or after the 5th, on the prior month's appointments.
- **Spiffs** run only when a window is turned on for that bookings week. **Manny decides week to week.** Kinds:
  - `same_next`: $5 per appointment set for the same day or next day.
  - `qa_bonus`: points × rate. $2 per Yes, $1 per Unclear, on credit and homeowner.
  - `team_goal`.
  - **Spiffs never stack.** One volume spiff per week, plus at most the QA stacker.
  - **eLocal transfers never earn a spiff.**
- **Out of territory:** a booking flagged out of territory **pays nothing** (no set, no spiff, no QA, no team goal), for bookings from **Oct 19, 2026** on.
- **No pay** (drawer flag, scope `all`): the booking pays nothing, any week.
- **No spiff** (scope `spiff`): set pay still pays; no spiff of any kind.
- **Break cap:** BRK pause time past **50 min a day** comes off paid hours.
- **Dispo cap:** dispo time past **45 min a day** comes off paid hours.
  - Both caps start with the **week of Dec 7, 2026** (`BREAK_CAP_FROM`).
  - Earlier weeks are already paid. **Never recalculate a paid week.**
- **Not capped (yet):** lunch, Admin pause, dead time.
- **Payroll history is not frozen.** There are no snapshots, so any rule change applies to every week inside its date range. Always gate new rules with a start date.

---

## 7. What agents must never see

- Revenue: LL Media's prices, payouts and buyer pricing. Ask Manny before showing sale dollar amounts.
- The **Demo** column and the **Channel** column. The SMS vs call split stays hidden from the team.
- No-pay / no-spiff tags, reasons and notes (agents only get the ID lists for the math).
- Any text saying time "wasn't paid" (the cap cuts, the Not paid line, the cap note).
- Transcripts (admin only; they reveal text bookings).
- The new Correct Phone / Pre Close / Call Close columns.
- Payouts.

**Withhold it in the Worker, not just in the page.** Hiding something in HTML is not security.

---

## 8. The QA scoring job (Cloud Run)

- **Job:** `vicidial-appointment-qa` (us-central1).
  - Cloud Scheduler `vicidial-appointment-qa-trigger` runs it at :07/:22/:37/:52 past every hour.
  - Healthy as of Dec 16: runs succeeding, 14 bookings scored in the last 24h.
- **Image:** `us-central1-docker.pkg.dev/ll-media-project/gcf-artifacts/vicidial-appointment-qa:v4-3-addr3-20261201221922`
- **Env:**
  - `QA_PROVIDER=openai`, `QA_MODEL=gpt-5.5` (someone changed it from gpt-5 after Dec 1)
  - `LOOKBACK_DAYS=15`, `BATCH_SIZE=20`, `RUN_DEADLINE_SEC=780`
  - `ADDRESS_ENABLED=1`, `ADDRESS_FROM=2026-11-23`
  - `OPENAI_API_KEY` comes from the secret `openai-api-key`
- **Writes:**
  - `vicidial.appointment_qa`, read through the view `leads.vw_appointments_qa`
  - `leads.appointment_address_qa` (latest row per `lead_id` wins)
- **Credit and homeowner rubric v4.3** (`qa_rubric.md`, `qa_scorer.py`):
  - **Pass / Fail / Unclear / Not Asked** for each question.
  - Any mention of a credit score that isn't a clear yes is **Unclear**. **Not Asked** only when credit never came up.
  - A stated number below the bar is a **Fail**.
  - "Stating the credit number and asking any question counts as asked."
  - The quote check strips speaker labels and filler words, then needs a 0.6 match.
    - An unverified **Pass** drops to Unclear.
    - An unverified **Fail** stays Fail.
  - `max_completion_tokens=8000`.
- **Address check `addr-v3`** (`address_check.py`):
  - Compares the address entered in Leadspedia with the one confirmed on the call or by text.
  - Values: Match / Mismatch / Unclear (sound-alike streets, a digit off) / Not Confirmed / N/A.
  - Leads with no Leadspedia match get N/A `no_booking_found`.
  - **eLocal transfers are skipped** (N/A `transfer`, no model call).
- **To change the job:**
  1. Copy `qa-job/*.py` + rubrics into a build folder with the `Dockerfile`.
  2. Build: `gcloud builds submit <dir> --tag .../vicidial-appointment-qa:<new-tag>`.
  3. Point the job at it: `gcloud run jobs update vicidial-appointment-qa --region us-central1 --image <new-image>`.
  4. Keep the env vars. Bump the rubric or address version and note it in `qa-job/README.md`.
- **Transcription** (separate jobs, owned elsewhere):
  - `vicidial-call-transcription` runs every 15 min. Its live code is the Secret Manager secret `vicidial-transcription-script`, not the image.
  - GHL call transcription runs hourly 7am–9pm (`ghl-call-transcription-trigger`).
  - `sync-call-transcriptions-15min`.
- **Never write to `vicidial.*`, `calls.*`, `ghl.*` or `sms.*` without Manny's explicit OK.**
  - The QA job is the exception: it owns `vicidial.appointment_qa`.
  - Our own tables live in `leads.*`.

---

## 9. eLocal

- Manny uses eLocal as "found money." Calls that don't fit a contractor get transferred to eLocal, which pays on calls over about 2 minutes. Examples: a cheap house, a garage roof, only one homeowner available, a zip mismatch.
- **Transfers** = campaigns with "Transfer" in the name (`eLocal Bath/Roofing/Window Transfers`). They **pay the $5 set** but no spiff, and there's no credit, homeowner or address scoring on them (setters enter a dummy address).
- **Revenue placeholders:** since Dec 9, Manny's admin posts each paid eLocal call into Leadspedia as a lead whose **first name is `elocal`** ("elocal Bath Calls," "elocal Roofing Call") with the payout as revenue (state AK, zip 99999). That keeps Leadspedia in sync with eLocal revenue.
  - **The dashboard ignores any lead with first name `elocal`.** They were being counted as setter bookings; Jon caught it Dec 11.
  - **The one rule for the admin: keep the first name exactly `elocal`.**
  - Side effect: eLocal revenue can't be broken out per setter. Manny is fine with that.
  - Idea for later: the eLocal tab on the main P&L dashboard already pulls every call and payout, so it could post the revenue automatically.

---

## 10. Recurring how-tos

- **Turn on a spiff for a week:**
  - Admin `POST /api/spiff-window` with `{admin:"session", kind:"same_next", start_date:"YYYY-MM-DD" (Monday), end_date (Sunday), rate:5, type_id:"same-next-5", note:"Same-day or next-day appointments"}`.
  - Or use the Spiffs tab form. Watch the dates: the form often defaults to *next* week.
- **No pay / no spiff on a booking:**
  - Admin `POST /api/no-pay` with `{admin:"session", lead_id, no_pay:true, reason, note, scope:"all"|"spiff"}`.
  - Reasons: `Bad credit, booked anyway`, `Not the homeowner`, `Owner won't be there`, `Buyer complaint`, `Duplicate`, `Other`.
  - Or use the drawer.
  - Use the API, not a straight BigQuery write: the API busts the cache.
- **A setter posted the same person twice:** mark the copy with less data as no pay, reason `Duplicate`. Keep the one with the QA scores.
  - Done so far: John Shunn (Jon, Dec 7), Casinaldo Rafael (Oscar, Dec 10).
  - Still open: Gloria Gomez (Jon, Nov 7) is an older double that's already paid. Manny hasn't said whether to flag it.
- **"What happened on this call?"** Use the `call-recon` skill: full timeline of VICIdial calls, GHL calls and texts, plus the QA score, from a phone number or name.
- **Wrong address or phone complaints from a buyer:**
  1. Run call-recon on the number.
  2. Compare the posted Leadspedia record (`leads.leads_get_all`, `leads.leads_get_sold`) with what was said on the call.
  3. Check the person's original source lead (another affiliate, same phone or email) for the real address.
  4. Only run DataZapp if Manny asks; it's the dashboard's Lookup tab, one paid lookup.
- **Setter feedback:** pull the setter's week from `/api/data` (`appts` + `appt_qa` + `appt_addr`). Lead with wins and quotes, then one fix, in Slack voice.

---

## 11. Open items (decisions waiting on Manny)

1. **No spiff is on for this week (Dec 14–20).** The last same/next window covered Dec 7–13. Ask whether he wants it.
2. **New scoring columns:** Correct Phone, Pre Close and Call Close are placeholders. Needs:
   - **Correct Phone:** the proposal is "the number posted matches the number we actually reached them on." That would have caught George Meredith's swapped digits (502-**349** vs **439**-9479).
   - **Pre Close** and **Call Close:** what the setter has to say or do for a Yes. Manny mentioned call-close scripts in a script database; not ready yet.
   - Then add them to the QA job, the payload (`appt_new[lead_id][phone_ok|pre_close|call_close]`; the widget already reads it), sorting, filters and export.
   - **This is meant to become the new appointment scoring**, possibly a quality-based spiff to replace same/next (Manny thinks same/next is "fudgeable").
3. **Lunch and Admin caps:**
   - **Lunch:** Manny is fine up to about 70m.
   - **Admin:** watch for it jumping now that breaks are capped. Jon runs about 1.5–2 hrs a day of Admin, which may be real work.
4. **Jon's lunch question:** David (former partner) told Jon that on 11–13 hour days he gets an hour lunch instead of 30m. Jon wants Manny to confirm.
5. **Auto-skip same-day double posts** (same setter + same phone + same buyer within a day, so only the first pays)? Offered, not decided. There were 3 cases in a month.
6. **Dialer dispo max:** suggested a VICIdial campaign setting that auto-closes dispo after 30–60 seconds, instead of only docking pay. Not done.
7. **Agents' notice of the caps:** Manny applied them starting the week of Dec 7. Make sure he told the team in writing.
8. **Credit-No bookings paying $0 automatically:** Manny said "leave them for now." He flags them by hand instead.
9. **Clear Day data to raise with Spencer:**
   - notes say "Closed Won" but no sale marked: Winnie Lecky, Carrie Carter
   - 4 sales with no price
   - 5 of our bookings missing from their report
10. **Older open TODO items** (see TODO.md): payroll snapshots / Mark as Paid, setter attribution v2, auto same/next spiffs, a spiffs/contests widget.

---

## 12. Related skills and docs

- **Skills:**
  - `call-recon`: calls and texts for a customer.
  - `new-dashboard-shell`: building other shells. Note: it now clones the Media Buying shell, not this one.
  - `github-push`
  - `ll-media-sub-widget`
  - `ll-media-sales-doctrine`: buyer emails and credits.
  - `my-writing-style`
  - `datazapp-lookup`
  - `leadspedia-advertiser-leads`
  - `appt-buyer-qa-review`
- **Docs (in Manny's Tokens folder unless noted):**
  - `APPOINTMENT_TRANSCRIPTS_AND_QA_HANDOFF.md`: where transcripts and QA live.
  - `APPOINTMENTS_WIDGET_DESIGN.md`: fonts, colors, components.
  - `SETTER_SLACK_COACHING_HANDOFF.md`: the approved plan for win alerts, Wednesday coaching DMs and a Friday wrap, to be built in its own chat. Manny has it as a download in the old chat; it is **not** in the Tokens folder.
  - `CALL_TRANSCRIPTS_BIGQUERY_REFERENCE.md`
  - `LL_MEDIA_BIGQUERY_OVERVIEW.md`
- **Ops shell:** Manny's separate operations dashboard. An "Archive" nest prompt was given to that chat.
- **Media Buying shell:** built by another chat using `new-dashboard-shell`.

---

## 13. Gotchas that bit us

- **Edge cache is per location**, and Cloudflare rollout takes a moment. If a check right after a deploy looks wrong, wait 30–60 seconds and re-check with `?refresh=1` before "fixing" anything.
- **Don't trust widget HTML from a cached response** when verifying a deploy; load it with `?v=<timestamp>`.
- **`wrangler deploy` ships your working copy.** Fetch first, or you'll overwrite another chat's change.
- **Setter attribution uses the time zone correctly only from Oct 5, 2026.** Earlier weeks are paid as originally attributed. Don't "fix" history.
- **Demo/sale matching** (`SQL_APPT_DEMOS`):
  - Matches by phone, then email, then the same first name + last name within one letter (14 days).
  - Only these buyers have disposition feeds: GES, Clear Day, Venture Solar, American Standard, HomeFix, Elevated, Windows & Doors Store, Foundry.
  - Pella and Long Home can't be matched.
  - No demo data ≠ no demo.
- **Transcripts mis-hear** numbers, names and streets ("1650" is usually 650). Check against the lead record before telling a buyer anything.
- **The agent view of Hours must never show "not paid."** If you touch Hours, re-check it with the agent login and in view-as.
- **The environment resets.** Keep anything Manny needs in the repo or his Tokens folder, never only in the scratchpad.

---

## 14. Recent history (newest first)

| Date | Change |
|---|---|
| Dec 15 | Correct Phone / Pre Close / Call Close columns (admin, placeholders); Address renamed Correct Address |
| Dec 14 | View as agent |
| Dec 11 | eLocal placeholder leads excluded; dispo cap 45m; break cap 50m (both from Dec 7); unpaid details admin-only; Dorothy Johnson and Casinaldo Rafael dupe no pay |
| Dec 9 | Hours drill-down by code; Dispo & Dead card; dispo per day; John Shunn dupe no pay; same/next spiff turned on for Dec 7–13 |
| Dec 5 | Clear Day reload; Windows & Doors Store + Foundry demo/sale matching; name fallback |
| Dec 1 | No-spiff flag; address check (job + column); eLocal skipped in address check |
| Nov 19–20 | No-pay flag; Sale column; rubric v4.3; agents can't see no-pay tags |
| Nov 17 | Wide admin drawer with transcripts |
| Oct 26 | Out of territory pays $0 (from Oct 19) |

The full detail is in TODO.md.
