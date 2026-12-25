"""ChatToolsMixin lifecycle sub-mixin (10 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service.constants import (
    IMPLICIT_WEB_TOOL_NAMES,
    NATIVE_TOOL_REGISTRY,
    Any,
    AuthContext,
    DeepSpaceMCPTool,
    copy,
    json,
    math,
    re,
    uuid,
)
from app.deepspace.services.chat.chat_service.tools.parsing import ChatToolsParsingMixin


class ChatToolsLifecycleMixin(ChatToolsParsingMixin):
    @staticmethod
    def _next_actionable_task(task_check: dict[str, Any]) -> dict[str, Any] | None:
        tasks = task_check.get("tasks")
        if not isinstance(tasks, list):
            return None
        for task in tasks:
            if not isinstance(task, dict):
                continue
            if task.get("status") == "in_progress":
                return task
        completed_ids = {
            str(task.get("id"))
            for task in tasks
            if isinstance(task, dict) and task.get("status") == "completed"
        }
        for task in tasks:
            if not isinstance(task, dict) or task.get("status") != "pending":
                continue
            dependencies = task.get("dependencies")
            if not isinstance(dependencies, list) or all(
                str(dependency) in completed_ids for dependency in dependencies
            ):
                return task
        return None

    @classmethod
    def _task_lifecycle_stage(cls, task_check: dict[str, Any]) -> tuple[str, str | None]:
        if not task_check.get("task_count"):
            return "final", None
        if task_check.get("complete"):
            return "verify_final", None
        task = cls._next_actionable_task(task_check)
        if task is None:
            # There is no ready task left only when the persisted ledger is
            # terminal (for example, a task was blocked). The assistant must
            # report that real blocker instead of repeating task verification.
            return "final", None
        task_id = str(task.get("id") or "").strip() or None
        return ("work" if task.get("status") == "in_progress" else "start_task"), task_id

    @staticmethod
    def _load_implicit_web_tool(
        *,
        tool_name: str,
        native_tool_names: set[str],
        permitted_tool_names: set[str],
        available_tools: list[dict[str, Any]],
    ) -> bool:
        """Load an authorized public web schema when a provider skips discovery.

        Some local and OpenAI-compatible models follow the research policy and
        emit ``url_read`` immediately after ``web_search`` even though the
        schema was not loaded on the previous round. Accepting only the
        public-web set preserves the discovery boundary for private Library,
        memory, task, and write tools while preventing a needless policy error
        and retry loop.
        """

        if tool_name not in IMPLICIT_WEB_TOOL_NAMES or tool_name not in native_tool_names:
            return False
        if tool_name not in permitted_tool_names:
            available_tools.append(NATIVE_TOOL_REGISTRY.emit(tool_name))
            permitted_tool_names.add(tool_name)
        return True

    @staticmethod
    def _looks_like_clarification_request(text: str) -> bool:
        """Recognize a model clarification that should use ``ask_user``.

        This deliberately requires both a question mark and explicit
        clarification language, so ordinary answers containing questions or
        rhetorical prose are not converted into an interactive pause.
        """
        normalized = " ".join(text.lower().split())
        if "?" not in normalized or len(normalized) < 20:
            return False
        # Full structured answers (multi-paragraph, headings, or bullet lists)
        # that end with a polite closing question (e.g. "What would you like
        # to start with?") are real answers, never clarification-only pauses
        # that should be ripped out of the main bubble into MODEL MESSAGE.
        stripped = text.strip()
        if (
            len(normalized) > 360
            or stripped.count("\n") >= 4
            or "\n- " in stripped
            or "\n* " in stripped
            or "\n#" in stripped
            or stripped.startswith("#")
        ):
            return False
        markers = (
            "could you clarify",
            "please clarify",
            "what would you like",
            "what are you trying to",
            "which action",
            "which one would you like",
            "please provide",
            "what do you mean",
            "are you asking",
            "i'm not sure what you mean",
            "your request is unclear",
            "request is unclear",
        )
        return any(marker in normalized for marker in markers)

    @classmethod
    def _tools_for_task_lifecycle(
        cls,
        *,
        stage: str,
        all_tools: list[dict[str, Any]],
        has_work_evidence: bool = False,
    ) -> list[dict[str, Any]]:
        allowed_names: set[str]
        if stage == "read_plan":
            allowed_names = {"todo_write"}
        elif stage == "start_task":
            allowed_names = {"todo_write"}
        elif stage == "verify_task" or stage == "verify_final":
            allowed_names = {"todo_write"}
        elif stage == "final":
            # Completion is ordinary assistant text after the persisted ledger
            # has been checked; there is no extra terminal function call.
            allowed_names = set()
        else:
            # A task may need several dependent tools (for example search,
            # page reads, then artifact creation). Keep those schemas and the
            # small discovery/control surface available until the model marks
            # the task terminal; the backend still verifies evidence.
            allowed_names = cls._tool_names(all_tools)
        selected_tools = [
            copy.deepcopy(item)
            for item in all_tools
            if isinstance(item.get("function"), dict)
            and str(item["function"].get("name") or "") in allowed_names
        ]
        stage_controls = {
            "read_plan": ("todo_write",),
            "start_task": ("todo_write",),
            "work": ("todo_write",),
            "verify_task": ("todo_write",),
            "verify_final": ("todo_write",),
        }.get(stage, ())
        selected_names = cls._tool_names(selected_tools)
        for name in stage_controls:
            if name not in selected_names:
                selected_tools.append(NATIVE_TOOL_REGISTRY.emit(name))
        todo_operation = {
            "read_plan": "read",
            "start_task": "update",
            "work": "update",
            "verify_task": "check",
            "verify_final": "check",
        }.get(stage)
        if todo_operation is not None:
            for index, item in enumerate(selected_tools):
                function = item.get("function")
                if not isinstance(function, dict) or function.get("name") != "todo_write":
                    continue
                parameters = function.get("parameters")
                if not isinstance(parameters, dict):
                    continue
                properties = parameters.get("properties")
                if not isinstance(properties, dict):
                    continue
                constrained_properties = {
                    **properties,
                    "operation": {"type": "string", "enum": [todo_operation]},
                }
                required = ["operation"]
                if todo_operation == "update":
                    constrained_properties["status"] = {
                        "type": "string",
                        "enum": (
                            ["in_progress"]
                            if stage == "start_task"
                            else (
                                ["completed", "blocked", "failed"]
                                if has_work_evidence
                                else ["blocked", "failed"]
                            )
                        ),
                    }
                    required.extend(["task_id", "status"])
                    if stage == "work":
                        required.append("evidence")
                selected_tools[index] = {
                    **item,
                    "function": {
                        **function,
                        "parameters": {
                            **parameters,
                            "properties": constrained_properties,
                            "required": required,
                        },
                    },
                }
        return selected_tools

    @staticmethod
    def _task_lifecycle_instruction(*, stage: str, task_id: str | None) -> str:
        if stage == "read_plan":
            return "The plan was saved. Call todo_write with operation='read' and use the persisted task IDs and statuses."
        if stage == "start_task":
            return (
                f"Start the next ready task with todo_write operation='update', task_id {task_id!r}, "
                "and status 'in_progress'."
            )
        if stage == "work":
            return (
                f"Work on active task {task_id!r}. Discover additional capabilities when needed and "
                "continue through dependent work steps. Once the task is truly complete or blocked, "
                "use todo_write operation='update' with evidence; the runtime will verify the persisted ledger."
            )
        if stage == "verify_task":
            return "The current task was marked complete. Call todo_write with operation='check' to verify it and choose the next ready task."
        if stage == "verify_final":
            return "Call todo_write with operation='check'. Do not finalise until the persisted ledger confirms every task is complete."
        if stage == "final":
            return (
                "The persisted ledger was checked. Answer the user now in ordinary text. Clearly report "
                "any recorded blocker, and do not claim incomplete work succeeded."
            )
        return f"Work only on active task {task_id!r} and verify the result before marking it complete."

    @staticmethod
    def _requires_connected_service_tool(
        prompt: str, mcp_bindings: dict[str, DeepSpaceMCPTool]
    ) -> bool:
        """Require a call only when the user actually targets an attached service.

        A short request such as "check my Gmail" or "check my inbox" should
        require a real structured call instead of letting the model answer from
        training data. Generic requests such as "create a picture logo in svg"
        contain an action verb ("create") but do not target any attached
        service and must never trigger a false-positive MCP requirement.
        """
        return any(
            ChatToolsLifecycleMixin._prompt_targets_mcp_binding(prompt, binding)
            for binding in mcp_bindings.values()
        )

    @staticmethod
    def _prompt_targets_mcp_binding(prompt: str, binding: DeepSpaceMCPTool) -> bool:
        """Whether the current user turn explicitly targets this MCP service.

        Generic connector labels such as "Composio", "MCP", "server", and
        "workspace" are intentionally ignored. Otherwise their presence in a
        tool description can make an unrelated drawing or coding request look
        like a Gmail/Drive action.
        """
        lowered = prompt.casefold()
        action_terms = (
            "check",
            "read",
            "search",
            "list",
            "count",
            "find",
            "show",
            "get",
            "open",
            "use",
            "retrieve",
            "sync",
            "create",
            "add",
            "update",
            "delete",
            "send",
            "schedule",
            "cancel",
            "look",
            "review",
            "summarize",
            "fetch",
            "latest",
            "recent",
            "upcoming",
            "unread",
        )
        if not any(re.search(rf"\b{re.escape(term)}\b", lowered) for term in action_terms):
            return False

        server = getattr(binding, "server", None)
        if server is None:
            return False
        raw_identity = (
            " ".join(
                str(value or "")
                for value in (
                    getattr(server, "name", ""),
                    getattr(server, "provider_slug", ""),
                )
            )
            .casefold()
            .replace("composio:", "")
        )
        identity_tokens = set(re.split(r"[^a-z0-9]+", raw_identity)) - {
            "",
            "mcp",
            "server",
            "tool",
            "tools",
            "composio",
            "connected",
            "account",
            "integration",
            "app",
            "hosted",
            "google",
            "microsoft",
        }
        service_record_patterns: dict[str, str] = {
            "gmail": (
                r"\b(?:my|your)\s+(?:gmail|inbox|emails?|mail|drafts?)\b"
                r"|\b(?:gmail|inbox)\b.{0,60}\b(?:emails?|messages?|drafts?|account|unread)\b"
                r"|\b(?:latest|most recent|recent|unread|last)\s+(?:\d+\s+)?emails?\b"
                r"|\bunread\s+messages?\b"
                r"|\b(?:send|reply|forward|archive|delete|label)\b.{0,60}\bemails?\b"
            ),
            "calendar": (
                r"\b(?:my|your)\s+calendar\b"
                r"|\b(?:upcoming|latest|recent|next)\s+(?:calendar\s+)?(?:events?|meetings?)\b"
                r"|\bschedule\b.{0,60}\b(?:meeting|event|appointment)\b"
                r"|\b(?:create|update|cancel|move|reschedule)\b.{0,60}\b(?:meeting|appointment|calendar\s+event)\b"
            ),
            "github": (
                r"\bgithub\b.{0,60}\b(?:repos?itories?|issues?|pull requests?|prs?|commits?|branches?|workflows?)\b"
                r"|\b(?:my|your)\s+(?:repos?itories?|issues?|pull requests?)\b"
            ),
            "slack": (
                r"\bslack\b.{0,60}\b(?:messages?|channels?|threads?|dms?|mentions?)\b"
                r"|\b(?:my|your)\s+(?:slack\s+)?(?:messages?|channels?|dms?)\b"
            ),
            "notion": r"\bnotion\b.{0,60}\b(?:pages?|databases?|documents?|workspace)\b",
            "drive": (
                r"\b(?:google\s+drive|gdrive)\b.{0,60}\b(?:files?|folders?|documents?|spreadsheets?)\b"
                r"|\bmy\s+drive\b.{0,40}\b(?:files?|folders?|documents?)\b"
            ),
        }
        for service, pattern in service_record_patterns.items():
            if service in identity_tokens:
                return bool(re.search(pattern, lowered))

        # Custom MCP servers have no known record vocabulary. Require the
        # connector's own name plus an action, and suppress incidental brand
        # mentions in requests to generate code, visuals, or prose.
        incidental_content = re.search(
            r"\b(?:logo|icon|svg|design|template|widget|calculator|diagram|chart|diff|code|script|illustration|html|markdown|table|callout|button|css|ui|component|self-contained)\b",
            lowered,
        )
        if incidental_content:
            return False
        return any(re.search(rf"\b{re.escape(token)}\b", lowered) for token in identity_tokens)

    @staticmethod
    def _chart_markdown_from_tool_arguments(arguments: Any) -> str | None:
        """Convert common provider pseudo-chart calls into the supported chart fence."""
        if not isinstance(arguments, dict):
            return None
        title = str(arguments.get("title") or "").strip()
        chart_type = str(arguments.get("chart_type") or arguments.get("type") or "bar").casefold()
        series = arguments.get("series")
        if (
            not title
            or len(title) > 200
            or chart_type not in {"line", "bar", "area", "scatter", "pie"}
            or not isinstance(series, list)
            or not 2 <= len(series) <= 100
        ):
            return None
        normalized_series: list[dict[str, Any]] = []
        for item in series:
            if not isinstance(item, dict):
                return None
            label = str(item.get("label") or item.get("name") or "").strip()
            value = item.get("value")
            if (
                not label
                or len(label) > 200
                or isinstance(value, bool)
                or not isinstance(value, int | float)
                or abs(value) > 1e100
                or not math.isfinite(float(value))
            ):
                return None
            normalized_series.append({"label": label, "value": value})
        payload: dict[str, Any] = {
            "title": title,
            "chart_type": chart_type,
            "series": normalized_series,
        }
        for key in ("x_label", "y_label", "equation"):
            value = arguments.get(key)
            if isinstance(value, str) and value.strip():
                payload[key] = value.strip()[:300]
        return f"```chart\n{json.dumps(payload, ensure_ascii=False)}\n```\n\n"

    def _has_explicit_memory_intent(
        self,
        user_prompt: str | None,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
    ) -> bool:
        prompt_text = str(user_prompt or "").strip()
        if not prompt_text:
            try:
                messages = self.chat.get_messages(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    user_id=auth.user_id,
                )
                for msg in reversed(messages):
                    if msg.role == "user" and msg.active_version and msg.active_version.content:
                        prompt_text = msg.active_version.content.strip()
                        break
            except Exception:  # noqa: BLE001
                pass

        if not prompt_text:
            return False

        lowered = prompt_text.casefold()
        memory_keywords = (
            "remember",
            "memory",
            "memories",
            "recall",
            "what do you know about me",
            "preference",
            "preferences",
            "who am i",
            "remind me",
            "saved memory",
            "past context",
        )
        return any(
            re.search(rf"\b{re.escape(k)}\b", lowered) if " " not in k else k in lowered
            for k in memory_keywords
        )
