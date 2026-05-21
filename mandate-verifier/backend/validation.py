"""Validation rules applied AFTER AI extraction.

The AI extracts values verbatim from the document. This module then runs
deterministic checks on those values:
  - SA ID number: 13 digits, valid Luhn checksum, plausible date of birth
  - Account number: digits-only, plausible length per bank
  - Branch code: exists in SA universal-branch-code registry, matches bank

These checks run on every verification regardless of which ruleset is active —
they're FICA/KYC fundamentals that apply to all SA debit orders.
"""
from __future__ import annotations
import re
from datetime import date


_DIGITS_ONLY = re.compile(r"\d{13}")


# SA universal branch codes — every major bank has a single "universal" code
# that works for any of their branches. Source: PASA / Bankserv directory.
# Keys are the canonical bank names; values are dicts with code + alternates
# (common abbreviations and variants customers actually write).
SA_BANK_BRANCH_CODES = {
    "capitec": {
        "universal_code": "470010",
        "name_aliases": ["capitec", "capitec bank", "capitec bank limited", "capitec bk"],
        "account_length_range": (10, 12),  # Capitec accounts are typically 11 digits
    },
    "fnb": {
        "universal_code": "250655",
        "name_aliases": ["fnb", "first national bank", "first national", "fnb bank"],
        "account_length_range": (9, 11),
    },
    "standard_bank": {
        "universal_code": "051001",
        "name_aliases": ["standard bank", "std bank", "standardbank", "standard"],
        "account_length_range": (9, 11),
    },
    "absa": {
        "universal_code": "632005",
        "name_aliases": ["absa", "absa bank", "amalgamated banks of south africa"],
        "account_length_range": (9, 11),
    },
    "nedbank": {
        "universal_code": "198765",
        "name_aliases": ["nedbank", "ned bank", "nedbank limited"],
        "account_length_range": (10, 11),
    },
    "investec": {
        "universal_code": "580105",
        "name_aliases": ["investec", "investec bank", "investec private bank", "investec private"],
        "account_length_range": (10, 12),
    },
    "african_bank": {
        "universal_code": "430000",
        "name_aliases": ["african bank", "african bank limited"],
        "account_length_range": (9, 11),
    },
    "tymebank": {
        "universal_code": "678910",
        "name_aliases": ["tymebank", "tyme bank", "tyme"],
        "account_length_range": (10, 12),
    },
    "discovery_bank": {
        "universal_code": "679000",
        "name_aliases": ["discovery bank"],
        "account_length_range": (10, 12),
    },
    "bank_zero": {
        "universal_code": "888000",
        "name_aliases": ["bank zero", "bankzero"],
        "account_length_range": (10, 12),
    },
}

# Reverse lookup: branch code → bank info. Populated below.
_BRANCH_TO_BANK = {info["universal_code"]: bank for bank, info in SA_BANK_BRANCH_CODES.items()}


def _normalise_bank_name(name: str | None) -> str | None:
    """Match a free-text bank name to a canonical key in SA_BANK_BRANCH_CODES.
    Returns the canonical key (e.g. 'capitec') or None if no match."""
    if not name:
        return None
    n = name.strip().lower()
    for canonical, info in SA_BANK_BRANCH_CODES.items():
        for alias in info["name_aliases"]:
            if alias == n or alias in n:
                return canonical
    return None


