"""Conversation CRUD and streaming/non-streaming text chat endpoints."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from backend.app.auth import get_current_session
from backend.app.background_jobs_repository import (
    BackgroundJobExistsError,
    BackgroundJobNotFoundError,
    serialize_job,
)
from backend.app.conversation_search import ConversationSearchError
from backend.app.errors import APIError
from backend.app.repositories import ConversationNotFoundError
from backend.app.schemas import (
    ConversationCreateRequest,
    ConversationOverrideRequest,
    ConversationSpaceRequest,
    DraftUpdateRequest,
    MessageCreateRequest,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("athena")


def _sse(
    event: str, data: dict[str, Any], *, seq: int | None = None
) -> str:
    prefix = f"id: {seq}\n" if seq is not None else ""
    return (
        f"{prefix}event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


def _stream_job(request: Request, job_id: str, *, after_seq: int = 0) -> StreamingResponse:
    manager = request.app.state.chat_jobs

    async def event_stream() -> AsyncIterator[str]:
        async for seq, event_name, data in manager.stream_events(
            job_id, after_seq=after_seq
        ):
            yield _sse(event_name, data, seq=seq)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _existing_response(
    request: Request, mapping: dict[str, Any]
) -> dict[str, Any]:
    repository = request.app.state.conversations
    service = request.app.state.conversation_turns
    user = repository.get_message(mapping["user_message_id"])
    assistant = repository.get_message(mapping["assistant_message_id"])
    if assistant is not None:
        assistant = service.enrich_message(assistant)
    return {
        "conversation_id": mapping["conversation_id"],
        "user_message": user,
        "assistant_message": assistant,
    }


def repository_missing(request: Request, conversation_id: str) -> bool:
    return request.app.state.conversations.get_conversation(conversation_id) is None


_JOB_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_BACKGROUND_USAGE = (
    "Use `/background <task>`, `/background status [job_id]`, "
    "`/background cancel [job_id]`, or `/background retry <job_id>`."
)


def _parse_background_command(content: str) -> tuple[str, str, str] | None:
    """Return (action, argument, goal) if content is a /background command."""
    stripped = content.lstrip()
    if not stripped.startswith("/background"):
        return None
    remainder = stripped[len("/background") :]
    if remainder and not remainder[0].isspace():
        return None
    rest = remainder.strip()
    if not rest:
        return ("invalid", "", "")
    parts = rest.split(None, 1)
    head = parts[0]
    tail = parts[1].strip() if len(parts) > 1 else ""
    if head == "status":
        return ("status", tail, "")
    if head == "cancel":
        return ("cancel", tail, "")
    if head == "retry":
        return ("retry", tail, "")
    return ("create", tail, rest)


def _validate_job_id(value: str) -> str:
    clean = value.strip()
    if not clean:
        raise APIError(422, "invalid_background_command", _BACKGROUND_USAGE)
    if len(clean.split()) != 1 or not _JOB_ID_RE.match(clean):
        raise APIError(422, "invalid_job_id", "Invalid background job ID.")
    return clean


def _job_status_line(job: dict[str, Any]) -> str:
    parts = [f"Job `{job['id']}`: {job['status']}"]
    if job.get("progress") and job["status"] in {"queued", "running"}:
        parts.append(str(job["progress"]))
    if job.get("question") and job["status"] == "waiting_user":
        parts.append(f"Question: {job['question']}")
    if job.get("error_code"):
        parts.append(f"Error: {job['error_code']}")
    if job.get("result") and job["status"] == "completed":
        parts.append(f"Result: {job['result']}")
    return " ".join(parts)


def _synthetic_sse(
    conversation_id: str,
    user_message: dict[str, Any],
    assistant_message: dict[str, Any],
    extra: dict[str, Any],
) -> StreamingResponse:
    async def event_stream() -> AsyncIterator[str]:
        yield _sse(
            "start",
            {
                "conversation_id": conversation_id,
                "user_message_id": user_message["id"],
                "assistant_message_id": assistant_message["id"],
            },
        )
        content = assistant_message.get("content") or ""
        if content:
            yield _sse("delta", {"text": content})
        done: dict[str, Any] = {
            "conversation_id": conversation_id,
            "user_message_id": user_message["id"],
            "assistant_message": assistant_message,
        }
        done.update(extra)
        yield _sse("done", done)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _background_response(
    request: Request,
    *,
    conversation_id: str,
    payload: MessageCreateRequest,
    assistant_text: str,
    jobs: list[dict[str, Any]],
    persist_user: bool = True,
    user_message: dict[str, Any] | None = None,
    assistant_message: dict[str, Any] | None = None,
) -> Any:
    repository = request.app.state.conversations
    service = request.app.state.conversation_turns
    if persist_user:
        user_message = repository.add_message(
            conversation_id, role="user", content=payload.content
        )
        assistant_message = repository.add_message(
            conversation_id, role="assistant", content=assistant_text
        )
    if assistant_message is not None:
        assistant_message = service.enrich_message(assistant_message)
    public_jobs = [serialize_job(job) for job in jobs]
    extra = {"background_jobs": public_jobs}
    if payload.stream:
        return _synthetic_sse(
            conversation_id,
            user_message or {},
            assistant_message or {},
            extra,
        )
    response = {
        "conversation_id": conversation_id,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "background_jobs": public_jobs,
    }
    return response


async def _handle_background_command(
    request: Request,
    conversation_id: str,
    payload: MessageCreateRequest,
    *,
    action: str,
    argument: str,
    goal: str,
) -> Any:
    manager = getattr(request.app.state, "background_jobs", None)
    if manager is None:
        raise APIError(
            503,
            "background_unavailable",
            "Background tasks are not available.",
        )
    repository = request.app.state.conversations
    if repository.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    if action == "invalid":
        raise APIError(422, "invalid_background_command", _BACKGROUND_USAGE)
    if action == "create":
        if not goal.strip():
            raise APIError(
                422,
                "invalid_background_command",
                "Background task must not be empty. " + _BACKGROUND_USAGE,
            )
        if len(goal) > int(request.app.state.settings.chat_max_message_chars):
            raise APIError(422, "message_too_long", "Message is too long.")
        try:
            job = manager.create_job(
                conversation_id, content=payload.content, goal=goal
            )
        except BackgroundJobExistsError as exc:
            raise APIError(
                409,
                "background_job_exists",
                "This conversation already has an active background task.",
            ) from exc
        except ConversationNotFoundError as exc:
            raise APIError(
                404, "conversation_not_found", "Conversation not found."
            ) from exc
        text = (
            f"Background task started. Job ID: `{job['id']}`. "
            f"Use `/background status {job['id']}` to check progress."
        )
        return _background_response(
            request,
            conversation_id=conversation_id,
            payload=payload,
            assistant_text=text,
            jobs=[job],
        )
    if action == "status":
        if argument:
            job_id = _validate_job_id(argument)
            job = manager.get_for_conversation(job_id, conversation_id)
            if job is None:
                raise APIError(
                    404, "background_job_not_found", "Background job not found."
                )
            jobs = [job]
            text = _job_status_line(job)
        else:
            active = manager.get_active(conversation_id)
            if active is not None:
                jobs = [active]
                text = _job_status_line(active)
            else:
                latest = manager.get_latest(conversation_id)
                if latest is None:
                    jobs = []
                    text = "No background tasks in this conversation."
                else:
                    jobs = [latest]
                    text = _job_status_line(latest)
        return _background_response(
            request,
            conversation_id=conversation_id,
            payload=payload,
            assistant_text=text,
            jobs=jobs,
        )
    if action == "cancel":
        if argument:
            job_id = _validate_job_id(argument)
            job = manager.get_for_conversation(job_id, conversation_id)
            if job is None:
                raise APIError(
                    404, "background_job_not_found", "Background job not found."
                )
        else:
            active = manager.get_active(conversation_id)
            if active is None:
                raise APIError(
                    409,
                    "no_active_background_job",
                    "There is no active background task to cancel.",
                )
            job = active
        if job["status"] not in {
            "queued",
            "running",
            "waiting_approval",
            "waiting_user",
        }:
            raise APIError(
                409,
                "background_job_not_active",
                "That background task is no longer active.",
            )
        cancelled = manager.cancel_job(job["id"])
        if cancelled is None:
            current = manager.get_for_conversation(job["id"], conversation_id)
            if current is not None and current["status"] not in {
                "queued",
                "running",
                "waiting_approval",
                "waiting_user",
            }:
                raise APIError(
                    409,
                    "background_job_not_active",
                    "That background task is no longer active.",
                )
            raise APIError(
                404, "background_job_not_found", "Background job not found."
            )
        return _background_response(
            request,
            conversation_id=conversation_id,
            payload=payload,
            assistant_text=(
                f"Background task cancelled. Job ID: `{cancelled['id']}`."
            ),
            jobs=[cancelled],
        )
    if action == "retry":
        if not argument:
            raise APIError(
                422,
                "invalid_background_command",
                "Usage: `/background retry <job_id>`. " + _BACKGROUND_USAGE,
            )
        job_id = _validate_job_id(argument)
        job = manager.get_for_conversation(job_id, conversation_id)
        if job is None:
            raise APIError(
                404, "background_job_not_found", "Background job not found."
            )
        try:
            retried = manager.retry_job(job_id)
        except BackgroundJobExistsError as exc:
            raise APIError(
                409,
                "background_job_conflict",
                "Another background task is active in this conversation.",
            ) from exc
        except BackgroundJobNotFoundError as exc:
            raise APIError(
                404, "background_job_not_found", "Background job not found."
            ) from exc
        if retried is None:
            raise APIError(
                409,
                "background_job_not_retryable",
                "That background task cannot be retried.",
            )
        return _background_response(
            request,
            conversation_id=conversation_id,
            payload=payload,
            assistant_text=(
                f"Background task queued for retry. Job ID: `{retried['id']}`."
            ),
            jobs=[retried],
        )
    raise APIError(422, "invalid_background_command", _BACKGROUND_USAGE)


@router.get("")
def list_conversations(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    space_id: str | None = Query(default=None, max_length=128),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversations = request.app.state.conversations.list_conversations(
        limit=limit, offset=offset, space_id=space_id
    )
    return {"conversations": conversations}


@router.post("", status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    space_id = payload.space_id
    if "space_id" in payload.model_fields_set:
        if space_id is not None:
            space_id = space_id.strip() or None
            if space_id is not None:
                spaces = getattr(request.app.state, "spaces", None)
                if spaces is None or not spaces.exists(space_id):
                    raise APIError(404, "space_not_found", "Space not found.")
    else:
        stored = request.app.state.chat_jobs_repo.get_ui_state("handoff") or {}
        candidate = stored.get("active_space_id")
        spaces = getattr(request.app.state, "spaces", None)
        if (
            isinstance(candidate, str)
            and spaces is not None
            and spaces.exists(candidate)
        ):
            space_id = candidate
        else:
            space_id = None
    conversation = request.app.state.conversations.create_conversation(
        payload.title, space_id=space_id
    )
    return {"conversation": conversation}


@router.get("/search")
def search_conversations(
    request: Request,
    query: str = Query(min_length=1, max_length=200),
    limit: int | None = Query(default=None, ge=1, le=10),
    space_id: str | None = Query(default=None, max_length=128),
    date_from: str | None = Query(default=None, max_length=32),
    date_to: str | None = Query(default=None, max_length=32),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = getattr(request.app.state, "conversation_search", None)
    if service is None:
        return {
            "query": query.strip(),
            "results": [],
            "total": 0,
            "returned": 0,
            "has_more": False,
            "search_mode": "keyword",
        }
    try:
        return service.search(
            query,
            limit=limit,
            space_id=space_id,
            date_from=date_from,
            date_to=date_to,
        )
    except ConversationSearchError as exc:
        raise APIError(422, "invalid_conversation_search", str(exc)) from exc


@router.put("/{conversation_id}/space")
def set_conversation_space(
    conversation_id: str,
    payload: ConversationSpaceRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    if repository.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    space_id = payload.space_id
    if space_id is not None:
        space_id = space_id.strip() or None
        if space_id is not None:
            spaces = getattr(request.app.state, "spaces", None)
            if spaces is None or not spaces.exists(space_id):
                raise APIError(404, "space_not_found", "Space not found.")
    updated = repository.set_conversation_space(conversation_id, space_id)
    if updated is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    indexer = getattr(request.app.state, "conversation_indexer", None)
    if indexer is not None:
        indexer.index_conversation_safe(conversation_id)
    return {"conversation": updated}


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversation = request.app.state.conversations.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {"conversation": conversation}


@router.get("/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    conversation = repository.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {
        "conversation": conversation,
        "messages": request.app.state.conversation_turns.enrich_messages(
            repository.get_messages(conversation_id)
        ),
    }


@router.get("/{conversation_id}/messages/{message_id}/context")
def get_message_context(
    conversation_id: str,
    message_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    if repository.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = repository.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    context = message.get("context")
    return {"context": context if isinstance(context, dict) else {}}


@router.put("/{conversation_id}/override")
def set_conversation_override(
    conversation_id: str,
    payload: ConversationOverrideRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    conversation = repository.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    model_router = request.app.state.model_router
    model_key = payload.model_key
    if model_key is not None:
        model = model_router._validate_explicit_model(model_key)
        model_key = model.key
    updated = repository.set_conversation_override(conversation_id, model_key)
    if updated is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {"conversation": updated}


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    service = request.app.state.conversation_turns
    jobs_repo = request.app.state.chat_jobs_repo
    manager = request.app.state.chat_jobs
    key = (payload.idempotency_key or "").strip() or None
    if key:
        existing = jobs_repo.get_idempotency(conversation_id, key)
        if existing is not None:
            if payload.stream and existing.get("job_id"):
                return _stream_job(request, existing["job_id"])
            return _existing_response(request, existing)
    parsed_background = _parse_background_command(payload.content)
    if parsed_background is not None:
        action, argument, goal = parsed_background
        return await _handle_background_command(
            request,
            conversation_id,
            payload,
            action=action,
            argument=argument,
            goal=goal,
        )
    background_manager = getattr(request.app.state, "background_jobs", None)
    if (
        background_manager is not None
        and not payload.content.lstrip().startswith("/")
    ):
        waiting = background_manager.get_waiting_user(conversation_id)
        if waiting is not None:
            if repository_missing(request, conversation_id):
                raise APIError(
                    404, "conversation_not_found", "Conversation not found."
                )
            updated = background_manager.answer_question(
                conversation_id, answer=payload.content
            )
            if updated is not None:
                messages = request.app.state.conversations.get_messages(
                    conversation_id
                )
                user_message = None
                assistant_message = None
                for message in reversed(messages):
                    if (
                        assistant_message is None
                        and message.get("role") == "assistant"
                        and message.get("content")
                    ):
                        assistant_message = message
                        continue
                    if (
                        assistant_message is not None
                        and user_message is None
                        and message.get("role") == "user"
                    ):
                        user_message = message
                        break
                return _background_response(
                    request,
                    conversation_id=conversation_id,
                    payload=payload,
                    assistant_text=(
                        assistant_message.get("content")
                        if assistant_message
                        else "Answer received."
                    ),
                    jobs=[updated],
                    persist_user=False,
                    user_message=user_message,
                    assistant_message=assistant_message,
                )
    if payload.stream:
        if not manager.has_capacity():
            raise APIError(
                429,
                "generation_limit_reached",
                "Too many responses are being generated at once. Try again shortly.",
            )
        ctx = await service.run_request(request, conversation_id, payload)
        job, started = manager.start_job(ctx, idempotency_key=key)
        return _stream_job(request, job["id"])
    result = await service.run_request(request, conversation_id, payload)
    try:
        jobs_repo.delete_draft(conversation_id)
    except Exception:
        pass
    if key:
        jobs_repo.create_idempotency(
            conversation_id=conversation_id,
            idempotency_key=key,
            user_message_id=result["user_message"]["id"],
            assistant_message_id=result["assistant_message"]["id"],
            job_id=None,
        )
    return result


@router.get("/{conversation_id}/messages/{message_id}/events")
async def reattach_message_events(
    conversation_id: str,
    message_id: str,
    request: Request,
    after_seq: int = Query(default=0, ge=0),
    _session: dict[str, Any] = Depends(get_current_session),
) -> StreamingResponse:
    conversations = request.app.state.conversations
    if conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = conversations.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    job = request.app.state.chat_jobs_repo.get_job_by_assistant_message(message_id)
    if job is None:
        raise APIError(404, "job_not_found", "No generation job found for this message.")
    header = request.headers.get("last-event-id")
    if header:
        try:
            after_seq = max(after_seq, int(header))
        except ValueError:
            pass
    return _stream_job(request, job["id"], after_seq=after_seq)


@router.post("/{conversation_id}/messages/{message_id}/cancel")
async def cancel_message_generation(
    conversation_id: str,
    message_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversations = request.app.state.conversations
    if conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = conversations.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    jobs_repo = request.app.state.chat_jobs_repo
    job = jobs_repo.get_job_by_assistant_message(message_id)
    if job is None:
        raise APIError(404, "job_not_found", "No generation job found for this message.")
    updated = await request.app.state.chat_jobs.cancel_job(job["id"])
    return {
        "job": updated or job,
        "cancelled": bool(updated and updated["status"] == "cancelled"),
    }


@router.get("/{conversation_id}/draft")
def get_draft(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if request.app.state.conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    draft = request.app.state.chat_jobs_repo.get_draft(conversation_id)
    return {"draft": draft}


@router.put("/{conversation_id}/draft")
def put_draft(
    conversation_id: str,
    payload: DraftUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if request.app.state.conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    jobs_repo = request.app.state.chat_jobs_repo
    if not payload.content:
        jobs_repo.delete_draft(conversation_id)
        return {"draft": None}
    draft = jobs_repo.set_draft(conversation_id, payload.content)
    return {"draft": draft}
