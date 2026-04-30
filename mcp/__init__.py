"""mcp package initializer

This module registers a small set of tools into the shared registry on import.
It wraps existing tool modules located under `mcp-dynamic-server/tools` so we don't
duplicate business logic.

It registers:
 - run_fund_report  -> wraps fund_report_generator.generate_full_report
 - generate_ai_report -> new lightweight AI report generator (local fallback)

The wrapper modifies nothing in the original modules; it only calls into them.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

from .core.registry import register_tool


# Make existing tools importable: add mcp-dynamic-server/tools to sys.path
_THIS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _THIS_DIR.parent
_TOOLS_PATH = (_PROJECT_ROOT / 'mcp-dynamic-server' / 'tools').resolve()
if str(_TOOLS_PATH) not in sys.path:
    sys.path.insert(0, str(_TOOLS_PATH))


def _import_fund_report():
    try:
        import fund_report_generator as fr
        return fr
    except Exception:
        return None


_fr = _import_fund_report()


def run_fund_report(fund_code: str, start_date: str, end_date: str, **kwargs) -> str:
    """Wrapper that calls into the existing fund_report_generator.generate_full_report

    Keep signature minimal; accepts kwargs and forwards them.
    """
    if _fr is None:
        raise RuntimeError("fund_report_generator not available")

    # existing function name is generate_full_report
    return _fr.generate_full_report(
        fund_code=fund_code,
        start_date=start_date,
        end_date=end_date,
        **{k: v for k, v in kwargs.items()}
    )


def generate_ai_report(fund_code: str, performance: Dict[str, Any] | None = None, analytics: Dict[str, Any] | None = None, signal: str | None = None) -> Dict[str, str]:
    """Simple AI report generator. Uses local heuristic text by default.

    Returns: {"report": str}
    """
    # Lightweight deterministic report (safe fallback, no external LLM calls)
    parts = [f"펀드 코드: {fund_code}"]
    if performance:
        parts.append(f"성과 요약: {str(performance)[:400]}")
    if analytics:
        parts.append(f"분석 요약: {str(analytics)[:400]}")
    if signal:
        parts.append(f"시그널: {signal}")

    report_text = "\n\n".join(parts) + "\n\n(자동 생성된 AI 코멘트 — 검토 필요)"
    return {"report": report_text}


# Register tools into global registry
register_tool("run_fund_report", run_fund_report)
register_tool("generate_ai_report", generate_ai_report)
