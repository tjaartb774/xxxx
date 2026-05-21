"""Extract mandate fields + parse company-specific requirement docs via Claude."""
import os
import json
import anthropic
from datetime import datetime

# Single source of truth for which Claude model to use across all extract calls.
# Override via CLAUDE_MODEL env var to switch without redeploying code (e.g. when
# a model is deprecated or you want to A/B test a newer model).
# v5.1.6: Default switched to Opus 4.7 for stricter literal-extraction behaviour
# (it follows the "extract verbatim, never auto-correct" instruction much more
# reliably than Sonnet 4.6, which silently fixed bad SA ID checksums in testing).
# Cost is ~1.67x Sonnet 4.6 ($5/$25 vs $3/$15 per million tokens) but extraction
# accuracy on edge cases is significantly higher. Customers can override to
# claude-sonnet-4-6 via env var if they want the cheaper option.
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-7")

DEFAULT_FIELDS = [
    {"key": "account_holder_name", "label": "Account holder name"},
    {"key": "id_number",           "label": "ID number"},
    {"key": "bank",                "label": "Bank"},
    {"key": "branch_code",         "label": "Branch code"},
    {"key": "account_number",      "label": "Account number"},
    {"key": "beneficiary_name",    "label": "Beneficiary name"},
    {"key": "abbreviated_name",    "label": "Abbreviated / short name"},
    {"key": "amount",              "label": "Amount"},
    {"key": "deduction_date",      "label": "Deduction date"},
    {"key": "frequency",           "label": "Frequency"},
]

DEFAULT_VOICE_CHECKLIST = [
    {"key": "consultant_name",              "label": "Consultant name stated"},
    {"key": "company_name",                 "label": "Company name stated"},
    {"key": "recording_disclosure",         "label": "Recording disclosure confirmed"},
    {"key": "purpose_explained",            "label": "Purpose of call explained"},
    {"key": "client_consent_yes",           "label": "Client consent (Yes) recorded"},
    {"key": "full_name_confirmed",          "label": "Full name stated and confirmed"},
    {"key": "id_confirmed",                 "label": "ID number stated"},
    {"key": "bank_name_stated",             "label": "Bank name stated"},
    {"key": "account_number_stated",        "label": "Account number stated"},
    {"key": "account_holder_confirmed",     "label": "Client is account holder confirmed"},
    {"key": "amount_stated",                "label": "Amount clearly stated"},
    {"key": "frequency_stated",             "label": "Frequency stated"},
    {"key": "action_date_stated",           "label": "Action / first debit date stated"},
    {"key": "abbreviated_name_confirmed",   "label": "Abbreviated name confirmed"},
    {"key": "authorisation_given",          "label": "Authorisation to debit given"},
    {"key": "amount_not_exceed_obligation", "label": "Amount will not exceed obligation"},
    {"key": "start_date_confirmed",         "label": "Start date confirmed"},
    {"key": "cancellation_terms_explained", "label": "Cancellation terms explained"},
    {"key": "public_holiday_clause",        "label": "Public holiday adjustment explained"},
    {"key": "cession_clause",               "label": "Cession / assignment clause mentioned"},
    {"key": "final_verbal_consent",         "label": "Final verbal consent (Yes)"},
    {"key": "no_ambiguity",                 "label": "No ambiguity in responses"},
]

DEFAULT_WRITTEN_CHECKLIST = [
    {"key": "account_holder_name",   "label": "Account holder name present"},
    {"key": "id_number",             "label": "ID number present"},
    {"key": "bank",                  "label": "Bank name present"},
    {"key": "branch_code",           "label": "Branch code present"},
    {"key": "account_number",        "label": "Account number present"},
    {"key": "beneficiary_name",      "label": "Beneficiary name present"},
    {"key": "abbreviated_name",      "label": "Abbreviated name present"},
    {"key": "amount",                "label": "Amount present"},
    {"key": "deduction_date",        "label": "Deduction date present"},
    {"key": "declaration_clause",    "label": "Declaration clause present"},
    {"key": "signed",                "label": "Document signed"},
    {"key": "authorisation_wording", "label": "Authorisation wording correct"},
    {"key": "cancellation_clause",   "label": "Cancellation clause present"},
    {"key": "public_holiday_clause", "label": "Public holiday clause present"},
    {"key": "cession_clause",        "label": "Cession clause present"},
]


