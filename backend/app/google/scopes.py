"""Least-privilege Google OAuth scope catalog and feature mapping.

Scope URIs and sensitivity classes were checked against official Google
documentation for Gmail, Calendar, Classroom, Drive and Tasks. Read scopes are
requested only for services explicitly enabled in configuration. Write scopes
are requested only when the corresponding write feature is explicitly enabled.
No Classroom write scope is defined here: ATHENA never submits coursework,
changes grades or modifies Classroom records.
"""

from __future__ import annotations

from dataclasses import dataclass

OPENID = "openid"
USERINFO_EMAIL = "https://www.googleapis.com/auth/userinfo.email"

GMAIL_READONLY = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
GMAIL_SEND = "https://www.googleapis.com/auth/gmail.send"

CALENDAR_CALENDARLIST_READONLY = (
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
)
CALENDAR_EVENTS_READONLY = (
    "https://www.googleapis.com/auth/calendar.events.readonly"
)
CALENDAR_EVENTS = "https://www.googleapis.com/auth/calendar.events"

CLASSROOM_COURSES_READONLY = (
    "https://www.googleapis.com/auth/classroom.courses.readonly"
)
CLASSROOM_ANNOUNCEMENTS_READONLY = (
    "https://www.googleapis.com/auth/classroom.announcements.readonly"
)
CLASSROOM_COURSEWORK_ME_READONLY = (
    "https://www.googleapis.com/auth/classroom.coursework.me.readonly"
)
CLASSROOM_COURSEWORKMATERIALS_READONLY = (
    "https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly"
)
CLASSROOM_SUBMISSIONS_ME_READONLY = (
    "https://www.googleapis.com/auth/classroom.student-submissions.me.readonly"
)

DRIVE_METADATA_READONLY = (
    "https://www.googleapis.com/auth/drive.metadata.readonly"
)
DRIVE_READONLY = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"

DOCUMENTS = "https://www.googleapis.com/auth/documents"

TASKS_READONLY = "https://www.googleapis.com/auth/tasks.readonly"
TASKS = "https://www.googleapis.com/auth/tasks"

BASE_SCOPES: tuple[str, ...] = (OPENID, USERINFO_EMAIL)

SERVICE_ORDER: tuple[str, ...] = (
    "gmail",
    "calendar",
    "classroom",
    "drive",
    "tasks",
)

SERVICE_READ_SCOPES: dict[str, tuple[str, ...]] = {
    "gmail": (GMAIL_READONLY,),
    "calendar": (CALENDAR_CALENDARLIST_READONLY, CALENDAR_EVENTS_READONLY),
    "classroom": (
        CLASSROOM_COURSES_READONLY,
        CLASSROOM_ANNOUNCEMENTS_READONLY,
        CLASSROOM_COURSEWORK_ME_READONLY,
        CLASSROOM_COURSEWORKMATERIALS_READONLY,
        CLASSROOM_SUBMISSIONS_ME_READONLY,
    ),
    "drive": (DRIVE_METADATA_READONLY, DRIVE_READONLY),
    "tasks": (TASKS_READONLY,),
}

WRITE_FEATURE_ORDER: tuple[str, ...] = (
    "gmail_draft",
    "gmail_send",
    "calendar_write",
    "drive_create",
    "drive_organize",
    "docs_write",
    "tasks_write",
)

WRITE_FEATURE_SCOPES: dict[str, tuple[str, ...]] = {
    "gmail_draft": (GMAIL_COMPOSE,),
    "gmail_send": (GMAIL_SEND,),
    "calendar_write": (CALENDAR_EVENTS,),
    "drive_create": (DRIVE_FILE,),
    "drive_organize": (DRIVE_FILE,),
    "docs_write": (DOCUMENTS, DRIVE_FILE),
    "tasks_write": (TASKS,),
}

WRITE_FEATURE_SERVICE: dict[str, str] = {
    "gmail_draft": "gmail",
    "gmail_send": "gmail",
    "calendar_write": "calendar",
    "drive_create": "drive",
    "drive_organize": "drive",
    "docs_write": "drive",
    "tasks_write": "tasks",
}

SCOPE_DESCRIPTIONS: dict[str, str] = {
    OPENID: "Confirm your Google account identity.",
    USERINFO_EMAIL: "View your primary Google Account email address.",
    GMAIL_READONLY: "Read Gmail messages and settings (restricted scope).",
    GMAIL_COMPOSE: "Create and manage Gmail drafts (also permits sending).",
    GMAIL_SEND: "Send email on your behalf (sensitive scope).",
    CALENDAR_CALENDARLIST_READONLY: "View your list of Google calendars.",
    CALENDAR_EVENTS_READONLY: "View events on your Google calendars.",
    CALENDAR_EVENTS: "Create, edit and delete events on your calendars.",
    CLASSROOM_COURSES_READONLY: "View your Google Classroom courses.",
    CLASSROOM_ANNOUNCEMENTS_READONLY: "View Classroom announcements.",
    CLASSROOM_COURSEWORK_ME_READONLY: "View your Classroom coursework and grades.",
    CLASSROOM_COURSEWORKMATERIALS_READONLY: "View Classroom classwork materials.",
    CLASSROOM_SUBMISSIONS_ME_READONLY: "View your own Classroom submission status.",
    DRIVE_METADATA_READONLY: "View metadata for files in Google Drive.",
    DRIVE_READONLY: "View and download Google Drive files (restricted scope).",
    DRIVE_FILE: "Create or modify only Drive files this app creates or opens.",
    DOCUMENTS: "Create and edit Google Docs documents (restricted scope).",
    TASKS_READONLY: "View your Google Tasks task lists and tasks.",
    TASKS: "Create, edit and delete Google Tasks.",
}

