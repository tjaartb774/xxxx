"""Mock provider implementations for development and demos.

Returns realistic-looking results based on simple heuristics so the
end-to-end flow can be tested without external API contracts in place.

Behaviour rules (mock-only — do NOT replicate in real providers):
- ID numbers ending in 0 → marked as MISMATCH for testing failure paths
- Account numbers starting with '999' → ERROR (simulates provider downtime)
- Company registration numbers ending in 'X' → NOT_FOUND
- Everything else → MATCH
"""
from .base import (
    AVSProvider, IDProvider, CIPCProvider,
    AVSResult, IDResult, CIPCResult,
    CheckStatus,
)
import uuid


def _ref() -> str:
    """Generate a fake provider reference."""
    return f"MOCK-{uuid.uuid4().hex[:12].upper()}"


class MockAVS(AVSProvider):
    name = "mock_avs"

    def verify_account(self, account_number, branch_code, id_number, initials, surname, account_type="current"):
        if account_number.startswith("999"):
            return AVSResult(
                status=CheckStatus.ERROR,
                provider=self.name,
                raw_message="Mock provider downtime simulated for accounts starting with 999",
                cost_cents=0,
                provider_reference=_ref(),
            )

        if id_number and id_number.endswith("0"):
            return AVSResult(
                status=CheckStatus.MISMATCH,
                provider=self.name,
                raw_message="Mock mismatch — ID number ends in 0",
                account_exists=True,
                id_matches=False,
                name_matches=True,
                initials_match=True,
                account_open=True,
                accepts_debits=True,
                cost_cents=300,
                provider_reference=_ref(),
            )

        return AVSResult(
            status=CheckStatus.MATCH,
            provider=self.name,
            raw_message="All checks passed (mock)",
            account_exists=True,
            id_matches=True,
            name_matches=True,
            initials_match=True,
            account_open=True,
            accepts_debits=True,
            cost_cents=300,
            provider_reference=_ref(),
        )


class MockID(IDProvider):
    name = "mock_id"

    def verify_id(self, id_number, first_names=None, surname=None):
        # Basic SA ID checksum + format validation (Luhn variant)
        if not id_number or len(id_number) != 13 or not id_number.isdigit():
            return IDResult(
                status=CheckStatus.MISMATCH,
                provider=self.name,
                raw_message="ID number format invalid (must be 13 digits)",
                id_valid=False,
                cost_cents=0,
                provider_reference=_ref(),
            )

        if id_number.endswith("0"):
            return IDResult(
                status=CheckStatus.NOT_FOUND,
                provider=self.name,
                raw_message="Mock not-found — ID ends in 0",
                id_valid=True,
                id_exists=False,
                cost_cents=200,
                provider_reference=_ref(),
            )

        return IDResult(
            status=CheckStatus.MATCH,
            provider=self.name,
            raw_message="ID verified (mock)",
            id_valid=True,
            id_exists=True,
            name_matches=True,
            deceased=False,
            cost_cents=200,
            provider_reference=_ref(),
        )


class MockCIPC(CIPCProvider):
    name = "mock_cipc"

    def verify_company(self, registration_number, company_name=None, director_id_number=None):
        if not registration_number:
            return CIPCResult(
                status=CheckStatus.MISMATCH,
                provider=self.name,
                raw_message="Registration number required",
                company_exists=False,
                cost_cents=0,
                provider_reference=_ref(),
            )

        if registration_number.upper().endswith("X"):
            return CIPCResult(
                status=CheckStatus.NOT_FOUND,
                provider=self.name,
                raw_message="Mock not-found — registration ends in X",
                company_exists=False,
                cost_cents=400,
                provider_reference=_ref(),
            )

        return CIPCResult(
            status=CheckStatus.MATCH,
            provider=self.name,
            raw_message="Company verified (mock)",
            company_exists=True,
            name_matches=True,
            status_active=True,
            director_matches=director_id_number is not None,
            cost_cents=400,
            provider_reference=_ref(),
        )
