"""Phone check (Manny, Dec 16 2026): did the setter post the right phone number on the booking?

Runs as a third pass inside the `vicidial-appointment-qa` job, after the address check. Unlike the
other passes it starts from the BOOKING (Leadspedia call-center lead, affiliate 212), because a
mistyped phone is exactly what breaks the phone-based links the other passes rely on.

For each booking since PHONE_FROM with no row yet:
  1. Find the number(s) we actually reached the homeowner on ("reached"), first hit wins:
     - direct:  a connected call (30s+, VICIdial or GHL) or an inbound text on the POSTED number
     - setter:  the setter's own APPTBK call in the 3h before the post, on a number no other
                booking was posted with (Judith Hines, Dec 16: called on her other line)
     - name:    the homeowner's source lead (any other affiliate, same first + last name, 30 days
                before) whose number had a connected call or reply (George Meredith 349 vs 439)
  2. Read that conversation for a phone number the HOMEOWNER gave or confirmed. A stated number
     wins (Manny: "if they state a phone number, that takes priority").
  3. Decide:
     - stated number == posted                      -> Yes  stated_match
     - stated number within 2 digit edits of posted,
       and we reached them on the posted number     -> Unclear likely_mishear (transcripts garble digits)
     - stated number != posted                      -> No   stated_different
     - nothing stated, posted number reached        -> Yes  reached_on_posted
     - nothing stated, reached on another number    -> No   posted_not_reached
     - no conversation found at all                 -> Unclear no_call_found
     - eLocal transfer                              -> N/A  transfer

Writes leads.appointment_phone_qa (latest scored_at per lead_id wins). Display only — no pay.
Reads vicidial.*, ghl.*, sms.*, leads.*; writes leads.appointment_phone_qa only.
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
PHONE_TABLE = f"{PROJECT}.leads.appointment_phone_qa"
PHONE_ENABLED = os.environ.get("PHONE_ENABLED", "1") == "1"
PHONE_FROM = os.environ.get("PHONE_FROM", "2026-12-14")   # Manny: this week on, no deep backfill
PHONE_BATCH = int(os.environ.get("PHONE_BATCH", "25"))
PHONE_WAIT_HOURS = int(os.environ.get("PHONE_WAIT_HOURS", "3"))   # let transcripts land first
PHONE_VERSION = "phone-v1.1"  # v1.1 (Dec 16): near-miss = within 2 digit edits, not 1
MIN_SEC = 30

TABLE_DDL = f"""
CREATE TABLE IF NOT EXISTS `{PHONE_TABLE}` (
  lead_id STRING, posted_phone STRING, booked_at DATETIME, setter STRING, campaign STRING,
  phone_ok STRING, phone_reason STRING, reached_phones STRING, link STRING,
  stated_phone STRING, phone_quote STRING, needs_review BOOL, review_reason STRING, notes STRING,
  model STRING, rubric_version STRING, scored_at TIMESTAMP
)"""

# Call-center bookings not yet checked. createdOn is Eastern wall-clock. Same junk rules as the dashboard.
CANDIDATES_SQL = f"""
WITH b AS (
  SELECT leadID, IFNULL(first_name,'') AS first_name, IFNULL(last_name,'') AS last_name,
         IFNULL(campaignName,'') AS campaign, createdOn,
         RIGHT(REGEXP_REPLACE(IFNULL(phone_home,''), r'\\D', ''), 10) AS ph
  FROM `{PROJECT}.leads.leads_get_all`
  WHERE affiliateID = 212 AND IFNULL(isTest,'No') != 'Yes'
    AND createdOn >= DATETIME(@from)
    AND createdOn <= DATETIME_SUB(CURRENT_DATETIME('America/New_York'), INTERVAL @waitHours HOUR)
    AND LOWER(TRIM(IFNULL(first_name,''))) NOT IN ('elocal', 'convertros')   -- revenue placeholders, not bookings
    AND LOWER(TRIM(CONCAT(IFNULL(first_name,''), ' ', IFNULL(last_name,'')))) NOT IN ('n a','na','test test','test','a a')
    AND leadID NOT IN (SELECT lead_id FROM `{PROJECT}.leads.cc_appt_exclude`)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY leadID ORDER BY createdOn) = 1
),
m AS (   -- setter credited by the Make feed (keyed by the POSTED phone, so it survives a typo)
  SELECT RIGHT(REGEXP_REPLACE(phone, r'\\D', ''), 10) AS ph, setter, set_at FROM `{PROJECT}.leads.appt_setter_map`
)
SELECT b.*, m.setter
FROM b
LEFT JOIN m ON m.ph = b.ph
  AND ABS(TIMESTAMP_DIFF(m.set_at, TIMESTAMP(b.createdOn, 'America/New_York'), HOUR)) <= 48
