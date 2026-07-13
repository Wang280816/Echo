"""Per-run report payload construction."""


def build_report(agent, task_state):
    return {
        "run_id": task_state.run_id,
        "task_id": task_state.task_id,
        "status": task_state.status,
        "stop_reason": task_state.stop_reason,
        "final_answer": task_state.final_answer,
        "tool_steps": task_state.tool_steps,
        "attempts": task_state.attempts,
        "checkpoint_id": task_state.checkpoint_id,
        "initial_resume_status": task_state.initial_resume_status,
        "resume_status": task_state.resume_status,
        "task_state": task_state.to_dict(),
        "prompt_metadata": agent.last_prompt_metadata,
        "durable_promotions": list(agent.last_durable_promotions),
        "durable_rejections": list(agent.last_durable_rejections),
        "durable_superseded": list(agent.last_durable_superseded),
        "redacted_env": agent.detected_secret_env_summary(),
    }
