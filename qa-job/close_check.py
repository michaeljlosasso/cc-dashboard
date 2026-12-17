"""Pre Close + Call Close check (Manny, Dec 16 2026): did the setter say the account's Pre Close and
Call Close?

Fourth pass inside the `vicidial-appointment-qa` job, after the phone check. Starts from the
Leadspedia booking (affiliate 212) and reuses the phone check's way of finding the conversation
(posted number → setter's booking call → source lead by name), so a mistyped phone doesn't hide it.

Scripts come from GHL custom values (`ghl.vw_custom_values_location_view`, refreshed nightly):
`{{ custom_values.pre_close }}` and `{{ custom_values.call_close }}` for the booking's account. The
account is the Make setter feed's `account` (it matches the GHL account name exactly), else the
VICIdial list name of the booking call. Merge tags inside a script ({{ custom_values.confirmation_person }})
are filled from the same account. The script text used is saved on every row, because GHL only keeps
the current version.

The model splits each script into its must-say points (facts and asks, not pleasantries) and checks
each against the conversation; paraphrase counts. Each point said needs a quote that is really in the
transcript, or it counts as not said. Grade per script: every point = Yes, some = Partial, none = No.
N/A: no script for the account, the Pre Close field holds a note to the setter rather than a line to say,
eLocal transfer, or no conversation found. Text bookings are scored on the text thread (setter and bot
messages count; automatic workflow texts don't).

Writes leads.appointment_close_qa (latest scored_at per lead_id wins). Display only — no pay.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone

from google.cloud import bigquery

import phone_check as pc
import qa_scorer as q

PROJECT = os.environ.get("GCP_PROJECT", "ll-media-project")
CLOSE_TABLE = f"{PROJECT}.leads.appointment_close_qa"
CLOSE_ENABLED = os.environ.get("CLOSE_ENABLED", "1") == "1"
CLOSE_FROM = os.environ.get("CLOSE_FROM", "2026-12-14")
CLOSE_BATCH = int(os.environ.get("CLOSE_BATCH", "20"))
CLOSE_WAIT_HOURS = int(os.environ.get("CLOSE_WAIT_HOURS", "3"))
CLOSE_VERSION = "close-v1.1"  # v1.1: no Call Close in GHL = "Missing"
GRADES = ["Yes", "Partial", "No", "N/A"]   # + "Missing" (set in code): no Call Close in GHL for the account

TABLE_DDL = f"""
CREATE TABLE IF NOT EXISTS `{CLOSE_TABLE}` (
  lead_id STRING, booked_at DATETIME, setter STRING, account STRING, channel STRING, link STRING,
  pre_close STRING, pre_script STRING, pre_points STRING,
  call_close STRING, call_script STRING, call_points STRING,
  needs_review BOOL, review_reason STRING, notes STRING,
  model STRING, rubric_version STRING, scored_at TIMESTAMP
)"""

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
m AS (
  SELECT RIGHT(REGEXP_REPLACE(phone, r'\\D', ''), 10) AS ph, setter, account, set_at FROM `{PROJECT}.leads.appt_setter_map`
)
SELECT b.*, m.setter, m.account
FROM b
LEFT JOIN m ON m.ph = b.ph
  AND ABS(TIMESTAMP_DIFF(m.set_at, TIMESTAMP(b.createdOn, 'America/New_York'), HOUR)) <= 48
LEFT JOIN (SELECT DISTINCT lead_id FROM `{CLOSE_TABLE}`) done ON done.lead_id = b.leadID
WHERE done.lead_id IS NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY b.leadID
  ORDER BY ABS(TIMESTAMP_DIFF(m.set_at, TIMESTAMP(b.createdOn, 'America/New_York'), MINUTE))) = 1
ORDER BY b.createdOn DESC
LIMIT @batch
"""

# Every custom value of every live account: {normalised account name: {key: value}}.
VALUES_SQL = f"""
SELECT location_name, custom_value_key, IFNULL(custom_value_value, '') AS v
FROM `{PROJECT}.ghl.vw_custom_values_location_view`
WHERE NOT STARTS_WITH(location_name, 'OLD') AND NOT STARTS_WITH(location_name, 'ARCHIVE')
"""