LEFT JOIN (SELECT DISTINCT lead_id FROM `{PHONE_TABLE}`) done ON done.lead_id = b.leadID
WHERE done.lead_id IS NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY b.leadID
  ORDER BY ABS(TIMESTAMP_DIFF(m.set_at, TIMESTAMP(b.createdOn, 'America/New_York'), MINUTE))) = 1
ORDER BY b.createdOn DESC
LIMIT @batch
"""

# Connected contact on a set of numbers in a window around the post (all times Eastern wall-clock).
CONTACT_SQL = f"""
WITH c AS (
  SELECT RIGHT(phone_number, 10) AS ph, DATETIME(call_date) AS t FROM `{PROJECT}.vicidial.vicidial_log`
   WHERE length_in_sec >= {MIN_SEC} AND call_date >= TIMESTAMP_SUB(TIMESTAMP(@at), INTERVAL 15 DAY)
  UNION ALL
  SELECT RIGHT(phone_number, 10), DATETIME(call_date) FROM `{PROJECT}.vicidial.vicidial_closer_log`
   WHERE length_in_sec >= {MIN_SEC} AND call_date >= TIMESTAMP_SUB(TIMESTAMP(@at), INTERVAL 15 DAY)
  UNION ALL
  SELECT RIGHT(REGEXP_REPLACE(IF(direction = 'inbound', from_number, to_number), r'\\D', ''), 10), DATETIME(call_timestamp_et)
  FROM `{PROJECT}.ghl.vw_call_transcripts_latest` WHERE duration_seconds >= {MIN_SEC}
  UNION ALL
  SELECT contact_phone10, DATETIME(date_added_et) FROM `{PROJECT}.sms.ghl_messages`
   WHERE direction = 'inbound' AND date_added >= TIMESTAMP_SUB(TIMESTAMP(@at), INTERVAL 16 DAY)
)
SELECT ph, COUNT(*) AS n FROM c
WHERE ph IN UNNEST(@phs) AND t BETWEEN DATETIME_SUB(@at, INTERVAL 14 DAY) AND DATETIME_ADD(@at, INTERVAL 1 DAY)
GROUP BY ph
"""

# The setter's booking calls just before the post, on numbers no other booking was posted with.
SETTER_SQL = f"""
WITH calls AS (
  SELECT RIGHT(phone_number, 10) AS ph, DATETIME(call_date) AS t, length_in_sec FROM `{PROJECT}.vicidial.vicidial_log`
   WHERE user = @user AND status = 'APPTBK'
  UNION ALL
  SELECT RIGHT(phone_number, 10), DATETIME(call_date), length_in_sec FROM `{PROJECT}.vicidial.vicidial_closer_log`
   WHERE user = @user AND status = 'APPTBK'
)
SELECT ph, t FROM (
SELECT ph, MAX(t) AS t FROM calls
WHERE t BETWEEN DATETIME_SUB(@at, INTERVAL 3 HOUR) AND DATETIME_ADD(@at, INTERVAL 30 MINUTE)
  AND ph != @ph
  AND ph NOT IN (
    SELECT RIGHT(REGEXP_REPLACE(IFNULL(phone_home,''), r'\\D', ''), 10) FROM `{PROJECT}.leads.leads_get_all`
    WHERE affiliateID = 212 AND createdOn BETWEEN DATETIME_SUB(@at, INTERVAL 12 HOUR) AND DATETIME_ADD(@at, INTERVAL 12 HOUR))
GROUP BY ph)
ORDER BY ABS(DATETIME_DIFF(t, @at, SECOND))
"""

# The homeowner's source lead(s): same first + last name on another affiliate in the 30 days before.
NAME_SQL = f"""
SELECT DISTINCT RIGHT(REGEXP_REPLACE(IFNULL(phone_home,''), r'\\D', ''), 10) AS ph
FROM `{PROJECT}.leads.leads_get_all`
WHERE affiliateID != 212
  AND LOWER(TRIM(first_name)) = @fn AND LOWER(TRIM(last_name)) = @ln
  AND createdOn BETWEEN DATETIME_SUB(@at, INTERVAL 30 DAY) AND @at
  AND RIGHT(REGEXP_REPLACE(IFNULL(phone_home,''), r'\\D', ''), 10) != @ph
