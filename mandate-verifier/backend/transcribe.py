"""OpenAI transcription — Whisper or GPT-4o-transcribe.

Model selection via WHISPER_MODEL env var (defaults to gpt-4o-mini-transcribe,
which is the current best-in-class model for SA accents and banking terminology).
Falls back to whisper-1 if a customer's account doesn't have GPT-4o access yet.

The transcription is primed with a SA-specific context prompt so spoken digits,
bank names, and Afrikaans particles transcribe correctly.
"""
import os
import subprocess
from openai import OpenAI


# Single source of truth for which transcription model to use.
# Override via WHISPER_MODEL env var.
# - 'gpt-4o-mini-transcribe' — current best balance of cost/accuracy (recommended)
# - 'gpt-4o-transcribe' — higher accuracy, ~3x cost
# - 'whisper-1' — older but cheapest; works fine for clear audio
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "gpt-4o-mini-transcribe")


# Priming prompt: gives Whisper context about what to expect in the audio,
# which dramatically improves accuracy for:
#  - Bank names (Capitec, FNB, ABSA, Nedbank, Standard Bank, Investec)
#  - SA ID numbers (13 digits often spoken as "eight three zero five...")
#  - Branch codes (6 digits)
#  - Account numbers (10-12 digits)
#  - Afrikaans surnames (van der Merwe, du Plessis)
#  - Currency phrasing ("rand", "R" prefix, "cents")
#
# Whisper uses this prompt as soft context, not a literal prefix to transcribe.
# It primes the language model to expect these terms and correctly distinguish
# similar-sounding words ("eight" vs "ate", "Nedbank" vs "Need bank").
SA_BANKING_PRIMING_PROMPT = (
    "This is a South African debit order mandate authorisation call. "
    "The recording will mention bank names like Capitec, FNB, First National Bank, "
    "ABSA, Nedbank, Standard Bank, Investec, African Bank, TymeBank, Discovery Bank. "
    "Account numbers are typically 9 to 12 digits. Branch codes are 6 digits, "
    "such as 470010, 250655, 051001, 632005, 198765, 580105. "
    "South African ID numbers are 13 digits, spoken as individual digits or in groups. "
    "Names may include Afrikaans particles like 'van der', 'du', 'de', 'le'. "
    "Common Afrikaans surnames: van der Merwe, du Plessis, le Roux, de Jager. "
    "Amounts are stated in rand and cents, prefixed with 'R'. "
    "The recording covers: account holder name, ID number, bank name, branch code, "
    "account number, debit amount, debit frequency, start date, and authorisation."
)


def convert_to_supported_format(input_path: str) -> str:
    """Whisper API supports mp3/wav/m4a/etc. Re-encode to mp3 mono 16k for safety."""
    out_path = input_path + ".mp3"
    subprocess.run(
        ["ffmpeg", "-i", input_path, "-ar", "16000", "-ac", "1",
         "-b:a", "64k", "-f", "mp3", out_path, "-y"],
        capture_output=True, check=True
    )
    return out_path


def transcribe_audio(file_path: str, api_key: str | None = None) -> str:
    """Send audio to OpenAI transcription API and return the transcript.

    Uses WHISPER_MODEL (defaults to gpt-4o-mini-transcribe). If the account
    can't access that model and returns a 404, automatically falls back to
    whisper-1 so transcription still works.

    If api_key is provided (BYOK), use it. Otherwise fall back to OPENAI_API_KEY env.
    """
    key = api_key or os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("No OpenAI API key available (neither BYOK nor environment)")

    client = OpenAI(api_key=key)

    converted = None
    try:
        converted = convert_to_supported_format(file_path)

        # Try the configured model first; if it 404s on this account, fall back
        # to whisper-1 (which every OpenAI account has access to)
        models_to_try = [WHISPER_MODEL]
        if WHISPER_MODEL != "whisper-1":
            models_to_try.append("whisper-1")

        last_err = None
        for model in models_to_try:
            try:
                with open(converted, "rb") as audio_file:
                    response = client.audio.transcriptions.create(
                        model=model,
                        file=audio_file,
                        language="en",
                        prompt=SA_BANKING_PRIMING_PROMPT,
                        response_format="text",
                    )
                # Success — return the transcript
                return response.strip() if isinstance(response, str) else response.text.strip()
            except Exception as e:
                last_err = e
                # Only fall back on 404 (model not available); other errors should bubble up
                msg = str(e)
                if "404" in msg or "not_found" in msg or "does not exist" in msg.lower():
                    continue
                raise

        # Both models failed — re-raise the last error
        raise last_err

    finally:
        if converted and os.path.exists(converted):
            os.unlink(converted)
