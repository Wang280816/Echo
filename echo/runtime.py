"""Echo runtime composition root and backwards-compatible facade."""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from . import memory as memorylib
from . import tools as toolkit
from .context_manager import ContextManager
from .core import model_output, tool_executor
from .core.constants import (
    CHECKPOINT_FULL_VALID_STATUS,  # noqa: F401 - compatibility exports
    CHECKPOINT_NONE_STATUS,  # noqa: F401
    CHECKPOINT_PARTIAL_STALE_STATUS,  # noqa: F401
    CHECKPOINT_SCHEMA_MISMATCH_STATUS,  # noqa: F401
    CHECKPOINT_SCHEMA_VERSION,  # noqa: F401
    CHECKPOINT_WORKSPACE_MISMATCH_STATUS,  # noqa: F401
    DEFAULT_FEATURE_FLAGS,
    DEFAULT_SHELL_ENV_ALLOWLIST,
)
from .core.context_orchestrator import ContextOrchestrator
from .core.engine import Engine
from .core.run_reporting import build_report
from .core.runtime_checkpoints import RuntimeCheckpointsMixin
from .core.runtime_memory import RuntimeMemoryMixin
from .core.runtime_prompt import PromptPrefix, RuntimePromptMixin  # noqa: F401
from .core.runtime_secrets import REDACTED_VALUE, RuntimeSecretsMixin  # noqa: F401
from .core.session_store import SessionStore  # noqa: F401
from .run_store import RunStore
from .workspace import now


class Echo(
    RuntimeSecretsMixin,
    RuntimeCheckpointsMixin,
    RuntimePromptMixin,
    RuntimeMemoryMixin,
):
    def __init__(
        self,
        model_client,
        workspace,
        session_store,
        session=None,
        run_store=None,
        approval_policy="ask",
        max_steps=6,
        max_new_tokens=512,
        depth=0,
        max_depth=1,
        read_only=False,
        shell_env_allowlist=None,
        secret_env_names=None,
        feature_flags=None,
    ):
        self.model_client = model_client
        self.workspace = workspace
        self.root = Path(workspace.repo_root)
        self.session_store = session_store
        self.approval_policy = approval_policy
        self.max_steps = max_steps
        self.max_new_tokens = max_new_tokens
        self.depth = depth
        self.max_depth = max_depth
        self.read_only = read_only
        self.shell_env_allowlist = tuple(shell_env_allowlist or DEFAULT_SHELL_ENV_ALLOWLIST)
        self.secret_env_names = {str(name).upper() for name in (secret_env_names or ())}
        self.feature_flags = dict(DEFAULT_FEATURE_FLAGS)
        if feature_flags:
            self.feature_flags.update({str(key): bool(value) for key, value in feature_flags.items()})
        self.run_store = run_store or RunStore(self.root / ".echo" / "runs")
        self.session = session or {
            "id": datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6],
            "created_at": now(),
            "workspace_root": workspace.repo_root,
            "history": [],
            "memory": memorylib.default_memory_state(),
        }
        self._ensure_session_shape()
        self.memory = memorylib.LayeredMemory(
            self.session.setdefault("memory", memorylib.default_memory_state()),
            workspace_root=self.root,
        )
        self.session["memory"] = self.memory.to_dict()
        self.tools = self.build_tools()
        self.prefix_state = self.build_prefix()
        self.prefix = self.prefix_state.text
        self.context_manager = ContextManager(self)
        self.context_orchestrator = ContextOrchestrator(self)
        self.engine = Engine(self)
        self.resume_state = self.evaluate_resume_state()
        self.session_path = self.session_store.save(self.session)
        self.current_task_state = None
        self.current_run_dir = None
        self.last_prompt_metadata = {}
        self.last_completion_metadata = {}
        self.last_durable_promotions = []
        self.last_durable_rejections = []
        self.last_durable_superseded = []
        self._last_tool_result_metadata = {}
        self._last_prefix_refresh = {"workspace_changed": False, "prefix_changed": False}

    @classmethod
    def from_session(cls, model_client, workspace, session_store, session_id, **kwargs):
        return cls(
            model_client=model_client,
            workspace=workspace,
            session_store=session_store,
            session=session_store.load(session_id),
            **kwargs,
        )

    @staticmethod
    def remember(bucket, item, limit):
        if not item:
            return
        if item in bucket:
            bucket.remove(item)
        bucket.append(item)
        del bucket[:-limit]

    def _build_prompt_and_metadata(self, user_message):
        return self.context_orchestrator.build(user_message)

    def emit_trace(self, task_state, event, payload=None):
        payload = self.redact_artifact(payload or {})
        payload["event"] = event
        payload["created_at"] = now()
        self.run_store.append_trace(task_state, payload)
        return payload

    def ask(self, user_message):
        return self.engine.ask(user_message)

    def run_tool(self, name, args):
        return tool_executor.run_tool(self, name, args)

    def repeated_tool_call(self, name, args):
        tools = [item for item in self.session["history"] if item["role"] == "tool"]
        return len(tools) >= 2 and all(
            item["name"] == name and item["args"] == args for item in tools[-2:]
        )

    @staticmethod
    def new_task_id():
        return "task_" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]

    @staticmethod
    def new_run_id():
        return "run_" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]

    def build_report(self, task_state):
        return build_report(self, task_state)

    def tool_example(self, name):
        return toolkit.tool_example(name)

    def validate_tool(self, name, args):
        if name == "delegate" and self.depth >= self.max_depth:
            raise ValueError("delegate depth exceeded")
        toolkit.validate_tool(self, name, args)

    def tool_list_files(self, args):
        return toolkit.tool_list_files(self, args)

    def tool_read_file(self, args):
        return toolkit.tool_read_file(self, args)

    def tool_search(self, args):
        return toolkit.tool_search(self, args)

    def tool_run_shell(self, args):
        return toolkit.tool_run_shell(self, args)

    def tool_write_file(self, args):
        return toolkit.tool_write_file(self, args)

    def tool_patch_file(self, args):
        return toolkit.tool_patch_file(self, args)

    def tool_delegate(self, args):
        return toolkit.tool_delegate(self, args)

    def approve(self, name, args):
        if self.read_only:
            return False
        if self.approval_policy == "auto":
            return True
        if self.approval_policy == "never":
            return False
        try:
            answer = input(f"approve {name} {json.dumps(args, ensure_ascii=True)}? [y/N] ")
        except EOFError:
            return False
        return answer.strip().lower() in {"y", "yes"}

    parse = staticmethod(model_output.parse)
    retry_notice = staticmethod(model_output.retry_notice)
    parse_xml_tool = staticmethod(model_output.parse_xml_tool)
    parse_attrs = staticmethod(model_output.parse_attrs)
    extract = staticmethod(model_output.extract)
    extract_raw = staticmethod(model_output.extract_raw)

    def reset(self):
        self.session["history"] = []
        self.session["memory"].clear()
        self.session["memory"].update(memorylib.default_memory_state())
        self.memory = memorylib.LayeredMemory(self.session["memory"], workspace_root=self.root)
        self.session_store.save(self.session)

    def path(self, raw_path):
        path = Path(raw_path)
        path = path if path.is_absolute() else self.root / path
        resolved = path.resolve()
        if os.path.commonpath([str(self.root), str(resolved)]) != str(self.root):
            raise ValueError(f"path escapes workspace: {raw_path}")
        return resolved


MiniAgent = Echo