"""

USER_SQL = f"SELECT user FROM `{PROJECT}.vicidial.vicidial_users` WHERE full_name = @name AND REGEXP_CONTAINS(user, r'^[0-9]+$') ORDER BY user LIMIT 1"

VICI_TX_SQL = f"""
SELECT recording_id, uniqueid, FORMAT_TIMESTAMP('%Y-%m-%d %H:%M:%S', call_date) AS d, call_status, agent_name,
       list_name, length_in_sec, segments, full_transcript
FROM `{PROJECT}.vicidial.call_transcripts`
WHERE phone_number IN UNNEST(@phs) AND transcription_status = 'completed'
  AND DATETIME(call_date) BETWEEN DATETIME_SUB(@at, INTERVAL 2 DAY) AND DATETIME_ADD(@at, INTERVAL 1 HOUR)
QUALIFY ROW_NUMBER() OVER (PARTITION BY recording_id ORDER BY transcript_version DESC) = 1
ORDER BY call_date
"""

GHL_TX_SQL = f"""
SELECT message_id, FORMAT_DATETIME('%Y-%m-%d %H:%M:%S', DATETIME(call_timestamp_et)) AS d, location_name,
       duration_seconds, segments, transcript
FROM `{PROJECT}.ghl.vw_call_transcripts_latest`
WHERE transcription_status = 'completed'
  AND (RIGHT(REGEXP_REPLACE(IFNULL(from_number, ''), r'\\D', ''), 10) IN UNNEST(@phs)
       OR RIGHT(REGEXP_REPLACE(IFNULL(to_number, ''), r'\\D', ''), 10) IN UNNEST(@phs))
  AND DATETIME(call_timestamp_et) BETWEEN DATETIME_SUB(@at, INTERVAL 1 DAY) AND DATETIME_ADD(@at, INTERVAL 2 HOUR)
ORDER BY call_timestamp_et
"""

SMS_TX_SQL = f"""
SELECT message_id, contact_phone10, FORMAT_DATETIME('%Y-%m-%d %H:%M', date_added_et) AS sent_et, sender_type, direction, body
FROM `{PROJECT}.sms.ghl_messages`
WHERE contact_phone10 IN UNNEST(@phs)
  AND DATETIME(date_added_et) BETWEEN DATETIME_SUB(@at, INTERVAL 14 DAY) AND DATETIME_ADD(@at, INTERVAL 3 HOUR)
ORDER BY date_added, message_id
LIMIT 80
"""

RUBRIC = """# Phone check: which phone number did the homeowner give or confirm?

You get a conversation between a setter and a homeowner (calls and/or a text thread, oldest first).
Transcripts are machine-made, so digits are sometimes mis-heard. Speaker labels are voices, not roles.

Find the LAST phone number the HOMEOWNER gave or confirmed as the number to reach them on:
- the setter reads a number and the homeowner agrees ("is this the best number, 419-308-6501?" → "yes"),
- the homeowner says or types a number to use, or corrects one the setter read
  ("no, use 419-655-2599"). A number the homeowner rejects does NOT count.
Ignore every other number: credit scores, addresses, zip codes, prices, dates, times, case numbers.
If no phone number is given or confirmed, return nulls.

