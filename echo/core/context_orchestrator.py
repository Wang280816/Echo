"""Prompt build facade over prefix, resume state, and ContextManager."""

from .constants import CHECKPOINT_NONE_STATUS


class ContextOrchestrator:
    def __init__(self, agent):
        self.agent = agent

    def build(self, user_message):
        agent = self.agent
        refresh = agent.refresh_prefix()
        agent.resume_state = agent.evaluate_resume_state()
        prompt, metadata = agent.context_manager.build(user_message)
        metadata.update(
            {
                "prefix_chars": len(agent.prefix),
                "workspace_chars": len(agent.workspace.text()),
                "memory_chars": len(agent.memory_text()),
                "history_chars": len(agent.history_text()),
                "request_chars": len(user_message),
                "tool_count": len(agent.tools),
                "workspace_docs": len(agent.workspace.project_docs),
                "recent_commits": len(agent.workspace.recent_commits),
                "prefix_hash": agent.prefix_state.hash,
                "prompt_cache_key": agent.prefix_state.hash,
                "workspace_fingerprint": agent.prefix_state.workspace_fingerprint,
                "tool_signature": agent.prefix_state.tool_signature,
                "workspace_changed": refresh["workspace_changed"],
                "prefix_changed": refresh["prefix_changed"],
                "prompt_cache_supported": bool(
                    getattr(agent.model_client, "supports_prompt_cache", False)
                ),
                "resume_status": agent.resume_state.get(
                    "status", CHECKPOINT_NONE_STATUS
                ),
                "stale_summary_invalidations": int(
                    agent.resume_state.get("stale_summary_invalidations", 0)
                ),
                "stale_paths": list(agent.resume_state.get("stale_paths", [])),
                "runtime_identity_mismatch_fields": list(
                    agent.resume_state.get("runtime_identity_mismatch_fields", [])
                ),
            }
        )
        metadata.update(agent.detected_secret_env_summary())
        return prompt, metadata
