"""Read-only Google Classroom adapter.

ATHENA never submits coursework, changes grades or modifies Classroom records.
There are no Classroom write methods or write scopes in this module. Google may
deny access depending on account type, role, institution settings, granted
scopes or API availability; those denials are reported honestly.
"""

from __future__ import annotations

from typing import Any, Callable

from backend.app.config import Settings
from backend.app.google.client import GoogleAPIClient
from backend.app.google.errors import (
    GoogleAccessDeniedError,
    GoogleAPIError,
    GoogleClassroomUnavailableError,
    GoogleError,
    GoogleValidationError,
)
from backend.app.google.validators import (
    int_range,
    optional_text,
    require_id,
    truncate,
    url_segment,
)

CLASSROOM_BASE = "https://classroom.googleapis.com/v1"

_COURSE_STATES = {"ACTIVE", "ARCHIVED", "PROVISIONED", "DECLINED", "SUSPENDED"}

AuditCallback = Callable[..., dict[str, Any]]


def _normalize_course(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoogleAPIError("Google Classroom returned an invalid course.")
    return {
        "id": str(raw.get("id") or ""),
        "name": str(raw.get("name") or "")[:500],
        "section": str(raw.get("section") or "")[:500],
        "description_heading": str(raw.get("descriptionHeading") or "")[:1000],
        "room": str(raw.get("room") or "")[:200],
        "owner_id": raw.get("ownerId") if isinstance(raw.get("ownerId"), str) else None,
        "state": str(raw.get("courseState") or ""),
        "alternate_link": (
            raw.get("alternateLink")
            if isinstance(raw.get("alternateLink"), str)
            else None
        ),
        "creation_time": raw.get("creationTime")
        if isinstance(raw.get("creationTime"), str)
        else None,
        "update_time": raw.get("updateTime")
        if isinstance(raw.get("updateTime"), str)
        else None,
    }


def _normalize_material_item(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    drive = item.get("driveFile") if isinstance(item.get("driveFile"), dict) else None
    if drive and isinstance(drive.get("driveFile"), dict):
        file_info = drive["driveFile"]
        return {
            "type": "drive_file",
            "id": file_info.get("id"),
            "title": file_info.get("title"),
            "alternate_link": file_info.get("alternateLink"),
        }
    youtube = item.get("youtubeVideo") if isinstance(item.get("youtubeVideo"), dict) else None
    if youtube:
        return {
            "type": "youtube_video",
            "id": youtube.get("id"),
            "title": youtube.get("title"),
            "alternate_link": youtube.get("alternateLink"),
        }
    link = item.get("link") if isinstance(item.get("link"), dict) else None
    if link:
        return {
            "type": "link",
            "url": link.get("url"),
            "title": link.get("title"),
        }
    form = item.get("form") if isinstance(item.get("form"), dict) else None
    if form:
        return {
            "type": "form",
            "title": form.get("title"),
            "form_url": form.get("formUrl"),
        }
    return None


class ClassroomAdapter:
    """Read-only Google Classroom operations."""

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
            service="classroom",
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
        except GoogleAccessDeniedError as exc:
            mapped = GoogleClassroomUnavailableError()
            self._record(action, "denied", error_code=mapped.code)
            raise mapped from exc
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

    def _page_size(self, page_size: int | None) -> int:
        return int_range(
            page_size if page_size is not None else self.settings.google_max_results,
            "page_size",
            minimum=1,
            maximum=100,
        )

    def list_courses(
        self,
        *,
        page_size: int | None = None,
        course_state: str | None = None,
    ) -> dict[str, Any]:
        """List Classroom courses visible to the connected account."""

        def run() -> dict[str, Any]:
            limit = self._page_size(page_size)
            params: dict[str, Any] = {"pageSize": limit}
            if course_state is not None:
                clean_state = require_id(course_state, "course_state").upper()
                if clean_state not in _COURSE_STATES:
                    raise GoogleValidationError("course_state is not supported.")
                params["courseStates"] = clean_state
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses", params=params
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Classroom returned an invalid course list.")
            courses: list[dict[str, Any]] = []
            raw_courses = payload.get("courses")
            if isinstance(raw_courses, list):
                for item in raw_courses[:limit]:
                    courses.append(_normalize_course(item))
            return {
                "courses": courses,
                "count": len(courses),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "classroom_list_courses",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_announcements(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        """List announcements for one course."""

        def run() -> dict[str, Any]:
            clean_course = require_id(course_id, "course_id")
            limit = self._page_size(page_size)
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses/{url_segment(clean_course)}/announcements",
                params={"pageSize": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError(
                    "Google Classroom returned an invalid announcement list."
                )
            announcements: list[dict[str, Any]] = []
            raw_items = payload.get("announcements")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    if not isinstance(item, dict):
                        continue
                    text = str(item.get("text") or "")
                    text, truncated = truncate(
                        text, self.settings.google_max_content_chars
                    )
                    announcements.append(
                        {
                            "id": str(item.get("id") or ""),
                            "text": text,
                            "text_truncated": truncated,
                            "state": str(item.get("state") or ""),
                            "creation_time": item.get("creationTime"),
                            "update_time": item.get("updateTime"),
                            "alternate_link": item.get("alternateLink"),
                            "creator_user_id": item.get("creatorUserId"),
                        }
                    )
            return {
                "course_id": clean_course,
                "announcements": announcements,
                "count": len(announcements),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "classroom_list_announcements",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_coursework(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        """List coursework (no grades) for one course."""

        def run() -> dict[str, Any]:
            clean_course = require_id(course_id, "course_id")
            limit = self._page_size(page_size)
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses/{url_segment(clean_course)}/courseWork",
                params={"pageSize": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError(
                    "Google Classroom returned an invalid coursework list."
                )
            items_out: list[dict[str, Any]] = []
            raw_items = payload.get("courseWork")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    if not isinstance(item, dict):
                        continue
                    description = str(item.get("description") or "")
                    description, truncated = truncate(
                        description, self.settings.google_max_content_chars
                    )
                    items_out.append(
                        {
                            "id": str(item.get("id") or ""),
                            "course_id": str(item.get("courseId") or clean_course),
                            "title": str(item.get("title") or "")[:500],
                            "description": description,
                            "description_truncated": truncated,
                            "state": str(item.get("state") or ""),
                            "work_type": str(item.get("workType") or ""),
                            "due_date": (
                                item.get("dueDate")
                                if isinstance(item.get("dueDate"), dict)
                                else None
                            ),
                            "due_time": (
                                item.get("dueTime")
                                if isinstance(item.get("dueTime"), dict)
                                else None
                            ),
                            "alternate_link": item.get("alternateLink"),
                            "creation_time": item.get("creationTime"),
                            "update_time": item.get("updateTime"),
                        }
                    )
            return {
                "course_id": clean_course,
                "coursework": items_out,
                "count": len(items_out),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "classroom_list_coursework",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_coursework_materials(
        self, *, course_id: str, page_size: int | None = None
    ) -> dict[str, Any]:
        """List classwork materials and bounded material links for one course."""

        def run() -> dict[str, Any]:
            clean_course = require_id(course_id, "course_id")
            limit = self._page_size(page_size)
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses/{url_segment(clean_course)}/courseWorkMaterials",
                params={"pageSize": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError(
                    "Google Classroom returned an invalid materials list."
                )
            materials: list[dict[str, Any]] = []
            raw_items = payload.get("courseWorkMaterial")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    if not isinstance(item, dict):
                        continue
                    description = str(item.get("description") or "")
                    description, truncated = truncate(
                        description, self.settings.google_max_content_chars
                    )
                    links: list[dict[str, Any]] = []
                    raw_materials = item.get("materials")
                    if isinstance(raw_materials, list):
                        for material in raw_materials[:20]:
                            normalized = _normalize_material_item(material)
                            if normalized is not None:
                                links.append(normalized)
                    materials.append(
                        {
                            "id": str(item.get("id") or ""),
                            "course_id": str(item.get("courseId") or clean_course),
                            "title": str(item.get("title") or "")[:500],
                            "description": description,
                            "description_truncated": truncated,
                            "state": str(item.get("state") or ""),
                            "creation_time": item.get("creationTime"),
                            "update_time": item.get("updateTime"),
                            "alternate_link": item.get("alternateLink"),
                            "materials": links,
                        }
                    )
            return {
                "course_id": clean_course,
                "materials": materials,
                "count": len(materials),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "classroom_list_coursework_materials",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_my_submissions(
        self,
        *,
        course_id: str,
        coursework_id: str,
        page_size: int | None = None,
    ) -> dict[str, Any]:
        """Read only the connected user's own submission status (no grades)."""

        def run() -> dict[str, Any]:
            clean_course = require_id(course_id, "course_id")
            clean_coursework = require_id(coursework_id, "coursework_id")
            limit = self._page_size(page_size)
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses/{url_segment(clean_course)}"
                f"/courseWork/{url_segment(clean_coursework)}/studentSubmissions",
                params={"userId": "me", "pageSize": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError(
                    "Google Classroom returned an invalid submission list."
                )
            submissions: list[dict[str, Any]] = []
            raw_items = payload.get("studentSubmissions")
            if isinstance(raw_items, list):
                for item in raw_items[:limit]:
                    if not isinstance(item, dict):
                        continue
                    state = str(item.get("state") or "")
                    submissions.append(
                        {
                            "id": str(item.get("id") or ""),
                            "course_id": str(item.get("courseId") or clean_course),
                            "coursework_id": str(
                                item.get("courseWorkId") or clean_coursework
                            ),
                            "state": state,
                            "late": bool(item.get("late")),
                            "turned_in": state in {"TURNED_IN", "RETURNED"},
                            "update_time": item.get("updateTime"),
                            "alternate_link": item.get("alternateLink"),
                        }
                    )
            return {
                "course_id": clean_course,
                "coursework_id": clean_coursework,
                "submissions": submissions,
                "count": len(submissions),
            }

        return self._audited(
            "classroom_list_my_submissions",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def check_access(self) -> None:
        """Minimal courses call used by the connection check endpoint."""

        def run() -> dict[str, Any]:
            payload = self.client.get_json(
                f"{CLASSROOM_BASE}/courses",
                params={"pageSize": 1, "courseStates": "ACTIVE"},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Classroom returned an invalid response.")
            return {"ok": True}

        self._audited("classroom_check", run)
