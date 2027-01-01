"""Root pytest plumbing: enforce the ``no_network`` marker with a real block.

The marker alone does not block sockets — without this fixture a test marked
``no_network`` could open connections silently while the advertised
``pytest -m no_network`` run stays green (review, PR #50). ``tests/privacy/``
keeps its own stricter autouse blocker; this fixture covers every other
``no_network``-marked module (audio analysis, aligned generation, CLI).
"""

from __future__ import annotations

import socket
from collections.abc import Iterator
from typing import Any

import pytest


class _NoNetwork(Exception):
    """Raised when a no_network-marked test attempts to open a socket."""


class _BlockingSocket:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise _NoNetwork(
            "test is marked no_network but attempted to open a socket; "
            "the network policy for these milestones is 'none' (AGENTS.md §1)"
        )


@pytest.fixture(autouse=True)
def _block_sockets_for_no_network(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    if request.node.get_closest_marker("no_network") is None:
        yield
        return
    monkeypatch.setattr(socket, "socket", _BlockingSocket)
    yield
