"""Abstract base classes for external provider integrations."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional


class CheckStatus(str, Enum):
    """Coarse outcome of an external check, suitable for storing in audit log."""
    MATCH = "match"             # Provider confirmed match
    MISMATCH = "mismatch"       # Provider confirmed mismatch
    PARTIAL = "partial"         # Some fields match, others don't
    NOT_FOUND = "not_found"     # Provider has no record
    ERROR = "error"             # Provider call failed
    NOT_RUN = "not_run"         # Check was disabled or skipped


@dataclass
class AVSResult:
    """Result of an Account Verification Service check."""
    status: CheckStatus
    provider: str
    raw_message: Optional[str] = None
    # Granular field-level outcomes (each: True/False/None)
    account_exists: Optional[bool] = None
    id_matches: Optional[bool] = None
    name_matches: Optional[bool] = None
    initials_match: Optional[bool] = None
    account_open: Optional[bool] = None
    accepts_debits: Optional[bool] = None
    # Cost in cents that this call generated for the merchant
    cost_cents: int = 0
    # Provider's reference (for dispute traceability) — store this, not personal data
    provider_reference: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class IDResult:
    """Result of a SA ID verification (Home Affairs / DHA NPR or aggregator)."""
    status: CheckStatus
    provider: str
    raw_message: Optional[str] = None
    id_valid: Optional[bool] = None              # Checksum + format valid
    id_exists: Optional[bool] = None             # Real ID number on the register
    name_matches: Optional[bool] = None          # Name on register matches submitted
    deceased: Optional[bool] = None              # Marked deceased
    cost_cents: int = 0
    provider_reference: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class CIPCResult:
    """Result of a CIPC company verification."""
    status: CheckStatus
    provider: str
    raw_message: Optional[str] = None
    company_exists: Optional[bool] = None
    name_matches: Optional[bool] = None
    status_active: Optional[bool] = None         # Company in good standing
    director_matches: Optional[bool] = None      # Submitted director listed
    cost_cents: int = 0
    provider_reference: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d


class AVSProvider(ABC):
    """Abstract base for AVS providers. Each implementation maps provider-specific responses to AVSResult."""
    name: str = "abstract"

    @abstractmethod
    def verify_account(
        self,
        account_number: str,
        branch_code: str,
        id_number: str,
        initials: str,
        surname: str,
        account_type: str = "current",
    ) -> AVSResult:
        ...


class IDProvider(ABC):
    """Abstract base for SA ID verification providers."""
    name: str = "abstract"

    @abstractmethod
    def verify_id(
        self,
        id_number: str,
        first_names: Optional[str] = None,
        surname: Optional[str] = None,
    ) -> IDResult:
        ...


class CIPCProvider(ABC):
    """Abstract base for CIPC company verification providers."""
    name: str = "abstract"

    @abstractmethod
    def verify_company(
        self,
        registration_number: str,
        company_name: Optional[str] = None,
        director_id_number: Optional[str] = None,
    ) -> CIPCResult:
        ...
