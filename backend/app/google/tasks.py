"""Google Tasks adapter (official Tasks API v1).

Google Tasks are completely separate from ATHENA-native tasks stored in local
SQLite. Nothing is synchronized automatically in either direction. Every
create, update, complete or delete requires the `tasks_write` feature and exact
approval.
"""

from __future__ import annotations

from typing import Any, Callable

from backend.app.config import Settings
from backend.app.google.client import GoogleAPIClient
from backend.app.google.errors import (
    GoogleAPIError,
    GoogleConfirmationRequiredError,
    GoogleError,
    GoogleValidationError,
)
from backend.app.google.validators import (
    int_range,
    optional_text,
    parse_datetime,
    require_id,
    require_text,
    truncate,
    url_segment,
)

TASKS_BASE = "https://tasks.googleapis.com/tasks/v1"

_TASK_STATUSES = {"needsAction", "completed"}

AuditCallback = Callable[..., dict[str, Any]]


def _normalize_task(raw: Any, *, max_chars: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoogleAPIError("Google Tasks returned an invalid task.")
    notes = raw.get("notes") if isinstance(raw.get("notes"), str) else ""
    notes, notes_truncated = truncate(notes, max_chars)
    return {
        "id": str(raw.get("id") or ""),
        "title": str(raw.get("title") or "")[:1024],
        "notes": notes,
        "notes_truncated": notes_truncated,
        "status": str(raw.get("status") or ""),
        "due": raw.get("due") if isinstance(raw.get("due"), str) else None,
        "completed": (
            raw.get("completed") if isinstance(raw.get("completed"), str) else None
        ),
        "updated": raw.get("updated") if isinstance(raw.get("updated"), str) else None,
        "deleted": bool(raw.get("deleted")),
        "hidden": bool(raw.get("hidden")),
    }


def _normalize_tasklist(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoogleAPIError("Google Tasks returned an invalid task list.")
    return {
        "id": str(raw.get("id") or ""),
        "title": str(raw.get("title") or "")[:1024],
        "updated": raw.get("updated") if isinstance(raw.get("updated"), str) else None,
    }


class TasksAdapter:
    """Narrow Google Tasks operations kept separate from ATHENA tasks."""

    def __init__(
        self,
        client: GoogleAPIClient,
        settings: Settings,
        audit: AuditCallback,
    ) -> None:
        self.client = client
        self.settings = settings
        self._audit = audit

    def _record(
        self,
        action: str,
        status: str,
        *,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._audit(
            action=action,
            service="tasks",
            status=status,
            error_code=error_code,
            metadata=metadata,
        )

    def _audited(
        self,
        action: str,
        operation: Callable[[], dict[str, Any]],
        *,
        metadata: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        try:
            result = operation()
        except GoogleError as exc:
            self._record(
                action,
                "denied" if exc.status_code == 403 else "failure",
                error_code=exc.code,
            )
            raise
        self._record(
            action,
            "success",
            metadata=metadata(result) if metadata is not None else None,
        )
        return result

    def _limit(self, max_results: int | None, *, maximum: int = 100) -> int:
        return int_range(
            max_results
            if max_results is not None
            else min(self.settings.google_max_results, maximum),
            "max_results",
            minimum=1,
            maximum=maximum,
        )

    def list_tasklists(self, *, max_results: int | None = None) -> dict[str, Any]:
        """List Google Tasks task lists."""

        def run() -> dict[str, Any]:
            limit = self._limit(max_results)
            payload = self.client.get_json(
                f"{TASKS_BASE}/users/@me/lists",
                params={"maxResults": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Tasks returned an invalid task list response.")
            items: list[dict[str, Any]] = []
            raw_items = payload.get("items")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    items.append(_normalize_tasklist(item))
            return {
                "tasklists": items,
                "count": len(items),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "tasks_list_tasklists",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_tasks(
        self,
        *,
        tasklist_id: str,
        show_completed: bool | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        """List tasks in one Google Tasks list."""

        def run() -> dict[str, Any]:
            clean_list = require_id(tasklist_id, "tasklist_id")
            if show_completed is not None and not isinstance(show_completed, bool):
                raise GoogleValidationError("show_completed must be a boolean.")
            limit = self._limit(max_results)
            params: dict[str, Any] = {"maxResults": limit}
            if show_completed is not None:
                params["showCompleted"] = "true" if show_completed else "false"
                params["showHidden"] = "true" if show_completed else "false"
            payload = self.client.get_json(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}/tasks",
                params=params,
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Tasks returned an invalid task response.")
            tasks: list[dict[str, Any]] = []
            raw_items = payload.get("items")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    tasks.append(
                        _normalize_task(
                            item, max_chars=self.settings.google_max_content_chars
                        )
                    )
            return {
                "tasklist_id": clean_list,
                "tasks": tasks,
                "count": len(tasks),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "tasks_list_tasks",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def get_task(self, *, tasklist_id: str, task_id: str) -> dict[str, Any]:
        """Read one Google Task."""

        def run() -> dict[str, Any]:
            clean_list = require_id(tasklist_id, "tasklist_id")
            clean_task = require_id(task_id, "task_id")
            payload = self.client.get_json(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}"
                f"/tasks/{url_segment(clean_task)}"
            )
            task = _normalize_task(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not task["id"]:
                task["id"] = clean_task
            return {"tasklist_id": clean_list, "task": task}

        return self._audited("tasks_get_task", run)

    def create_task(
        self,
        *,
        tasklist_id: str,
        title: str,
        notes: str | None = None,
        due: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a Google Task after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_list = require_id(tasklist_id, "tasklist_id")
            clean_title = require_text(
                title, "title", max_length=1024, allow_newlines=False
            )
            body: dict[str, Any] = {"title": clean_title}
            if notes is not None:
                clean_notes = optional_text(
                    notes, "notes", max_length=8000, allow_newlines=True
                )
                if clean_notes:
                    body["notes"] = clean_notes
            if due is not None:
                body["due"] = parse_datetime(due, "due").isoformat()
            payload = self.client.post_json(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}/tasks",
                json_body=body,
            )
            task = _normalize_task(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not task["id"]:
                raise GoogleAPIError("Google Tasks did not confirm the created task.")
            return {
                "tasklist_id": clean_list,
                "task": task,
                "status": "created",
            }

        return self._audited(
            "tasks_create_task",
            run,
            metadata=lambda result: {"resource_id": result["task"]["id"]},
        )

    def update_task(
        self,
        *,
        tasklist_id: str,
        task_id: str,
        title: str | None = None,
        notes: str | None = None,
        due: str | None = None,
        status: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Update a Google Task after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_list = require_id(tasklist_id, "tasklist_id")
            clean_task = require_id(task_id, "task_id")
            body: dict[str, Any] = {}
            if title is not None:
                body["title"] = require_text(
                    title, "title", max_length=1024, allow_newlines=False
                )
            if notes is not None:
                body["notes"] = (
                    optional_text(notes, "notes", max_length=8000, allow_newlines=True)
                    or ""
                )
            if due is not None:
                body["due"] = parse_datetime(due, "due").isoformat()
            if status is not None:
                if status not in _TASK_STATUSES:
                    raise GoogleValidationError(
                        "status must be 'needsAction' or 'completed'."
                    )
                body["status"] = status
            if not body:
                raise GoogleValidationError(
                    "At least one task field must be provided to update."
                )
            payload = self.client.patch_json(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}"
                f"/tasks/{url_segment(clean_task)}",
                json_body=body,
            )
            task = _normalize_task(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not task["id"]:
                task["id"] = clean_task
            return {
                "tasklist_id": clean_list,
                "task": task,
                "status": "updated",
            }

        return self._audited(
            "tasks_update_task",
            run,
            metadata=lambda result: {"resource_id": result["task"]["id"]},
        )

    def complete_task(
        self, *, tasklist_id: str, task_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Mark a Google Task completed after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_list = require_id(tasklist_id, "tasklist_id")
            clean_task = require_id(task_id, "task_id")
            payload = self.client.patch_json(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}"
                f"/tasks/{url_segment(clean_task)}",
                json_body={"status": "completed"},
            )
            task = _normalize_task(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not task["id"]:
                task["id"] = clean_task
            if task["status"] != "completed":
                raise GoogleAPIError(
                    "Google Tasks did not confirm that the task was completed."
                )
            return {
                "tasklist_id": clean_list,
                "task": task,
                "status": "completed",
            }

        return self._audited(
            "tasks_complete_task",
            run,
            metadata=lambda result: {"resource_id": result["task"]["id"]},
        )

    def delete_task(
        self, *, tasklist_id: str, task_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Delete a Google Task after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_list = require_id(tasklist_id, "tasklist_id")
            clean_task = require_id(task_id, "task_id")
            self.client.delete(
                f"{TASKS_BASE}/lists/{url_segment(clean_list)}"
                f"/tasks/{url_segment(clean_task)}"
            )
            return {
                "tasklist_id": clean_list,
                "task_id": clean_task,
                "deleted": True,
                "status": "deleted",
            }

        return self._audited(
            "tasks_delete_task",
            run,
            metadata=lambda result: {"resource_id": result["task_id"]},
        )

    def check_access(self) -> None:
        """Minimal task lists call used by the connection check endpoint."""

        def run() -> dict[str, Any]:
            payload = self.client.get_json(
                f"{TASKS_BASE}/users/@me/lists",
                params={"maxResults": 1},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Tasks returned an invalid response.")
            return {"ok": True}

        self._audited("tasks_check", run)
