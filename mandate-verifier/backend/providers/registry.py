"""Provider registry — selects the active implementation based on settings.

Resolution order:
1. Per-flow override (future: stored on CaptureFlow)
2. Platform-level setting (PlatformSettings.avs_provider, etc.)
3. Environment variable override (AVS_PROVIDER=hyphen, ID_PROVIDER=mock, etc.)
4. Default: mock

Add new providers here once their stub is implemented.
"""
import os
from .base import AVSProvider, IDProvider, CIPCProvider
from .mock import MockAVS, MockID, MockCIPC
from .stubs import (
    HyphenAVS, BankservAVS, DatanamixAVS,
    DatanamixID, CIPCDirect,
)


_AVS_PROVIDERS: dict[str, type[AVSProvider]] = {
    "mock": MockAVS,
    "hyphen": HyphenAVS,
    "bankserv": BankservAVS,
    "datanamix": DatanamixAVS,
}

_ID_PROVIDERS: dict[str, type[IDProvider]] = {
    "mock": MockID,
    "datanamix": DatanamixID,
}

_CIPC_PROVIDERS: dict[str, type[CIPCProvider]] = {
    "mock": MockCIPC,
    "cipc_direct": CIPCDirect,
}


def get_avs_provider(name: str | None = None) -> AVSProvider:
    """Return an AVS provider instance. Falls back to mock on any error."""
    requested = (name or os.environ.get("AVS_PROVIDER") or "mock").lower()
    cls = _AVS_PROVIDERS.get(requested, MockAVS)
    try:
        return cls()
    except Exception:
        return MockAVS()


def get_id_provider(name: str | None = None) -> IDProvider:
    requested = (name or os.environ.get("ID_PROVIDER") or "mock").lower()
    cls = _ID_PROVIDERS.get(requested, MockID)
    try:
        return cls()
    except Exception:
        return MockID()


def get_cipc_provider(name: str | None = None) -> CIPCProvider:
    requested = (name or os.environ.get("CIPC_PROVIDER") or "mock").lower()
    cls = _CIPC_PROVIDERS.get(requested, MockCIPC)
    try:
        return cls()
    except Exception:
        return MockCIPC()
