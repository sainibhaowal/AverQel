from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import and_, case, delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import generate_uuid7_with_fallback
from app.deepspace.models.memory.agent_memory import AgentMemory
from app.deepspace.models.memory.agent_memory_preferences import AgentMemoryPreferences
from app.deepspace.models.runtime.agent_todo import AgentTodo
from app.ingestion.services.pipeline.embedding_service import EmbeddingService
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaService

logger = logging.getLogger(__name__)

MEMORY_EMBEDDING_VERSION = "deepspace-memory-v1"

SESSION_MEMORY_RETENTION_DAYS = 7

MEMORY_DECAY_HALF_LIFE_DAYS = 120.0

MAX_MEMORY_RETRIEVAL_ITEMS = 8

MEMORY_STATUS_ACTIVE = "active"

MEMORY_STATUS_PENDING = "pending"

MEMORY_STATUS_ARCHIVED = "archived"

MEMORY_SCHEMA_VERSION = "deepspace-memory-v2"

MAX_AUTO_MEMORY_CANDIDATES = 3

__all__ = [
    "AgentMemory",
    "AgentMemoryPreferences",
    "AgentTodo",
    "Any",
    "EmbeddingService",
    "Literal",
    "MAX_AUTO_MEMORY_CANDIDATES",
    "MAX_MEMORY_RETRIEVAL_ITEMS",
    "MEMORY_DECAY_HALF_LIFE_DAYS",
    "MEMORY_EMBEDDING_VERSION",
    "MEMORY_SCHEMA_VERSION",
    "MEMORY_STATUS_ACTIVE",
    "MEMORY_STATUS_ARCHIVED",
    "MEMORY_STATUS_PENDING",
    "SESSION_MEMORY_RETENTION_DAYS",
    "Session",
    "StorageLifecycleService",
    "StorageQuotaService",
    "UTC",
    "and_",
    "case",
    "datetime",
    "delete",
    "generate_uuid7_with_fallback",
    "get_settings",
    "hashlib",
    "logger",
    "logging",
    "math",
    "or_",
    "re",
    "select",
    "timedelta",
]
