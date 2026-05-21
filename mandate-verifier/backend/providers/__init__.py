"""Provider abstraction for external compliance checks (AVS, ID verification, CIPC).

Design principles:
- Provider-agnostic: switch from mock to Hyphen/BankservAfrica/Datanamix without UI changes
- Returns structured Result objects, not raw provider responses
- All methods are sync — wrap with asyncio.to_thread if needed elsewhere
- Settings determine which provider is active
- No personal data is logged or persisted by these modules — caller decides
"""
from .base import (
    AVSProvider, IDProvider, CIPCProvider,
    AVSResult, IDResult, CIPCResult,
    CheckStatus,
)
from .registry import get_avs_provider, get_id_provider, get_cipc_provider

__all__ = [
    "AVSProvider", "IDProvider", "CIPCProvider",
    "AVSResult", "IDResult", "CIPCResult",
    "CheckStatus",
    "get_avs_provider", "get_id_provider", "get_cipc_provider",
]
