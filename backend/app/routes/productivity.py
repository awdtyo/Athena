"""Task, reminder and briefing endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.productivity import (
    ProductivityNotFoundError,
    ProductivityRuleError,
    ProductivityValidationError,
)
from backend.app.schemas import (
    ReminderCreateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)

router = APIRouter(tags=["productivity"])


def _service(request: Request) -> Any:
    return request.app.state.productivity


def _activity(request: Request) -> Any:
    return getattr(request.app.state, "activity", None)


def _translate(
    exc: Exception, *, not_found_code: str = "productivity_not_found"
) -> APIError:
    if isinstance(exc, ProductivityNotFoundError):
        return APIError(404, not_found_code, "Record not found.")
    if isinstance(exc, ProductivityRuleError):
        return APIError(409, "invalid_productivity_state", str(exc))
    if isinstance(exc, ProductivityValidationError):
        return APIError(422, "invalid_productivity_request", str(exc))
    return APIError(500, "internal_error", "Internal server error.")


@router.get("/tasks")
def list_tasks(
    request: Request,
    query: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None, max_length=20),
    priority: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        tasks, total = _service(request).list_tasks(
            query=query,
            status=status,
            priority=priority,
            limit=limit,
            offset=offset,
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    return {"tasks": tasks, "total": total}


@router.post("/tasks", status_code=201)
def create_task(
    payload: TaskCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        task = _service(request).create_task(
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            due_at=payload.due_at,
            source="user",
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    activity = _activity(request)
    if activity is not None:
        try:
            activity.record_task_created(task)
        except Exception:
            pass
    return {"task": task}


@router.get("/tasks/{task_id}")
def get_task(
    task_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        task = _service(request).get_task(task_id)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="task_not_found") from exc
    return {"task": task}


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: str,
    payload: TaskUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    service = _service(request)
    try:
        previous = service.get_task(task_id)
    except ProductivityNotFoundError:
        previous = None
    try:
        task = service.update_task(task_id, changes)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="task_not_found") from exc
    except (ProductivityValidationError, ProductivityRuleError) as exc:
        raise _translate(exc) from exc
    activity = _activity(request)
    if activity is not None and previous is not None:
        try:
            activity.record_task_changed("updated", previous, task)
        except Exception:
            pass
    return {"task": task}


@router.post("/tasks/{task_id}/complete")
def complete_task(
    task_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        previous = service.get_task(task_id)
    except ProductivityNotFoundError:
        previous = None
    try:
        task = service.complete_task(task_id)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="task_not_found") from exc
    except ProductivityRuleError as exc:
        raise _translate(exc) from exc
    activity = _activity(request)
    if activity is not None and previous is not None:
        try:
            activity.record_task_changed("completed", previous, task)
        except Exception:
            pass
    return {"task": task}


@router.post("/tasks/{task_id}/archive")
def archive_task(
    task_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        previous = service.get_task(task_id)
    except ProductivityNotFoundError:
        previous = None
    try:
        task = service.archive_task(task_id)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="task_not_found") from exc
    except ProductivityRuleError as exc:
        raise _translate(exc) from exc
    activity = _activity(request)
    if activity is not None and previous is not None:
        try:
            activity.record_task_changed("archived", previous, task)
        except Exception:
            pass
    return {"task": task}


@router.get("/reminders")
def list_reminders(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    upcoming_before: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        reminders, total = _service(request).list_reminders(
            status=status,
            upcoming_before=upcoming_before,
            limit=limit,
            offset=offset,
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    return {"reminders": reminders, "total": total}


@router.post("/reminders", status_code=201)
def create_reminder(
    payload: ReminderCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        reminder = _service(request).create_reminder(
            title=payload.title,
            note=payload.note,
            remind_at=payload.remind_at,
            timezone_name=payload.timezone,
            recurrence=payload.recurrence,
            task_id=payload.task_id,
            source="user",
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="task_not_found") from exc
    activity = _activity(request)
    if activity is not None:
        try:
            activity.record_reminder_created(reminder)
        except Exception:
            pass
    return {"reminder": reminder}


@router.get("/reminders/deliveries")
def list_reminder_deliveries(
    request: Request,
    reminder_id: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    deliveries = request.app.state.productivity.repository.list_deliveries(
        reminder_id, limit=limit
    )
    return {"deliveries": deliveries}


@router.get("/reminders/{reminder_id}")
def get_reminder(
    reminder_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        reminder = _service(request).get_reminder(reminder_id)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="reminder_not_found") from exc
    return {"reminder": reminder}


@router.post("/reminders/{reminder_id}/cancel")
def cancel_reminder(
    reminder_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        previous = service.get_reminder(reminder_id)
    except ProductivityNotFoundError:
        previous = None
    try:
        reminder = service.cancel_reminder(reminder_id)
    except ProductivityNotFoundError as exc:
        raise _translate(exc, not_found_code="reminder_not_found") from exc
    except ProductivityRuleError as exc:
        raise _translate(exc) from exc
    activity = _activity(request)
    if (
        activity is not None
        and previous is not None
        and previous.get("status") == "pending"
        and reminder.get("status") == "cancelled"
    ):
        try:
            activity.record_reminder_cancelled(previous)
        except Exception:
            pass
    return {"reminder": reminder}


@router.get("/briefings/daily")
def daily_briefing(
    request: Request,
    timezone: str | None = Query(default=None, max_length=64),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        briefing = _service(request).briefing(
            "daily", timezone_name=timezone
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    return {"briefing": briefing}


@router.get("/briefings/weekly")
def weekly_briefing(
    request: Request,
    timezone: str | None = Query(default=None, max_length=64),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        briefing = _service(request).briefing(
            "weekly", timezone_name=timezone
        )
    except ProductivityValidationError as exc:
        raise _translate(exc) from exc
    return {"briefing": briefing}
