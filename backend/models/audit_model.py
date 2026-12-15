"""Audit logging model."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from backend.db import execute_write


def log_audit_event(
    action: str,
    entity_type: str,
    entity_id: Optional[Any] = None,
    actor_user_id: Optional[int] = None,
    actor_role: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    cur=None,
) -> None:
    """Persist an audit log entry inside an existing cursor or standalone write."""
    sql = """
        INSERT INTO audit_logs (actor_user_id, actor_role, action, entity_type, entity_id, details_json, ip_address)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """
    params = (
        actor_user_id,
        actor_role,
        action[:100],
        entity_type[:80],
        str(entity_id)[:80] if entity_id is not None else None,
        json.dumps(details, ensure_ascii=False) if details is not None else None,
        ip_address[:64] if ip_address else None,
    )
    if cur is not None:
        cur.execute(sql, params)
    else:
        execute_write(sql, params)
