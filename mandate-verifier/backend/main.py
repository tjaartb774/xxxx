"""Multi-tenant mandate verifier — companies, roles, custom requirements, billing, multi-mandate batches."""
import os, asyncio, tempfile, shutil, uuid
from datetime import datetime, timedelta
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from database import init_db, get_db, User, Company, Verification, MandateRequirement, BillingEvent
from security import get_current_user, file_sha256, hash_password
from auth_routes import router as auth_router
from admin_routes import router as admin_router
from capture_routes import router as capture_router
from mfa_routes import router as mfa_router
from dsr_routes import router as dsr_router
from account_routes import router as account_router
from signup_routes import router as signup_router
import database_eyez  # noqa: F401 — registers eyez v5.2 SQLAlchemy models on Base.metadata
from extract import extract_mandate_fields, detect_mandate_count, split_into_mandates
from pdf_extract import extract_from_pdf
from byok import resolve_keys_for_company
from report import generate_pdf_report
from cleanup import cleanup_loop, REPORT_RETENTION_DAYS

limiter = Limiter(key_func=get_remote_address)
UPLOAD_DIR = Path(tempfile.gettempdir()) / "mandate_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)





def _get_max_mandates(db) -> int:
    """Read configurable cap from PlatformSettings, fallback 10."""
    from database import PlatformSettings
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if s and s.max_mandates_per_file:
        return s.max_mandates_per_file
    return 10

def _ensure_bootstrap_admin():
    """Create the very first super_admin from env vars, but only when explicitly
    enabled and the user table is empty. Refuses to run unless BOOTSTRAP_ENABLED=true
    so a leaked env file can't silently re-create admin accounts."""
    from database import SessionLocal
    if os.environ.get("BOOTSTRAP_ENABLED", "").lower() != "true":
        return
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL")
            password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")
            if email and password:
                u = User(
                    email=email, hashed_password=hash_password(password),
                    full_name="Super Admin", role="super_admin", is_active=True,
                )
                db.add(u); db.commit()
                print(f"[bootstrap] Created super_admin: {email}. "
                      f"Rotate this password and unset BOOTSTRAP_ENABLED now.")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup — log errors visibly so Railway logs show why boot failed
    import traceback
    try:
        print("[startup] Running init_db (migrations + table creation)...")
        init_db()
        print("[startup] init_db OK")
    except Exception as e:
        print(f"[startup] FATAL: init_db failed: {e}")
        traceback.print_exc()
        raise
    try:
        _ensure_bootstrap_admin()
        print("[startup] Bootstrap admin check OK")
    except Exception as e:
        # Non-fatal — don't block boot if this fails (e.g. duplicate email race)
        print(f"[startup] WARN: bootstrap admin failed (non-fatal): {e}")
        traceback.print_exc()
    cleanup_task = asyncio.create_task(cleanup_loop())
    print("[startup] Lifespan ready")
    yield
    cleanup_task.cancel()


