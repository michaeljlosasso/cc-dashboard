# vicidial-appointment-qa (snapshot)

The Cloud Run job that scores booked appointments for Credit / Homeowners and writes
`vicidial.appointment_qa`. Its source wasn't in any repo this chat could reach, so this
folder is a copy pulled from the live image, kept here so rubric changes are reviewable.
The job is owned by its own chat; this is a reference copy, not the build source of truth.

- Live image (Oct 20 2026): `vicidial-appointment-qa:v3-1-20261020152559` — rubric v3 + fallback path.
- Built as a thin layer: `Dockerfile` = v1 image + `main.py` + `qa_rubric.md` + `qa_scorer.py`.
- Previous image: `v1-20261015191845` (rubric v2).

## v3 changes (Manny, Oct 20 2026)
- Credit: any yes to the credit question is a Pass, including hedged ones ("I think so",
  "probably", "absolutely"). Mangled thresholds ("1650") read as 650; questions worded as
  qualifying for tax credits / incentives count.
- Quote check: an ellipsis in a quote means text was skipped; each piece is verified on its
  own, so correctly trimmed quotes no longer get downgraded to Unclear/garbled.

## Re-score done Oct 20 2026
52 rows with credit = Unclear from the previous 14 days were backed up to
`leads.appointment_qa_backup_20261020`, deleted, and re-scored by the job under v3.

## Rollback
```
gcloud run jobs update vicidial-appointment-qa --region us-central1 \
  --image us-central1-docker.pkg.dev/ll-media-project/gcf-artifacts/vicidial-appointment-qa:v1-20261015191845
```
(Rows re-scored under v3 keep rubric_version='v3'; restore from the backup table if needed.)

## v3.1 — no more blanks (Oct 20 2026, Manny)
Bookings set on/after 2026-10-19 that still had no real score now always get one.
- **Transcription** (`vicidial-call-transcription`): its live code is NOT the image — it's the
  Secret Manager secret `vicidial-transcription-script`, mounted at /vici. Version 4 (copy in
  `transcription/vici_auto.py`) also transcribes every 20s+ call to a booked phone from 1 day
  before the set to 60 min after, any disposition (`BOOKED_FROM`, default 2026-10-19).
  Rollback: `gcloud run jobs update vicidial-call-transcription --region us-central1
  --update-secrets=/vici/vici_auto.py=vicidial-transcription-script:3`
- **Scorer** fallback (`score_fallback` in main.py, `FALLBACK_FROM`): for each appt_setter_map
  row with no scorable score: score those calls; else the text thread; else write Not Asked
  (no evidence). "Not scorable" on a known booking is recorded as Not Asked. Rows use
  appt_uniqueid `map-<phone>-<set_at>`.
- Dashboard join prefers a scorable row when a booking has more than one.
- First run filled Angela Wagner (Pass / Not Asked), Paul Wehrle, John Mcgee, Diana Campo (Not Asked).

## v4 — QA spiff (Oct 20 2026, Manny)
Image `v4-20261020160905`. Unclear now always means the setter ASKED: a credit requirement only stated is
Not Asked (`stated_only`); a homeowners line nobody answered is Not Asked (`no_acknowledgment`).
That makes pill = pay for the QA spiff (Yes $2, Unclear $1 per question; No / Not Asked $0).
10 affected rows from Oct 19+ backed up to `leads.appointment_qa_backup_20261020_v4` and re-scored.

## v4.1 — stated number + a question = asked (Oct 30 2026, Manny)
Image `v4-1-20261030170338` (live). From Manny's review of the Oct 19–25 agent comments (Sharon Martin):
"He clearly said 650, and then, is that something you're looking to do? That's good. That's worth a buck."
- Credit: if the setter states the number and follows it with ANY question about it or about
  financing ("Is that something you're looking to do?", "Would you be looking to finance?"), that
  counts as ASKED. Homeowner confirms a score / says they'd qualify → Pass; anything else → Unclear
  (new reason `asked_financing`). Number with no question after it is still `stated_only` / Not Asked.
- `max_completion_tokens` 3000 → 8000: long calls (Eric Klein, 394s) used the whole budget on
  reasoning and returned no content.
- Dry run before deploy: Sharon Martin → Unclear/asked_financing; Abel Aguilar and Paul Woods →
  still Not Asked/stated_only; Eric Klein → Pass/confirmed.
- Applies to new scores only. Earlier rows keep rubric_version='v4'.
Rollback: `gcloud run jobs update vicidial-appointment-qa --region us-central1 --image us-central1-docker.pkg.dev/ll-media-project/gcf-artifacts/vicidial-appointment-qa:v4-20261020160905`

## v4.2 — any credit-score mention = Unclear (Oct 30 2026, Manny)
Image `v4-2-20261030171758` (live). "Anytime they ask or anytime they mention the credit score, I'm counting that
as unclear… where they don't mention it at all, it's not payable."
- Credit: setter states the credit score requirement (a number / "credit score"), with or without a
  question → at least Unclear (`stated_only` is now Unclear). Pass still needs the homeowner to confirm.
- "Financing options" / "if you qualify" with no credit score said → Not Asked.
- Dry run: Abel Aguilar → Unclear/stated_only; Paul Woods → Not Asked (cut off before the number);
  Sharon Martin → Unclear.
- New scores only. Rows scored before keep their rubric_version.

