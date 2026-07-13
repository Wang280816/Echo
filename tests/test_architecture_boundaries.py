"""Architecture budgets that keep Echo's runtime as a composition root."""

from pathlib import Path


def test_core_modules_stay_within_responsibility_budgets():
    root = Path(__file__).resolve().parents[1]
    budgets = {
        "echo/runtime.py": 260,
        "echo/context_manager.py": 330,
        "echo/core/engine.py": 230,
        "echo/core/tool_executor.py": 140,
        "echo/core/runtime_checkpoints.py": 250,
        "echo/core/runtime_prompt.py": 180,
        "echo/core/runtime_memory.py": 130,
        "echo/core/turn_history.py": 160,
    }
    for relative, maximum in budgets.items():
        count = len((root / relative).read_text(encoding="utf-8").splitlines())
        assert count <= maximum, f"{relative} has {count} lines; budget is {maximum}"


def test_runtime_delegates_control_and_tool_execution():
    source = (Path(__file__).resolve().parents[1] / "echo/runtime.py").read_text(
        encoding="utf-8"
    )
    assert "return self.engine.ask(user_message)" in source
    assert "return tool_executor.run_tool(self, name, args)" in source
    assert "while tool_steps" not in source
    assert "model_client.complete(" not in source
