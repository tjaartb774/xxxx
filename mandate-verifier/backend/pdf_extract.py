import pdfplumber
import anthropic
import base64
import os
from pdf2image import convert_from_path

# Single source of truth — same env var as extract.py
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
from io import BytesIO


def extract_from_pdf(file_path: str, api_key: str | None = None) -> str:
    """Extract text from PDF.
    1. Try native pdfplumber text extraction
    2. If scanned/handwritten, send pages to Claude Vision for accurate OCR
    
    api_key is the Anthropic key to use for vision OCR fallback (BYOK mode).
    If None, falls back to ANTHROPIC_API_KEY env var (managed mode).
    """

    # --- Attempt 1: native text extraction ---
    text_parts = []
    with pdfplumber.open(file_path) as pdf:
        for page_num, page in enumerate(pdf.pages, 1):
            page_text = page.extract_text()
            if page_text and page_text.strip():
                text_parts.append(f"[Page {page_num}]\n{page_text}")

    native_text = "\n\n".join(text_parts).strip()
    if native_text and len(native_text) > 100:
        return native_text

    # --- Attempt 2: Claude Vision OCR for scanned/handwritten PDFs ---
    return _claude_vision_ocr(file_path, api_key=api_key)


def _claude_vision_ocr(file_path: str, api_key: str | None = None) -> str:
    """Convert PDF pages to images and extract all text using Claude Vision."""
    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))

    images = convert_from_path(file_path, dpi=200)
    all_text = []

    for page_num, image in enumerate(images, 1):
        # Convert PIL image to base64
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=90)
        img_b64 = base64.b64encode(buffer.getvalue()).decode()

        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=2000,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": img_b64
                        }
                    },
                    {
                        "type": "text",
                        "text": """Transcribe ALL text visible in this mandate document image, including handwritten text.
Preserve the structure — label each field clearly, e.g.:
Name of account holder: [value]
Account number: [value]
Amount: [value]
Date: [value]
Bank: [value]
Beneficiary: [value]
Payment day: [value]
Include ALL printed and handwritten text you can see."""
                    }
                ]
            }]
        )

        page_text = response.content[0].text
        all_text.append(f"[Page {page_num}]\n{page_text}")

    return "\n\n".join(all_text)
