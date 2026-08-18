# -*- coding: utf-8 -*-
"""
Universal Document Bridge — MCP 도구
====================================================================
Covenant 대시보드의 Document Bridge 와 **같은 잡 저장소·같은 워커·같은 다운로드 토큰**을
쓴다. 다만 HTTP 로 대시보드를 호출하지는 않는다.

  ⚠️ 왜 HTTP 를 쓰지 않는가 (실측):
     `/mcp/run` 은 이 함수를 대시보드의 이벤트 루프 안에서 동기 실행한다.
     그 안에서 대시보드 자신의 API 를 부르면 서버가 자기 요청에 응답할 수 없어
     **데드락 → 62초 타임아웃**이 난다. 그래서 services 모듈을 직접 import 해
     잡을 만들고, 실행은 큐(대시보드 프로세스) 또는 백그라운드 스레드에 맡긴다.

지원 action
  plain     : 인가된 Office 세션이 화면에 보여주는 '값'을 읽어 새 파일로 재작성한 사본.
              DRM 복호화·해제가 아니라 재입력이며 서식·수식·차트는 이관되지 않는다.
              format=native → xlsx/docx/pptx · format=pdf → Excel 한정 평문 PDF
  export    : Office 로 열어 PDF 내보내기 (원본이 DRM 이면 산출물도 DRM 유지)
  original  : 원본 사본 그대로

보안
  · 경로는 서버측 allowlist 안에서만 허용(D:\\Covenant, K:\\부서 공유, 사용자 Downloads/Desktop/Documents)
  · 원본은 읽기 전용으로만 다루고 수정·삭제하지 않는다 (job 폴더로 복사해 처리)
  · 모든 호출이 data/document_bridge/audit.jsonl 감사로그에 남는다
  · 정책상 금지된 내보내기는 EXPORT_RESTRICTED 로 끝나며 우회하지 않는다
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid

PROJECT_ROOT = r"D:\Covenant\Docker_app\JSX React Vite"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from services import document_bridge_policy as P  # noqa: E402

WORKER = os.path.join(PROJECT_ROOT, "services", "document_bridge_worker.py")
VENV_PY = os.path.join(PROJECT_ROOT, ".venv", "Scripts", "python.exe")
DASHBOARD = "http://localhost:8000"
TERMINAL = P.STATUS_TERMINAL


def _python() -> str:
    return VENV_PY if os.path.exists(VENV_PY) else sys.executable


def _run_subprocess(job_id: str) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        subprocess.run([_python(), WORKER, "--job", job_id], cwd=PROJECT_ROOT,
                       creationflags=flags, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=P.TOTAL_JOB_TIMEOUT)
    except subprocess.TimeoutExpired:
        P.update_job(job_id, status="TIMEOUT", step="timeout", progress=100,
                     error_code="TIMEOUT", message=P.ERROR_MESSAGES["TIMEOUT"])
    except Exception as e:
        P.fail_job(job_id, "UNKNOWN_ERROR", f"{type(e).__name__}: {e}")


def _submit(job_id: str) -> str:
    """대시보드 프로세스 안이면 기존 직렬 큐를, 아니면 백그라운드 스레드를 쓴다."""
    try:
        from services import document_bridge_service as S
        S._ensure_thread()
        S._QUEUE.put(job_id)
        return "queue"
    except Exception:
        threading.Thread(target=_run_subprocess, args=(job_id,), daemon=True).start()
        return "thread"


def _in_event_loop() -> bool:
    try:
        import asyncio
        asyncio.get_running_loop()
        return True
    except Exception:
        return False


def _summary(job: dict) -> dict:
    out = job.get("output") or {}
    token = ((job.get("download") or {}).get("token"))
    return {
        "job_id": job.get("job_id"),
        "status": job.get("status"),
        "engine": job.get("engine"),
        "duration_sec": job.get("duration"),
        "message": job.get("message"),
        "detail": job.get("detail"),
        "rewrite_note": job.get("rewrite_note"),
        "output": ({
            "name": out.get("name"),
            "kind": out.get("label"),
            "size_mb": out.get("size_mb"),
            "pages": out.get("pages"),
            "drm_protected": out.get("protected"),
        } if out else None),
        "download_url": (f"{DASHBOARD}/api/v1/document-bridge/download/{token}"
                         if token else None),
        "note": ("산출물이 DRM 컨테이너입니다 — 사내 인가 PC 에서만 열립니다."
                 if out.get("protected") else None),
    }


def main(path: str = "", action: str = "plain", format: str = "native",
         sheets: list = None, force: bool = False,
         wait: bool = True, timeout_sec: int = 300, job_id: str = "") -> dict:
    """문서를 Office 자동화로 변환하고 브라우저 다운로드 URL 을 돌려준다.

    job_id 만 주면 진행 중인 작업의 상태를 조회한다.
    """
    # ── 상태 조회 ────────────────────────────────────────────────
    if job_id:
        job = P.read_job(job_id)
        if not job:
            return {"error": f"job 없음(또는 TTL {P.TTL_SECONDS//60}분 경과): {job_id}"}
        return _summary(job)

    if not path:
        return {"error": r"path 가 필요합니다 (예: K:\부서 공유\...\운용보고서.xlsx)"}

    action = (action or "plain").lower()
    if action not in ("plain", "export", "original"):
        return {"error": "action 은 plain · export · original 중 하나"}
    fmt = (format or "native").lower()
    if action == "export":
        fmt = "pdf"
    if action == "plain" and fmt not in ("native", "pdf"):
        return {"error": "plain 의 format 은 native 또는 pdf"}

    src = (path or "").strip().strip('"')
    if not P.is_allowed_source(src):
        return {"error": "허용된 폴더 밖의 경로입니다.",
                "allowed_roots": P.ALLOWED_SOURCE_ROOTS}
    if not os.path.isfile(src):
        return {"error": f"파일이 없습니다: {src}"}

    name = P.safe_basename(os.path.basename(src))
    ext = os.path.splitext(name)[1].lower()
    if ext not in P.ADAPTERS:
        return {"error": P.ERROR_MESSAGES["DOC_UNSUPPORTED"], "extension": ext}
    size = os.path.getsize(src)
    if size > P.MAX_UPLOAD_BYTES:
        return {"error": P.ERROR_MESSAGES["DOC_TOO_LARGE"], "size": size}

    # ── job 생성 (원본은 읽기만, 사본으로 처리) ──────────────────
    P.ensure_dirs()
    P.cleanup_expired()
    jid = uuid.uuid4().hex[:16]
    workdir = P.job_dir(jid)
    os.makedirs(workdir, exist_ok=True)
    dst = os.path.join(workdir, "source" + ext)
    shutil.copyfile(src, dst)

    detect = P.detect(dst, name)
    if action == "plain" and fmt == "pdf" and detect["application"] == "word":
        return {"error": "평문 PDF 는 Excel·PowerPoint 만 가능합니다 "
                         "(Word 는 PDF 저장 시 DRM 이 재적용됨 — 평문 DOCX 로 받으세요)"}

    P.write_job({"job_id": jid, "status": "QUEUED", "step": "queued", "progress": 3,
                 "message": "대기 중", "source_path": dst, "detect": detect,
                 "action": action, "format": fmt, "sheets": sheets or [],
                 "force": bool(force), "origin": "mcp", "created": time.time(),
                 "started": time.time()})
    P.audit({"job_id": jid, "event": "mcp_submit", "file": name, "sha": detect["sha256"],
             "type": detect["application"], "drm": detect["drm_status"],
             "action": action, "format": fmt, "size": size})
    mode = _submit(jid)

    # ── 대기 ────────────────────────────────────────────────────
    # 이벤트 루프 안(대시보드 /mcp/run)에서는 절대 블로킹하지 않는다 — 대시보드가 멈춘다.
    if not wait or _in_event_loop():
        return {"job_id": jid, "status": "QUEUED", "submitted_via": mode,
                "detect": {k: detect[k] for k in
                           ("filename", "kind_label", "size_mb", "drm_detected", "macro")},
                "hint": "같은 도구를 job_id 로 다시 호출하면 진행상태·다운로드 URL 을 돌려줍니다"
                        + ("" if wait else "")}

    deadline = time.time() + max(30, int(timeout_sec))
    while time.time() < deadline:
        job = P.read_job(jid) or {}
        if job.get("status") in TERMINAL:
            return _summary(job)
        time.sleep(2)
    return {"job_id": jid, "status": "RUNNING",
            "error": f"{timeout_sec}초 안에 끝나지 않았습니다. job_id 로 조회하세요."}