SERVICE_LIMITATIONS: dict[str, str] = {
    "gmail": (
        "Restricted scope; Google may require OAuth verification and a security "
        "assessment for external production apps. Gmail.compose also permits "
        "sending, so ATHENA enforces draft-only and per-message send gates in code."
    ),
    "calendar": (
        "Read access is limited to calendars and events. Creating or editing "
        "events requires the separate calendar_write feature and exact approval."
    ),
    "classroom": (
        "Classroom availability depends on account type, role, institution or "
        "admin settings, granted scopes and API exposure. ATHENA is read-only: "
        "it cannot submit coursework, alter grades or modify Classroom records."
    ),
    "drive": (
        "Restricted scopes; Google may require verification and a security "
        "assessment for external production apps. drive.file only permits files "
        "this app creates or opens, so moving or deleting arbitrary files may be "
        "denied. Drive indexing is not implemented."
    ),
    "tasks": (
        "Google Tasks are separate from ATHENA-native tasks. Nothing is synced "
        "automatically in either direction; changes require exact approval."
    ),
}


@dataclass(frozen=True)
class ScopeRequirement:
    """Scopes required for one service read or write feature."""

    service: str
    scopes: tuple[str, ...]
    description: str


def normalize_scopes(scopes: list[str] | tuple[str, ...] | str) -> list[str]:
    """Return a de-duplicated, order-preserving list of scope URIs."""
    if isinstance(scopes, str):
        raw_items = scopes.split()
    else:
        raw_items = list(scopes)
    result: list[str] = []
    for item in raw_items:
        cleaned = str(item).strip()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def required_scopes(
    *,
    read_services: list[str] | tuple[str, ...],
    write_features: list[str] | tuple[str, ...],
) -> list[str]:
    """Compute the exact scopes needed for the enabled read services/features."""
    scopes: list[str] = list(BASE_SCOPES)
    for service in SERVICE_ORDER:
        if service in read_services:
            scopes.extend(SERVICE_READ_SCOPES[service])
    for feature in WRITE_FEATURE_ORDER:
        if feature in write_features:
            scopes.extend(WRITE_FEATURE_SCOPES[feature])
    return normalize_scopes(scopes)


def missing_scopes(granted: list[str] | tuple[str, ...], required: list[str]) -> list[str]:
    """Return required scopes that are not present in the granted scope list."""
    granted_set = set(granted)
    return [scope for scope in required if scope not in granted_set]


def missing_write_scopes(
    service: str,
    granted: list[str] | tuple[str, ...],
    write_features: list[str] | tuple[str, ...],
) -> list[str]:
    """Return missing write scopes for features of a service that are enabled."""
    missing: list[str] = []
    for feature in WRITE_FEATURE_ORDER:
        if feature not in write_features:
            continue
        if WRITE_FEATURE_SERVICE[feature] != service:
            continue
        for scope in WRITE_FEATURE_SCOPES[feature]:
            if scope not in granted and scope not in missing:
                missing.append(scope)
    return missing


def feature_enabled(
    feature: str, write_features: list[str] | tuple[str, ...]
) -> bool:
    return feature in write_features


def service_payload(
    service: str,
    *,
    read_enabled: bool,
    granted: list[str],
    write_features: list[str],
) -> dict[str, object]:
    """Build the safe status payload for one Google service."""
    read_scopes = list(SERVICE_READ_SCOPES[service])
    read_missing = missing_scopes(granted, read_scopes)
    service_features: list[dict[str, object]] = []
    for feature in WRITE_FEATURE_ORDER:
        if WRITE_FEATURE_SERVICE[feature] != service:
            continue
        enabled = feature in write_features
        feature_scopes = list(WRITE_FEATURE_SCOPES[feature])
        service_features.append(
            {
                "id": feature,
                "enabled": enabled,
                "scopes": feature_scopes,
                "scope_descriptions": [
                    SCOPE_DESCRIPTIONS.get(scope, scope) for scope in feature_scopes
                ],
                "missing_scopes": missing_scopes(granted, feature_scopes),
                "requires_approval": True,
            }
        )
    return {
        "id": service,
        "name": service.title(),
        "read_enabled": read_enabled,
        "read_scopes": read_scopes,
        "read_scope_descriptions": [
            SCOPE_DESCRIPTIONS.get(scope, scope) for scope in read_scopes
        ],
        "missing_read_scopes": read_missing,
        "scopes_granted": bool(read_enabled and not read_missing),
        "write_features": service_features,
        "limitation": SERVICE_LIMITATIONS[service],
    }
