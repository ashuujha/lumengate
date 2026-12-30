"""Amounts and assets. All arithmetic is in integer stroops (1 unit = 10^7)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from stellar_sdk import Asset as StellarAsset

STROOPS = 10_000_000
MAX_STROOPS = 2**63 - 1


def to_stroops(amount: str | int | Decimal, *, zero_ok: bool = False) -> int:
    if isinstance(amount, (float, bool)):
        raise TypeError('write prices as strings, e.g. "0.5": floats lose precision')
    try:
        scaled = Decimal(amount) * STROOPS
    except InvalidOperation as exc:
        raise ValueError(f"not an amount: {amount!r}") from exc
    if not scaled.is_finite() or scaled != scaled.to_integral_value():
        raise ValueError("Stellar amounts have at most 7 decimal places")
    if not (0 if zero_ok else 1) <= scaled <= MAX_STROOPS:
        raise ValueError("the amount is out of range")
    return int(scaled)


def from_stroops(stroops: int) -> str:
    whole, part = divmod(stroops, STROOPS)
    return f"{whole}.{part:07d}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class Asset:
    code: str
    issuer: str | None = None

    def contract(self, passphrase: str) -> str:
        """The address of this asset's token contract on a network."""
        asset = StellarAsset(self.code, self.issuer) if self.issuer else StellarAsset.native()
        return asset.contract_id(passphrase)


XLM = Asset("XLM")
USDC_TESTNET = Asset("USDC", "GBBD47IF6LWK7P7MDEVSCWR7DPUWV3NY3DTQEVFL4NAT4AQH3ZLLFLA5")
USDC_MAINNET = Asset("USDC", "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN")