app = FastAPI(title="Mandate Verifier API", version="5.1.6", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def _resolve_cors_origins() -> list[str]:
    """Read CORS_ALLOWED_ORIGINS as a comma-separated list. In dev we default to
    local frontend ports; in production an explicit list is required."""
    from security import APP_ENV  # avoid import cycle at module top
    raw = os.environ.get("CORS_ALLOWED_ORIGINS", "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    if APP_ENV == "production":
        raise RuntimeError(
            "CORS_ALLOWED_ORIGINS must be set when APP_ENV=production. "
            "Example: CORS_ALLOWED_ORIGINS=https://eyez.example.com,https://app.example.com"
        )
    return ["http://localhost:3000", "http://localhost:8080", "http://127.0.0.1:3000"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_resolve_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    """Defence-in-depth response headers. Applies to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    return response

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(capture_router)
app.include_router(mfa_router)
app.include_router(dsr_router)
app.include_router(account_router)
app.include_router(signup_router)

@app.get("/health")
async def health():
    """Process-level health. Returns 200 as long as the app process is running.
    Railway uses this to determine readiness — it should NOT depend on the DB
    so that a startup migration failure produces a visible 'unhealthy' state
    via /health/db rather than blocking the entire deploy."""
    return {"status": "ok", "version": "5.1.6"}


@app.get("/health/db")
async def health_db(db: Session = Depends(get_db)):
    """Database-level health. Verifies the connection works and migrations are in place."""
    try:
        max_m = _get_max_mandates(db)
        return {"status": "ok", "max_mandates_per_file": max_m}
    except Exception as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"status": "db_error", "detail": str(e)[:200]})


@app.get("/platform-settings")
async def public_platform_settings(db: Session = Depends(get_db)):
    from database import PlatformSettings
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if not s:
        return {"system_name": "Mandate Verifier", "primary_colour": "#111827", "has_logo": False, "privacy_notice": ""}
    return {
        "system_name": s.system_name or "Mandate Verifier",
        "primary_colour": s.primary_colour or "#111827",
        "has_logo": s.logo_data is not None,
        "privacy_notice": s.privacy_notice or "",
    }


@app.get("/platform-settings/logo")
async def platform_logo(db: Session = Depends(get_db)):
    from database import PlatformSettings
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if not s or not s.logo_data:
        raise HTTPException(404, "Logo not found")
    return Response(content=s.logo_data, media_type=s.logo_mime or "image/png")


@app.get("/companies/{cid}/logo")
async def get_logo(cid: int, db: Session = Depends(get_db)):
    co = db.query(Company).filter(Company.id == cid).first()
    if not co or not co.logo_data:
        raise HTTPException(404, "Logo not found")
    return Response(content=co.logo_data, media_type=co.logo_mime or "image/png")


def _resolve_requirement(db: Session, user: User, requirement_id: int | None) -> dict | None:
    if requirement_id:
        req = db.query(MandateRequirement).filter(MandateRequirement.id == requirement_id).first()
        if req and (user.role == "super_admin" or req.company_id == user.company_id):
            return _req_dict(req)
    if user.company_id:
        req = db.query(MandateRequirement).filter(
            MandateRequirement.company_id == user.company_id,
            MandateRequirement.is_default == True,
        ).first()
        if req:
            return _req_dict(req)
    return None


def _req_dict(req):
    return {
        "id": req.id, "name": req.name,
        "fields_json": req.fields_json,
        "voice_checklist_json": req.voice_checklist_json,
        "written_checklist_json": req.written_checklist_json,
    }


def _resolve_keys_for_user(db: Session, user: User) -> dict[str, str]:
    """Return the OpenAI + Anthropic keys for this user's verifications.

    BYOK-only as of v5.1. Every company must have its own keys configured.
    Super-admins without a company cannot run verifications directly — they
    impersonate via the admin tooling instead.

    Raises HTTPException with a structured `detail` dict (see errors.py).
    """
    from errors import (
        ERR_KEYS_NOT_CONFIGURED, ERR_KEYS_NOT_CONFIGURED_VERIFIER,
        ERR_COMPANY_DEACTIVATED,
    )

    if not user.company_id:
        raise HTTPException(400, {
            "error": "no_company",
            "provider": None,
            "message": "Super-admin accounts cannot run verifications directly.",
            "action": "Sign in as a user attached to a company that has API keys configured.",
            "action_url": None,
        })
    co = db.query(Company).filter(Company.id == user.company_id).first()
    if not co:
        raise HTTPException(404, {
            "error": "company_not_found",
            "provider": None,
            "message": "Your company record could not be found.",
            "action": "Contact R-Tech support — this should not happen.",
            "action_url": None,
        })
    if not co.is_active:
        raise HTTPException(400, ERR_COMPANY_DEACTIVATED)
    try:
        return resolve_keys_for_company(co)
    except ValueError:
        if user.role in ("company_admin", "super_admin"):
            raise HTTPException(400, ERR_KEYS_NOT_CONFIGURED)
        else:
            raise HTTPException(400, ERR_KEYS_NOT_CONFIGURED_VERIFIER)


def _company_dict(db: Session, user: User) -> dict | None:
    """Build company branding context. Logo: company logo > platform logo > none."""
    if not user.company_id:
        from database import PlatformSettings
        s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
        if not s: return None
        return {
            "id": None, "name": s.system_name or "Mandate Verifier",
            "primary_colour": s.primary_colour or "#111827",
            "logo_data": s.logo_data, "has_logo": s.logo_data is not None,
        }
    co = db.query(Company).filter(Company.id == user.company_id).first()
    if not co: return None
    logo_data = co.logo_data
    if not logo_data:
        from database import PlatformSettings
        s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
        if s and s.logo_data: logo_data = s.logo_data
    return {
        "id": co.id, "name": co.name,
        "primary_colour": co.primary_colour,
        "logo_data": logo_data, "has_logo": logo_data is not None,
    }


def _log_verification(db, user, request, result, file_hash, filename, source, requirement_id, batch_id, batch_position, batch_size, mandate_identifier):
    """Persist a single mandate verification + billing event."""
    report_filename = None
    expires_at = None
    if result.get("report_url"):
        report_filename = result["report_url"].split("/")[-1]
        expires_at = datetime.utcnow() + timedelta(days=REPORT_RETENTION_DAYS)

    cost_cents = 0
    co = None
    if user.company_id:
        co = db.query(Company).filter(Company.id == user.company_id).first()
    if co:
        if source == "voice" and co.bill_voice_mandates:
            cost_cents = co.voice_mandate_cents or 0
        elif source == "pdf" and co.bill_pdf_mandates:
            cost_cents = co.pdf_mandate_cents or 0

    entry = Verification(
        user_id=user.id, company_id=user.company_id,
        requirement_id=requirement_id,
        file_hash=file_hash, filename=filename, source=source,
        verdict=result.get("overall_verdict", "ERROR"),
        compliance_score=result.get("compliance_score", 0),
        fields_present=result.get("fields_present", 0),
        fields_total=result.get("fields_total", 8),
        report_filename=report_filename, report_expires_at=expires_at,
        summary=result.get("summary", ""),
        flags_count=len(result.get("flags", [])),
        ip_address=get_remote_address(request) if request else None,
        cost_cents=cost_cents,
        batch_id=batch_id, batch_position=batch_position, batch_size=batch_size,
        mandate_identifier=mandate_identifier,
    )
    db.add(entry)

    if co and cost_cents > 0:
        db.add(BillingEvent(
            company_id=co.id, event_type=f"{source}_mandate",
            amount_cents=cost_cents,
            description=f"{'Voice' if source == 'voice' else 'PDF'} mandate verification" + (f" ({batch_position}/{batch_size})" if batch_size > 1 else ""),
        ))

    db.commit(); db.refresh(entry)
    return entry


def _process_single_mandate(text, source, filename, file_hash, user, request, db, requirement, position, total, identifier, batch_id, keys=None):
    """Run extraction + report + persist for a single mandate. Returns the result dict with verification_id."""
    anthropic_key = (keys or {}).get("anthropic")
    result = extract_mandate_fields(text, source_type=source, requirement=requirement, api_key=anthropic_key)
    result["transcript"] = text
    result["source"] = source
    result["filename"] = filename
    result["file_hash"] = file_hash[:16]
    result["verified_by"] = user.email
    result["verified_at"] = datetime.utcnow().isoformat() + "Z"
    result["requirement_used"] = requirement["name"] if requirement else None
    result["batch_id"] = batch_id
    result["batch_position"] = position
    result["batch_size"] = total
    result["mandate_identifier"] = identifier

    # Generate per-mandate PDF report
    report_path = generate_pdf_report(result, company=_company_dict(db, user))
    result["report_url"] = f"/report/{Path(report_path).name}"

    entry = _log_verification(
        db, user, request, result, file_hash, filename, source,
        requirement["id"] if requirement else None,
        batch_id=batch_id, batch_position=position, batch_size=total,
        mandate_identifier=identifier,
    )
    result["verification_id"] = entry.id
    return result


def _verify_text_payload(text, source, filename, file_hash, user, request, db, requirement_id, keys=None):
    """Detect mandate count, split if needed, process each, return batch result."""
    requirement = _resolve_requirement(db, user, requirement_id)
    keys = keys or _resolve_keys_for_user(db, user)
    anthropic_key = keys.get("anthropic")

    detection = detect_mandate_count(text, api_key=anthropic_key)
    count = detection.get("count", 1)

    max_allowed = _get_max_mandates(db)
    if count > max_allowed:
        raise HTTPException(
            400,
            f"This file contains {count} mandates, exceeding the configured limit of {max_allowed}. "
            f"Please split the file into smaller batches before uploading, or ask a super admin to raise the limit in Settings."
        )

    batch_id = str(uuid.uuid4())[:12]

    # Single mandate — fast path, skip splitting
    if count <= 1:
        result = _process_single_mandate(
            text, source, filename, file_hash, user, request, db, requirement,
            position=1, total=1, identifier=detection["boundaries"][0].get("identifier") if detection.get("boundaries") else None,
            batch_id=batch_id, keys=keys,
        )
        return {
            "batch_id": batch_id, "batch_size": 1,
            "detection": detection,
            "mandates": [result],
            "summary": {
                "total": 1,
                "compliant": 1 if result["overall_verdict"] == "COMPLIANT" else 0,
                "non_compliant": 1 if result["overall_verdict"] == "NON-COMPLIANT" else 0,
                "incomplete": 1 if result["overall_verdict"] == "INCOMPLETE" else 0,
                "error": 1 if result["overall_verdict"] == "ERROR" else 0,
            },
        }

    # Multi-mandate — split, then process each sequentially
    chunks = split_into_mandates(text, count, api_key=anthropic_key)
    mandates_results = []
    for i, chunk in enumerate(chunks, start=1):
        try:
            result = _process_single_mandate(
                chunk.get("text", ""), source, filename, file_hash, user, request, db, requirement,
                position=i, total=count,
                identifier=chunk.get("identifier", f"mandate_{i}"),
                batch_id=batch_id, keys=keys,
            )
        except Exception as e:
            # Don't fail the entire batch — record an error verification
            result = {
                "overall_verdict": "ERROR",
                "compliance_score": 0,
                "fields_present": 0, "fields_total": 8,
                "summary": f"Failed to process mandate {i}: {e}",
                "flags": [str(e)],
                "filename": filename, "source": source,
                "verified_by": user.email,
                "verified_at": datetime.utcnow().isoformat() + "Z",
                "batch_id": batch_id, "batch_position": i, "batch_size": count,
                "mandate_identifier": chunk.get("identifier", f"mandate_{i}"),
                "transcript": chunk.get("text", ""),
                "error": True,
            }
            entry = _log_verification(
                db, user, request, result, file_hash, filename, source,
                requirement["id"] if requirement else None,
                batch_id=batch_id, batch_position=i, batch_size=count,
                mandate_identifier=chunk.get("identifier", f"mandate_{i}"),
            )
            result["verification_id"] = entry.id
        mandates_results.append(result)

    summary = {
        "total": len(mandates_results),
        "compliant":     sum(1 for r in mandates_results if r["overall_verdict"] == "COMPLIANT"),
        "non_compliant": sum(1 for r in mandates_results if r["overall_verdict"] == "NON-COMPLIANT"),
        "incomplete":    sum(1 for r in mandates_results if r["overall_verdict"] == "INCOMPLETE"),
        "error":         sum(1 for r in mandates_results if r["overall_verdict"] == "ERROR"),
    }
    return {
        "batch_id": batch_id, "batch_size": count,
        "detection": detection,
        "mandates": mandates_results,
        "summary": summary,
    }


@app.post("/verify/voice")
@limiter.limit("60/minute")
async def verify_voice(
    request: Request,
    file: UploadFile = File(...),
    requirement_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not file.filename.lower().endswith((".wav", ".mp3", ".m4a", ".ogg", ".flac")):
        raise HTTPException(400, "Unsupported audio format.")

    # Resolve keys upfront — for BYOK companies this raises early if not configured
    keys = _resolve_keys_for_user(db, user)
    # eyez v5.2 — trial / subscription gate (pdf)
    try:
        from signup_routes import gate_subscription
        if user.company_id:
            co_for_gate = db.query(Company).filter(Company.id == user.company_id).first()
            if co_for_gate:
                gate_subscription(co_for_gate, db)
    except HTTPException:
        raise
    except Exception:
        pass  # gate is best-effort; never break verifications if its import fails

    tmp_path = UPLOAD_DIR / f"audio_{os.urandom(8).hex()}{Path(file.filename).suffix}"
    try:
        with open(tmp_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        file_hash = file_sha256(str(tmp_path))

        from transcribe import transcribe_audio
        from errors import raise_classified

        try:
            transcript = transcribe_audio(str(tmp_path), api_key=keys.get("openai"))
        except HTTPException:
            raise
        except Exception as e:
            raise_classified(e)

        try:
            return _verify_text_payload(transcript, "voice", file.filename, file_hash, user, request, db, requirement_id, keys=keys)
        except HTTPException:
            raise
        except Exception as e:
            raise_classified(e)
    finally:
        if tmp_path.exists(): tmp_path.unlink()


@app.post("/verify/pdf")
@limiter.limit("60/minute")
async def verify_pdf(
    request: Request,
    file: UploadFile = File(...),
    requirement_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "File must be a PDF.")

    # Resolve keys upfront — for BYOK companies this raises early if not configured
    keys = _resolve_keys_for_user(db, user)
# eyez v5.2 — trial / subscription gate (voice)
    try:
        from signup_routes import gate_subscription
        if user.company_id:
            co_for_gate = db.query(Company).filter(Company.id == user.company_id).first()
            if co_for_gate:
                gate_subscription(co_for_gate, db)
    except HTTPException:
        raise
    except Exception:
        pass  # gate is best-effort; never break verifications if its import fails
    
    tmp_path = UPLOAD_DIR / f"pdf_{os.urandom(8).hex()}.pdf"
    try:
        with open(tmp_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        file_hash = file_sha256(str(tmp_path))

        from errors import raise_classified

        try:
            extracted_text = extract_from_pdf(str(tmp_path), api_key=keys.get("anthropic"))
        except HTTPException:
            raise
        except Exception as e:
            raise_classified(e)

        try:
            return _verify_text_payload(extracted_text, "pdf", file.filename, file_hash, user, request, db, requirement_id, keys=keys)
        except HTTPException:
            raise
        except Exception as e:
            raise_classified(e)
    finally:
        if tmp_path.exists(): tmp_path.unlink()


@app.get("/report/{filename}")
async def get_report(filename: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    entry = db.query(Verification).filter(Verification.report_filename == filename).first()
    if not entry:
        raise HTTPException(404, "Report not found.")
    if user.role == "super_admin" or entry.user_id == user.id or (user.role == "company_admin" and entry.company_id == user.company_id):
        report_path = UPLOAD_DIR / filename
        if not report_path.exists():
            raise HTTPException(404, "Report file expired or removed for POPIA compliance.")
        return FileResponse(str(report_path), media_type="application/pdf", filename=filename,
                            headers={"Content-Disposition": f"attachment; filename={filename}"})
    raise HTTPException(403, "Not authorised")


@app.get("/history")
async def history(db: Session = Depends(get_db), user: User = Depends(get_current_user), limit: int = 50):
    q = db.query(Verification).order_by(Verification.created_at.desc())
    if user.role == "verifier":
        q = q.filter(Verification.user_id == user.id)
    elif user.role == "company_admin":
        q = q.filter(Verification.company_id == user.company_id)
    entries = q.limit(min(limit, 200)).all()
    return [{
        "id": e.id, "filename": e.filename, "source": e.source, "verdict": e.verdict,
        "compliance_score": e.compliance_score, "fields_present": e.fields_present, "fields_total": e.fields_total,
        "summary": e.summary, "flags_count": e.flags_count,
        "report_filename": e.report_filename,
        "report_expired": (e.report_expires_at is None or e.report_expires_at < datetime.utcnow()) if e.report_filename else True,
        "created_at": e.created_at.isoformat() + "Z",
        "user_email": e.user.email if user.role != "verifier" and e.user else None,
        "company_name": e.company.name if e.company and user.role == "super_admin" else None,
        "cost_cents": e.cost_cents,
        "batch_id": e.batch_id,
        "batch_position": e.batch_position,
        "batch_size": e.batch_size,
        "mandate_identifier": e.mandate_identifier,
    } for e in entries]


@app.get("/my-requirements")
async def my_requirements(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not user.company_id:
        return []
    rows = db.query(MandateRequirement).filter(MandateRequirement.company_id == user.company_id).all()
    return [{"id": r.id, "name": r.name, "is_default": r.is_default} for r in rows]
