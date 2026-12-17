# cc-dashboard — TODO

## Next up

### ▶ Spiff decision still open (noted Nov 24 2026)
Same/next-day ran Nov 2, 9, 16 and 23 ($165, $210, $265, this week TBD). Manny: the guys love it "because
they can really fudge the quality." He wants something better but doesn't want to hurt Jonathan
(his best worker, 6 days a week). Call-close scripts aren't ready yet.
- **Ruled out:** an attendance / 6-day bonus ("fudgeable — guys clock in and phone it in"; he tried it before).
- **Priced for Nov 16 week:** same/next $265 · QA spiff $129 · same/next paid only when homeowner = Yes and
  credit raised (text bookings: homeowner only) $95 — Jon $145 → $35, because his text bookings rarely get a
  reply to the all-homeowners line (one-line fix: "Will everyone on the title be there?").
- Next step when he's ready: build the quality-gated same/next as a saved spiff, with a week's notice to the team.

### ▶ Week of Nov 23 — Manny is coming back for this: "call close" spiff (noted Nov 17 2026)
Manny's plan, in his words: load the **call closes** into "some sort of script database", then check
whether the guys **match the call close and book the appointment properly, setting expectations
properly**. The spiff should "incentivize behavior that is going to make the appointments better,
book us more appointments."
- **What he'll bring:** the call-close script(s). Nothing to build until he does.
- **Likely build:** store the close script(s) (per buyer/vertical if they differ) in a table; add a third
  QA score to the appointment scorer ("Close followed": Yes / Partly / No, with the quote) next to
  Credit and Homeowner; show it as a pill + drawer line (transcript quote-jump already works); then a
  saved spiff that pays on it (same shape as `qa_bonus`).
- **Why he wants a change:** he feels he's overpaying. Same/next-day ran Nov 2, 9 and 16 at $165 / $210 /
  ~$200 and doesn't move behavior (~60% of bookings are same/next day with or without it). QA spiff was
  ~$125/wk and did move credit asking (Not Asked 19% with it → 30–33% after).
- **Context to remember:**
  - He told Jonathan NOT to ask credit by text (long credit text, people stop replying). Data: 53 people
    asked credit by text in 6 weeks, 8 went silent and never booked; homeowner question loses more (33%).
    So any text-booking scoring should not require the credit question.
  - No evidence asking credit on calls hurts bookings (booked per 60s+ conversation: 16–17% normal;
    12.5% and 11.3% the weeks of Oct 26 / Nov 2; back to 15.8% Nov 9 at the same ask rate).
  - Cheaper option he hasn't used lately: saved `team-goal-80` (pays only if the team hits the number).
  - Still open from Oct 30: the 6 pencil corrections for Oct 19–25 were paid by hand ($10) but never
    entered on the dashboard; GHL-call claims (Ralph Spagnola +$4 Jon; Stott/Witherspoon/Mcgee +$3 Oscar) unverified.


- [ ] **Setter attribution v2 (closes the text-set blind spot)**
  - [x] Create `leads.appt_setter_map` table (done — SA granted project write)
  - [x] Backfill loaded: 683 rows, Jun 1 – Aug 6 (`source='csv_backfill'`, Andres normalized)
  - [x] Worker endpoint `POST /api/appt` live (header `X-Ingest-Key`, writes `source='make'`) — deployed + smoke-tested Aug 22
  - [ ] Manny: add HTTP "Make a request" module to the ONE Make scenario that posts to Slack → POST to `/api/appt`
  - [x] Worker attribution: setter map (leadID, else phone+date) → VICIdial phone-match → unattributed (live)
  - Note: do NOT try to edit the ~100 GHL webhook workflows that post into Leadspedia — Make is the single choke point

- [ ] **Payroll snapshots + Mark as Paid** — freeze what was actually paid so history can't drift
  - `payroll_snapshots` table in BigQuery (one row per agent per payout date)
  - Worker endpoints: save snapshot on "Mark as Paid", read snapshots for past Fridays
  - Payroll widget: past Fridays load from snapshot; current/future stay live-calculated
  - Est: ~10–15 min build

- [ ] **Auto same/next-day spiffs** — blocked on the Make module above
  - Once `appointment_date` flows in from Make, compute same/next-day ($5 each) automatically
  - Retires the manual weekly spiff paste