def _luhn_check(digits: str) -> bool:
    """SA Home Affairs ID checksum: every 2nd digit doubled, sum mod 10 == 0.

    Algorithm (per Home Affairs spec):
      For each digit at odd 0-indexed position (1, 3, 5, ..., 11), double it;
      if the doubled value > 9, subtract 9. Add to running total.
      For each digit at even position (0, 2, ..., 10, 12), add as-is.
      The full 13-digit number is valid if total % 10 == 0.
    """
    if len(digits) != 13 or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _plausible_dob(digits: str) -> tuple[bool, str | None]:
    """Verify YYMMDD prefix decodes to a real date and a reasonable birth year.

    Returns (is_plausible, reason_if_not).
    """
    if len(digits) < 6 or not digits[:6].isdigit():
        return False, "First 6 characters are not a valid YYMMDD date"
    yy = int(digits[0:2])
    mm = int(digits[2:4])
    dd = int(digits[4:6])

    # Best-guess century: SA IDs cover births from ~1900 to current year.
    # Use a 110-year sliding window: anyone alive today is at most ~110.
    today = date.today()
    current_yy = today.year % 100
    if yy <= current_yy:
        full_year = 2000 + yy
    else:
        full_year = 1900 + yy

    try:
        date(full_year, mm, dd)
    except ValueError:
        return False, f"Date {full_year:04d}-{mm:02d}-{dd:02d} is not a real calendar date"

    age = today.year - full_year
    if age < 0:
        return False, f"Birth year {full_year} is in the future"
    if age > 120:
        return False, f"Birth year {full_year} implies an implausible age ({age})"

    return True, None


def validate_sa_id(value: str | None) -> dict:
    """Run all SA ID checks. Returns:
    {
        "valid": bool,
        "issues": [list of human-readable problems],
        "normalised": "13-digit string" | None,
    }
    """
    if not value:
        return {"valid": False, "issues": ["No ID number provided"], "normalised": None}

    # Strip whitespace and dashes that some forms include
    cleaned = re.sub(r"[\s\-]", "", str(value))

    issues = []

    # Length / digit-only check
    if not cleaned.isdigit():
        issues.append("ID number contains non-digit characters")
        return {"valid": False, "issues": issues, "normalised": None}

    if len(cleaned) != 13:
        issues.append(f"ID number must be 13 digits (got {len(cleaned)})")
        return {"valid": False, "issues": issues, "normalised": None}

    # Date of birth check
    dob_ok, dob_reason = _plausible_dob(cleaned)
    if not dob_ok:
        issues.append(f"Date of birth invalid: {dob_reason}")

    # Citizenship digit (position 10): 0=SA citizen, 1=permanent resident
    citizen_digit = cleaned[10]
    if citizen_digit not in ("0", "1"):
        issues.append(f"Citizenship digit at position 11 must be 0 or 1 (got {citizen_digit})")

    # Luhn checksum
    if not _luhn_check(cleaned):
        issues.append("Checksum (Luhn) digit is invalid — this ID number is mathematically incorrect")

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "normalised": cleaned,
    }


def validate_account_number(value: str | None, bank_name: str | None = None) -> dict:
    """Validate a SA bank account number.

    SA account numbers do NOT have a checksum, but we can check:
      - Length is plausible (8-13 digits)
      - Contains only digits (after stripping whitespace/dashes)
      - If the bank is known, length matches that bank's typical range

    Returns same shape as validate_sa_id.
    """
    if not value:
        return {"valid": False, "issues": ["No account number provided"], "normalised": None}

    cleaned = re.sub(r"[\s\-]", "", str(value))

    issues = []

    if not cleaned.isdigit():
        issues.append("Account number contains non-digit characters")
        return {"valid": False, "issues": issues, "normalised": None}

    # Loose plausibility — SA accounts are 8-13 digits across all banks
    if len(cleaned) < 8 or len(cleaned) > 13:
        issues.append(f"Account number length is unusual ({len(cleaned)} digits) — SA accounts are typically 8-13 digits")

    # Tighter check if we know the bank
    canonical_bank = _normalise_bank_name(bank_name)
    if canonical_bank:
        info = SA_BANK_BRANCH_CODES[canonical_bank]
        min_len, max_len = info["account_length_range"]
        if len(cleaned) < min_len or len(cleaned) > max_len:
            issues.append(
                f"Account number length ({len(cleaned)} digits) is unusual for {canonical_bank} "
                f"(typically {min_len}-{max_len} digits) — please verify"
            )

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "normalised": cleaned,
    }