## v4.3 — quote check fixed; an unverified No stays No (Nov 19 2026, Manny)
Image `v4-3-20261119184430` (live). Trigger: Travis Crouse (Felix, Nov 18) said his score was
"590 below" against 650 and showed **Unclear**. The model had scored it Fail, but its quote
('Setter: "…" Homeowner: "…"', filler removed) failed the word-for-word check, and a failed check
turned every score into Unclear — so a No paid $1.
- `quote_in_transcript`: strips speaker labels in any case, ignores uh/um and apostrophes, splits on
  … / — / quote marks, checks 2–3 word replies whole, threshold 0.7 → 0.6. On the 22 real quotes the
  old check rejected since Oct 19, 20 now pass; on 608 quotes from other calls, 2 false matches
  (a setter's stock line).
- `verify`: an unverified **Pass** still drops to Unclear; an unverified **Fail stays Fail** (flagged for review).
- Rubric: a number below the stated one is Fail even when the setter offered a range; "my credit
  isn't good" = Fail; "you'll be there, correct?" → "Yes, I will be here" = homeowners Pass;
  quotes must be copied exactly with no speaker labels.
- Dry run before deploy (no writes): Travis → Fail / homeowners Pass; Felix's Spanish call (Oct 23)
  → Fail; 6 others that were Unclear only because of the check → Pass.
- New scores only. Older rows keep their rubric_version. Travis corrected by hand in cc_qa_override.
- **Re-score done Nov 19 2026** (Manny OK'd): the 22 bookings since Oct 19 whose latest score said
  "quote not found" were re-scored with v4.3 and appended (old rows kept; the dashboard reads the
  newest). QA spiff weeks moved: Oct 19 wk Jon +3, Oscar +2 (Lillian Best + Michael Burwell, already
  paid by hand Oct 30), Bernardo −1; Oct 26 wk Jon +1, Oscar +1, Felix +1.

## Address check (Nov 30 2026, Manny) — addr-v3

- **v3 (Dec 1):** eLocal transfers (Leadspedia campaign contains "Transfer") are skipped: written as N/A / `transfer`, no model call. Setters enter a dummy address on these, so nothing to check.
Image `v4-3-addr2-20261201215738` (live, env `ADDRESS_ENABLED=1`, `ADDRESS_FROM=2026-11-23`). A second pass in the same job
(`address_check.py`): for each booked appointment, compare the address the setter ENTERED (Leadspedia
call-center booking, affiliate 212, same phone, nearest createdOn within 36h) with the address confirmed
on the call / text thread (same conversation the QA scorer used, plus any GHL call from 1 day before to
2 hours after). Writes `leads.appointment_address_qa` (latest per lead wins). Values: Match · Mismatch ·
Unclear (shown as "Check": sound-alike street, setter-read number off by a digit, or unverifiable quote) ·
Not Confirmed · N/A. v2 treats transcript mis-hearings as Unclear, not Mismatch; a text thread can't
mis-hear, so differences there are real. No booking posted → N/A, no model call. Display only — no pay.
Backfilled Nov 23 – Dec 1 (158 bookings): Match 70 · Check 23 · Mismatch 12 · Not Confirmed 10 · N/A 2.
Turn off: `--update-env-vars ADDRESS_ENABLED=0`.

## Phone check (Dec 16 2026, Manny) — phone-v1.1

Third pass in the same job (`phone_check.py`), after the address check. Image `v4-3-addr3-phone11-20261217002858` (live; env
`PHONE_ENABLED=1` default, `PHONE_FROM=2026-11-23` default, `PHONE_BATCH=25`). Starts from the Leadspedia
booking (affiliate 212), not the dialer call, because a mistyped phone is what breaks the phone-based links.
1. Find the number we reached the homeowner on: **direct** (30s+ call or an inbound text on the posted number,
   14 days before to 1 day after) → **setter** (the setter's own APPTBK call up to 3h before the post, on a number
   no other booking used) → **name** (same first + last name on another affiliate in the 30 days before, with contact).
2. Ask the model for the last number the HOMEOWNER gave or confirmed (only when the conversation mentions a phone);
   the number has to appear in the transcript digits or it's ignored. A stated number wins (Manny).
3. Yes = stated == posted, or nothing stated and we reached them on the posted number. No = stated a different
   number, or we reached them on another number. Unclear ("Check") = stated number within 2 digit edits of a posted
   number we reached (transcript garble), or no call found. N/A = eLocal transfer.
Writes `leads.appointment_phone_qa` (latest per lead). Display only — no pay. Turn off: `--update-env-vars PHONE_ENABLED=0`.
Real catches it was built on: George Meredith (502-349 posted, reached on 439), Constantine Guillermo (702-459 posted,
disconnected; booked on 465). Judith Hines is a Yes: she gave Felix her other number on the call.

## Pre Close + Call Close (Dec 16 2026, Manny) — close-v1

Fourth pass (`close_check.py`), after the phone check. Image `v4-3-addr3-phone11-close1-20261217010958`. Env `CLOSE_FROM=2026-12-14` (backfill this
week only), `CLOSE_BATCH=20`, `CLOSE_ENABLED=1`. Starts from the Leadspedia booking and reuses the phone check's
linking (posted number → setter's booking call → source lead by name) and conversation (calls, else the text thread).
Scripts: GHL custom values `pre_close` / `call_close` (`ghl.vw_custom_values_location_view`, nightly) for the
account named in the Make setter feed (matches GHL exactly), else the VICIdial list name. Merge tags filled from the
same account. The model splits each script into must-say points and checks each (meaning counts, names and numbers
must be there); a point only counts if its quote is in the transcript. Yes = all points, Partial = some, No = none,
N/A = no script / a Pre Close that's a note to the setter (One & Done) / transfer / no conversation. Text bookings are
graded on SETTER + BOT texts (AUTO workflow texts don't count). Script text saved on each row. Writes
`leads.appointment_close_qa`. Display only — no pay.