Return phone_said as exactly 10 digits (drop a leading 1), phone_quote as the exact words from the
conversation where the number was given or confirmed (copy them exactly, no speaker labels), and
phone_by: "homeowner_gave" (the homeowner said or typed it) or "setter_read_confirmed" (the setter read
it and the homeowner agreed).
"""


def _n(t: str) -> list[str]:
    return [t, "null"]


SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"phone_said": {"type": _n("string")}, "phone_quote": {"type": _n("string")},
                   "phone_by": {"type": _n("string"), "enum": ["homeowner_gave", "setter_read_confirmed", None]},
                   "notes": {"type": _n("string")}},
    "required": ["phone_said", "phone_quote", "phone_by", "notes"],
}

PHONEISH = re.compile(r"\d{3}\D{0,3}\d{3}\D{0,3}\d{4}|\d{7,}|\b(phone|number|cell)\b", re.I)


def _segs(rows) -> list[dict]:
    return [{"speakerLabel": s.get("speaker"), "startOffsetMs": s.get("start_ms"), "text": s.get("text")} for s in (rows or [])]


def _cfg(**kw) -> bigquery.QueryJobConfig:
    ps = []
    for k, (typ, v) in kw.items():
        ps.append(bigquery.ArrayQueryParameter(k, typ, v) if isinstance(v, list) else bigquery.ScalarQueryParameter(k, typ, v))
    return bigquery.QueryJobConfig(query_parameters=ps)


def near(a: str, b: str, limit: int = 2) -> bool:
    """Within `limit` digit edits (change / add / drop / swap). Transcripts garble read-back numbers
    ("502-252-36203" for 502-523-6202, Dec 16), so a near miss on a number we reached is not a real No."""
    if a == b:
        return False
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if prev2 and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1] <= limit


def find_reached(bq: bigquery.Client, c: dict, at: datetime) -> tuple[list[str], str]:
    """-> (numbers we reached the homeowner on, how we linked them)."""
    ph = c["ph"]
    hit = {r["ph"] for r in bq.query(CONTACT_SQL, job_config=_cfg(at=("DATETIME", at), phs=("STRING", [ph]))).result()}
    if ph in hit:
        return [ph], "direct"
    if c.get("setter"):
        u = next(iter(bq.query(USER_SQL, job_config=_cfg(name=("STRING", c["setter"]))).result()), None)
        if u:
            rows = list(bq.query(SETTER_SQL, job_config=_cfg(user=("STRING", u["user"]), at=("DATETIME", at),
                                                             ph=("STRING", ph))).result())
            if rows:
                return [rows[0]["ph"]], "setter"
    fn, ln = c["first_name"].strip().lower(), c["last_name"].strip().lower()
    if fn and ln:
        others = [r["ph"] for r in bq.query(NAME_SQL, job_config=_cfg(fn=("STRING", fn), ln=("STRING", ln),
                                                                    at=("DATETIME", at), ph=("STRING", ph))).result() if r["ph"]]
        if others:
            hit = [r["ph"] for r in bq.query(CONTACT_SQL, job_config=_cfg(at=("DATETIME", at), phs=("STRING", others))).result()]
            if hit:
                return sorted(hit), "name"
    return [], "none"


def conversation(bq: bigquery.Client, phs: list[str], at: datetime, setter: str) -> list:
    cfg = _cfg(at=("DATETIME", at), phs=("STRING", phs))
    items: list[tuple[str, Any]] = []
    for r in bq.query(VICI_TX_SQL, job_config=cfg).result():
        items.append((r["d"], q.CallTranscript(str(r["recording_id"]), r["uniqueid"], r["d"], r["call_status"] or "",
                                               r["agent_name"] or "", r["list_name"] or "", int(r["length_in_sec"] or 0),
                                               _segs(r["segments"]), r["full_transcript"] or "")))
    for r in bq.query(GHL_TX_SQL, job_config=cfg).result():
        items.append((r["d"], q.CallTranscript(r["message_id"], "", r["d"], "GHL call", "", r["location_name"] or "",
                                               int(r["duration_seconds"] or 0), _segs(r["segments"]), r["transcript"] or "")))
    items.sort(key=lambda x: x[0])
    convo = [x[1] for x in items]
    msgs = [dict(m.items()) for m in bq.query(SMS_TX_SQL, job_config=cfg).result()]
    if any(m["direction"] == "inbound" for m in msgs):
        convo.append(q.SmsThread(phone_number=phs[0], setter_name=setter or "", account="",
                                 booked_at_et=at.strftime("%Y-%m-%d %H:%M:%S"), messages=msgs))
    return convo


def ask(text: str, model: str) -> dict:
    from openai import OpenAI
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": RUBRIC}, {"role": "user", "content": "# Conversation, oldest first\n\n" + text}],
        response_format={"type": "json_schema", "json_schema": {"name": "phone_check_v1", "strict": True, "schema": SCHEMA}},
        max_completion_tokens=6000, reasoning_effort="low",
    )
    raw = resp.choices[0].message.content if resp.choices else None
    if not raw:
        raise ValueError("model returned no content")
    return json.loads(re.search(r"\{.*\}", raw, re.S).group(0))


def check_one(bq: bigquery.Client, c: dict, model: str, scored_at: str) -> dict:
    at = c["createdOn"]
    P = c["ph"]
    base = {"lead_id": c["leadID"], "posted_phone": P, "booked_at": at.isoformat(), "setter": c.get("setter"),
            "campaign": c["campaign"], "model": None, "rubric_version": PHONE_VERSION, "scored_at": scored_at,
            "reached_phones": None, "link": None, "stated_phone": None, "phone_quote": None, "notes": None}
    if re.search(r"transfer", c["campaign"], re.I):
        return {**base, "phone_ok": "N/A", "phone_reason": "transfer", "needs_review": False, "review_reason": None,
                "notes": "eLocal transfer — not checked"}
    reached, link = find_reached(bq, c, at)
    base.update(reached_phones=",".join(reached) or None, link=link)
    stated, quote, notes = None, None, None
    if reached:
        convo = conversation(bq, reached, at, c.get("setter") or "")
        text = "\n\n".join(x.rendered(i + 1) for i, x in enumerate(convo))
        if text and PHONEISH.search(text):
            r = ask(text, model)
            base["model"] = model
            notes = r.get("notes")
            s = re.sub(r"\D", "", r.get("phone_said") or "")
            s = s[1:] if len(s) == 11 and s.startswith("1") else s
            if len(s) == 10:
                # the stated number must really be in the conversation (digits, in any formatting)
                digits = re.sub(r"\D", "", text)
                if s in digits or s[-7:] in digits:
                    stated, quote = s, r.get("phone_quote")
                else:
                    notes = f"model said {s} but it isn't in the transcript; ignored. " + (notes or "")
    base.update(stated_phone=stated, phone_quote=quote, notes=notes)
    if stated:
        if stated == P:
            ok, why = "Yes", "stated_match"
        elif near(stated, P) and P in reached:
            ok, why = "Unclear", "likely_mishear"
        else:
            ok, why = "No", "stated_different"
    elif not reached:
        ok, why = "Unclear", "no_call_found"
    elif P in reached:
        ok, why = "Yes", "reached_on_posted"
    else:
        ok, why = "No", "posted_not_reached"
    review = {"No": "posted phone doesn't match the homeowner's number",
              "Unclear": "check the phone by hand"}.get(ok)
    return {**base, "phone_ok": ok, "phone_reason": why, "needs_review": bool(review), "review_reason": review}


def ensure_table(bq: bigquery.Client) -> None:
    bq.query(TABLE_DDL).result()


def write(bq: bigquery.Client, rows: list[dict]) -> None:
    if not rows:
        return
    t = bq.get_table(PHONE_TABLE)
    bq.load_table_from_json(rows, t, job_config=bigquery.LoadJobConfig(
        schema=t.schema, write_disposition="WRITE_APPEND")).result()


def candidates(bq: bigquery.Client, batch: int) -> list[dict]:
    return [dict(r.items()) for r in bq.query(CANDIDATES_SQL, job_config=_cfg(
        **{"from": ("STRING", PHONE_FROM)}, waitHours=("INT64", PHONE_WAIT_HOURS), batch=("INT64", batch))).result()]


def run(bq: bigquery.Client, started: float, deadline_sec: int, model: str, log) -> int:
    """Check up to PHONE_BATCH bookings within the run's time budget. Returns failures."""
    if not PHONE_ENABLED:
        return 0
    ensure_table(bq)
    todo = candidates(bq, PHONE_BATCH)
    log("phone_check_candidates", count=len(todo))
    rows, failures = [], 0
    for c in todo:
        if time.time() - started > deadline_sec:
            log("phone_check_deadline", done=len(rows))
            break
        try:
            row = check_one(bq, c, model, datetime.now(timezone.utc).isoformat())
            rows.append(row)
            log("phone_checked", lead_id=c["leadID"], phone_ok=row["phone_ok"], reason=row["phone_reason"], link=row["link"])
        except Exception as e:  # retried next run
            failures += 1
            log("phone_check_failed", lead_id=c.get("leadID"), error=str(e)[:400])
    write(bq, rows)
    log("phone_check_completed", written=len(rows), failed=failures)
    return failures
