"""SQLite connection management and versioned schema migrations."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from backend.app.time_utils import utc_now_iso


@dataclass(frozen=True)
class Migration:
    """One ordered, named schema migration."""

    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_chat_schema",
        statements=(
            """
            CREATE TABLE conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
                content TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (status IN ('streaming', 'complete', 'cancelled', 'error')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX messages_conversation_order_idx
                ON messages (conversation_id, created_at)
            """,
            """
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE sessions (
                token_hash TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX sessions_expires_idx ON sessions (expires_at)
            """,
        ),
    ),
    Migration(
        version=2,
        name="model_routing_and_attribution",
        statements=(
            "ALTER TABLE conversations ADD COLUMN override_model_key TEXT",
            "ALTER TABLE messages ADD COLUMN model_key TEXT",
            "ALTER TABLE messages ADD COLUMN provider_id TEXT",
            "ALTER TABLE messages ADD COLUMN model_id TEXT",
            "ALTER TABLE messages ADD COLUMN route_mode TEXT",
            "ALTER TABLE messages ADD COLUMN task_category TEXT",
            (
                "ALTER TABLE messages "
                "ADD COLUMN fallback_used INTEGER NOT NULL DEFAULT 0"
            ),
            """
            CREATE TABLE routing_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mode TEXT NOT NULL CHECK (mode IN ('auto', 'manual')),
                manual_model_key TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE task_routes (
                task_category TEXT PRIMARY KEY,
                model_keys TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE model_health (
                model_key TEXT PRIMARY KEY,
                last_result TEXT,
                last_latency_ms INTEGER,
                last_success_at TEXT,
                last_failure_at TEXT,
                last_error_code TEXT,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                cooldown_until TEXT
            )
            """,
        ),
    ),
    Migration(
        version=3,
        name="identity_memory_and_summaries",
        statements=(
            """
            CREATE TABLE memories (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL CHECK (category IN (
                    'user_fact',
                    'user_preference',
                    'project_goal',
                    'episodic_summary',
                    'active_context',
                    'procedural_preference'
                )),
                content TEXT NOT NULL,
                subject TEXT,
                source TEXT NOT NULL CHECK (source IN (
                    'user_explicit',
                    'chat_explicit',
                    'conversation_summary',
                    'memory_correction'
                )),
                source_ref TEXT,
                confidence REAL NOT NULL DEFAULT 1.0
                    CHECK (confidence >= 0.0 AND confidence <= 1.0),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'superseded')),
                supersedes_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
                superseded_by TEXT REFERENCES memories(id) ON DELETE SET NULL,
                conversation_id TEXT REFERENCES conversations(id)
                    ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX memories_status_category_idx
                ON memories (status, category, updated_at)
            """,
            """
            CREATE INDEX memories_source_idx ON memories (source)
            """,
            """
            CREATE INDEX memories_subject_idx
                ON memories (category, subject, status)
            """,
            """
            CREATE TABLE memory_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id TEXT NOT NULL
                    REFERENCES memories(id) ON DELETE CASCADE,
                action TEXT NOT NULL CHECK (action IN (
                    'created', 'updated', 'corrected', 'superseded'
                )),
                previous_content TEXT,
                new_content TEXT NOT NULL,
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX memory_history_memory_idx
                ON memory_history (memory_id, created_at)
            """,
            """
            CREATE VIRTUAL TABLE memories_fts USING fts5(
                memory_id UNINDEXED,
                content,
                subject,
                tokenize = 'porter unicode61'
            )
            """,
        ),
    ),
    Migration(
        version=4,
        name="productivity_research_files_and_tool_approvals",
        statements=(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK (status IN (
                    'open', 'in_progress', 'done', 'archived'
                )),
                priority TEXT NOT NULL CHECK (priority IN (
                    'low', 'medium', 'high', 'urgent'
                )),
                due_at TEXT,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                archived_at TEXT
            )
            """,
            """
            CREATE INDEX tasks_status_due_idx ON tasks (status, due_at)
            """,
            """
            CREATE INDEX tasks_updated_idx ON tasks (updated_at DESC)
            """,
            """
            CREATE TABLE reminders (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                remind_at TEXT NOT NULL,
                timezone TEXT NOT NULL,
                recurrence TEXT NOT NULL CHECK (recurrence IN (
                    'none', 'daily', 'weekly', 'monthly'
                )),
                status TEXT NOT NULL CHECK (status IN (
                    'pending', 'delivered', 'cancelled'
                )),
                task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_fired_at TEXT,
                delivered_at TEXT,
                fire_count INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE INDEX reminders_due_idx ON reminders (status, remind_at)
            """,
            """
            CREATE TABLE reminder_deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reminder_id TEXT NOT NULL
                    REFERENCES reminders(id) ON DELETE CASCADE,
                scheduled_for TEXT NOT NULL,
                delivered_at TEXT NOT NULL,
                UNIQUE (reminder_id, scheduled_for)
            )
            """,
            """
            CREATE INDEX reminder_deliveries_reminder_idx
                ON reminder_deliveries (reminder_id, delivered_at DESC)
            """,
            """
            CREATE TABLE research_sources (
                id TEXT PRIMARY KEY,
                url TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL DEFAULT '',
                snippet TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK (status IN (
                    'unverified', 'fetched', 'failed'
                )),
                fetched_at TEXT,
                content_type TEXT NOT NULL DEFAULT '',
                extracted_text TEXT NOT NULL DEFAULT '',
                word_count INTEGER NOT NULL DEFAULT 0,
                error_code TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX research_sources_status_idx
                ON research_sources (status, updated_at DESC)
            """,
            """
            CREATE TABLE documents (
                id TEXT PRIMARY KEY,
                root_id TEXT NOT NULL,
                relative_path TEXT NOT NULL,
                display_name TEXT NOT NULL,
                extension TEXT NOT NULL,
                media_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                source_modified_at TEXT,
                extracted_text TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                tables_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL,
                word_count INTEGER NOT NULL,
                char_count INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX documents_created_idx ON documents (created_at DESC)
            """,
            """
            CREATE TABLE tool_approvals (
                id TEXT PRIMARY KEY,
                tool_name TEXT NOT NULL,
                tier TEXT NOT NULL CHECK (tier IN ('approval', 'blocked')),
                arguments_json TEXT NOT NULL,
                summary TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN (
                    'pending', 'approved', 'rejected', 'executed',
                    'failed', 'expired'
                )),
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                decided_at TEXT,
                executed_at TEXT,
                error_code TEXT
            )
            """,
            """
            CREATE INDEX tool_approvals_status_idx
                ON tool_approvals (status, expires_at)
            """,
        ),
    ),
    Migration(
        version=5,
        name="google_oauth_states_and_audit_log",
        statements=(
            """
            CREATE TABLE google_oauth_states (
                state_hash TEXT PRIMARY KEY,
                code_verifier TEXT NOT NULL,
                scopes TEXT NOT NULL,
                redirect_uri TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT
            )
            """,
            """
            CREATE INDEX google_oauth_states_expiry_idx
                ON google_oauth_states (expires_at)
            """,
            """
            CREATE TABLE google_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                service TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN (
                    'success', 'failure', 'denied', 'pending'
                )),
                error_code TEXT,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX google_audit_log_created_idx
                ON google_audit_log (created_at DESC)
            """,
            """
            CREATE INDEX google_audit_log_service_idx
                ON google_audit_log (service, created_at DESC)
            """,
        ),
    ),
    Migration(
        version=6,
        name="assistant_inferred_memory_source",
        statements=(
            "PRAGMA foreign_keys = OFF",
            """
            CREATE TABLE memories_new (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL CHECK (category IN (
                    'user_fact',
                    'user_preference',
                    'project_goal',
                    'episodic_summary',
                    'active_context',
                    'procedural_preference'
                )),
                content TEXT NOT NULL,
                subject TEXT,
                source TEXT NOT NULL CHECK (source IN (
                    'user_explicit',
                    'chat_explicit',
                    'conversation_summary',
                    'memory_correction',
                    'assistant_inferred'
                )),
                source_ref TEXT,
                confidence REAL NOT NULL DEFAULT 1.0
                    CHECK (confidence >= 0.0 AND confidence <= 1.0),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'superseded')),
                supersedes_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
                superseded_by TEXT REFERENCES memories(id) ON DELETE SET NULL,
                conversation_id TEXT REFERENCES conversations(id)
                    ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            INSERT INTO memories_new
                (id, category, content, subject, source, source_ref, confidence,
                 status, supersedes_id, superseded_by, conversation_id,
                 created_at, updated_at)
            SELECT
                id, category, content, subject, source, source_ref, confidence,
                status, supersedes_id, superseded_by, conversation_id,
                created_at, updated_at
            FROM memories
            """,
            "DROP TABLE memories",
            "ALTER TABLE memories_new RENAME TO memories",
            """
            CREATE INDEX memories_status_category_idx
                ON memories (status, category, updated_at)
            """,
            "CREATE INDEX memories_source_idx ON memories (source)",
            """
            CREATE INDEX memories_subject_idx
                ON memories (category, subject, status)
            """,
        ),
    ),
    Migration(
        version=7,
        name="chat_tool_calls",
        statements=(
            """
            CREATE TABLE chat_tool_calls (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                user_message_id TEXT NOT NULL
                    REFERENCES messages(id) ON DELETE CASCADE,
                assistant_message_id TEXT NOT NULL
                    REFERENCES messages(id) ON DELETE CASCADE,
                provider_call_id TEXT NOT NULL,
                round_index INTEGER NOT NULL,
                tool_name TEXT NOT NULL,
                tier TEXT NOT NULL CHECK (tier IN (
                    'free', 'chat_write', 'approval'
                )),
                arguments_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN (
                    'running', 'completed', 'failed', 'pending_approval',
                    'approved', 'executed', 'rejected', 'expired',
                    'cancelled'
                )),
                result_json TEXT,
                result_summary TEXT NOT NULL DEFAULT '',
                error_code TEXT,
                approval_id TEXT REFERENCES tool_approvals(id)
                    ON DELETE SET NULL,
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (user_message_id, round_index, provider_call_id)
            )
            """,
            """
            CREATE INDEX chat_tool_calls_conversation_idx
                ON chat_tool_calls (conversation_id, created_at)
            """,
            """
            CREATE INDEX chat_tool_calls_message_idx
                ON chat_tool_calls (assistant_message_id, created_at)
            """,
            """
            CREATE INDEX chat_tool_calls_approval_idx
                ON chat_tool_calls (approval_id)
            """,
            """
            CREATE INDEX chat_tool_calls_tool_created_idx
                ON chat_tool_calls (tool_name, created_at)
            """,
        ),
    ),
    Migration(
        version=8,
        name="google_approval_provenance",
        statements=(
            "ALTER TABLE tool_approvals ADD COLUMN tainted INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE tool_approvals ADD COLUMN timezone TEXT",
        ),
    ),
    Migration(
        version=9,
        name="search_quotas_cache_and_provider_state",
        statements=(
            "ALTER TABLE research_sources ADD COLUMN provider TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE research_sources ADD COLUMN published_date TEXT",
            """
            CREATE TABLE search_usage (
                provider TEXT NOT NULL,
                period TEXT NOT NULL CHECK (period IN ('day', 'month')),
                period_key TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (provider, period, period_key)
            )
            """,
            """
            CREATE TABLE search_cache (
                cache_key TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                value_json TEXT NOT NULL,
                size_chars INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE INDEX search_cache_expires_idx
                ON search_cache (expires_at)
            """,
            """
            CREATE INDEX search_cache_kind_expires_idx
                ON search_cache (kind, expires_at)
            """,
            """
            CREATE TABLE search_provider_state (
                provider TEXT PRIMARY KEY,
                failure_count INTEGER NOT NULL DEFAULT 0,
                open_until TEXT,
                last_error_code TEXT,
                last_error_at TEXT,
                updated_at TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=10,
        name="research_runs",
        statements=(
            """
            CREATE TABLE research_runs (
                id TEXT PRIMARY KEY,
                question TEXT NOT NULL,
                mode TEXT NOT NULL CHECK (mode IN ('quick', 'standard', 'deep')),
                status TEXT NOT NULL CHECK (status IN (
                    'running', 'completed', 'failed', 'cancelled'
                )),
                provider TEXT NOT NULL DEFAULT '',
                answer TEXT NOT NULL DEFAULT '',
                plan_json TEXT NOT NULL DEFAULT '{}',
                queries_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                citations_json TEXT NOT NULL DEFAULT '[]',
                invalid_citations_json TEXT NOT NULL DEFAULT '[]',
                warnings_json TEXT NOT NULL DEFAULT '[]',
                grounding_json TEXT NOT NULL DEFAULT '{}',
                attribution_json TEXT NOT NULL DEFAULT '{}',
                usage_json TEXT NOT NULL DEFAULT '{}',
                error_code TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            """
            CREATE INDEX research_runs_created_idx
                ON research_runs (created_at DESC)
            """,
        ),
    ),
    Migration(
        version=11,
        name="durable_chat_jobs",
        statements=(
            """
            CREATE TABLE chat_jobs (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                user_message_id TEXT NOT NULL,
                assistant_message_id TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('running', 'complete', 'failed', 'cancelled')
                ),
                error_code TEXT,
                last_seq INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            """
            CREATE INDEX chat_jobs_conversation_idx
                ON chat_jobs (conversation_id)
            """,
            """
            CREATE INDEX chat_jobs_assistant_message_idx
                ON chat_jobs (assistant_message_id)
            """,
            """
            CREATE TABLE chat_job_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL
                    REFERENCES chat_jobs(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                event TEXT NOT NULL,
                data_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (job_id, seq)
            )
            """,
            """
            CREATE INDEX chat_job_events_job_seq_idx
                ON chat_job_events (job_id, seq)
            """,
            """
            CREATE TABLE message_idempotency (
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                idempotency_key TEXT NOT NULL,
                user_message_id TEXT NOT NULL,
                assistant_message_id TEXT NOT NULL,
                job_id TEXT,
                created_at TEXT NOT NULL,
                PRIMARY KEY (conversation_id, idempotency_key)
            )
            """,
            """
            CREATE TABLE conversation_drafts (
                conversation_id TEXT PRIMARY KEY
                    REFERENCES conversations(id) ON DELETE CASCADE,
                content TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE ui_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=12,
        name="named_devices_and_sessions",
        statements=(
            "ALTER TABLE sessions ADD COLUMN device_id TEXT",
            "ALTER TABLE sessions ADD COLUMN device_name TEXT",
            "ALTER TABLE sessions ADD COLUMN user_agent TEXT",
            "ALTER TABLE sessions ADD COLUMN ip_prefix TEXT",
            "ALTER TABLE sessions ADD COLUMN last_seen_at TEXT",
            """
            CREATE INDEX sessions_device_id_idx ON sessions (device_id)
            """,
        ),
    ),
    Migration(
        version=13,
        name="route_reason_metadata",
        statements=(
            "ALTER TABLE messages ADD COLUMN route_reason TEXT",
        ),
    ),
    Migration(
        version=14,
        name="spaces_capture_vision_briefs",
        statements=(
            """
            CREATE TABLE spaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                instructions TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE conversations ADD COLUMN space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL",
            "ALTER TABLE memories ADD COLUMN space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL",
            "CREATE INDEX conversations_space_idx ON conversations (space_id)",
            "CREATE INDEX memories_space_idx ON memories (space_id)",
            """
            CREATE TABLE inbox_items (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL CHECK (source IN ('gmail', 'drive')),
                external_id TEXT NOT NULL,
                space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'new' CHECK (
                    status IN ('new', 'accepted', 'dismissed')
                ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (source, external_id)
            )
            """,
            "CREATE INDEX inbox_items_created_idx ON inbox_items (created_at DESC)",
            """
            CREATE TABLE inbox_processed (
                source TEXT NOT NULL,
                external_id TEXT NOT NULL,
                item_id TEXT,
                processed_at TEXT NOT NULL,
                PRIMARY KEY (source, external_id)
            )
            """,
            """
            CREATE TABLE briefings (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL CHECK (kind IN ('calendar_event', 'task_deadline')),
                ref_id TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                due_at TEXT NOT NULL,
                deliver_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (
                    status IN ('pending', 'delivered', 'dismissed')
                ),
                created_at TEXT NOT NULL,
                delivered_at TEXT,
                UNIQUE (kind, ref_id, due_at)
            )
            """,
            "CREATE INDEX briefings_deliver_idx ON briefings (status, deliver_at)",
        ),
    ),
    Migration(
        version=15,
        name="notification_center",
        statements=(
            """
            CREATE TABLE notifications (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'normal' CHECK (
                    priority IN ('low', 'normal', 'urgent')
                ),
                action_label TEXT,
                action_target TEXT,
                dedupe_key TEXT,
                status TEXT NOT NULL DEFAULT 'unread' CHECK (
                    status IN ('unread', 'read', 'dismissed')
                ),
                channel_state TEXT NOT NULL DEFAULT 'pending' CHECK (
                    channel_state IN (
                        'pending', 'held', 'delivered', 'skipped', 'failed'
                    )
                ),
                deliver_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                delivered_at TEXT,
                read_at TEXT
            )
            """,
            "CREATE INDEX notifications_created_idx ON notifications (created_at DESC)",
            "CREATE INDEX notifications_status_idx ON notifications (status, created_at DESC)",
            "CREATE INDEX notifications_dedupe_idx ON notifications (dedupe_key, created_at DESC)",
            "CREATE INDEX notifications_channel_idx ON notifications (channel_state, deliver_at)",
        ),
    ),
    Migration(
        version=16,
        name="activity_trust_and_message_context",
        statements=(
            """
            CREATE TABLE activity_log (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT,
                summary TEXT NOT NULL,
                undoable INTEGER NOT NULL DEFAULT 0,
                undo_state TEXT NOT NULL DEFAULT 'none' CHECK (
                    undo_state IN (
                        'none', 'available', 'used', 'expired', 'failed'
                    )
                ),
                undo_data_json TEXT,
                source TEXT NOT NULL DEFAULT 'user',
                expires_at TEXT,
                created_at TEXT NOT NULL,
                undone_at TEXT
            )
            """,
            "CREATE INDEX activity_log_created_idx ON activity_log (created_at DESC)",
            "CREATE INDEX activity_log_state_idx ON activity_log (undo_state, expires_at)",
            "CREATE INDEX activity_log_target_idx ON activity_log (target_type, target_id)",
            """
            CREATE TABLE trust_rules (
                id TEXT PRIMARY KEY,
                tool_name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE messages ADD COLUMN context_json TEXT",
        ),
    ),
    Migration(
        version=17,
        name="web_push_subscriptions",
        statements=(
            """
            CREATE TABLE push_subscriptions (
                id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                label TEXT NOT NULL DEFAULT '',
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth_secret TEXT NOT NULL,
                expiration_time INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_success_at TEXT,
                last_failure_at TEXT,
                failure_count INTEGER NOT NULL DEFAULT 0
            )
            """,
            "CREATE INDEX push_subscriptions_device_idx ON push_subscriptions(device_id)",
        ),
    ),
    Migration(
        version=18,
        name="semantic_memory_and_conversation_chunks",
        statements=(
            """
            CREATE TABLE memory_embeddings (
                memory_id TEXT PRIMARY KEY
                    REFERENCES memories(id) ON DELETE CASCADE,
                model_id TEXT NOT NULL,
                dim INTEGER NOT NULL,
                vector BLOB NOT NULL,
                content_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX memory_embeddings_model_idx
                ON memory_embeddings (model_id, updated_at)
            """,
            """
            CREATE TABLE conversation_chunks (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                role_label TEXT NOT NULL,
                content TEXT NOT NULL,
                token_estimate INTEGER NOT NULL,
                space_id TEXT REFERENCES spaces(id) ON DELETE SET NULL,
                anchor_message_id TEXT,
                message_ids_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (conversation_id, seq)
            )
            """,
            """
            CREATE INDEX conversation_chunks_conversation_idx
                ON conversation_chunks (conversation_id, seq)
            """,
            """
            CREATE INDEX conversation_chunks_space_idx
                ON conversation_chunks (space_id, created_at DESC)
            """,
            """
            CREATE VIRTUAL TABLE conversation_chunks_fts USING fts5(
                chunk_id UNINDEXED,
                content,
                tokenize = 'porter unicode61'
            )
            """,
            """
            CREATE TRIGGER conversation_chunks_fts_insert
            AFTER INSERT ON conversation_chunks BEGIN
                DELETE FROM conversation_chunks_fts WHERE chunk_id = new.id;
                INSERT INTO conversation_chunks_fts (chunk_id, content)
                VALUES (new.id, new.content);
            END
            """,
            """
            CREATE TRIGGER conversation_chunks_fts_update
            AFTER UPDATE OF content ON conversation_chunks BEGIN
                DELETE FROM conversation_chunks_fts WHERE chunk_id = old.id;
                INSERT INTO conversation_chunks_fts (chunk_id, content)
                VALUES (new.id, new.content);
            END
            """,
            """
            CREATE TRIGGER conversation_chunks_fts_delete
            AFTER DELETE ON conversation_chunks BEGIN
                DELETE FROM conversation_chunks_fts WHERE chunk_id = old.id;
            END
            """,
            """
            CREATE TABLE conversation_chunk_embeddings (
                chunk_id TEXT PRIMARY KEY
                    REFERENCES conversation_chunks(id) ON DELETE CASCADE,
                model_id TEXT NOT NULL,
                dim INTEGER NOT NULL,
                vector BLOB NOT NULL,
                content_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX conversation_chunk_embeddings_model_idx
                ON conversation_chunk_embeddings (model_id, updated_at)
            """,
        ),
    ),
    Migration(
        version=19,
        name="background_jobs",
        statements=(
            """
            CREATE TABLE background_jobs (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                user_message_id TEXT NOT NULL,
                assistant_message_id TEXT NOT NULL,
                goal TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN (
                    'queued', 'running', 'waiting_approval', 'waiting_user',
                    'completed', 'failed', 'cancelled', 'needs_attention'
                )),
                phase TEXT NOT NULL DEFAULT 'model' CHECK (phase IN (
                    'idle', 'model', 'tool_read', 'tool_write',
                    'approval_execute'
                )),
                progress TEXT NOT NULL DEFAULT '',
                progress_json TEXT NOT NULL DEFAULT '{}',
                messages_json TEXT NOT NULL DEFAULT '[]',
                state_json TEXT NOT NULL DEFAULT '{}',
                pending_json TEXT,
                approval_id TEXT,
                question TEXT,
                result TEXT,
                error_code TEXT,
                error_message TEXT,
                steps_used INTEGER NOT NULL DEFAULT 0,
                tool_calls_used INTEGER NOT NULL DEFAULT 0,
                retries_used INTEGER NOT NULL DEFAULT 0,
                max_steps INTEGER NOT NULL,
                max_runtime_seconds REAL NOT NULL,
                max_retries INTEGER NOT NULL,
                elapsed_seconds REAL NOT NULL DEFAULT 0,
                run_started_at TEXT,
                deadline_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            """
            CREATE INDEX background_jobs_conversation_idx
                ON background_jobs (conversation_id, created_at DESC)
            """,
            """
            CREATE INDEX background_jobs_status_idx
                ON background_jobs (status, created_at)
            """,
            """
            CREATE INDEX background_jobs_approval_idx
                ON background_jobs (approval_id)
            """,
            """
            CREATE UNIQUE INDEX background_jobs_active_conversation_idx
                ON background_jobs (conversation_id)
                WHERE status IN (
                    'queued', 'running', 'waiting_approval', 'waiting_user'
                )
            """,
            """
            CREATE TABLE background_job_approvals (
                approval_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL
                    REFERENCES background_jobs(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX background_job_approvals_job_idx
                ON background_job_approvals (job_id)
            """,
        ),
    ),
    Migration(
        version=20,
        name="managed_upload_library_and_chunks",
        statements=(
            "ALTER TABLE documents ADD COLUMN source TEXT NOT NULL DEFAULT 'root'",
            "ALTER TABLE documents ADD COLUMN storage_id TEXT",
            "ALTER TABLE documents ADD COLUMN content_hash TEXT",
            "ALTER TABLE documents ADD COLUMN status TEXT NOT NULL DEFAULT 'ready'",
            "ALTER TABLE documents ADD COLUMN error_code TEXT",
            "ALTER TABLE documents ADD COLUMN error_message TEXT",
            "ALTER TABLE documents ADD COLUMN analysis_json TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE documents ADD COLUMN updated_at TEXT",
            "ALTER TABLE documents ADD COLUMN chunk_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE documents ADD COLUMN duplicate_of TEXT",
            """
            CREATE INDEX documents_source_created_idx
                ON documents (source, created_at DESC)
            """,
            """
            CREATE UNIQUE INDEX documents_upload_hash_idx
                ON documents (content_hash)
                WHERE source = 'upload' AND content_hash IS NOT NULL
            """,
            """
            CREATE TABLE document_chunks (
                id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL
                    REFERENCES documents(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL,
                content TEXT NOT NULL,
                locator_type TEXT NOT NULL DEFAULT 'text',
                locator TEXT NOT NULL DEFAULT '',
                locator_index INTEGER,
                section TEXT,
                char_start INTEGER NOT NULL DEFAULT 0,
                char_end INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE (document_id, seq)
            )
            """,
            """
            CREATE INDEX document_chunks_document_idx
                ON document_chunks (document_id, seq)
            """,
            """
            CREATE VIRTUAL TABLE document_chunks_fts USING fts5(
                chunk_id UNINDEXED,
                content,
                tokenize = 'porter unicode61'
            )
            """,
            """
            CREATE TRIGGER document_chunks_fts_insert
            AFTER INSERT ON document_chunks BEGIN
                DELETE FROM document_chunks_fts WHERE chunk_id = new.id;
                INSERT INTO document_chunks_fts (chunk_id, content)
                VALUES (new.id, new.content);
            END
            """,
            """
            CREATE TRIGGER document_chunks_fts_update
            AFTER UPDATE OF content ON document_chunks BEGIN
                DELETE FROM document_chunks_fts WHERE chunk_id = old.id;
                INSERT INTO document_chunks_fts (chunk_id, content)
                VALUES (new.id, new.content);
            END
            """,
            """
            CREATE TRIGGER document_chunks_fts_delete
            AFTER DELETE ON document_chunks BEGIN
                DELETE FROM document_chunks_fts WHERE chunk_id = old.id;
            END
            """,
        ),
    ),
)


class Database:
    """Small SQLite wrapper using one short-lived connection per operation."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create the database directory/file and apply pending migrations."""
        parent_existed = self.path.parent.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not parent_existed:
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass

        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
            applied = {
                int(row["version"])
                for row in conn.execute("SELECT version FROM schema_migrations")
            }
            for migration in MIGRATIONS:
                if migration.version in applied:
                    continue
                try:
                    for statement in migration.statements:
                        conn.execute(statement)
                    conn.execute(
                        """
                        INSERT INTO schema_migrations (version, name, applied_at)
                        VALUES (?, ?, ?)
                        """,
                        (migration.version, migration.name, utc_now_iso()),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise

        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def schema_version(self) -> int:
        """Return the highest applied migration version, or 0 if uninitialized."""
        try:
            with self.connect() as conn:
                row = conn.execute(
                    "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
                ).fetchone()
                return int(row["version"]) if row else 0
        except sqlite3.Error:
            return 0

    def ping(self) -> bool:
        """Return True when a simple query succeeds."""
        try:
            with self.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False
