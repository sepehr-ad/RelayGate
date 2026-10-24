#!/usr/bin/env python3
"""Dashboard period totals must agree with retained historical request logs."""

import os
import tempfile
from inspect import signature
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import TypeAdapter

with tempfile.TemporaryDirectory(prefix="relaygate-dashboard-") as temp:
    os.environ["DATABASE_URL"] = f"sqlite:///{temp}/test.db"

    from app.admin_routes import dashboard
    from app.db import Base, SessionLocal, engine
    from app.models import RequestLog

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for index, status in enumerate(("success", "failed")):
            db.add(RequestLog(
                request_id=f"old-{index}", route_slug="sms", client_name="example",
                provider_name="example", source_ip="127.0.0.1", status=status,
                http_status=200 if status == "success" else 502, latency_ms=100,
                created_at=datetime.now(timezone.utc) - timedelta(days=4),
            ))
        db.commit()

        day = dashboard(window_hours=24, db=db, _=None)
        assert day["total_requests"] == 0
        assert day["success_rate"] is None and day["average_latency_ms"] is None
        assert len(day["recent_requests"]) == 2

        week = dashboard(window_hours=168, db=db, _=None)
        assert week["total_requests"] == 2 and week["successful_requests"] == 1
        assert week["failed_requests"] == 1 and week["success_rate"] == 50.0
        assert week["average_latency_ms"] == 100.0
        assert week["requests_by_client"] == [{"name": "example", "count": 2}]
        assert dashboard(window_hours=0, db=db, _=None)["total_requests"] == 2
        try:
            dashboard(window_hours=48, db=db, _=None)
            raise AssertionError("Invalid dashboard window was accepted")
        except HTTPException as error:
            assert error.status_code == 422

    # FastAPI receives query values as strings; integer validation must
    # convert them before invoking the dashboard handler.
    assert signature(dashboard).parameters["window_hours"].annotation is int
    assert TypeAdapter(int).validate_python("24") == 24

print("Dashboard window test: PASS")