RUBRIC = """# Pre Close and Call Close check

You get the PRE CLOSE and CALL CLOSE scripts for one client account, and the conversation in which a
setter booked an appointment for that client (calls and/or a text thread, oldest first). Transcripts
are machine-made and speaker labels are voices, not roles. In a text thread, only SETTER and BOT
messages are ours to grade; AUTO messages are automatic and never count.

For EACH script:
1. If the script is empty, or it is a note to the setter rather than something to say or ask
   (for example "No confirmation call for Same Day / Next Day"), return grade "N/A" and no points.
2. Otherwise split it into its must-say POINTS: the facts and asks the homeowner has to hear. Leave out
   pleasantries ("Great!", "Ok", "Sound good?"). Usually 2 to 5 points. Examples:
   - "We've got you all set for [DATE] & [TIME]" → "confirms the appointment date and time"
   - "Sam will give a quick call or text before" → "Sam will call or text before the appointment"
   - "We just ask that you please answer or reply to confirm" → "asks them to answer / reply to confirm"
   - "a flat $500 off for anyone who answers that confirmation call" → "$500 off for answering the confirmation call"
   - Pre Close "Did you have a budget in mind? (If under $8,000: our projects start around $8,000...)"
     → "asks about their budget" and, only if their budget is under $8,000 or unsure, "says projects start around $8,000"
     (a conditional point the situation never called for counts as said).
3. For each point decide if the setter (or our text bot) got it across at any point in the conversation.
   Meaning counts, not exact words: "my expert Sam will give you a call" covers "Sam will call or text".
   A name or number in the script must be there (a named person said as "our expert" is NOT said; a
   "617 number" left out is NOT said). Square-bracket placeholders ([DATE], [TIME], [confirmation_person])
   are details filled in on the call: a blank name placeholder means the role alone counts
   ("our estimate coordinator will call"). Something the homeowner says doesn't count.
   For each point said, copy the setter's exact words as the quote (no speaker labels). If not said, quote null.
4. grade: "Yes" if every point was said, "Partial" if some, "No" if none.

If there is no real conversation with the homeowner (voicemail, wrong person), grade both "N/A" and say why in notes.
"""

POINT = {"type": "object", "additionalProperties": False,
         "properties": {"point": {"type": "string"}, "said": {"type": "boolean"}, "quote": {"type": ["string", "null"]}},
         "required": ["point", "said", "quote"]}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "pre_close": {"type": "string", "enum": GRADES}, "pre_points": {"type": "array", "items": POINT},
        "call_close": {"type": "string", "enum": GRADES}, "call_points": {"type": "array", "items": POINT},
        "notes": {"type": ["string", "null"]},
    },
    "required": ["pre_close", "pre_points", "call_close", "call_points", "notes"],
}


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def load_values(bq: bigquery.Client) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for r in bq.query(VALUES_SQL).result():
        key = re.sub(r"\s", "", r["custom_value_key"] or "")
        out.setdefault(norm(r["location_name"]), {})[key] = r["v"]
    return out


def fill(script: str, values: dict[str, str]) -> str:
    """Fill {{custom_values.x}} merge tags from the same account; an empty one is left as [x]."""
    def rep(m):
        k = re.sub(r"\s", "", m.group(0))
        v = (values.get(k) or "").strip()
        return v or "[" + m.group(1) + "]"
    return re.sub(r"\{\{\s*custom_values\.([a-z0-9_]+)\s*\}\}", rep, script or "", flags=re.I).strip()


def account_for(c: dict, convo: list, values: dict) -> str | None:
    if c.get("account") and norm(c["account"]) in values:
        return c["account"]
    for x in convo:                       # VICIdial list name of a call ("Windows  Doors Store")
        n = getattr(x, "list_name", "") or ""
        if n and norm(n) in values:
            return n
    return c.get("account")


def ask(pre: str, call: str, text: str, model: str) -> dict:
    from openai import OpenAI
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    user = (f"PRE CLOSE SCRIPT:\n{pre or '(none)'}\n\nCALL CLOSE SCRIPT:\n{call or '(none)'}\n\n"
            f"# Conversation, oldest first\n\n{text}")
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": RUBRIC}, {"role": "user", "content": user}],
        response_format={"type": "json_schema", "json_schema": {"name": "close_check_v1", "strict": True, "schema": SCHEMA}},
        max_completion_tokens=8000, reasoning_effort="medium",
    )
    raw = resp.choices[0].message.content if resp.choices else None
    if not raw:
        raise ValueError("model returned no content")
    return json.loads(re.search(r"\{.*\}", raw, re.S).group(0))


