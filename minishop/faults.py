"""Bounded in-process demo faults. Restart clears state; no infrastructure repair."""
import asyncio
from collections import deque
import logging
import os
import secrets
from threading import Lock
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from structured_logging import configure_logging, event as log_event


class FaultRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scenario: Literal["checkout_http_500", "slow_checkout", "dependency_unavailable"]
    ttl_seconds: int = Field(default=60, ge=1, le=120)
    delay_seconds: float = Field(default=2.0, ge=0.1, le=3.0, allow_inf_nan=False)


class CheckoutFaults:
    """Expiry is enforced on every access, including metrics; no timer thread.

    Audit is a bounded private ring plus structured process logs, not durable DB
    history. No session IDs, credentials, or user-provided text are recorded.
    """
    MAX_WAITERS = 32

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = Lock()
        self.active = None
        self.waiters = 0
        self.events = deque(maxlen=128)

    def _record(self, action, fault):
        event = {"action": action, "scenario": fault["scenario"], "fault_id": fault["id"],
                 "timestamp": time.time(), "authorization": "private_operator_secret"}
        self.events.append(event)
        log_event(configure_logging("minishop", os.getenv("ENVIRONMENT", "development"),
                                    os.getenv("LOG_FILE", "")), logging.WARNING,
                  "Demo fault lifecycle", action=action, scenario=fault["scenario"], fault_id=fault["id"])

    def _expire(self):
        if self.active and self.clock() >= self.active["deadline"]:
            self._record("expired", self.active)
            self.active = None

    def snapshot(self):
        with self.lock:
            self._expire()
            return dict(self.active) if self.active else None

    def activate(self, request):
        with self.lock:
            self._expire()
            if self.active or self.waiters:
                raise HTTPException(409, "A checkout fault or pending slow request is already active.")
            self.active = {"id": secrets.token_hex(12), "scenario": request.scenario,
                           "deadline": self.clock() + request.ttl_seconds,
                           "delay_seconds": request.delay_seconds}
            self._record("activated", self.active)
        return self.status()

    def reset(self):
        with self.lock:
            self._expire()
            if self.active:
                self._record("reset", self.active)
                self.active = None
        return self.status()

    def status(self):
        with self.lock:
            self._expire()
            fault = self.active
            return {"active": fault is not None, "scenario": fault["scenario"] if fault else None,
                    "fault_id": fault["id"] if fault else None,
                    "expires_in_seconds": max(0, fault["deadline"] - self.clock()) if fault else 0,
                    "pending_slow_requests": self.waiters}

    def audit(self):
        with self.lock:
            self._expire()
            return [dict(event) for event in self.events]

    async def reject_checkout(self, fault):
        if fault["scenario"] == "checkout_http_500":
            raise HTTPException(500, "Checkout failed. Your cart is unchanged. Please retry shortly.")
        if fault["scenario"] == "dependency_unavailable":
            raise HTTPException(503, "Checkout is temporarily unavailable. Your cart is unchanged.")
        with self.lock:
            if self.waiters >= self.MAX_WAITERS:
                raise HTTPException(429, "Checkout is busy. Your cart is unchanged. Please retry.")
            self.waiters += 1
        try:
            # Real elapsed-time bound even when a test supplies a frozen expiry clock.
            end = time.monotonic() + fault["delay_seconds"]
            while True:
                current = self.snapshot()
                if not current or current["id"] != fault["id"]:
                    raise HTTPException(409, "Checkout was interrupted. Your cart is unchanged. Please retry.")
                remaining = min(end - time.monotonic(), current["deadline"] - self.clock())
                if remaining <= 0:
                    break
                await asyncio.sleep(min(0.05, remaining))
            raise HTTPException(504, "Checkout timed out. Your cart is unchanged. Please retry shortly.")
        finally:
            with self.lock:
                self.waiters -= 1
