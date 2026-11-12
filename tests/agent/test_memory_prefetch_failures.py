"""Recall failures must be distinguishable from successful empty recall."""

import threading
from types import SimpleNamespace

from agent.memory_manager import MemoryManager


class RecallProvider:
    name = "failure-test"

    def __init__(self):
        self.result = ""
        self.error = None
        self.entered = threading.Event()
        self.release = threading.Event()
        self.done = threading.Event()

    def shutdown(self):
        self.release.set()

    def prefetch(self, query, *, session_id=""):
        if self.error:
            raise self.error
        try:
            if self.result == "blocking":
                self.entered.set()
                assert self.release.wait(5)
            return self.result
        finally:
            self.done.set()


def manager_with(provider):
    manager = MemoryManager(external_prefetch_timeout=2)
    manager._providers = [provider]
    return manager


def test_empty_success_is_silent_but_errors_are_explicit():
    provider = RecallProvider()
    manager = manager_with(provider)
    try:
        assert manager.prefetch_all("What are my plans?") == ""
        provider.error = RuntimeError("synthetic private provider detail")
        failed = manager.prefetch_all("What are my plans?")
        assert "MEMORY UNAVAILABLE" in failed
        assert "synthetic private provider detail" not in failed
    finally:
        manager.shutdown_all()


def test_timeout_and_admission_skip_are_explicit(monkeypatch):
    provider = RecallProvider()
    provider.result = "blocking"
    manager = manager_with(provider)
    manager._external_prefetch_timeout = 0.01
    try:
        assert "MEMORY UNAVAILABLE" in manager.prefetch_all("What are my plans?")
        assert provider.entered.wait(5)
        # Exercise the gate's rejection path without depending on elapsed time.
        monkeypatch.setattr(manager, "_PREFETCH_GATE", SimpleNamespace(
            enter=lambda *args: (1, 1), leave=manager._PREFETCH_GATE.leave))
        assert "MEMORY UNAVAILABLE" in manager.prefetch_all("What are my plans?")
    finally:
        provider.release.set()
        assert provider.done.wait(5)
        manager.shutdown_all()