def validate_branch_code(value: str | None, bank_name: str | None = None) -> dict:
    """Validate a SA branch code.

    Checks:
      - Is exactly 6 digits
      - Exists in the SA universal branch code registry
      - If the bank is also known, the code matches that bank's universal code

    Returns same shape as validate_sa_id.
    """
    if not value:
        return {"valid": False, "issues": ["No branch code provided"], "normalised": None}

    # Branch codes can be written as "Capitec / 470010" or just "470010".
    # Extract the 6-digit code if embedded.
    raw = str(value).strip()
    match = re.search(r"\b\d{6}\b", raw)
    if not match:
        return {
            "valid": False,
            "issues": [f"Could not find a 6-digit branch code in '{raw}'"],
            "normalised": None,
        }
    cleaned = match.group(0)

    issues = []

    # Is it a known universal branch code?
    matched_bank = _BRANCH_TO_BANK.get(cleaned)
    if not matched_bank:
        issues.append(
            f"Branch code {cleaned} is not a recognised SA universal branch code "
            "— please verify against the bank's published code"
        )

    # If we know the stated bank, check the code matches
    canonical_bank = _normalise_bank_name(bank_name)
    if canonical_bank and matched_bank and canonical_bank != matched_bank:
        issues.append(
            f"Branch code {cleaned} belongs to {matched_bank.upper()}, "
            f"but the stated bank is {canonical_bank.upper()} — possible typo"
        )

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "normalised": cleaned,
    }


def apply_extraction_cross_check(parsed: dict, source_content: str) -> dict:
    """Verify AI-extracted values appear verbatim in the source content.

    Catches the AI auto-correction failure mode where it silently "fixes" a value
    it thinks is wrong (e.g. changing a bad SA ID checksum to a Luhn-valid one).

    For each field with a value, search for that exact string in source_content.
    If not found, treat the AI as having modified the value — flag it loudly so
    the user knows the report shows a corrected/hallucinated value, not the
    document's actual content.

    Numeric fields are compared with whitespace stripped from both sides
    (so '1234 5678' in the doc still matches '12345678' from the AI).

    The check is intentionally lenient on names and addresses (which legitimately
    get formatted) — strict on numeric identifiers (ID, account, branch).

    Returns the same dict (mutated).
    """
    fields = parsed.get("fields") or {}
    flags = parsed.setdefault("flags", [])

    if not source_content:
        return parsed  # nothing to compare against

    # Strict cross-check on numeric identifier fields. These are the values
    # the AI must NEVER modify — if the document says X, the report says X.
    numeric_id_fields = ["id_number", "account_number", "branch_code"]

    # Pre-compute a digits-only version of the source for fuzzy match (handles
    # spaces and dashes in the doc that don't match the AI's stripped value).
    source_lower = str(source_content).lower()
    source_digits_only = re.sub(r"\D", "", source_lower)

    for field_key in numeric_id_fields:
        field = fields.get(field_key)
        if not field or not field.get("present"):
            continue

        ai_value = field.get("value")
        if not ai_value:
            continue

        ai_value_str = str(ai_value).strip()
        ai_value_lower = ai_value_str.lower()

        # Try direct substring match first (handles "Branch and Code" combined values)
        if ai_value_lower in source_lower:
            field["verbatim_match"] = True
            continue

        # Try digits-only match (allows whitespace/dash differences)
        ai_value_digits = re.sub(r"\D", "", ai_value_str)
        if ai_value_digits and ai_value_digits in source_digits_only:
            field["verbatim_match"] = True
            continue

        # No match — the AI extracted a value that isn't in the source.
        # This is either auto-correction or hallucination. Either way, dangerous.
        field["verbatim_match"] = False
        field["confidence"] = "low"
        field.setdefault("validation_issues", []).append(
            "AI-extracted value does not appear verbatim in the source document — "
            "possible auto-correction or hallucination. Verify against the original."
        )
        flags.append(
            f"⚠ {field_key.replace('_', ' ').title()} cross-check failed: "
            f"AI returned '{ai_value_str}' but this value is not present in the document. "
            f"This may indicate the AI silently corrected the value — verify manually."
        )

        # Hard failure: downgrade verdict
        current_verdict = parsed.get("overall_verdict", "")
        if current_verdict == "COMPLIANT":
            parsed["overall_verdict"] = "NON-COMPLIANT"
        score = parsed.get("compliance_score", 0)
        if isinstance(score, (int, float)) and score > 50:
            parsed["compliance_score"] = max(30, int(score) - 40)

    return parsed


