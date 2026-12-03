"""Codex-facing facade for the existing Covenant Bloomberg Excel Agent.

The tool never connects to Bloomberg. Data acquisition is performed only by
the existing Excel Agent and Bloomberg Office Tools on the Bloomberg PC.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests


API_BASE = os.environ.get("DASHBOARD_API_BASE", "http://127.0.0.1:8000").rstrip("/")
API_PREFIX = "/api/v1/bloomberg-excel"
BLOOMBERG_ROOT = Path(
    os.environ.get("COVENANT_BLOOMBERG_ROOT", r"K:\부서 공유\솔루션운용부\IS_Bloomberg")
)
HUB_ROOT = BLOOMBERG_ROOT / "_BloombergDataHub"
RESULTS_DIR = HUB_ROOT / "results"
OUTPUTS_DIR = HUB_ROOT / "outputs"
JOB_ID_RE = re.compile(r"^[0-9A-Za-z._-]{1,80}$")


def _request(
    method: str,
    endpoint: str,
    *,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    require_fresh: bool = False,
    allow_stale: bool = False,
) -> dict[str, Any]:
    parsed_base = urlparse(API_BASE)
    if parsed_base.scheme not in {"http", "https"} or parsed_base.hostname not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        raise ValueError("Excel Agent 서비스는 로컬 Covenant 대시보드 주소만 허용합니다.")
    response = requests.request(
        method,
        f"{API_BASE}{API_PREFIX}{endpoint}",
        params=query or None,
        json=body or None,
        timeout=60,
    )
    try:
        payload = response.json()
    except ValueError:
        payload = {"detail": response.text[:2000]}
    if response.status_code >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else payload
        raise RuntimeError(f"Excel Agent 서비스 HTTP {response.status_code}: {detail}")
    if not isinstance(payload, dict):
        raise RuntimeError("Excel Agent 서비스 응답이 JSON 객체가 아닙니다.")
    if require_fresh:
        freshness = str(payload.get("freshness") or "unknown").lower()
        if freshness != "fresh" and not allow_stale:
            raise ValueError(
                f"결과 freshness가 '{freshness}'이므로 반환을 차단했습니다. "
                "저장값이 반드시 필요한 경우에만 allow_stale=true를 사용하세요."
            )
    return payload


def _job_id(value: str) -> str:
    clean = str(value or "").strip()
    if not JOB_ID_RE.fullmatch(clean):
        raise ValueError("유효한 job_id가 필요합니다.")
    return clean


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _result_file(job_id: str, result_format: str, allow_stale: bool) -> dict[str, Any]:
    clean_job_id = _job_id(job_id)
    clean_format = str(result_format or "json").lower()
    if clean_format not in {"json", "xlsx", "pickle"}:
        raise ValueError("format은 json, xlsx, pickle 중 하나여야 합니다.")
    registry_path = RESULTS_DIR / f"{clean_job_id}.json"
    if not registry_path.is_file():
        raise FileNotFoundError(f"작업 결과를 찾을 수 없습니다: {clean_job_id}")
    result = json.loads(registry_path.read_text(encoding="utf-8"))
    freshness = str(
        result.get("freshness") or (result.get("export") or {}).get("freshness") or "unknown"
    ).lower()
    if freshness != "fresh" and not allow_stale:
        raise ValueError(
            f"결과 freshness가 '{freshness}'이므로 파일 반환을 차단했습니다. "
            "저장값이 반드시 필요한 경우에만 allow_stale=true를 사용하세요."
        )
    raw_path = (result.get("files") or {}).get(clean_format)
    if not raw_path:
        raise FileNotFoundError(f"{clean_format} 결과 파일이 없습니다.")
    output_path = Path(raw_path).resolve()
    if not output_path.is_file() or not _is_within(output_path, OUTPUTS_DIR.resolve()):
        raise ValueError("결과 파일이 허용된 Excel Agent 출력 폴더 밖에 있습니다.")
    return {
        "job_id": clean_job_id,
        "state": result.get("status", "unknown"),
        "freshness": freshness,
        "format": clean_format,
        "path": str(output_path),
        "size_bytes": output_path.stat().st_size,
        "source_sha256": result.get("source_sha256"),
        "output_sha256": result.get("output_sha256"),
    }


def main(
    action: str,
    query: str = "",
    path: str = "",
    workbook_sha256: str = "",
    changes: dict[str, Any] | None = None,
    ticker_additions: list[dict[str, str]] | None = None,
    job_id: str = "",
    sheet: str = "",
    offset: int = 0,
    limit: int = 100,
    timeout_seconds: int = 300,
    output_name: str = "",
    format: str = "json",
    allow_stale: bool = False,
) -> str:
    """Run a safe operation through the existing Bloomberg Excel Agent queue."""
    action = str(action or "").lower().strip()
    if action == "health":
        payload = _request("GET", "/health")
    elif action == "catalog":
        payload = _request("GET", "/workbooks", query={"q": query, "limit": max(1, min(limit, 500))})
    elif action == "inspect":
        if not path:
            raise ValueError("inspect에는 path가 필요합니다.")
        payload = _request("POST", "/inspect", body={"path": path})
    elif action == "create":
        if not path or not re.fullmatch(r"[0-9A-Fa-f]{64}", workbook_sha256 or ""):
            raise ValueError("create에는 path와 inspect가 반환한 workbook_sha256이 필요합니다.")
        body: dict[str, Any] = {
            "path": path,
            "workbook_sha256": workbook_sha256,
            "changes": changes or {},
            "ticker_additions": ticker_additions or [],
            "timeout_seconds": max(30, min(int(timeout_seconds), 900)),
        }
        if output_name:
            body["output_name"] = output_name
        payload = _request("POST", "/jobs", body=body)
    elif action == "status":
        payload = _request("GET", f"/jobs/{_job_id(job_id)}")
    elif action == "rows":
        params: dict[str, Any] = {
            "offset": max(0, int(offset)),
            "limit": max(1, min(int(limit), 300)),
        }
        if sheet:
            params["sheet"] = sheet
        payload = _request(
            "GET",
            f"/jobs/{_job_id(job_id)}/preview",
            query=params,
            require_fresh=True,
            allow_stale=allow_stale,
        )
    elif action == "file":
        payload = _result_file(job_id, format, allow_stale)
    else:
        raise ValueError("action은 health, catalog, inspect, create, status, rows, file 중 하나여야 합니다.")
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)
