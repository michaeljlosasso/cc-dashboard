"""Address check (Manny, Nov 30 2026): does the address the setter ENTERED on the booking match
the address confirmed with the homeowner on the call or by text?

Runs as a second pass inside the `vicidial-appointment-qa` job, after the credit/homeowner
scoring. For every booked appointment scored since ADDRESS_FROM with no address row yet it:
  - re-uses exactly the conversation the QA scorer used (its recording_ids or sms_message_ids),
  - adds any GHL phone call to that number from 1 day before the booking to 2 hours after
    (setters often confirm details on a GHL call; the main scorer doesn't read those),
  - reads the address the setter entered from the call-center booking in Leadspedia
    (leads_get_all, affiliateID 212, same phone, nearest createdOn within 36 hours),
  - asks the model to compare, verifies its quote against the transcript, and
  - appends one row to leads.appointment_address_qa (latest scored_at per lead wins).

Values: Match · Mismatch · Unclear (likely mis-heard number, or the quote couldn't be verified)
· Not Confirmed (the address never came up) · N/A (nothing to judge). Display only — no pay.

Reads vicidial.*, sms.*, ghl.*, leads.*; writes leads.appointment_address_qa only.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

from google.cloud import bigquery

import qa_scorer as q

PROJECT = os.environ.get("GCP_PROJECT", "ll-media-project")
ADDR_TABLE = f"{PROJECT}.leads.appointment_address_qa"
ADDRESS_ENABLED = os.environ.get("ADDRESS_ENABLED", "1") == "1"
ADDRESS_FROM = os.environ.get("ADDRESS_FROM", "2026-11-23")
ADDRESS_BATCH = int(os.environ.get("ADDRESS_BATCH", "25"))
ADDRESS_WAIT_HOURS = int(os.environ.get("ADDRESS_WAIT_HOURS", "3"))   # let GHL calls land first
ADDRESS_VERSION = "addr-v3"  # v3 (Dec 1): eLocal transfers skipped (N/A transfer). v2 (Nov 30): sound-alike streets / setter-read numbers are Unclear, not Mismatch

RUBRIC = """# Address check — did the setter enter the address the homeowner confirmed?

You get (1) the ADDRESS THE SETTER ENTERED on the booking and (2) the conversation with the homeowner
(calls and/or a text thread, oldest first). Transcripts are machine-made: numbers and street names are
often mis-heard ("1650" for "650", "Fairmount" vs "Fairmont"). Speaker labels are voices, not roles.

Decide whether the conversation CONFIRMS an address, and whether it matches what was entered.

An address is confirmed when:
- the setter reads an address and the homeowner agrees ("is that 182 Mill St?" → "yes"),
- the homeowner says or types their address, or corrects one the setter read, or
- by text, the bot/setter asks "you own the home at 182 Mill St, right?" and the homeowner says yes.
The LAST address the homeowner confirmed or gave is the one that counts.

Compare only: house number, street name, and (when the conversation mentions them) unit and zip.
Ignore case, punctuation and formatting: St = Street, Rd = Road, Ave = Avenue, N/NW = North/Northwest,
"33 Ter" = "33rd Terrace", ordinal suffixes, a missing city or state in the entry.

THE TRANSCRIPT IS USUALLY WHAT'S WRONG, NOT THE ENTRY. Most setters read the address off the lead and
the homeowner says "yes", so the entry is normally right and speech-to-text garbled it. Therefore:
- A street name in the transcript that SOUNDS LIKE the entered one ("Bell Creek" / Bel Pre, "Old Town" /
  Welltown, "N Key" / Wilke, "Star Call" / Dark Hawk, "H St" / 8th St, "Harford" / Harwall, "82nd Ave" /
  "80 Hughes Ave") is Unclear (`sounds_alike`), never Mismatch.
- A house number the SETTER read that differs from the entry by a digit or two ("84" / 844, "4372" / 372)
  is Unclear (`number_unclear`). It is Mismatch only when the HOMEOWNER said, typed or corrected a
  different number.
- City or town: ignore a different city when the zip in the entry matches (towns share zips, and
  "Auburn" for Albion is a mis-hearing). Only a clearly different STATE or a homeowner-given zip
  that differs is a mismatch.
- A text thread has no mis-hearing: there, any difference in number or street the homeowner typed or
  confirmed is a real Mismatch.

