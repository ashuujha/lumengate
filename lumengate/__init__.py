"""Lumengate: the more people buy it, the less everyone paid."""
from .gate import Lumengate
from .money import USDC_MAINNET, USDC_TESTNET, XLM, Asset

__version__ = "0.2.0"
__all__ = ["Lumengate", "Asset", "XLM", "USDC_TESTNET", "USDC_MAINNET"]
