from __future__ import annotations


class LumengateError(Exception):
    status = 500


class NotPaid(LumengateError):
    """Nobody has shown that they bought this. The answer is an offer."""
    status = 402

    def __init__(self, offer: dict, why: str) -> None:
        super().__init__(why)
        self.offer = offer


class BadProof(LumengateError):
    status = 401


class ChainDown(LumengateError):
    """Stellar could not be asked. Nothing is known, so nothing is refused."""
    status = 503


class Refused(LumengateError):
    """The contract or the network said no."""
