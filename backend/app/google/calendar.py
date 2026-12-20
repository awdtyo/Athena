"""Google Calendar adapter (official Calendar API v3).

Read-only listing, conflict detection and study-slot suggestion are free-tier
tools. Creating, updating and deleting events require the separate
`calendar_write` feature and exact approval of the proposed change. Event
changes use `sendUpdates=none` by default so Google does not email guests
without an additional explicit action.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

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
    validate_recipients,
)

CALENDAR_BASE = "https://www.googleapis.com/calendar/v3"

AuditCallback = Callable[..., dict[str, Any]]


def _normalize_event(raw: Any, *, max_chars: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoogleAPIError("Google Calendar returned an invalid event.")
    start_raw = raw.get("start") if isinstance(raw.get("start"), dict) else {}
    end_raw = raw.get("end") if isinstance(raw.get("end"), dict) else {}
    start = {
        key: start_raw[key]
        for key in ("dateTime", "date", "timeZone")
        if isinstance(start_raw.get(key), str)
    }
    end = {
        key: end_raw[key]
        for key in ("dateTime", "date", "timeZone")
        if isinstance(end_raw.get(key), str)
    }
    description = raw.get("description") if isinstance(raw.get("description"), str) else ""
    description, description_truncated = truncate(description, max_chars)
    attendees: list[dict[str, Any]] = []
    raw_attendees = raw.get("attendees")
    if isinstance(raw_attendees, list):
        for item in raw_attendees[:100]:
            if not isinstance(item, dict):
                continue
            entry: dict[str, Any] = {}
            for key in ("email", "displayName", "responseStatus", "optional"):
                if key in item and isinstance(item[key], (str, bool)):
                    entry[key] = item[key]
            if entry:
                attendees.append(entry)
    creator = raw.get("creator") if isinstance(raw.get("creator"), dict) else {}
    organizer = raw.get("organizer") if isinstance(raw.get("organizer"), dict) else {}
    return {
        "id": str(raw.get("id") or ""),
        "summary": str(raw.get("summary") or "")[:500],
        "description": description,
        "description_truncated": description_truncated,
        "location": str(raw.get("location") or "")[:500],
        "status": str(raw.get("status") or ""),
        "html_link": raw.get("htmlLink") if isinstance(raw.get("htmlLink"), str) else None,
        "start": start,
        "end": end,
        "attendees": attendees,
        "creator_email": creator.get("email") if isinstance(creator.get("email"), str) else None,
        "organizer_email": (
            organizer.get("email") if isinstance(organizer.get("email"), str) else None
        ),
        "recurring_event_id": (
            raw.get("recurringEventId")
            if isinstance(raw.get("recurringEventId"), str)
            else None
        ),
        "updated": raw.get("updated") if isinstance(raw.get("updated"), str) else None,
    }


def _event_interval(raw: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, datetime] | None:
    """Return a UTC interval for an event, supporting date-only events."""
    start_raw = raw.get("start") if isinstance(raw.get("start"), dict) else {}
    end_raw = raw.get("end") if isinstance(raw.get("end"), dict) else {}

    def parse_point(value: dict[str, Any], *, is_end: bool) -> datetime | None:
        date_time = value.get("dateTime")
        if isinstance(date_time, str) and date_time:
            try:
                parsed = datetime.fromisoformat(date_time.replace("Z", "+00:00"))
            except ValueError:
                return None
            if parsed.tzinfo is None:
                event_tz_name = value.get("timeZone")
                try:
                    event_tz = ZoneInfo(event_tz_name) if isinstance(event_tz_name, str) else tz
                except Exception:
                    event_tz = tz
                parsed = parsed.replace(tzinfo=event_tz)
            return parsed.astimezone(timezone.utc)
        date_value = value.get("date")
        if isinstance(date_value, str) and date_value:
            try:
                parsed_date = date.fromisoformat(date_value)
            except ValueError:
                return None
            local = datetime.combine(parsed_date, time.min, tzinfo=tz)
            if is_end:
                local += timedelta(days=1)
            return local.astimezone(timezone.utc)
        return None

    start = parse_point(start_raw, is_end=False)
    end = parse_point(end_raw, is_end=True)
    if start is None or end is None or end <= start:
        return None
    return start, end


class CalendarAdapter:
    """Narrow Google Calendar operations with explicit write confirmation."""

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
            service="calendar",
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

    def list_calendars(self, *, max_results: int | None = None) -> dict[str, Any]:
        """List calendars visible to the connected account."""

        def run() -> dict[str, Any]:
            limit = int_range(
                max_results if max_results is not None else self.settings.google_max_results,
                "max_results",
                minimum=1,
                maximum=250,
            )
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/users/me/calendarList",
                params={"maxResults": limit},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Calendar returned an invalid calendar list.")
            calendars: list[dict[str, Any]] = []
            items = payload.get("items")
            if isinstance(items, list):
                for item in items[:limit]:
                    if not isinstance(item, dict):
                        continue
                    calendars.append(
                        {
                            "id": str(item.get("id") or ""),
                            "summary": str(item.get("summary") or "")[:300],
                            "description": str(item.get("description") or "")[:1000],
                            "primary": bool(item.get("primary")),
                            "access_role": str(item.get("accessRole") or ""),
                            "time_zone": (
                                item.get("timeZone")
                                if isinstance(item.get("timeZone"), str)
                                else None
                            ),
                        }
                    )
            return {"calendars": calendars, "count": len(calendars)}

        return self._audited(
            "calendar_list_calendars",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def list_events(
        self,
        *,
        calendar_id: str = "primary",
        time_min: str | None = None,
        time_max: str | None = None,
        query: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        """List events in a time window with bounded results."""

        def run() -> dict[str, Any]:
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            limit = int_range(
                max_results if max_results is not None else self.settings.google_max_results,
                "max_results",
                minimum=1,
                maximum=250,
            )
            params: dict[str, Any] = {
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": limit,
            }
            if time_min is not None:
                params["timeMin"] = parse_datetime(time_min, "time_min").isoformat()
            if time_max is not None:
                params["timeMax"] = parse_datetime(time_max, "time_max").isoformat()
            if time_min is not None and time_max is not None:
                if parse_datetime(time_min, "time_min") >= parse_datetime(time_max, "time_max"):
                    raise GoogleValidationError("time_max must be after time_min.")
            if query is not None:
                clean_query = optional_text(
                    query, "query", max_length=500, allow_newlines=False
                )
                if clean_query:
                    params["q"] = clean_query
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}/events",
                params=params,
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Calendar returned an invalid event list.")
            events: list[dict[str, Any]] = []
            items = payload.get("items")
            if isinstance(items, list):
                for item in items[:limit]:
                    events.append(
                        _normalize_event(
                            item, max_chars=self.settings.google_max_content_chars
                        )
                    )
            return {
                "calendar_id": clean_calendar,
                "events": events,
                "count": len(events),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "calendar_list_events",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def get_event(self, *, event_id: str, calendar_id: str = "primary") -> dict[str, Any]:
        """Read one Calendar event by identifier."""

        def run() -> dict[str, Any]:
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            clean_event = require_id(event_id, "event_id")
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}"
                f"/events/{url_segment(clean_event)}"
            )
            event = _normalize_event(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not event["id"]:
                event["id"] = clean_event
            return {"calendar_id": clean_calendar, "event": event}

        return self._audited("calendar_get_event", run)

    def find_conflicts(
        self,
        *,
        calendar_id: str = "primary",
        time_min: str,
        time_max: str,
    ) -> dict[str, Any]:
        """Find events overlapping a requested interval."""

        def run() -> dict[str, Any]:
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            start = parse_datetime(time_min, "time_min")
            end = parse_datetime(time_max, "time_max")
            if end <= start:
                raise GoogleValidationError("time_max must be after time_min.")
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}/events",
                params={
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "timeMin": start.isoformat(),
                    "timeMax": end.isoformat(),
                    "maxResults": 100,
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Calendar returned an invalid event list.")
            conflicts: list[dict[str, Any]] = []
            raw_items = payload.get("items")
            if isinstance(raw_items, list):
                for raw in raw_items:
                    if not isinstance(raw, dict):
                        continue
                    if raw.get("status") == "cancelled":
                        continue
                    interval = _event_interval(raw, ZoneInfo(self.settings.timezone))
                    if interval is None:
                        continue
                    event_start, event_end = interval
                    if event_start < end and event_end > start:
                        conflicts.append(
                            _normalize_event(
                                raw,
                                max_chars=self.settings.google_max_content_chars,
                            )
                        )
            return {
                "calendar_id": clean_calendar,
                "time_min": start.isoformat(),
                "time_max": end.isoformat(),
                "conflicts": conflicts,
                "count": len(conflicts),
            }

        return self._audited(
            "calendar_find_conflicts",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def suggest_study_slots(
        self,
        *,
        duration_minutes: int,
        after: str | None = None,
        before: str | None = None,
        days: int = 7,
        calendar_id: str = "primary",
        max_slots: int = 5,
    ) -> dict[str, Any]:
        """Suggest free daytime study slots from busy Calendar events."""

        def run() -> dict[str, Any]:
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            duration = int_range(
                duration_minutes, "duration_minutes", minimum=15, maximum=480
            )
            day_count = int_range(days, "days", minimum=1, maximum=14)
            slot_limit = int_range(max_slots, "max_slots", minimum=1, maximum=10)
            tz = ZoneInfo(self.settings.timezone)
            now = datetime.now(timezone.utc)
            if after is not None:
                after_dt = parse_datetime(after, "after")
            else:
                local_now = now.astimezone(tz)
                rounded_minutes = ((local_now.minute + 14) // 15) * 15
                after_dt = local_now.replace(
                    minute=0, second=0, microsecond=0
                ) + timedelta(minutes=rounded_minutes)
                after_dt = after_dt.astimezone(timezone.utc)
            if before is not None:
                before_dt = parse_datetime(before, "before")
            else:
                local_after = after_dt.astimezone(tz)
                end_local = datetime.combine(
                    local_after.date() + timedelta(days=day_count),
                    time(21, 0),
                    tzinfo=tz,
                )
                before_dt = end_local.astimezone(timezone.utc)
            if before_dt <= after_dt:
                raise GoogleValidationError("before must be after after.")
            if before_dt - after_dt > timedelta(days=31):
                raise GoogleValidationError(
                    "The study-slot search window must be 31 days or less."
                )
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}/events",
                params={
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "timeMin": after_dt.isoformat(),
                    "timeMax": before_dt.isoformat(),
                    "maxResults": 250,
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Calendar returned an invalid event list.")
            busy: list[tuple[datetime, datetime]] = []
            raw_items = payload.get("items")
            if isinstance(raw_items, list):
                for raw in raw_items:
                    if not isinstance(raw, dict):
                        continue
                    if raw.get("status") == "cancelled" or raw.get("transparency") == "transparent":
                        continue
                    interval = _event_interval(raw, tz)
                    if interval is not None:
                        busy.append(interval)
            busy.sort()
            merged: list[tuple[datetime, datetime]] = []
            for start_i, end_i in busy:
                if merged and start_i <= merged[-1][1]:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], end_i))
                else:
                    merged.append((start_i, end_i))

            slots: list[dict[str, Any]] = []
            local_after = after_dt.astimezone(tz)
            local_before = before_dt.astimezone(tz)
            current_date = local_after.date()
            last_date = local_before.date()
            while current_date <= last_date and len(slots) < slot_limit:
                window_start = datetime.combine(current_date, time(9, 0), tzinfo=tz)
                window_end = datetime.combine(current_date, time(21, 0), tzinfo=tz)
                if window_start < local_after:
                    window_start = local_after
                if window_end > local_before:
                    window_end = local_before
                if window_end <= window_start:
                    current_date += timedelta(days=1)
                    continue
                cursor = window_start.astimezone(timezone.utc)
                limit_dt = window_end.astimezone(timezone.utc)
                for busy_start, busy_end in merged:
                    if busy_end <= cursor:
                        continue
                    if busy_start >= limit_dt:
                        break
                    if busy_start > cursor:
                        gap_end = min(busy_start, limit_dt)
                        if gap_end - cursor >= timedelta(minutes=duration):
                            slot_end = cursor + timedelta(minutes=duration)
                            if cursor > now:
                                slots.append(
                                    {
                                        "start": cursor.astimezone(tz).isoformat(),
                                        "end": slot_end.astimezone(tz).isoformat(),
                                        "timezone": self.settings.timezone,
                                    }
                                )
                                if len(slots) >= slot_limit:
                                    break
                            cursor = slot_end
                    if busy_end > cursor:
                        cursor = busy_end
                    if cursor >= limit_dt:
                        break
                if len(slots) < slot_limit and limit_dt - cursor >= timedelta(minutes=duration):
                    slot_end = cursor + timedelta(minutes=duration)
                    if cursor > now:
                        slots.append(
                            {
                                "start": cursor.astimezone(tz).isoformat(),
                                "end": slot_end.astimezone(tz).isoformat(),
                                "timezone": self.settings.timezone,
                            }
                        )
                current_date += timedelta(days=1)
            return {
                "calendar_id": clean_calendar,
                "timezone": self.settings.timezone,
                "duration_minutes": duration,
                "window_start": after_dt.astimezone(tz).isoformat(),
                "window_end": before_dt.astimezone(tz).isoformat(),
                "busy_count": len(busy),
                "slots": slots[:slot_limit],
                "count": len(slots[:slot_limit]),
                "working_hours": {"start": "09:00", "end": "21:00"},
            }

        return self._audited(
            "calendar_suggest_study_slots",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def _validate_write_fields(
        self,
        *,
        summary: Any,
        start: Any,
        end: Any,
        description: Any,
        location: Any,
        attendees: Any,
        require_times: bool,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if summary is not None:
            fields["summary"] = require_text(
                summary, "summary", max_length=300, allow_newlines=False
            )
        start_dt: datetime | None = None
        end_dt: datetime | None = None
        if start is not None:
            start_dt = parse_datetime(start, "start")
            fields["start"] = {"dateTime": start_dt.isoformat()}
        if end is not None:
            end_dt = parse_datetime(end, "end")
            fields["end"] = {"dateTime": end_dt.isoformat()}
        if require_times and (start_dt is None or end_dt is None):
            raise GoogleValidationError("Both start and end are required.")
        if start_dt is not None and end_dt is not None:
            if end_dt <= start_dt:
                raise GoogleValidationError("end must be after start.")
            if end_dt - start_dt > timedelta(days=31):
                raise GoogleValidationError("Events longer than 31 days are not supported.")
        if description is not None:
            clean_description = optional_text(
                description, "description", max_length=5000, allow_newlines=True
            )
            fields["description"] = clean_description or ""
        if location is not None:
            clean_location = optional_text(
                location, "location", max_length=500, allow_newlines=False
            )
            fields["location"] = clean_location or ""
        if attendees is not None:
            emails = validate_recipients(attendees, "attendees", required=False)
            fields["attendees"] = [{"email": email} for email in emails]
        return fields

    def create_event(
        self,
        *,
        summary: str,
        start: str,
        end: str,
        description: str | None = None,
        location: str | None = None,
        calendar_id: str = "primary",
        attendees: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a Calendar event only after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            fields = self._validate_write_fields(
                summary=summary,
                start=start,
                end=end,
                description=description,
                location=location,
                attendees=attendees,
                require_times=True,
            )
            payload = self.client.post_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}/events",
                params={"sendUpdates": "none"},
                json_body=fields,
            )
            event = _normalize_event(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not event["id"]:
                raise GoogleAPIError("Google Calendar did not confirm the created event.")
            return {
                "calendar_id": clean_calendar,
                "event": event,
                "send_updates": "none",
                "status": "created",
            }

        return self._audited(
            "calendar_create_event",
            run,
            metadata=lambda result: {"resource_id": result["event"]["id"]},
        )

    def update_event(
        self,
        *,
        event_id: str,
        calendar_id: str = "primary",
        summary: str | None = None,
        start: str | None = None,
        end: str | None = None,
        description: str | None = None,
        location: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Patch a Calendar event only after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            clean_event = require_id(event_id, "event_id")
            fields = self._validate_write_fields(
                summary=summary,
                start=start,
                end=end,
                description=description,
                location=location,
                attendees=None,
                require_times=False,
            )
            if not fields:
                raise GoogleValidationError(
                    "At least one event field must be provided to update."
                )
            payload = self.client.patch_json(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}"
                f"/events/{url_segment(clean_event)}",
                params={"sendUpdates": "none"},
                json_body=fields,
            )
            event = _normalize_event(
                payload, max_chars=self.settings.google_max_content_chars
            )
            if not event["id"]:
                event["id"] = clean_event
            return {
                "calendar_id": clean_calendar,
                "event": event,
                "send_updates": "none",
                "status": "updated",
            }

        return self._audited(
            "calendar_update_event",
            run,
            metadata=lambda result: {"resource_id": result["event"]["id"]},
        )

    def delete_event(
        self,
        *,
        event_id: str,
        calendar_id: str = "primary",
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Delete a Calendar event only after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_calendar = require_id(calendar_id or "primary", "calendar_id", max_length=300)
            clean_event = require_id(event_id, "event_id")
            self.client.delete(
                f"{CALENDAR_BASE}/calendars/{url_segment(clean_calendar)}"
                f"/events/{url_segment(clean_event)}",
                params={"sendUpdates": "none"},
            )
            return {
                "calendar_id": clean_calendar,
                "event_id": clean_event,
                "send_updates": "none",
                "status": "deleted",
                "deleted": True,
            }

        return self._audited(
            "calendar_delete_event",
            run,
            metadata=lambda result: {"resource_id": result["event_id"]},
        )

    def check_access(self) -> None:
        """Minimal calendar list call used by the connection check endpoint."""

        def run() -> dict[str, Any]:
            payload = self.client.get_json(
                f"{CALENDAR_BASE}/users/me/calendarList",
                params={"maxResults": 1},
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Calendar returned an invalid response.")
            return {"ok": True}

        self._audited("calendar_check", run)
