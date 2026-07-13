"""Context build metadata projection."""

from .context_sections import CURRENT_REQUEST_SECTION, RELEVANT_MEMORY_LIMIT, SECTION_ORDER


class ContextReportBuilder:
    def __init__(self, total_budget, reduction_order):
        self.total_budget = int(total_budget)
        self.reduction_order = tuple(reduction_order)

    def build(self, prompt, rendered, budgets, reduction_log, selected_notes, user_message, section_texts):
        sections = {
            section: {
                "raw_chars": rendered[section].raw_chars,
                "budget_chars": int(budgets.get(section, 0)),
                "rendered_chars": rendered[section].rendered_chars,
            }
            for section in SECTION_ORDER[:-1]
        }
        sections[CURRENT_REQUEST_SECTION] = {
            "raw_chars": len(section_texts[CURRENT_REQUEST_SECTION]),
            "budget_chars": None,
            "rendered_chars": len(rendered[CURRENT_REQUEST_SECTION].rendered),
        }
        relevant = rendered["relevant_memory"]
        history = rendered["history"]
        return {
            "prompt_chars": len(prompt),
            "prompt_budget_chars": self.total_budget,
            "prompt_over_budget": len(prompt) > self.total_budget,
            "section_order": list(SECTION_ORDER),
            "section_budgets": {
                section: None if section == CURRENT_REQUEST_SECTION else int(budgets.get(section, 0))
                for section in SECTION_ORDER
            },
            "sections": sections,
            "budget_reductions": reduction_log,
            "reduction_order": list(self.reduction_order),
            "relevant_memory": {
                "limit": RELEVANT_MEMORY_LIMIT,
                "selected_count": len(selected_notes),
                "selected_notes": [note["text"] for note in selected_notes],
                "selected_sources": [str(note.get("source", "")).strip() for note in selected_notes],
                "selected_kinds": [str(note.get("kind", "episodic")).strip() or "episodic" for note in selected_notes],
                "selected_durable_count": sum(
                    1 for note in selected_notes
                    if (str(note.get("kind", "episodic")).strip() or "episodic") == "durable"
                ),
                "raw_chars": relevant.raw_chars,
                "rendered_chars": relevant.rendered_chars,
                "rendered_notes": list(relevant.details.get("rendered_notes", [])),
                "rendered_count": int(relevant.details.get("rendered_count", 0)),
            },
            "history": {
                "raw_chars": history.raw_chars,
                "rendered_chars": history.rendered_chars,
                "older_entries_count": int(history.details.get("older_entries_count", 0)),
                "collapsed_duplicate_reads": int(history.details.get("collapsed_duplicate_reads", 0)),
                "reused_file_summary_count": int(history.details.get("reused_file_summary_count", 0)),
                "summarized_tool_count": int(history.details.get("summarized_tool_count", 0)),
            },
            "current_request": {
                "text": user_message,
                "raw_chars": len(user_message),
                "rendered_chars": len(user_message),
                "section_chars": len(rendered[CURRENT_REQUEST_SECTION].rendered),
            },
        }
