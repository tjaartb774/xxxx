"""Cost tracking — infra and LLM costs vs billed revenue (super admin only)."""
from datetime import datetime
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import Verification, Company, User, PlatformSettings


def _get_rates(db: Session) -> dict:
    """Read rates from PlatformSettings, fallback to defaults."""
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if s:
        return {
            "voice": s.cost_voice_cents or 55,
            "ocr": s.cost_ocr_cents or 30,
            "extraction": s.cost_extraction_cents or 50,
            "railway": s.cost_railway_monthly_cents or 50000,
        }
    return {"voice": 55, "ocr": 30, "extraction": 50, "railway": 50000}


def cost_overview(db: Session, company_id: int | None = None) -> dict:
    rates = _get_rates(db)
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    q = db.query(Verification).filter(Verification.created_at >= month_start)
    if company_id:
        q = q.filter(Verification.company_id == company_id)

    voice_count = q.filter(Verification.source == "voice").count()
    pdf_count = q.filter(Verification.source == "pdf").count()
    total_count = voice_count + pdf_count

    cost_transcription = voice_count * rates["voice"]
    cost_ocr = pdf_count * rates["ocr"]
    cost_extraction = total_count * rates["extraction"]
    # Infra is fixed monthly — only allocate it when viewing all (not filtered)
    cost_infra = rates["railway"] if company_id is None else 0
    cost_total = cost_transcription + cost_ocr + cost_extraction + cost_infra

    # Revenue
    co_q = db.query(Company)
    if company_id:
        co_q = co_q.filter(Company.id == company_id)

    monthly_fees = 0; user_fees = 0; voice_revenue = 0; pdf_revenue = 0
    per_company = []

    for co in co_q.all():
        active_users = db.query(func.count(User.id)).filter(
            User.company_id == co.id, User.is_active == True
        ).scalar() or 0
        co_voice = db.query(func.count(Verification.id)).filter(
            Verification.company_id == co.id,
            Verification.source == "voice",
            Verification.created_at >= month_start,
        ).scalar() or 0
        co_pdf = db.query(func.count(Verification.id)).filter(
            Verification.company_id == co.id,
            Verification.source == "pdf",
            Verification.created_at >= month_start,
        ).scalar() or 0

        co_monthly = co.monthly_fee_cents if co.bill_monthly_fee else 0
        co_user = (co.user_monthly_cents * active_users) if co.bill_per_user else 0
        co_voice_rev = (co.voice_mandate_cents * co_voice) if co.bill_voice_mandates else 0
        co_pdf_rev = (co.pdf_mandate_cents * co_pdf) if co.bill_pdf_mandates else 0
        co_revenue = co_monthly + co_user + co_voice_rev + co_pdf_rev

        co_cost = (co_voice * rates["voice"]) + (co_pdf * rates["ocr"]) + ((co_voice + co_pdf) * rates["extraction"])

        monthly_fees += co_monthly
        user_fees += co_user
        voice_revenue += co_voice_rev
        pdf_revenue += co_pdf_rev

        per_company.append({
            "company_id": co.id,
            "company_name": co.name,
            "is_active": co.is_active,
            "voice_count": co_voice,
            "pdf_count": co_pdf,
            "active_users": active_users,
            "revenue_cents": co_revenue,
            "cost_cents": co_cost,
            "margin_cents": co_revenue - co_cost,
        })

    revenue_total = monthly_fees + user_fees + voice_revenue + pdf_revenue
    margin = revenue_total - cost_total
    margin_pct = (margin / revenue_total * 100) if revenue_total else 0

    return {
        "period": month_start.strftime("%B %Y"),
        "filter_company_id": company_id,
        "verifications": {"voice": voice_count, "pdf": pdf_count, "total": total_count},
        "costs": {
            "transcription_cents": cost_transcription,
            "ocr_cents": cost_ocr,
            "extraction_cents": cost_extraction,
            "infra_cents": cost_infra,
            "total_cents": cost_total,
        },
        "revenue": {
            "monthly_fees_cents": monthly_fees,
            "user_fees_cents": user_fees,
            "voice_mandate_cents": voice_revenue,
            "pdf_mandate_cents": pdf_revenue,
            "total_cents": revenue_total,
        },
        "margin": {
            "amount_cents": margin,
            "percentage": round(margin_pct, 1),
        },
        "rates": {
            "voice_transcription_cents": rates["voice"],
            "ocr_per_page_cents": rates["ocr"],
            "extraction_cents": rates["extraction"],
            "railway_monthly_cents": rates["railway"],
        },
        "per_company": per_company if not company_id else [],
    }
