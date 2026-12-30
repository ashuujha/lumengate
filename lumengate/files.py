"""Where files for sale are kept. Only encrypted bytes ever get here: see links.py."""
from __future__ import annotations

import secrets
from pathlib import Path
from typing import Protocol

import httpx

from .errors import ChainDown

LONGEST_FILE = 4_000_000  # what fits through a Vercel function, with some room


class Files(Protocol):
    async def put(self, body: bytes) -> str: ...
    async def get(self, where: str) -> bytes: ...


class Folder:
    """A folder on the shop's own disk."""

    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._path.mkdir(parents=True, exist_ok=True)

    async def put(self, body: bytes) -> str:
        name = secrets.token_hex(16)
        (self._path / name).write_bytes(body)
        return name

    async def get(self, where: str) -> bytes:
        return (self._path / where).read_bytes()


class VercelBlob:
    """Vercel's file store, for a shop that runs there and has no disk."""

    def __init__(self, token: str, api: str = "https://vercel.com/api/blob") -> None:
        self._token, self._api = token, api

    async def put(self, body: bytes) -> str:
        async with httpx.AsyncClient(timeout=30) as net:
            try:
                r = await net.put(f"{self._api}/", params={"pathname": f"sold/{secrets.token_hex(16)}"}, content=body, headers={
                    "Authorization": f"Bearer {self._token}", "x-api-version": "13", "x-vercel-blob-access": "public",
                    "x-add-random-suffix": "0", "x-content-type": "application/octet-stream",
                    "x-vercel-blob-store-id": self._token.split("_")[3]})
                r.raise_for_status()
                return r.json()["url"]
            except (httpx.HTTPError, KeyError, ValueError, IndexError) as exc:
                raise ChainDown("The file could not be stored. Try again in a moment.") from exc

    async def get(self, where: str) -> bytes:
        async with httpx.AsyncClient(timeout=30) as net:
            try:
                return (await net.get(where)).raise_for_status().content
            except httpx.HTTPError as exc:
                raise ChainDown("The file could not be fetched. You own it: try again in a moment.") from exc
