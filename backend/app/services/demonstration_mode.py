"""D1 mode preferences only: no fault controls, migrations or recovery executor."""
import time
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import text

from app.models.audit_log import AuditLog
from app.services.automatic_detection import CONFIG, LEASE_KEY, latest, monitor_status, preferences

MODE = "demonstration_mode"


def revision(row):
    return row.id if row else 0


def pause_verified(db):
    """Nonblocking barrier against all G2 ticks, including another backend process.

    Caller has read disabled configuration before this check. A tick starting
    after this transaction ends will read disabled configuration. Failure to
    acquire is conservative: another resource may be in flight. No heartbeat
    timeout is treated as proof that an in-flight cycle finished.
    """
    if db.get_bind().dialect.name != "postgresql":
        return None
    return bool(db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE_KEY}))


def mode_status(db, resource, worker_enabled):
    entry = latest(db, resource.id, [MODE])
    config_entry = latest(db, resource.id, [CONFIG])
    monitor = monitor_status(db, resource, worker_enabled)
    details = entry.details if entry else None
    active = bool(details and not details["restored"])
    conflict = bool(active and details["config_revision"] != revision(config_entry))
    effective = "unavailable"
    if not monitor["enabled"]:
        barrier = pause_verified(db)
        effective = "paused" if barrier is True else "pausing" if barrier is False else "pause_unverified"
    elif monitor["state"] == "runtime_mismatch":
        effective = "runtime_mismatch"
    elif monitor["state"] in ("active", "degraded"):
        # An old success must not certify a newly enabled configuration.
        last = monitor["last_attempt"]
        changed_at = config_entry.created_at.timestamp() if config_entry else 0
        if config_entry and config_entry.created_at.tzinfo is None:
            changed_at = config_entry.created_at.replace(tzinfo=timezone.utc).timestamp()
        if active:
            changed_at = max(changed_at, details["requested_at"])
        effective = monitor["state"] if last["started_at"] >= changed_at else "awaiting_cycle"
    return {
        "resource_id": str(resource.id), "revision": revision(entry),
        "requested_mode": details["requested_mode"] if active else None,
        "effective_state": effective, "configuration_conflict": conflict,
        "original_configuration": details["original_configuration"] if details else None,
        "restore_available": active and not conflict, "restored": bool(details and details["restored"]),
        "monitor": monitor, "recovery_available": False,
        "pause_note": "An in-flight cycle may finish after pause. Paused requires a worker exclusion check.",
    }


def change_mode(db, resource, user, mode, expected_revision, *, validate_enable):
    """Caller holds the resource row lock, shared with existing configuration API.

    Snapshot, configuration and mode event commit atomically. Configuration row
    identity detects intervening changes, even changes subsequently reversed.
    """
    entry = latest(db, resource.id, [MODE])
    config_entry = latest(db, resource.id, [CONFIG])
    details = entry.details if entry else None
    active = bool(details and not details["restored"])
    conflict = bool(active and details["config_revision"] != revision(config_entry))
    if conflict and mode != "manual":
        raise HTTPException(409, "Detector configuration changed outside mode control; no settings overwritten.")
    # Safe replay of the same outcome produces no additional audit writes.
    if not conflict and details and ((mode == "restore" and details["restored"]) or
                    (active and mode == details["requested_mode"])):
        if preferences(db, resource.id)["enabled"]:
            validate_enable(resource)
        return
    if expected_revision != revision(entry):
        raise HTTPException(409, "Mode changed since it was read. Refresh before trying again.")
    current = dict(preferences(db, resource.id))
    if mode == "restore":
        if not active:
            raise HTTPException(409, "There is no original configuration to restore.")
        original = details["original_configuration"]
        target = dict(original)
    else:
        # A conflicting manual request starts a new snapshot; retain old audits,
        # but never restore an obsolete configuration over intervening changes.
        original = details["original_configuration"] if active and not conflict else current
        target = {**current, "enabled": mode == "aiops"}
    if target["enabled"]:
        validate_enable(resource)
    if target != current:
        config_entry = AuditLog(user_id=user.id, action=CONFIG, resource_type="infrastructure_resource",
                               resource_id=str(resource.id), details=target,
                               created_at=datetime.now(timezone.utc))
        db.add(config_entry)
        db.flush()
    db.add(AuditLog(user_id=user.id, action=MODE, resource_type="infrastructure_resource",
                   resource_id=str(resource.id), details={
                       "requested_mode": None if mode == "restore" else mode,
                       "original_configuration": original, "config_revision": revision(config_entry),
                       "restored": mode == "restore", "requested_at": time.time(),
                   }))
    db.commit()
