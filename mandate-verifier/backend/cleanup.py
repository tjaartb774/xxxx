"""Background task: auto-delete expired report files + prune audit logs for
POPIA / data-minimisation compliance."""
import os
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from sqlalchemy.orm import Session

from database import SessionLocal, Verification

# Reports auto-delete after this many days
REPORT_RETENTION_DAYS = int(os.environ.get("REPORT_RETENTION_DAYS", "7"))
# Audit-log style tables prune after this many days
AUDIT_LOG_RETENTION_DAYS = int(os.environ.get("AUDIT_LOG_RETENTION_DAYS", "90"))


def cleanup_expired_reports():
    """Remove report files past their expiry, mark records as cleaned."""
    db: Session = SessionLocal()
    try:
        now = datetime.utcnow()
        expired = db.query(Verification).filter(
            Verification.report_filename.isnot(None),
            Verification.report_expires_at < now,
        ).all()

        for v in expired:
            if v.report_filename:
                report_path = Path("/tmp/mandate_uploads") / v.report_filename
                if report_path.exists():
                    try:
                        report_path.unlink()
                    except Exception:
                        pass
                v.report_filename = None  # mark as cleaned

        db.commit()
        return len(expired)
    finally:
        db.close()


def cleanup_audit_logs():
    """Prune audit-style tables past their retention window.

    Tables touched: api_key_audit_log, capture_events, signup_audit, payment_events.
    Tables kept indefinitely: data_subject_requests (POPIA evidence trail),
    billing_events (financial record), users (account lifecycle).
    """
    from database import APIKeyAuditLog, CaptureEvent
    cutoff = datetime.utcnow() - timedelta(days=AUDIT_LOG_RETENTION_DAYS)
    db: Session = SessionLocal()
    pruned = {"api_key_audit_log": 0, "capture_events": 0, "signup_audit": 0, "payment_events": 0}
    try:
        pruned["api_key_audit_log"] = db.query(APIKeyAuditLog).filter(
            APIKeyAuditLog.created_at < cutoff
        ).delete(synchronize_session=False)
        # Only prune capture_events that are terminal (delivered/abandoned).
        # In-flight rows must survive even if older than cutoff so we don't lose
        # webhook retries mid-flight.
        pruned["capture_events"] = db.query(CaptureEvent).filter(
            CaptureEvent.started_at < cutoff,
            CaptureEvent.webhook_status.in_(["delivered", "failed"]) | (CaptureEvent.abandoned == True),  # noqa: E712
        ).delete(synchronize_session=False)
        try:
            from database_eyez import SignupAudit, PaymentEvent
            pruned["signup_audit"] = db.query(SignupAudit).filter(
                SignupAudit.created_at < cutoff
            ).delete(synchronize_session=False)
            pruned["payment_events"] = db.query(PaymentEvent).filter(
                PaymentEvent.created_at < cutoff
            ).delete(synchronize_session=False)
        except Exception:
            # eyez models not loaded — nothing to prune
            pass
        db.commit()
        return pruned
    finally:
        db.close()


async def cleanup_loop():
    """Run cleanup every hour in the background."""
    while True:
        try:
            cleanup_expired_reports()
        except Exception as e:
            print(f"[cleanup] reports error: {e}")
        try:
            result = cleanup_audit_logs()
            if any(result.values()):
                print(f"[cleanup] audit prune: {result}")
        except Exception as e:
            print(f"[cleanup] audit error: {e}")
        await asyncio.sleep(3600)  # 1 hour