- [x] **Manual hour adjustments** — `leads.cc_hours_adjust`, layered over VICIdial in `SQL_HOURS`.
      Admin → "+ Adjust Hours" in the Hours widget. Two modes: `set` (pay exactly this, ignore
      logged time) and `add` (on top of logged). One row per user per day, MERGE on write, so
      re-submitting a day is a correction not a double entry. Adjusted cells show purple with a
      hover reason. Seeded: Labor Day Mon Sep 7 2026 — 8 hr flat for 2002/2004/2007/2008, 6 hr
      for 2009 (Andres), `set` mode so Jonathan's 5.52 logged is replaced, not stacked.
      NOTE: we never write to `vicidial.vicidial_agent_log` — the dialer sync would clobber it.

- [x] **Spiffs tab is now an earnings tracker** (Oct 8 2026). Month picker, tiles, per-Friday
      table, month-by-month history; the on/off schedule stays underneath. A month = the Friday
      paydays inside it (Manny's call: matches deposits, nothing split). Spiffs only, not sets/sits.
      Spiff math is COPIED from widgets/payroll — change both together. Nav: Spiffs moved to
      Payroll, Appointments moved to Team. Month-by-month history card and ON/OFF tiles removed (Manny).

- [ ] **Timezone bug in phone-tier attribution, fixed only from Oct 5 2026.** Leadspedia createdOn
      is Eastern; Make's set_at is UTC; the query compared them as the same zone. Fixed via
      created_ts in SQL_APPTS_V2 with a cutoff at the first unpaid week. A global fix would
      move 27 historical bookings (Apr–Sep, incl. Sep 16 + Sep 22 already paid). Revisit only
      together with payroll snapshots. The VICIdial call-tier comparison was NOT changed
      (call_date's zone unverified).

- [x] **Admin login** (Oct 20 2026). Same login screen, two passwords: DASH_PASSCODE = agent view,
      ADMIN_PASSCODE = admin view (Manny's). Role is baked into the cookie; server decides what data
      ships. /api/me, /api/logout (cookie is HttpOnly — the old JS sign-out never actually worked).
      Admin payload cached separately (/api/data?role=admin). Admin session satisfies handleAdmin, and
      the shell sets sessionStorage cc_admin_pc="session" so older tabs' admin controls just appear.
      Old per-tab passcode prompts still accept ADMIN_PASSCODE; retire them tab by tab.
      Owner button removed; Owner section shows automatically for admin.
- [x] **SMS channel (admin only)** on Appointments: column, filter, export. Inferred — no 60s+ dialer
      call to the phone 24h before the lead posted. Agrees with the QA job's text-vs-call scoring
      234/241. Manny feeds Jonathan the SMS; agents must not see this.

- [x] **Per-agent hourly rate** (Oct 20 2026): cc_config `hourly_rate_<user>` overrides the flat
      `hourly_rate` ($5). Jonathan (2002) = $7.50. Applies to every week ($5 was a placeholder).
      Stripped from the agent payload — admin only. Payouts table skips unattributed appts.

- [x] **Convertros Call leads pay no one** (Oct 20 2026, Manny). Pella's own inbound calls posted back
      into Leadspedia; they used to inherit a setter by phone. Forced Unattributed from CONVERTROS_FROM
      (2026-10-12, first unpaid sets week). 4 older ones stay credited (paid weeks): Bernardo Sep 10 +
      Sep 24, Oscar Sep 11, Andres Oct 9. Verified vs Manny's Oct 12–18 export: setters now match 86/86.
- [ ] Open (Manny to decide): unsold/trashed eLocal transfers still pay the $5 set (DelRossi/Felix,
      B. Williams/Bernardo, Oct 16); trashed "Not Match" appt Paul Cail/Jon Oct 13.

- [x] **Admin QA corrections** (Oct 20 2026). Pencil next to each Credit/Homeowner pill (admin only) →
      Yes/No/Unclear/Not Asked + optional note, or undo. Saved to `leads.cc_qa_override` (lead_id+topic,
      MERGE) via /api/qa-override; never touches vicidial.appointment_qa. Edit wins everywhere (pill,
      filters, export); everyone sees the corrected pill, note is admin-only. Hover shows scorer's original.

- [x] **QA rubric v3** (Oct 20 2026, Manny): any yes to the credit question = Pass (hedged too),
      "1650" = 650, tax-credit wording counts; quote check respects ellipses. Job image
      vicidial-appointment-qa:v3-*, reference copy + rollback in qa-job/. 52 Unclear-credit rows
      (last 14 days) backed up to leads.appointment_qa_backup_20261020 and re-scored.

- [x] **Saved spiffs (the A-list)** (Oct 20 2026). `leads.cc_spiff_types` = reusable spiffs; the Spiffs
      tab's "Saved spiff" dropdown fills $, goal and wording, and turning one on copies them onto a
      `cc_spiff_windows` row (new cols threshold, type_id) — editing a saved spiff never changes past weeks.
      Rules live ONLY in public/widgets/shared/spiff-rules.js (same_next, team_goal), loaded by both the
      Commission and Spiffs tabs. Worker: SPIFF_KINDS allow-list, one programmatic spiff per week
      (overlap refused). Verified: all 14 Fridays' payouts unchanged; team_goal reproduces Oct 5–11 ($176).
      New spiff = a row in cc_spiff_types if an existing rule fits; else a new rule + SPIFF_KINDS entry.
      Owner Payouts (/api/admin/payroll) now imports the same spiff-rules.js (globalThis.SpiffRules) —
      fixed Oct 20: it used to count same/next every week (Aug 31, Sep 21, Oct 5, Oct 19 overstated).

- [x] **QA spiff** (Oct 20 2026, on for bookings Oct 19–25, pays Fri Oct 30). Rule `qa_bonus` in
      spiff-rules.js: per non-transfer appointment, per question, Yes = 2 pts, Unclear = 1, else 0;
      $1/pt; follows Manny's pencil edits. Stacks with the volume spiff (STACKING_KINDS; one of each
      per week). Shown on Commission (inside Spiff $), Spiffs tab, owner Payouts (QA $ column).
      Saved spiff `qa-spiff-1`. Scorer rubric v4 so pill = pay. Open: SMS booking flow must ask both
      questions or SMS bookings (mostly Jon's) score Not Asked.

- [x] **Territory column** (Oct 20 2026) on Appointments: Yes by default; admin clicks the pill to flip
      to No (`leads.cc_territory_override`, only "out" rows stored; /api/territory). Everyone sees it,
      filter + export included. Display only — no effect on pay (Manny).

- [x] **Remove a lead by hand**: `leads.cc_appt_exclude` (lead_id, reason) is filtered out in
      JUNK_LEAD_SQL — gone from Appointments and pay; Leadspedia untouched. First use Oct 21: duplicate
      Mark Feder / Pella Albany (removed UD1LHR7N, kept sold 0AWK1IJ7). No UI yet — insert a row.

- [x] **Attribution drift fix** (Oct 21 2026): call tier only counts calls placed before the booking
      (or ≤1 day after), from CALL_WINDOW_FROM = Oct 5 (a 10s dial Oct 21 had moved Andres's Oct 9 lead
      to Bernardo). CONVERTROS_FROM moved Oct 12 → Oct 5 so the Oct 5–11 sits (paid Oct 23) skip them.
      Diffed all 3,149 leads: only V6QP9H8D changed. Fri Oct 23 back to $960 (Bernardo $175).
      Side effect: Fri Oct 16 view now shows Andres $5 under what was paid (no snapshots).

- [x] **Manual appointments** (Oct 21 2026): `leads.cc_appt_manual` (id MANUAL…, booked_at Eastern,
      agent_user, campaign, name, phone…) appended to appts in buildPayload — counts and pays like any
      booking (set, sits, spiffs), tagged "Manual" on Appointments. No UI yet; insert a row.
      First: MANUAL0001 Ryon Hayman / Onsite Energy, Jon, Oct 21 5:13 PM, campaign "LL Media".

- [x] **Appointment comments** (Oct 23 2026): bubble on every row → side panel. Anyone logged in adds
      comments (topic: Credit/Homeowner/Territory/Customer/Other), several per row, never locked —
      /api/comment is the ONLY agent write. Admin: Resolve/Reopen with reply, Delete, and
      "Comments: Open…" filter (spans all weeks) with "Resolve all shown" + one reply. Table
      `leads.cc_appt_comments`. Export has a Comments column. Saves update locally (no reload).

- [x] **Wide drawer (admin)** (Nov 17 2026): admin drawer is two columns (~1120px): details/QA/flags/comments left, transcript + sticky audio player right (always open). Click a QA quote → transcript scrolls to and highlights those lines (`jumpToQuote`, 4-word runs per sentence). Click a timestamp → recording plays from there. ‹ › buttons and ↑/↓ keys step through the table order; open row is outlined. Transcript pane is kept across redraws so audio/scroll survive comment saves. Agents keep the 420px drawer (no transcript).
- [x] **Transcript in the drawer — ADMIN ONLY** (Nov 17 2026): drawer shows the recorded-call transcripts (with audio player) and the GHL text thread for the booking, loaded on demand from `GET /api/transcript?lead=` (vicidial.call_transcripts −7d/+1d, sms.ghl_messages −14d/+3d around the booking). Read-only; nothing is generated. Collapsed by default; agents get 403.
- [x] **QA rubric v4.2** (Oct 30 2026, Manny): any credit-score mention = Unclear ($1); only no mention at all is Not Asked. Oct 19–25 review: $10 from comments (Oscar $8, Jon $2) + $8 not commented (Jon $4, Bernardo $2, Felix $2) = $18.
- [x] **QA rubric v4.1** (Oct 30 2026, Manny): stated credit number + any question after it (even "is that something you are looking to do?") = asked → Pass if they confirm, else Unclear ($1). Live in the QA job; details in qa-job/README.md. Oct 19–25 comment review: second payment $9 (Oscar $7, Jon $2) — pencil corrections on the dashboard not applied yet (awaiting Manny).
- [x] **Same / Next column** (Oct 28 2026): Same Day (green) / Next Day (cyan) / "N days" / — (no appointment time), days from booking date to appointment date (same math as the same_next spiff). Everyone sees it. Header funnel filter (Same or next / Same / Next / 2+ / No time), sortable, in export. Display only.
- [x] **Column-header filters** (Oct 28 2026): Credit, Homeowner, Territory and Lead (Duplicates + admin-only Comments) filter from a funnel in the header; removed from the filter bar. Label click still sorts. Menu is position:fixed on body (`openHf`, `HF` config) so the scrolling table box cannot clip it. Funnel + header turn purple when active. Still in the bar: Week, Agents, Contractors, Complaint, Red Flags, Channel (admin).
- [x] **Out of territory = uncommissionable** (Oct 26 2026): bookings flagged out of territory from **Oct 19** on pay $0 — no set pay, no spiffs, no QA points, no team-goal credit. One rule: `SpiffRules.payableRows` / `OOT_UNPAID_FROM` in shared/spiff-rules.js, used by Commission, Spiffs and the Worker Payouts. Appointments tooltip says "Not commissionable". Verified 16 weeks: only Felix changed (Oct 19 wk $145→$123; Oct 26 wk $5→$0). ⚠ No payroll snapshots yet — flagging a booking after its week is paid would lower that paid week on screen.
- [x] **Demo column — ADMIN ONLY, display only, v1.0** (Oct 25 2026): Demoed / No Demo / Pending / — (no data) from `dispositions.appointment_demos`, matched in the Worker (SQL_APPT_DEMOS → `appt_demo`) by advertiser (from campaign name) + phone, email fallback, nearest entry_date within 45 days. Joinable today: GES, Clear Day, Venture (American Standard mapped but no 2026 overlap). Pella / Long Home have no contact fields → no data. Does NOT feed payroll. In admin export + drawer; sortable.
- [x] **Red Flags filter** (Oct 24 2026): All / Red only / Clean only. Red = credit No, homeowner No, complaint, or out of territory (same rows the table shades with the magenta bar; duplicates alone don't count). Everyone sees it; exports name the file red-flags.
- [x] **Complaint column** (Oct 23 2026): No by default; admin clicks to flag Yes (red).
      `leads.cc_complaint_flag`, /api/complaint. Everyone sees it; filter + export. Manual for now.

- [x] **Details drawer + complaint reasons** (Oct 23 2026): click a lead name (or the comment bubble)
      → drawer with appointment details, call QA quotes, Territory/Complaint flags (admin edits complaint
      reason + note there), and comments. cc_complaint_flag gained `reason` (Credit, Didn't show, Not
      interested, Out of area, Wrong product, Other); note = buyer feedback; both visible to agents.
      Flagged 18 GES complaints from GES customer service (8 Credit, 5 Didn't show, 4 Other, 1 Not interested).

- [x] **Refresh keeps the tab** (Nov 19 2026): the shell reopens the tab named in the URL hash (`#appointments`, `#hours`, `#payouts`…) on load and on hash change; unknown hash → Commission. Before, only `#hours` was honored and everything else reset to the first tab.

- [x] **QA v4.3** (Nov 19 2026): quote check fixed; an unverified No stays No (was turning into Unclear and paying $1). Details in qa-job/README.md. ~11 older rows since Oct 19 were downgraded by the old check; not re-scored (needs Manny OK).

- [x] **No pay flag** (Nov 19 2026, Manny): admin marks one booking "no pay" from the drawer (Flags → Pay) with a reason + private note. It pays nothing — no set pay, no spiff, no QA points, no team-goal credit — in Commission, Spiffs and Payouts (`SpiffRules.payableRows` + `no_pay` in the payload, table `leads.cc_pay_exclude`, endpoint `/api/no-pay`). Row shows a "No pay" tag — ADMIN ONLY since Nov 20 (agents see no tag, drawer line or export column; they only get the ID list so Commission math matches). First use: Travis Crouse (Felix, Nov 18, 590 credit, Twist & Spout complaint) → Felix's Nov 16 week $40 → $30. "Pay it again" clears it.

- [x] **Sale column** (Nov 20 2026, Manny): everyone sees "Yes" + a soft-green row when the contractor's report (`dispositions.appointment_demos`, `sold`) marks the booking sold. Matched in the Worker with the Demo SQL (phone, email for Venture; nearest entry_date within 45 days); each contractor record credits one booking (nearest), so a duplicate booking doesn't show two sales. Agents get only the `sold` lead-ID list — no revenue, no disposition text. HomeFix + Elevated Remodeling added to the matching (Demo column too). Green wins over the pink flag colors. Header filter, sortable, in export and drawer. Pella / Long Home can't match (no phone/email in their feeds). Display only.

- [x] **Address column** (Nov 30 2026, Manny): did the entered address match the one confirmed on the call/text? Scored automatically by the QA job (`qa-job/address_check.py` → `leads.appointment_address_qa`), shown to everyone as Match / Mismatch / Check / Not Confirmed after Homeowner, with tooltip, header filter, sort, export (Address, Address Entered, Address Confirmed) and a drawer line (entered vs confirmed + quote jump). Groundwork for a possible address spiff — no pay yet.
  - Dec 1: eLocal transfers bypassed (dummy address, call is handed off) — job writes N/A `transfer` without a model call; column shows — for transfers. The 9 already-scored eLocal rows were set to N/A.

## Parked

- [x] GitHub repo created and pushed (michaeljlosasso/cc-dashboard, main)
- [x] Goals sub-widget (team + per-agent progress bars) — shipped Aug 22, replaces the
      "Leaderboard" idea. Ranked boards rejected: Jonathan took #1 in 10 of 12 weeks.
      Targets live in cc_config (`goal_team_week`, `goal_team_month`, `goal_<user>`).
- [ ] Spiffs / contests sub-widget
- [x] Monthly commission retired after August 2026 (`LAST_COMMISSION_MONTH` in payroll widget). Pays Fri Sep 11 as owed, never again after. Safe to strip the code entirely after Sep 11.
- [ ] Optional: move shell to cc.llmedia.info (nicer URL for agents; makes widgets same-site if Access is ever wanted)

## Sub-widgets

| Page | Source | Notes |
|---|---|---|
| Commission | in-repo `/widgets/payroll/` | admin: +Spiff, Rates |
| Hours | in-repo `/widgets/hours/` | logged-in time only; breaks card |
| Appointments | in-repo `/widgets/appointments/` | no revenue data shown |
| Zips | `llmedia-zip-lookup-widget.michael-5fa.workers.dev` | migrated off Manus Aug 20; `?code=` gate. Repo `michaeljlosasso/llmedia-zip-lookup-widget` (see its HANDOFF.md — the deployed Worker source is NOT in that repo). Own chat: cse_01YB9G6vT8MbrnkFJoWp85ir |

## Reference

- Live: https://cc-dashboard.michael-5fa.workers.dev (passcode: dialerportal0987)
- Build chat: https://claude.ai/cowork/cse_01G9RPR1XJfihMy8gmFT5Jc6

- [x] **No spiff per booking** (Dec 1 2026, Manny): drawer Pay editor now has "No spiff (set pay only)" next to "No pay at all". Same table `leads.cc_pay_exclude`, new `scope` column ('all' | 'spiff'); payload `no_spiff`; rule `SpiffRules.spiffRows` (same/next, QA points, team goal) used by Commission, Spiffs and Payouts. Admin-only tag. First use: Shirley Coleman (Felix, Dec 1) and Rubin Smith (Bernardo, Nov 30) — terrible credit.

- [x] **Demo/Sale matching widened** (Dec 5 2026, after Manny reloaded Clear Day — 86 rows, 43 demos, 10 sales): `SQL_APPT_DEMOS` now also matches **Windows & Doors Store** and **Foundry** (both were in `dispositions.appointment_demos` but never mapped — 220 + 37 bookings now show Demo/Sale), and falls back to **same first name + last name within one letter, ≤14 days** when a phone typo broke the match (Clear Day: Juan Correa 9926/9916, Thurman Austin 388/338). Phone/email matches still win.
  - Clear Day data to raise with Spencer: notes say "Closed Won" but sold not marked (Winnie Lecky, Carrie Carter); 4 sales with no price (John Mcgee, Vinh Phan, Regina Clarke, Linda Campbell); 5 of our bookings missing from the report (Tom Weil, Kathleen Demmel, Tom Crammer, Gloria Stigman, Steve Boyer).
  - Not mapped yet: Renuity (in the view, no campaign prefix identified); Pella / Long Home have no phone or email (can't match).

- [x] **Daily break drill-down on Hours** (Dec 9 2026, Manny): click an agent (or Expand all) to see lunch, breaks, longest single break and admin minutes under each day, plus the week's time over limit. Rows: Lunch, Break, Admin, Other (break codes). Red past lunch 60m or break 30m a day, 5m grace. Longest-pause row removed at Manny's request. `SQL_BREAKS` now returns longest pause (`max_min`) and count per code. Display only — pay isn't capped yet (Manny considering a 60/30 cap; Admin is the open loophole).

- [x] **Dispo & Dead time** (Dec 9 2026, Manny — Jon says Felix sits on dispo): new `SQL_DISPO` (per user/day: dispo hrs, dead hrs, calls, dispos 30s+/2m+, 30s+ dispos after <60s talk, dead 1m+) → payload `dispo`. Hours tab: third card "Dispo & Dead Time" (columns: calls, dispo hrs, avg dispo per call, dispo minutes per day worked, dispos 2m+ [hover: 30s+ count and how many after short calls], dead hrs, dead 1m+, hours, dispo+dead %; red: avg dispo 10s+, dispo/day over 40m, 10+ dispos 2m+, 10+ dead 1m+, dispo+dead 10%+), and Dispo/Dead lines in the daily drill-down (red past 40m / 15m a day). Week of Nov 30: Felix 8.9 dispo hrs (21% with dead) vs 5–9% for the others; 300 of his 319 long dispos followed short/unanswered calls. Idea: VICIdial campaign "dispo max" setting to auto-close dispo.

- [x] **Break cap: 50 minutes a day, paid hours** (Dec 11 2026, Manny — "starting with this week's pay"): breaks (pause code BRK) past 50m a day come off that day's paid hours, from the week of Dec 7 on (`BREAK_CAP_MIN`, `BREAK_CAP_FROM` in `src/index.js`; math is in `SQL_HOURS`, so Hours, Commission and Payouts all use the capped number). Earlier weeks are never recalculated. A manual 'set' hours adjustment still wins. Hours row gained an 8th field `brk_cut`; payload has `break_cap`. Hours tab shows it to ADMIN ONLY (Manny, Dec 11): red underlined day, "−1.3h breaks" under the total, a "Not paid" line in the daily drill-down, and the cap note. Agents get the same capped hours and the red break minutes, but nothing on their screen says time was not paid (`brk_cut` and `break_cap` are stripped from the agent payload). Same cap for everyone (Jon runs ~49m a day so it barely touches him).
  - Not capped yet, Manny wants to go piece by piece: lunch (he's fine up to ~70m), dispo (idea: dialer dispo-max, or 40m/day), Admin (watch for it jumping once breaks are capped).

- [x] **Dispo cap: 45 minutes a day, paid hours** (Dec 11 2026, Manny — also starting with the week of Dec 7): dispo time past 45m a day comes off paid hours, same mechanics as the break cap (`DISPO_CAP_MIN` in `src/index.js`, math in `SQL_HOURS`; hours row gained a 9th field `dispo_cut`; `break_cap.dispo_min` in the admin payload). Admin view: capped days red with a tooltip split (breaks vs dispo), "−2.5h not paid" under the total, "Not paid" line in the drill-down = both caps added. Agents see only the capped hours and red minutes. Lunch, Admin and dead time still uncapped.

- [x] **eLocal call-revenue placeholders excluded from bookings** (Dec 11 2026, Jon flagged counts running 1–2 high): since Dec 9 something posts each paid eLocal call as a lead named "elocal Bath Calls" / "elocal Roofing Call" / "elocal Window Calls" into the eLocal Transfers campaigns (affiliate 212, all from IP 54.68.110.200, state AK, zip 99999, RPL = the payout). The dashboard counted them as setter bookings and phone-matched them to whoever last dialed the number; one doubled a transfer the setter had already posted (Wanda Bivens, Felix). `JUNK_LEAD_SQL` now drops `first_name = 'elocal'`. 6 rows removed (Dec 9: 2, Dec 11: 4). Spiff was never affected (transfers don't earn it); set counts were. Open: confirm with Manny which automation posts these, and that it should keep using that name.

- [x] **View as agent** (Dec 14 2026, Manny): an admin can preview exactly what agents see without signing out. Eye button next to the ADMIN tag (bottom left) → `POST /api/view-as {mode:"agent"}` sets an HttpOnly `cc_view=agent` cookie (2 hours); while it's set the Worker treats the request as a plain agent session everywhere (`adminSess` false: agent payload, no admin endpoints, no transcripts, Owner nav hidden). Purple "Agent view" pill top right + bottom left, "Back to admin" switches back. It can only lower access — the cookie does nothing without a real admin session; agent logins get 403. `/api/me` now returns `{admin, preview, can_preview}`. Logout clears the cookie.

- [x] **New scoring columns, visual only** (Dec 15 2026, Manny): Appointments table now has **Correct Phone**, **Pre Close** and **Call Close** between Correct Address and Territory. ADMIN ONLY (hidden from agents, and in agent view). Same Yes / No pills as the other QA columns; nothing scores them yet so every row shows a dash. Config is `NEW_QA_COLS` in the appointments widget; values will come from `S.data.appt_new[lead_id][key]` (`phone_ok`, `pre_close`, `call_close`) once scoring exists. "Address" header renamed **Correct Address** for everyone. Not sortable, not filterable, not in the export yet.
  - Next: define each one (what counts as a pre close / call close; phone = number posted vs number dialed), add the scoring to the QA job, then sort/filter/export.

- [x] **Handoff** (Dec 16 2026): HANDOFF.md rewritten as the full guide for the next chat (setup, architecture, pay rules, admin-only list, QA job, eLocal, how-tos, open decisions, gotchas). README points to it. Removed a stray file committed by accident on Oct 23 (a pasted test script saved under a garbage name). Health check at handoff: QA job running (14 scored in 24h, model gpt-5.5), all feeds fresh, both logins clean, no unflagged same-day double posts since Dec 7, no spiff on for Dec 14–20.

- [x] **Same/next spiff pre-scheduled** (Dec 16 2026, Manny): same/next $5 (`same-next-5`) windows added for **Dec 14–20** and **Dec 21–27**, so it runs every week through the end of the year. Future-dated windows work as-is: `windowFor` picks up any window that overlaps the week. Written straight to `leads.cc_spiff_windows` (no admin passcode in this chat), using the same clash check as `/api/spiff-window`. Still open: whether Dec 28–Jan 3 gets it (Jan 1–3 falls in that week).

- [x] **Correct Phone scoring** (Dec 16 2026, Manny): new phone pass in the QA job (`qa-job/phone_check.py`, phone-v1.1; see qa-job/README.md) writes `leads.appointment_phone_qa`. Rule: a number the homeowner states on the call wins; otherwise the posted number must be the one we reached them on. Worker sends it ADMIN ONLY as `appt_new[lead_id]` (`phone_ok`, why, posted, reached, stated, quote); the widget's Correct Phone column shows Yes / No / Check with a hover and a Phone line in the drawer. Backfill from Nov 23 runs 25 bookings per job run.
  - **Not deployed yet:** the Worker and widget changes are committed but the dashboard deploy waits on Manny's OK plus the passcodes to verify both logins.
  - Open: 3 "Convertros Call" leads (Pella New England) have no call at all; ask whether they're revenue placeholders like `elocal` and should be excluded.
  - Known gap, not fixed: when the posted phone is wrong, Credit / Homeowner / Address don't link to the call either (Judith Hines, Constantine Guillermo show Not Asked).

- [x] **Same/next spiff through Jan 3** (Dec 16 2026, Manny): added the full week **Dec 28 – Jan 3** (same-next-5, $5), so it now runs Dec 14 through Jan 3. Manny decides what follows after that week. Note: one setter reported the spiff missing; the windows had been in since 6:55 pm ET, so it was most likely a stale page.

- [x] **Pre Close + Call Close scoring** (Dec 16 2026, Manny): step 4 of the QA job (`qa-job/close_check.py`, close-v1) grades each booking against the account's GHL Pre Close / Call Close as **Yes / Partial / No** (N/A when there's no script). Text bookings are graded on the text thread. Backfill: this week only (Dec 14 on). Worker adds `pre_close` / `call_close` + points to the admin-only `appt_new`; the widget shows pills with said/missed on hover and a checklist in the drawer.
  - Not deployed to the dashboard yet (same hold as Correct Phone).
  - GHL gaps found: no Call Close for Pella Boise, Pella New England, Pella Cincinnati, Pella San Antonio, Quality Windows Direct; blank `confirmation_person` for Bathroom Pros of NJ and Keller Exteriors Windows; One & Done's Pre Close field holds a note, not a script.

- [x] **Deployed Correct Phone + Pre Close + Call Close; Missing; Convertros out** (Dec 16 2026, Manny OK'd the deploy): Worker version 7b21d9f2. Changes:
  - An account with no Call Close in GHL now shows a purple **Missing** pill (close-v1.1) instead of N/A.
  - **Convertros Call** leads (revenue placeholders, Pella New England) are removed from the dashboard (`JUNK_LEAD_SQL`) and from the phone and close checks.
  - The phone check now starts at Dec 14 (`PHONE_FROM`), so there's no deep backfill. Rows already written for Nov 23 to Dec 13 stay.
  - **Not verified with logins yet:** no passcodes in this chat. The widget and API are behind auth (401 unauthenticated); the code was syntax-checked only. Re-check both logins and view-as once the passcodes are available.

- [x] **Agents now see Correct Phone, Pre Close, Call Close** (Dec 17 2026, Manny): Worker version cef15f27. This reverses the handoff's "agents never see the new columns" rule.
  - Agents get the columns, the hovers (what was said and missed), the drawer checklists and quotes, and the CSV export columns.
  - **Still admin-only:** transcript jump links (agents see plain quotes, like Credit) and the close scorer's notes (`close_notes`, which can mention a text thread).
  - Not yet verified with logins: no passcodes in this chat.

- [x] **Gear icon → new build chat** (Dec 17 2026, Manny): the default `SOURCE_CHAT_URL` and the Commission, Hours, Spiffs, Goals, Appointments and Payouts nav items now open https://claude.ai/chat/60a8dfc8-619d-3a46-ad58-2bbe8a11f836 (was the old Cowork chat cse_01G9RPR1…). Tools links keep their own chats.

- [x] **Copy transcript button** (Dec 17 2026, Manny): the admin transcript pane on Appointments has a "Copy transcript" button at the top. It copies the booking line, every call (timestamps, Speaker A/B) and the text thread (Setter / AI bot / Auto / Homeowner) as plain text. It falls back to execCommand if the Clipboard API is blocked (the shell iframe already allows clipboard-write). Admin-only, because the transcript pane is.