def regrade(grade: str, points: list[dict], text: str) -> tuple[str, list[dict], int]:
    """A point only counts as said if its quote is really in the transcript; grade from the points."""
    if grade == "N/A" or not points:
        return ("N/A" if grade == "N/A" or not points else grade), [], 0
    dropped = 0
    for p in points:
        if p.get("said") and not (p.get("quote") and q.quote_in_transcript(p["quote"], text)):
            p["said"], p["unverified"] = False, True
            dropped += 1
    n = sum(1 for p in points if p.get("said"))
    return ("Yes" if n == len(points) else "Partial" if n else "No"), points, dropped


def check_one(bq: bigquery.Client, c: dict, values: dict, model: str, scored_at: str) -> dict:
    at = c["createdOn"]
    row = {"lead_id": c["leadID"], "booked_at": at.isoformat(), "setter": c.get("setter"), "account": c.get("account"),
           "channel": None, "link": None, "pre_close": "N/A", "pre_script": None, "pre_points": None,
           "call_close": "N/A", "call_script": None, "call_points": None, "needs_review": False, "review_reason": None,
           "notes": None, "model": None, "rubric_version": CLOSE_VERSION, "scored_at": scored_at}
    if re.search(r"transfer", c["campaign"], re.I):
        return {**row, "notes": "eLocal transfer — no close to check"}
    reached, link = pc.find_reached(bq, c, at)
    row["link"] = link
    convo = pc.conversation(bq, reached, at, c.get("setter") or "") if reached else []
    if not convo:
        return {**row, "notes": "no call or text thread found"}
    row["channel"] = "call" if any(isinstance(x, q.CallTranscript) for x in convo) else "text"
    acct = account_for(c, convo, values)
    row["account"] = acct
    vals = values.get(norm(acct or ""), {})
    pre = fill(vals.get("{{custom_values.pre_close}}", ""), vals)
    call = fill(vals.get("{{custom_values.call_close}}", ""), vals)
    row["pre_script"], row["call_script"] = pre or None, call or None
    # Manny, Dec 16: an account with no Call Close in GHL shows "Missing" (fix the script), not N/A.
    missing = "Missing" if not call else None
    if not pre and not call:
        return {**row, "call_close": "Missing", "notes": f"no Call Close in GHL for {acct or 'this account'}"}
    text = "\n\n".join(x.rendered(i + 1) for i, x in enumerate(convo))
    r = ask(pre, call, text, model)
    row["model"] = model
    pg, pp, d1 = regrade(r["pre_close"] if pre else "N/A", r.get("pre_points") or [], text)
    cg, cp, d2 = regrade(r["call_close"] if call else "N/A", r.get("call_points") or [], text)
    cg = missing or cg
    review = "quote not found in transcript" if (d1 or d2) else None
    return {**row, "pre_close": pg, "pre_points": json.dumps(pp) if pp else None,
            "call_close": cg, "call_points": json.dumps(cp) if cp else None,
            "needs_review": bool(review), "review_reason": review, "notes": r.get("notes")}


def write(bq: bigquery.Client, rows: list[dict]) -> None:
    if not rows:
        return
    t = bq.get_table(CLOSE_TABLE)
    bq.load_table_from_json(rows, t, job_config=bigquery.LoadJobConfig(
        schema=t.schema, write_disposition="WRITE_APPEND")).result()


def candidates(bq: bigquery.Client, batch: int) -> list[dict]:
    return [dict(r.items()) for r in bq.query(CANDIDATES_SQL, job_config=pc._cfg(
        **{"from": ("STRING", CLOSE_FROM)}, waitHours=("INT64", CLOSE_WAIT_HOURS), batch=("INT64", batch))).result()]


def run(bq: bigquery.Client, started: float, deadline_sec: int, model: str, log) -> int:
    if not CLOSE_ENABLED:
        return 0
    bq.query(TABLE_DDL).result()
    todo = candidates(bq, CLOSE_BATCH)
    log("close_check_candidates", count=len(todo))
    if not todo:
        return 0
    values = load_values(bq)
    rows, failures = [], 0
    for c in todo:
        if time.time() - started > deadline_sec:
            log("close_check_deadline", done=len(rows))
            break
        try:
            row = check_one(bq, c, values, model, datetime.now(timezone.utc).isoformat())
            rows.append(row)
            log("close_checked", lead_id=c["leadID"], pre=row["pre_close"], call=row["call_close"], account=row["account"])
        except Exception as e:
            failures += 1
            log("close_check_failed", lead_id=c.get("leadID"), error=str(e)[:400])
    write(bq, rows)
    log("close_check_completed", written=len(rows), failed=failures)
    return failures
