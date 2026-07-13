"""Turn-level model and tool control loop."""

import time

from ..task_state import TaskState
from ..workspace import clip, now
from .constants import (
    CHECKPOINT_NONE_STATUS,
    CHECKPOINT_PARTIAL_STALE_STATUS,
    CHECKPOINT_WORKSPACE_MISMATCH_STATUS,
)


class Engine:
    def __init__(self, runtime):
        self.runtime = runtime

    def ask(self, user_message):
        agent = self.runtime
        run_started_at = time.monotonic()
        agent.memory.set_task_summary(user_message)
        agent.record({"role": "user", "content": user_message, "created_at": now()})
        task_state = TaskState.create(
            run_id=agent.new_run_id(),
            task_id=agent.new_task_id(),
            user_request=user_message,
        )
        task_state.initial_resume_status = agent.resume_state.get(
            "status", CHECKPOINT_NONE_STATUS
        )
        task_state.resume_status = task_state.initial_resume_status
        agent.current_task_state = task_state
        agent.current_run_dir = agent.run_store.start_run(task_state)
        agent.emit_trace(
            task_state,
            "run_started",
            {"task_id": task_state.task_id, "user_request": clip(user_message, 300)},
        )

        tool_steps = 0
        attempts = 0
        max_attempts = max(agent.max_steps * 3, agent.max_steps + 4)
        while tool_steps < agent.max_steps and attempts < max_attempts:
            attempts += 1
            task_state.record_attempt()
            agent.run_store.write_task_state(task_state)
            prompt_started_at = time.monotonic()
            prompt, prompt_metadata = agent._build_prompt_and_metadata(user_message)
            task_state.resume_status = str(
                prompt_metadata.get("resume_status", task_state.resume_status)
            )
            agent.run_store.write_task_state(task_state)
            agent.emit_trace(
                task_state,
                "prompt_built",
                {
                    "prompt_metadata": prompt_metadata,
                    "duration_ms": int((time.monotonic() - prompt_started_at) * 1000),
                },
            )
            self._checkpoint_for_prompt(task_state, user_message, prompt_metadata)
            agent.emit_trace(
                task_state,
                "model_requested",
                {
                    "attempts": task_state.attempts,
                    "tool_steps": task_state.tool_steps,
                    "prompt_cache_key": prompt_metadata.get("prompt_cache_key"),
                },
            )
            cache_key = None
            cache_retention = None
            if getattr(agent.model_client, "supports_prompt_cache", False):
                cache_key = prompt_metadata.get("prompt_cache_key")
                cache_retention = "in_memory"
            model_started_at = time.monotonic()
            raw = agent.model_client.complete(
                prompt,
                agent.max_new_tokens,
                prompt_cache_key=cache_key,
                prompt_cache_retention=cache_retention,
            )
            completion_metadata = dict(
                getattr(agent.model_client, "last_completion_metadata", {}) or {}
            )
            if completion_metadata:
                prompt_metadata.update(completion_metadata)
            agent.last_completion_metadata = completion_metadata
            agent.last_prompt_metadata = prompt_metadata
            kind, payload = agent.parse(raw)
            agent.emit_trace(
                task_state,
                "model_parsed",
                {
                    "kind": kind,
                    "completion_metadata": completion_metadata,
                    "duration_ms": int((time.monotonic() - model_started_at) * 1000),
                },
            )
            if kind == "tool":
                tool_steps += 1
                self._execute_tool(task_state, user_message, payload)
                continue
            if kind == "retry":
                agent.record({"role": "assistant", "content": payload, "created_at": now()})
                agent.run_store.write_task_state(task_state)
                continue
            final = (payload or raw).strip()
            task_state.finish_success(final)
            return self._finish(task_state, user_message, final, "run_finished", run_started_at)

        if attempts >= max_attempts and tool_steps < agent.max_steps:
            final = "Stopped after too many malformed model responses without a valid tool call or final answer."
            task_state.stop_retry_limit(final)
        else:
            final = "Stopped after reaching the step limit without a final answer."
            task_state.stop_step_limit(final)
        return self._finish(
            task_state,
            user_message,
            final,
            task_state.stop_reason or "run_stopped",
            run_started_at,
        )

    def _checkpoint_for_prompt(self, task_state, user_message, metadata):
        agent = self.runtime
        trigger = None
        if metadata.get("resume_status") == CHECKPOINT_PARTIAL_STALE_STATUS:
            trigger = "freshness_mismatch"
        elif metadata.get("resume_status") == CHECKPOINT_WORKSPACE_MISMATCH_STATUS:
            agent.emit_trace(
                task_state,
                "runtime_identity_mismatch",
                {"fields": list(metadata.get("runtime_identity_mismatch_fields", []))},
            )
            trigger = "workspace_mismatch"
        if trigger:
            self._create_checkpoint(task_state, user_message, trigger)
        if metadata.get("budget_reductions"):
            self._create_checkpoint(task_state, user_message, "context_reduction")

    def _execute_tool(self, task_state, user_message, payload):
        agent = self.runtime
        name = payload.get("name", "")
        args = payload.get("args", {})
        task_state.record_tool(name)
        started_at = time.monotonic()
        result = agent.run_tool(name, args)
        agent.record(
            {
                "role": "tool",
                "name": name,
                "args": args,
                "content": result,
                "created_at": now(),
            }
        )
        agent.run_store.write_task_state(task_state)
        agent.emit_trace(
            task_state,
            "tool_executed",
            {
                "name": name,
                "args": args,
                "result": clip(result, 500),
                "duration_ms": int((time.monotonic() - started_at) * 1000),
                **dict(agent._last_tool_result_metadata or {}),
            },
        )
        self._create_checkpoint(task_state, user_message, "tool_executed")

    def _create_checkpoint(self, task_state, user_message, trigger):
        agent = self.runtime
        checkpoint = agent.create_checkpoint(task_state, user_message, trigger=trigger)
        agent.run_store.write_task_state(task_state)
        agent.emit_trace(
            task_state,
            "checkpoint_created",
            {"checkpoint_id": checkpoint["checkpoint_id"], "trigger": trigger},
        )

    def _finish(self, task_state, user_message, final, trigger, run_started_at):
        agent = self.runtime
        agent.record({"role": "assistant", "content": final, "created_at": now()})
        agent.promote_durable_memory(user_message, final)
        if task_state.status != "completed":
            agent.run_store.write_task_state(task_state)
        self._create_checkpoint(task_state, user_message, trigger)
        agent.emit_trace(
            task_state,
            "run_finished",
            {
                "status": task_state.status,
                "stop_reason": task_state.stop_reason,
                "final_answer": final,
                "run_duration_ms": int((time.monotonic() - run_started_at) * 1000),
            },
        )
        agent.run_store.write_report(
            task_state, agent.redact_artifact(agent.build_report(task_state))
        )
        return final
