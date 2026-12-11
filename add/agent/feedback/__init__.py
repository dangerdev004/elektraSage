"""Feedback loop: explain how the user's workspace circuit differs from the circuit the agent generated.

Code finds the differences (spice_diff / circuitjs_diff); the LLM only words them (explainer); session.py is the glue
used by app.py. See explainer.py for the rules (huge diff, number guard, fixed disclaimer)."""
from . import session
from .explainer import DISCLAIMER
from .session import clear_baseline, default_llm, explain, record_baseline, record_workspace_baseline

__all__ = ["DISCLAIMER", "session", "clear_baseline", "default_llm", "explain", "record_baseline", "record_workspace_baseline"]