| address | address_reason | When |
|---|---|---|
| Match | `confirmed_match` | An address was confirmed and the entry has the same house number and street (and the same zip/city if those were said). |
| Mismatch | `entered_differs` | The homeowner said, typed or confirmed an address that is clearly a DIFFERENT place from the entry: a different house number the homeowner stated, a street that doesn't sound alike, a different state, or a homeowner-given zip that differs. |
| Mismatch | `correction_not_entered` | The homeowner corrected the address and the entry still has the old one. |
| Mismatch | `no_entry` | An address was confirmed but the entry is blank or junk (e.g. zip 99999, no street). |
| Unclear | `number_unclear` | The street matches but a setter-read house number or zip differs by a digit or two, or the confirmation is garbled. |
| Unclear | `sounds_alike` | The transcript's street name sounds like the entered one but is spelled differently (likely mis-heard). |
| Not Confirmed | `not_discussed` | The address never came up, or the setter read it with no answer from the homeowner. |
| N/A | `not_scorable` | No usable conversation (voicemail only, wrong number). |

`address_said`: the address as confirmed in the conversation, written plainly (e.g. "182 Mill St, 01238"), or null.
`address_quote`: the shortest exact snippet (≤ 40 words) proving it, copied word-for-word from the conversation
(keep its spelling and filler, no speaker labels, "…" where you skip words). Null for not_discussed / not_scorable.
`address_call` / `address_sec`: which call (1-based) and the [Nn s] second it starts — or the message number for a
text thread. `notes` (≤ 25 words) only when notable.

Return ONLY JSON with exactly these keys:
{"address": "...", "address_reason": "...", "address_said": null, "address_quote": null,
 "address_call": null, "address_sec": null, "notes": null}
"""

VALUES = ["Match", "Mismatch", "Unclear", "Not Confirmed", "N/A"]
REASONS = ["confirmed_match", "entered_differs", "correction_not_entered", "no_entry", "number_unclear",
           "sounds_alike", "not_discussed", "not_scorable", "quote_not_found", "no_booking_found", "transfer"]
_n = lambda t: {"type": [t, "null"]}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "address": {"type": "string", "enum": VALUES},
        "address_reason": {"type": "string", "enum": REASONS[:-3]},
        "address_said": _n("string"), "address_quote": _n("string"),
        "address_call": _n("integer"), "address_sec": _n("integer"), "notes": _n("string"),
    },
    "required": ["address", "address_reason", "address_said", "address_quote", "address_call", "address_sec", "notes"],
}

CANDIDATES_SQL = f"""
WITH qa AS (
  SELECT * FROM `{PROJECT}.vicidial.appointment_qa`
  WHERE appt_date >= TIMESTAMP(@from) AND NOT IFNULL(is_transfer_account, FALSE)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY appt_uniqueid ORDER BY IF(scorable = 'YES', 0, 1), scored_at DESC) = 1
)
SELECT qa.appt_uniqueid, qa.phone_number, qa.appt_date, qa.agent_name, qa.list_name, qa.booked_via,
       qa.recording_ids, qa.sms_message_ids, qa.scorable
FROM qa
WHERE qa.appt_date <= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL @waitHours HOUR)
  AND NOT EXISTS (SELECT 1 FROM `{ADDR_TABLE}` a WHERE a.appt_uniqueid = qa.appt_uniqueid)
ORDER BY qa.appt_date DESC
LIMIT @batch
"""

# The call-center booking (what the setter entered). appt_date is Eastern wall-clock in a TIMESTAMP.
ENTERED_SQL = f"""
SELECT leadID, IFNULL(campaignName, '') AS campaign, IFNULL(address, '') AS address, IFNULL(city, '') AS city, IFNULL(state, '') AS state,
       IFNULL(zip_code, '') AS zip
FROM `{PROJECT}.leads.leads_get_all`
WHERE affiliateID = 212 AND IFNULL(isTest, 'No') != 'Yes'
  AND RIGHT(REGEXP_REPLACE(IFNULL(phone_home, ''), r'\\D', ''), 10) = @ph
  AND ABS(DATETIME_DIFF(createdOn, @at, HOUR)) <= 36
ORDER BY ABS(DATETIME_DIFF(createdOn, @at, SECOND))
LIMIT 1
"""

CALLS_SQL = f"""
SELECT recording_id, uniqueid, FORMAT_TIMESTAMP('%Y-%m-%d %H:%M:%S', call_date) AS d, call_status, agent_name,
       list_name, length_in_sec, segments, full_transcript
FROM `{PROJECT}.vicidial.call_transcripts`
WHERE recording_id IN UNNEST(@ids) AND transcription_status = 'completed'
QUALIFY ROW_NUMBER() OVER (PARTITION BY recording_id ORDER BY transcript_version DESC) = 1
ORDER BY call_date
"""

GHL_SQL = f"""
SELECT message_id, FORMAT_DATETIME('%Y-%m-%d %H:%M:%S', DATETIME(call_timestamp_et)) AS d, location_name,
       duration_seconds, segments, transcript
