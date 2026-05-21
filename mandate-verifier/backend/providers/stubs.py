"""Stubs for real provider integrations.

Each stub raises NotImplementedError. Replace with actual API calls when the
relevant commercial agreement is in place.

Future implementations:
- HyphenAVS — talks to Hyphen Technology's AVS API
- BankservAVS — direct to BankservAfrica (requires bank/SO status)
- DatanamixAVS — Datanamix unified API

Each implementation must:
1. Map provider responses to the AVSResult/IDResult/CIPCResult shape
2. Set the .provider field to the provider name
3. Set .cost_cents to the actual cost charged for this call (in cents)
4. Set .provider_reference to the provider's transaction ID for traceability
5. Never log or persist personal data — that's the caller's responsibility
6. Return CheckStatus.ERROR (not raise) on any provider-side failure
"""
from .base import (
    AVSProvider, IDProvider, CIPCProvider,
    AVSResult, IDResult, CIPCResult,
)


class HyphenAVS(AVSProvider):
    """Hyphen Technology AVS — TODO: implement when contract is signed."""
    name = "hyphen_avs"

    def __init__(self, api_key: str = None, endpoint: str = None):
        self.api_key = api_key
        self.endpoint = endpoint

    def verify_account(self, account_number, branch_code, id_number, initials, surname, account_type="current"):
        raise NotImplementedError("HyphenAVS pending commercial agreement")


class BankservAVS(AVSProvider):
    """Direct BankservAfrica AVS-R — pending non-bank participation rule change."""
    name = "bankserv_avs"

    def verify_account(self, account_number, branch_code, id_number, initials, surname, account_type="current"):
        raise NotImplementedError("BankservAfrica direct access not yet available to non-banks")


class DatanamixAVS(AVSProvider):
    """Datanamix unified AVS API — TODO: implement."""
    name = "datanamix_avs"

    def verify_account(self, account_number, branch_code, id_number, initials, surname, account_type="current"):
        raise NotImplementedError("DatanamixAVS pending commercial agreement")


class DatanamixID(IDProvider):
    """Datanamix SA ID verification — TODO: implement."""
    name = "datanamix_id"

    def verify_id(self, id_number, first_names=None, surname=None):
        raise NotImplementedError("DatanamixID pending commercial agreement")


class CIPCDirect(CIPCProvider):
    """Direct CIPC API — TODO: implement when registered as approved party."""
    name = "cipc_direct"

    def verify_company(self, registration_number, company_name=None, director_id_number=None):
        raise NotImplementedError("CIPCDirect pending registration as approved verification party")
