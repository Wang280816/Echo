"""Tool validation, authorization, execution, and observation."""

import re

from ..workspace import clip


def run_tool(agent, name, args):
    tool = agent.tools.get(name)
    if tool is None:
        agent._last_tool_result_metadata = _metadata(
            None, "rejected", "unknown_tool", risk_level="high", read_only=False
        )
        return f"error: unknown tool '{name}'"
    try:
        agent.validate_tool(name, args)
    except Exception as exc:
        example = agent.tool_example(name)
        message = f"error: invalid arguments for {name}: {exc}"
        if example:
            message += f"\nexample: {example}"
        security = "path_escape" if "path escapes workspace" in str(exc) else ""
        agent._last_tool_result_metadata = _metadata(
            tool, "rejected", "invalid_arguments", security_event_type=security
        )
        return message
    if agent.repeated_tool_call(name, args):
        agent._last_tool_result_metadata = _metadata(
            tool, "rejected", "repeated_identical_call"
        )
        return (
            f"error: repeated identical tool call for {name}; "
            "choose a different tool or return a final answer"
        )
    if tool["risky"] and not agent.approve(name, args):
        agent._last_tool_result_metadata = _metadata(
            tool,
            "rejected",
            "approval_denied",
            security_event_type="read_only_block" if agent.read_only else "approval_denied",
        )
        return f"error: approval denied for {name}"

    before = agent.capture_workspace_snapshot() if tool["risky"] else {}
    try:
        result = clip(tool["run"](args))
        after = agent.capture_workspace_snapshot() if tool["risky"] else before
        affected_paths, diff_summary = agent.diff_workspace_snapshots(before, after)
        workspace_changed = bool(affected_paths)
        status, error_code = "ok", ""
        if name == "run_shell":
            match = re.search(r"exit_code:\s*(-?\d+)", result)
            exit_code = int(match.group(1)) if match else 0
            if exit_code != 0 and workspace_changed:
                status, error_code = "partial_success", "tool_partial_success"
            elif exit_code != 0:
                status, error_code = "error", "tool_failed"
        agent.update_memory_after_tool(name, args, result)
        agent._last_tool_result_metadata = _metadata(
            tool,
            status,
            error_code,
            affected_paths=affected_paths,
            workspace_changed=workspace_changed,
            workspace_fingerprint=agent.workspace.fingerprint(),
            diff_summary=diff_summary,
        )
        agent.record_process_note_for_tool(name, agent._last_tool_result_metadata)
        return result
    except Exception as exc:
        after = agent.capture_workspace_snapshot() if tool["risky"] else before
        affected_paths, diff_summary = agent.diff_workspace_snapshots(before, after)
        workspace_changed = bool(affected_paths)
        security = "path_escape" if "path escapes workspace" in str(exc) else ""
        agent._last_tool_result_metadata = _metadata(
            tool,
            "partial_success" if workspace_changed else "error",
            "tool_partial_success" if workspace_changed else "tool_failed",
            security_event_type=security,
            affected_paths=affected_paths,
            workspace_changed=workspace_changed,
            workspace_fingerprint=agent.workspace.fingerprint(),
            diff_summary=diff_summary,
        )
        agent.record_process_note_for_tool(name, agent._last_tool_result_metadata)
        return f"error: tool {name} failed: {exc}"


def _metadata(
    tool,
    status,
    error_code="",
    *,
    security_event_type="",
    risk_level=None,
    read_only=None,
    affected_paths=None,
    workspace_changed=False,
    workspace_fingerprint=None,
    diff_summary=None,
):
    payload = {
        "tool_status": status,
        "tool_error_code": error_code,
        "security_event_type": security_event_type,
        "risk_level": risk_level if risk_level is not None else ("high" if tool["risky"] else "low"),
        "read_only": read_only if read_only is not None else not tool["risky"],
        "affected_paths": list(affected_paths or []),
        "workspace_changed": bool(workspace_changed),
        "diff_summary": list(diff_summary or []),
    }
    if workspace_fingerprint is not None:
        payload["workspace_fingerprint"] = workspace_fingerprint
    return payload