FROM `{PROJECT}.ghl.vw_call_transcripts_latest`
WHERE transcription_status = 'completed'
  AND @ph IN (RIGHT(REGEXP_REPLACE(IFNULL(from_number, ''), r'\\D', ''), 10),
              RIGHT(REGEXP_REPLACE(IFNULL(to_number, ''), r'\\D', ''), 10))
  AND DATETIME(call_timestamp_et) BETWEEN DATETIME_SUB(@at, INTERVAL 1 DAY) AND DATETIME_ADD(@at, INTERVAL 2 HOUR)
ORDER BY call_timestamp_et
"""

SMS_SQL = f"""
SELECT message_id, FORMAT_DATETIME('%Y-%m-%d %H:%M', date_added_et) AS sent_et, sender_type, direction, body
FROM `{PROJECT}.sms.ghl_messages` WHERE message_id IN UNNEST(@ids) ORDER BY date_added, message_id
"""


def _segs(rows) -> list[dict]:
    return [{"speakerLabel": s.get("speaker"), "startOffsetMs": s.get("start_ms"), "text": s.get("text")} for s in (rows or [])]


def _entered_text(e: dict | None) -> str:
    if not e:
        return ""
    parts = [e["address"].strip(), " ".join(x for x in (e["city"].strip(), e["state"].strip()) if x), e["zip"].strip()]
    return ", ".join(p for p in parts if p)


def _conversation(bq: bigquery.Client, c: dict, at: datetime) -> tuple[list, int]:
    """[CallTranscript…] (VICIdial + GHL calls, oldest first) or [SmsThread]; plus the GHL call count."""
    P = bigquery.ArrayQueryParameter
    S = bigquery.ScalarQueryParameter
    ph = (c["phone_number"] or "")[-10:]
    items: list[tuple[str, Any]] = []
    if c.get("recording_ids"):
        for r in bq.query(CALLS_SQL, job_config=bigquery.QueryJobConfig(
                query_parameters=[P("ids", "INT64", list(c["recording_ids"]))])).result():
            items.append((r["d"], q.CallTranscript(str(r["recording_id"]), r["uniqueid"], r["d"], r["call_status"] or "",
                                                   r["agent_name"] or "", r["list_name"] or "", int(r["length_in_sec"] or 0),
                                                   _segs(r["segments"]), r["full_transcript"] or "")))
    ghl = 0
    for r in bq.query(GHL_SQL, job_config=bigquery.QueryJobConfig(
            query_parameters=[S("ph", "STRING", ph), S("at", "DATETIME", at)])).result():
        ghl += 1
        items.append((r["d"], q.CallTranscript(r["message_id"], "", r["d"], "GHL call", "", r["location_name"] or "",
                                               int(r["duration_seconds"] or 0), _segs(r["segments"]), r["transcript"] or "")))
    items.sort(key=lambda x: x[0])
    convo = [x[1] for x in items]
    if c.get("sms_message_ids"):
        msgs = [dict(m.items()) for m in bq.query(SMS_SQL, job_config=bigquery.QueryJobConfig(
            query_parameters=[P("ids", "STRING", list(c["sms_message_ids"]))])).result()]
        thread = q.SmsThread(phone_number=ph, setter_name=c.get("agent_name") or "", account=c.get("list_name") or "",
                             booked_at_et=at.strftime("%Y-%m-%d %H:%M:%S"), messages=msgs)
        convo = convo + [thread]   # calls first, the text thread last
    return convo, ghl


def _ask(convo: list, entered: str, model: str) -> dict:
    from openai import OpenAI
    text = "\n\n".join(c.rendered(i + 1) for i, c in enumerate(convo))
    user = (f"ADDRESS THE SETTER ENTERED: {entered or '(blank)'}\n\n# Conversation, oldest first\n\n{text}")
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": RUBRIC}, {"role": "user", "content": user}],
        response_format={"type": "json_schema", "json_schema": {"name": "address_check_v1", "strict": True, "schema": SCHEMA}},
        max_completion_tokens=8000, reasoning_effort="medium",
    )
    raw = resp.choices[0].message.content if resp.choices else None
    if not raw:
        raise ValueError("model returned no content")
    out = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    if out.get("address") not in VALUES:
        raise ValueError(f"bad address value {out.get('address')!r}")
    out["_text"] = text
    return out


def check_one(bq: bigquery.Client, c: dict, model: str, scored_at: str) -> dict:
    at = c["appt_date"].replace(tzinfo=None)       # Eastern wall-clock stored in a TIMESTAMP
    S = bigquery.ScalarQueryParameter
    ent = next(iter(bq.query(ENTERED_SQL, job_config=bigquery.QueryJobConfig(query_parameters=[
        S("ph", "STRING", (c["phone_number"] or "")[-10:]), S("at", "DATETIME", at)])).result()), None)
    ent = dict(ent.items()) if ent else None
    entered = _entered_text(ent)
    # eLocal transfers (Manny, Dec 1 2026): the setter hands the call off and enters a dummy
    # address ("AK"), so there is nothing to check — same as credit / homeowner.
    is_transfer = bool(ent and re.search(r"transfer", ent["campaign"], re.I))
    convo, ghl = ([], 0) if (not ent or is_transfer) else _conversation(bq, c, at)
    if is_transfer:
        r = {"address": "N/A", "address_reason": "transfer", "address_said": None, "address_quote": None,
             "address_call": None, "address_sec": None, "notes": "eLocal transfer — no address needed", "_text": ""}
    elif not ent:
        # Dispositioned as booked in the dialer, but no call-center booking was posted for this
        # phone: there is no entered address to check (and nothing shows on the dashboard).
        r = {"address": "N/A", "address_reason": "no_booking_found", "address_said": None, "address_quote": None,
             "address_call": None, "address_sec": None, "notes": "no call-center booking in Leadspedia for this phone", "_text": ""}
    elif not convo:
        r = {"address": "N/A", "address_reason": "not_scorable", "address_said": None, "address_quote": None,
             "address_call": None, "address_sec": None, "notes": "no transcript or text thread", "_text": ""}
    else:
        r = _ask(convo, entered, model)
    review = None
    if r["address"] in ("Match", "Mismatch", "Unclear") and r.get("address_quote") \
            and not q.quote_in_transcript(r["address_quote"], r["_text"]):
        review = "address quote not found in transcript"
        if r["address"] == "Match":           # never credit a match we can't see
            r["address"], r["address_reason"] = "Unclear", "quote_not_found"
    if r["address"] in ("Mismatch", "Unclear") and not review:
        review = "check the address before the appointment" if r["address"] == "Mismatch" else "possible mis-hearing"
    return {
        "appt_uniqueid": c["appt_uniqueid"], "lead_id": ent["leadID"] if ent else None,
        "phone_number": c["phone_number"], "appt_date": c["appt_date"].isoformat(),
        "agent_name": c.get("agent_name"), "list_name": c.get("list_name"), "booked_via": c.get("booked_via"),
        "entered_address": entered or None,
        "address": r["address"], "address_reason": r["address_reason"], "address_said": r.get("address_said"),
        "address_quote": r.get("address_quote"),
        "address_call": r.get("address_call") if isinstance(r.get("address_call"), int) else None,
        "address_sec": r.get("address_sec") if isinstance(r.get("address_sec"), int) else None,
        "ghl_calls": ghl, "needs_review": bool(review), "review_reason": review, "notes": r.get("notes"),
        "model": model, "rubric_version": ADDRESS_VERSION, "scored_at": scored_at,
    }


def write(bq: bigquery.Client, rows: list[dict]) -> None:
    if not rows:
        return
    t = bq.get_table(ADDR_TABLE)
    bq.load_table_from_json(rows, t, job_config=bigquery.LoadJobConfig(
        schema=t.schema, write_disposition="WRITE_APPEND")).result()


def run(bq: bigquery.Client, started: float, deadline_sec: int, model: str, log) -> int:
    """Check up to ADDRESS_BATCH appointments within the run's time budget. Returns failures."""
    if not ADDRESS_ENABLED:
        return 0
    S = bigquery.ScalarQueryParameter
    todo = [dict(r.items()) for r in bq.query(CANDIDATES_SQL, job_config=bigquery.QueryJobConfig(query_parameters=[
        S("from", "STRING", ADDRESS_FROM), S("waitHours", "INT64", ADDRESS_WAIT_HOURS),
        S("batch", "INT64", ADDRESS_BATCH)])).result()]
    log("address_check_candidates", count=len(todo))
    rows, failures = [], 0
    for c in todo:
        if time.time() - started > deadline_sec:
            log("address_check_deadline", done=len(rows))
            break
        try:
            row = check_one(bq, c, model, datetime.now(timezone.utc).isoformat())
            rows.append(row)
            log("address_checked", uniqueid=c["appt_uniqueid"], address=row["address"], reason=row["address_reason"])
        except Exception as e:  # retried next run
            failures += 1
            log("address_check_failed", uniqueid=c.get("appt_uniqueid"), error=str(e)[:400])
    write(bq, rows)
    log("address_check_completed", written=len(rows), failed=failures)
    return failures