def apply_post_extraction_validation(parsed: dict) -> dict:
    """Run validation on the AI-extracted fields and update the result in-place.

    Validates:
      - id_number (SA ID Luhn + DOB + format)
      - account_number (length, digits-only, bank-specific length)
      - branch_code (universal code lookup, matches bank)

    For each field where validation fails:
      - field.valid = False
      - field.validation_issues = [...]
      - field.confidence = 'low'
      - flags get appended with the issues
      - if any HARD failure (Luhn bad, branch/bank mismatch), verdict downgrades

    Returns the same dict (mutated).
    """
    fields = parsed.get("fields") or {}
    flags = parsed.setdefault("flags", [])

    bank_field = fields.get("bank") or {}
    bank_name = bank_field.get("value") if bank_field.get("present") else None

    hard_failure_occurred = False

    # ── SA ID ─────────────────────────────────────────────
    id_field = fields.get("id_number") or {}
    if id_field.get("present"):
        raw_value = id_field.get("value")
        result = validate_sa_id(raw_value)
        if not result["valid"]:
            id_field["valid"] = False
            id_field["validation_issues"] = result["issues"]
            id_field["confidence"] = "low"
            for issue in result["issues"]:
                flags.append(f"SA ID validation: {issue} (extracted value: {raw_value})")
            hard_failure_occurred = True
        else:
            id_field["valid"] = True
            if result["normalised"] != raw_value:
                id_field["raw_value"] = raw_value
                id_field["value"] = result["normalised"]

    # ── Account number ─────────────────────────────────────
    acc_field = fields.get("account_number") or {}
    if acc_field.get("present"):
        raw_value = acc_field.get("value")
        result = validate_account_number(raw_value, bank_name=bank_name)
        if not result["valid"]:
            acc_field["valid"] = False
            acc_field["validation_issues"] = result["issues"]
            # Account length warnings are softer than ID Luhn — keep confidence
            # at medium rather than dropping all the way to low
            if acc_field.get("confidence") == "high":
                acc_field["confidence"] = "medium"
            for issue in result["issues"]:
                flags.append(f"Account number validation: {issue} (extracted value: {raw_value})")
            # Length issues are warnings, not hard failures (some banks have
            # legacy account types with unusual lengths)
        else:
            acc_field["valid"] = True
            if result["normalised"] != raw_value:
                acc_field["raw_value"] = raw_value
                acc_field["value"] = result["normalised"]

    # ── Branch code ────────────────────────────────────────
    # The AI may have extracted "Branch and Code" as a single value like
    # "Centurion / 250655". Look in both 'branch_code' and 'branch_and_code'
    # field keys, since rulesets vary.
    branch_field = fields.get("branch_code") or fields.get("branch_and_code") or {}
    if branch_field.get("present"):
        raw_value = branch_field.get("value")
        result = validate_branch_code(raw_value, bank_name=bank_name)
        if not result["valid"]:
            branch_field["valid"] = False
            branch_field["validation_issues"] = result["issues"]
            branch_field["confidence"] = "low"
            for issue in result["issues"]:
                flags.append(f"Branch code validation: {issue} (extracted value: {raw_value})")
            # Bank/branch mismatch is a hard failure (likely typo or wrong bank)
            if any("does not match" in i or "belongs to" in i for i in result["issues"]):
                hard_failure_occurred = True
        else:
            branch_field["valid"] = True

    # ── Verdict adjustment ─────────────────────────────────
    if hard_failure_occurred:
        current_verdict = parsed.get("overall_verdict", "")
        if current_verdict == "COMPLIANT":
            parsed["overall_verdict"] = "NON-COMPLIANT"
        score = parsed.get("compliance_score", 0)
        if isinstance(score, (int, float)) and score > 60:
            parsed["compliance_score"] = max(40, int(score) - 30)

    return parsed
