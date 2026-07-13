"""Runtime-facing working and durable memory coordination."""

import re

from .. import memory as memorylib
from .runtime_secrets import REDACTED_VALUE

DURABLE_MEMORY_INTENT_PATTERN = re.compile(r"(?i)\b(capture|remember|save|store|persist|note)\b")
DURABLE_MEMORY_INTENT_ZH_PATTERN = re.compile(r"(记住|保存|记录|沉淀|长期记忆|持久记忆)")
DURABLE_MEMORY_LINE_PATTERNS = (
    ("project-conventions", re.compile(r"(?i)^Project convention:\s*(.+)$")),
    ("key-decisions", re.compile(r"(?i)^Decision:\s*(.+)$")),
    ("dependency-facts", re.compile(r"(?i)^Dependency:\s*(.+)$")),
    ("user-preferences", re.compile(r"(?i)^Preference:\s*(.+)$")),
    ("project-conventions", re.compile(r"^项目约定：\s*(.+)$")),
    ("key-decisions", re.compile(r"^决策：\s*(.+)$")),
    ("dependency-facts", re.compile(r"^依赖：\s*(.+)$")),
    ("user-preferences", re.compile(r"^偏好：\s*(.+)$")),
)
SECRET_SHAPED_TEXT_PATTERN = re.compile(r"(?i)(\b(api[_ -]?key|token|secret|password)\b|sk-[A-Za-z0-9_-]{6,})")


class RuntimeMemoryMixin:
    def memory_text(self):
        return self.memory.render_memory_text()

    def update_memory_after_tool(self, name, args, result):
        if not self.feature_enabled("memory") or not args.get("path"):
            return
        path = self.memory.canonical_path(args["path"])
        if name in {"read_file", "write_file", "patch_file"}:
            self.memory.remember_file(path)
        if name == "read_file":
            summary = memorylib.summarize_read_result(result)
            self.memory.set_file_summary(path, summary)
            self.memory.append_note(summary, tags=(path,), source=path)
        elif name in {"write_file", "patch_file"}:
            self.memory.invalidate_file_summary(path)

    def note_tool(self, name, args, result):
        self.update_memory_after_tool(name, args, result)

    def record_process_note_for_tool(self, name, metadata):
        status = str(metadata.get("tool_status", "")).strip()
        if status not in {"partial_success", "error", "rejected"}:
            return
        paths = [str(path).strip() for path in metadata.get("affected_paths", []) if str(path).strip()]
        target = ", ".join(paths) or "workspace"
        text = (
            f"{name} partial_success on {target}; inspect diff before retry"
            if status == "partial_success"
            else f"{name} error on {target}; check the failure before retry"
            if status == "error"
            else f"{name} rejected; choose a different action before retry"
        )
        self.memory.append_note(text, tags=tuple(["process", status, *paths]), source=name, kind="process")
        self.session["memory"] = self.memory.to_dict()

    def reject_durable_reason(self, note_text):
        text = str(note_text or "").strip()
        lowered = text.lower()
        if not text:
            return "empty"
        if REDACTED_VALUE in text or SECRET_SHAPED_TEXT_PATTERN.search(text):
            return "secret_shaped"
        prefixes = (
            "current goal", "current blocker", "next step", "current phase", "key files",
            "freshness", "当前目标", "当前卡点", "下一步", "当前阶段", "关键文件", "已完成", "已排除",
        )
        if any(lowered.startswith(prefix) for prefix in prefixes):
            return "transient_task_state"
        if re.search(r"(?i)\b(stdout|stderr|traceback|exit_code)\b", text) or len(text) > 220:
            return "noisy_output"
        return ""

    def extract_durable_promotions(self, user_message, final_answer):
        user_text = str(user_message or "")
        if not (DURABLE_MEMORY_INTENT_PATTERN.search(user_text) or DURABLE_MEMORY_INTENT_ZH_PATTERN.search(user_text)):
            return [], []
        promotions, rejections = [], []
        for line in str(final_answer or "").splitlines():
            text = line.strip()
            if not text or REDACTED_VALUE in text:
                continue
            for topic, pattern in DURABLE_MEMORY_LINE_PATTERNS:
                match = pattern.match(text)
                if not match:
                    continue
                note = match.group(1).strip()
                reason = self.reject_durable_reason(note)
                (rejections if reason else promotions).append(
                    f"{topic}:{reason}" if reason else (topic, note)
                )
                break
        return promotions, rejections

    def promote_durable_memory(self, user_message, final_answer):
        promotions, rejections = self.extract_durable_promotions(user_message, final_answer)
        promoted, superseded = self.memory.promote_durable(promotions)
        self.session["memory"] = self.memory.to_dict()
        self.last_durable_promotions = promoted
        self.last_durable_rejections = rejections
        self.last_durable_superseded = superseded
        return promoted, rejections, superseded
