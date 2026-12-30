"""Starts the local network from devnet/ with the real compiled contract."""
import json
import os
import subprocess
from pathlib import Path

import httpx
import pytest
from stellar_sdk import Keypair

ROOT = Path(__file__).resolve().parent.parent
NODE = os.environ.get("LUMENGATE_DEVNET", str(ROOT / "devnet/target/debug/lumengate-devnet"))
WASM = os.environ.get("LUMENGATE_WASM", str(ROOT / "target/wasm32v1-none/release/lumengate_share.wasm"))


@pytest.fixture(scope="session")
def net():
    if not (Path(NODE).exists() and Path(WASM).exists()):
        pytest.fail("build the contract and devnet/ first: see README, Run the tests")
    node = subprocess.Popen([NODE, WASM, "8893"], stdout=subprocess.PIPE, text=True)
    yield json.loads(node.stdout.readline())
    node.kill()


@pytest.fixture
def person(net):
    def make() -> Keypair:
        pair = Keypair.random()
        httpx.get(net["rpc"], params={"addr": pair.public_key}).raise_for_status()
        return pair
    return make