def _client(api_key: str | None = None):
    """Create an Anthropic client. If api_key is provided, use it (BYOK).
    Otherwise fall back to the ANTHROPIC_API_KEY env var (managed mode)."""
    return anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))


def extract_mandate_fields(content: str, source_type: str = "voice",
                            requirement: dict | None = None,
                            api_key: str | None = None) -> dict:
    """Extract fields and run compliance checks. If a custom requirement is given, use it."""
    fields_spec = (requirement or {}).get("fields_json") or DEFAULT_FIELDS
    voice_spec  = (requirement or {}).get("voice_checklist_json") or DEFAULT_VOICE_CHECKLIST
    written_spec = (requirement or {}).get("written_checklist_json") or DEFAULT_WRITTEN_CHECKLIST

    fields_block = "\n".join(f'    "{f["key"]}": {{"present": true/false, "value": "...", "confidence": "high/medium/low"}}' for f in fields_spec)
    voice_block  = "\n".join(f'    "{f["key"]}": {{"present": true/false, "note": "..."}}' for f in voice_spec)
    written_block = "\n".join(f'    "{f["key"]}": {{"present": true/false, "note": "..."}}' for f in written_spec)

    fields_descriptions = "\n".join(f'- {f["key"]}: {f["label"]}' for f in fields_spec)
    voice_descriptions = "\n".join(f'- {f["key"]}: {f["label"]}' for f in voice_spec)
    written_descriptions = "\n".join(f'- {f["key"]}: {f["label"]}' for f in written_spec)

    prompt = f"""You are a South African debit order mandate compliance officer.

Source type: {source_type}
Content:
\"\"\"
{content[:10000]}
\"\"\"

Extract these fields:
{fields_descriptions}

Voice mandate checklist items:
{voice_descriptions}

Written mandate checklist items:
{written_descriptions}

CRITICAL EXTRACTION RULES — read carefully before extracting any field:

1. EXTRACT VERBATIM. Copy the value EXACTLY as it appears in the document — character for character, including any typos, spaces, or formatting. NEVER "fix", "correct", or "normalise" any value. If a number looks wrong, extract it as-shown — validation happens later in a separate step.

   This rule is ABSOLUTE. It applies even when:
   • A number's checksum looks wrong to you
   • A number appears to have a typo
   • A value seems implausible
   • You "know" what the correct value should be from training data
   
   In all such cases, extract the value EXACTLY as shown and let downstream validation flag the issue.

   ⚠ WORKED EXAMPLE — VERY IMPORTANT:
   
   Document text reads: "T. Mabaso (ID: 9906305123097)"
   
   ✓ CORRECT extraction → id_number.value = "9906305123097"
   ✗ WRONG extraction  → id_number.value = "9906305123085"  (this is auto-correction — DO NOT DO THIS)
   ✗ WRONG extraction  → id_number.value = "9906305123080"  (this is auto-correction — DO NOT DO THIS)
   
   Even though the checksum digit 7 produces a Luhn-invalid ID, you MUST extract the literal characters from the document. Do not change a single digit. The validation layer will catch the bad checksum and flag it. Your job is extraction, not correction.

2. SOUTH AFRICAN ID NUMBER — look in ALL of these locations:
   • A dedicated row labelled "ID Number", "South African ID Number", "RSA ID Number", "Identity Number", "ID No.", or similar — typically appears in Section A between the Address and Bank fields. THIS IS THE MOST COMMON LOCATION on PASA/SANRAL-format mandates.
   • Inline with the holder name, e.g. "John Smith (ID: 8501015555088)" or "Jane Doe, ID 8501015555088"
   • In a separate FICA / KYC / verification section
   • In any field where a 13-digit number appears that matches the SA ID format (YYMMDDgggg08C)
   
   If you find a 13-digit SA ID anywhere in the document, extract it EXACTLY as shown. Only mark id_number as not present (present:false, value:null) if there is genuinely NO 13-digit SA ID anywhere in the content. NEVER invent or guess an ID. NEVER change a single digit of the extracted ID.

3. AMOUNT — extract the value as it appears in the structured/labelled "Amount" field. If the document also contains a contradictory amount in body prose or a clarifying note, set confidence to "low" and add a flag describing the discrepancy — but the extracted value should be the one in the Amount field.

4. BRANCH CODE — only extract if explicitly written in the document. NEVER infer a branch code from the bank name (e.g. don't write "470010" just because the bank says "Capitec"). If the branch field is blank/empty, mark present:false.

5. ABBREVIATED NAME — this is a separate field from the formal beneficiary name. On SANRAL/PASA mandates it appears as "Abbreviated Name as Registered with the Bank". Extract whatever short form is in that field, even if it differs from how you'd abbreviate the formal name.

6. NAMES — preserve case, particles, and abbreviations exactly. "JL v.d. Merwe" stays as "JL v.d. Merwe". Do not expand to "JL van der Merwe" or normalise to "JL Merwe".

Respond ONLY with valid JSON — no markdown, no backticks:

{{
  "fields": {{
{fields_block}
  }},
  "voice_checklist": {{
{voice_block}
  }},
  "written_checklist": {{
{written_block}
  }},
  "overall_verdict": "COMPLIANT" or "NON-COMPLIANT" or "INCOMPLETE",
  "compliance_score": <integer 0-100>,
  "flags": ["specific issues"],
  "summary": "2-3 sentence plain English compliance summary"
}}

For voice mandates focus on voice_checklist; for PDF/written focus on written_checklist; populate both."""

    try:
        msg = _client(api_key).messages.create(
            model=CLAUDE_MODEL,
            max_tokens=2500,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = msg.content[0].text.strip().replace("```json", "").replace("```", "").strip()
        parsed = json.loads(raw)

        parsed["processed_at"] = datetime.utcnow().isoformat() + "Z"
        parsed["source_type"] = source_type

        f = parsed.get("fields", {})
        parsed["fields_present"] = sum(1 for v in f.values() if v.get("present"))
        parsed["fields_total"] = len(fields_spec)

        # Echo specs so frontend can render labels
        parsed["fields_spec"] = fields_spec
        parsed["voice_checklist_spec"] = voice_spec
        parsed["written_checklist_spec"] = written_spec

        # Defensive cross-check: confirm the AI's extracted values appear verbatim
        # in the source content. Catches the auto-correction failure mode where
        # the AI silently changes a digit to "fix" a perceived typo. Runs BEFORE
        # validation so a mismatch is flagged regardless of Luhn outcome.
        from validation import apply_extraction_cross_check, apply_post_extraction_validation
        parsed = apply_extraction_cross_check(parsed, source_content=content)
        parsed = apply_post_extraction_validation(parsed)

        return parsed

    except json.JSONDecodeError as e:
        return _err(f"Failed to parse Claude response: {e}", fields_spec)
    except Exception as e:
        return _err(str(e), fields_spec)


def _err(msg: str, fields_spec: list) -> dict:
    return {
        "overall_verdict": "ERROR", "compliance_score": 0, "flags": [msg],
        "summary": f"Processing error: {msg}",
        "fields": {f["key"]: {"present": False, "value": None, "confidence": "low"} for f in fields_spec},
        "voice_checklist": {}, "written_checklist": {},
        "fields_spec": fields_spec, "voice_checklist_spec": [], "written_checklist_spec": [],
        "processed_at": datetime.utcnow().isoformat() + "Z",
        "fields_present": 0, "fields_total": len(fields_spec),
    }


def generate_requirements_from_doc(raw_text: str, api_key: str | None = None) -> dict:
    """Send a requirement spec doc to Claude — return structured fields and checklists."""
    prompt = f"""You are designing a debit order mandate compliance schema.

Read this requirements specification document and extract:
1. The list of mandate fields that need to be checked (e.g. account holder, ID, amount).
2. The voice mandate compliance checklist items (things the call recording must contain).
3. The written mandate compliance checklist items (clauses the document must contain).

Document:
\"\"\"
{raw_text[:15000]}
\"\"\"

Respond ONLY with valid JSON — no markdown, no backticks:

{{
  "fields": [
    {{"key": "snake_case_key", "label": "Human readable label"}},
    ...
  ],
  "voice_checklist": [
    {{"key": "snake_case_key", "label": "Item description"}},
    ...
  ],
  "written_checklist": [
    {{"key": "snake_case_key", "label": "Item description"}},
    ...
  ]
}}

Use snake_case for keys. Be comprehensive — extract every field and clause mentioned."""

    try:
        msg = _client(api_key).messages.create(
            model=CLAUDE_MODEL,
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = msg.content[0].text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception as e:
        return {"fields": DEFAULT_FIELDS, "voice_checklist": DEFAULT_VOICE_CHECKLIST,
                "written_checklist": DEFAULT_WRITTEN_CHECKLIST, "error": str(e)}

# ── Multi-mandate detection ────────────────────────────────────
DETECT_PROMPT = """You are analyzing a debit-order mandate document or voice transcript. Determine how many DISTINCT mandates it contains.

A "distinct mandate" means a separate authorisation for a different account holder, OR a clearly different debit instruction (different amounts, dates, beneficiaries) for the same person treated as a separate mandate.

Return ONLY this JSON, no other text:
{
  "count": <integer 1-50>,
  "boundaries": [
    {"position": 1, "identifier": "<account holder name or first few words>", "marker": "<page X-Y or starts with...>"},
    ...
  ],
  "confidence": "high" | "medium" | "low",
  "notes": "<brief explanation>"
}

If the file is a single mandate, return count=1 with one boundary entry.
If you cannot determine, return count=1 with confidence=low.

Document/transcript:
"""

def detect_mandate_count(text: str, api_key: str | None = None) -> dict:
    """Single-call mandate count detection. Returns {count, boundaries, confidence, notes}."""
    if not text or len(text.strip()) < 20:
        return {"count": 1, "boundaries": [{"position": 1, "identifier": "single", "marker": "n/a"}], "confidence": "low", "notes": "Empty or very short input"}

    try:
        client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        msg = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1500,
            messages=[{"role": "user", "content": DETECT_PROMPT + text[:30000]}],
        )
        raw = msg.content[0].text.strip()
        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"): raw = raw[4:]
            raw = raw.strip()
        result = json.loads(raw)
        count = max(1, min(50, int(result.get("count", 1))))
        boundaries = result.get("boundaries", [])
        if not boundaries:
            boundaries = [{"position": i+1, "identifier": f"mandate_{i+1}", "marker": "n/a"} for i in range(count)]
        return {
            "count": count,
            "boundaries": boundaries[:count],
            "confidence": result.get("confidence", "medium"),
            "notes": result.get("notes", ""),
        }
    except Exception as e:
        # Conservative fallback — treat as single mandate
        return {"count": 1, "boundaries": [{"position": 1, "identifier": "single", "marker": "n/a"}], "confidence": "low", "notes": f"Detection failed: {e}"}


SPLIT_PROMPT = """You are splitting a document containing multiple debit-order mandates into separate text blocks.

There are {count} mandates total. Return ONLY a JSON array, one entry per mandate, in order:
[
  {{"position": 1, "identifier": "<account holder>", "text": "<full text of mandate 1, complete and self-contained>"}},
  {{"position": 2, "identifier": "<account holder>", "text": "<full text of mandate 2>"}},
  ...
]

Each "text" should contain ALL information for that mandate (account details, amounts, dates, declarations, signatures) — enough to verify it independently. Include relevant boilerplate/declaration text with each mandate.

Document:
"""

def split_into_mandates(text: str, count: int, api_key: str | None = None) -> list[dict]:
    """Ask Claude to split a multi-mandate doc into individual mandate texts. Returns list of {position, identifier, text}."""
    if count <= 1:
        return [{"position": 1, "identifier": "single", "text": text}]

    try:
        client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        msg = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=15000,
            messages=[{"role": "user", "content": SPLIT_PROMPT.format(count=count) + text[:50000]}],
        )
        raw = msg.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"): raw = raw[4:]
            raw = raw.strip()
        result = json.loads(raw)
        if not isinstance(result, list) or len(result) == 0:
            raise ValueError("Empty split result")
        return result
    except Exception as e:
        # Fallback — return original as single chunk so downstream still works
        return [{"position": 1, "identifier": "split_failed", "text": text, "error": str(e)}]
