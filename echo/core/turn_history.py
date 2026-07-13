"""Prompt-ready rendering of persisted Echo history."""

import json


def tail_clip(text, limit):
    text = str(text)
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


class TurnHistoryRenderer:
    def __init__(self, agent):
        self.agent = agent

    def render(self, budget):
        history = list(self.agent.session.get("history", []))
        raw = self.raw_text(history)
        if not history:
            return raw, "Transcript:\n- empty", {
                "rendered_entries": [],
                "older_entries_count": 0,
                "collapsed_duplicate_reads": 0,
                "reused_file_summary_count": 0,
                "summarized_tool_count": 0,
            }
        recent_window = 6
        recent_start = max(0, len(history) - recent_window)
        entries, details = self._compressed_entries(history, recent_start)
        rendered_entries = []
        for entry in reversed(entries):
            recent = bool(entry.get("recent", False))
            candidate_lines = list(entry.get("lines", []))
            candidate_entries = candidate_lines + rendered_entries
            if len("\n".join(["Transcript:", *candidate_entries])) <= budget:
                rendered_entries = candidate_entries
                continue
            if recent:
                available = budget - len("Transcript:")
                if rendered_entries:
                    available -= sum(len(line) + 1 for line in rendered_entries)
                candidate_lines = [tail_clip(line, max(20, available - 1)) for line in candidate_lines]
            else:
                candidate_lines = [tail_clip(line, 20) for line in candidate_lines]
            candidate_entries = candidate_lines + rendered_entries
            if len("\n".join(["Transcript:", *candidate_entries])) <= budget:
                rendered_entries = candidate_entries
        rendered = "\n".join(["Transcript:", *rendered_entries])
        if len(rendered) > budget and budget > 0:
            rendered = tail_clip(raw, budget)
        return raw, rendered, {
            "recent_window": recent_window,
            "recent_start": recent_start,
            "rendered_entries": rendered_entries,
            **details,
        }

    def raw_text(self, history):
        if not history:
            return "Transcript:\n- empty"
        lines = []
        for item in history:
            if item["role"] == "tool":
                lines.append(f"[tool:{item['name']}] {json.dumps(item['args'], sort_keys=True)}")
                lines.append(str(item["content"]))
            else:
                lines.append(f"[{item['role']}] {item['content']}")
        return "\n".join(["Transcript:", *lines])

    def _compressed_entries(self, history, recent_start):
        entries, seen_reads = [], set()
        details = {
            "older_entries_count": 0,
            "collapsed_duplicate_reads": 0,
            "reused_file_summary_count": 0,
            "summarized_tool_count": 0,
        }
        for index, item in enumerate(history):
            recent = index >= recent_start
            if recent:
                entries.append({"recent": True, "lines": self._render_item(item, 900)})
                continue
            if item["role"] == "tool" and item["name"] == "read_file":
                path = str(item["args"].get("path", "")).strip()
                if path in seen_reads:
                    details["collapsed_duplicate_reads"] += 1
                    continue
                seen_reads.add(path)
                summary = self._reusable_file_summary(path)
                if summary:
                    entries.append({"recent": False, "lines": [f"{path} -> {summary}"]})
                    details["older_entries_count"] += 1
                    details["reused_file_summary_count"] += 1
                    continue
            if item["role"] == "tool":
                entries.append({"recent": False, "lines": [self._summarize_tool(item)]})
                details["older_entries_count"] += 1
                details["summarized_tool_count"] += 1
                continue
            entries.append({"recent": False, "lines": self._render_item(item, 60)})
        return entries, details

    def _reusable_file_summary(self, path):
        memory = getattr(self.agent, "memory", None)
        if memory is None or not hasattr(memory, "to_dict"):
            return ""
        return str(memory.to_dict().get("file_summaries", {}).get(str(path), {}).get("summary", "")).strip()

    def _summarize_tool(self, item):
        if item["name"] == "run_shell":
            command = str(item["args"].get("command", "")).strip() or "shell"
            lines = [line.strip() for line in str(item.get("content", "")).splitlines() if line.strip()]
            return f"{command} -> {' | '.join(lines[:3]) if lines else '(empty)'}"
        return self._render_item(item, 60)[0]

    @staticmethod
    def _render_item(item, line_limit):
        if item["role"] == "tool":
            prefix = f"[tool:{item['name']}] {json.dumps(item['args'], sort_keys=True)}"
            return [prefix, tail_clip(item["content"], max(20, line_limit))]
        return [f"[{item['role']}] {tail_clip(item['content'], line_limit)}"]
