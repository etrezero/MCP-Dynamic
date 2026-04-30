# -*- coding: utf-8 -*-
"""
jsx_dashboard.py — JSX React Vite 통합 대시보드 MCP 도구
=========================================================
서버 관리, 컴포넌트 관리, API 호출, 스캐폴딩, 빌드를 단일 도구로 통합.

충돌 방지 원칙:
  - 서버는 "클라이언트" 패턴 (포트 체크 후 이미 실행 중이면 스킵)
  - MCP가 start한 프로세스만 stop 가능 (PID 파일 분리)
  - scaffold/list/sync는 파일시스템만 조작 (서버 무관)
"""

import sys
import os
import json
import socket
import subprocess
import time
import re
import webbrowser
import urllib.request
import urllib.error
from pathlib import Path

# ============================================================================
# 상수
# ============================================================================

PROJECT_DIR = Path(r"D:\Covenant\Docker_app\JSX React Vite")
SRC_DIR = PROJECT_DIR / "src"
SERVICES_DIR = PROJECT_DIR / "services"
COMPONENTS_FILE = PROJECT_DIR / "components.json"
MCP_PID_DIR = Path(__file__).parent / ".jsx_dashboard_pids"

FASTAPI_PORT = 8000
VITE_PORT = 5173

# 외부 API 서버 포트 매핑
KNOWN_PORTS = {
    8000: "FastAPI (메인)",
    5173: "Vite Dev",
    8052: "TDF 포커스 API",
    9010: "DB생명 API",
    9011: "TDF 라이브 API",
    9012: "글로벌자산/수탁고 API",
    9013: "FRED 매크로 API",
}

# auto_register.py import (핵심 로직 재사용)
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

_auto_register = None

def _get_auto_register():
    """auto_register 모듈을 lazy import"""
    global _auto_register
    if _auto_register is None:
        try:
            import auto_register as ar
            _auto_register = ar
        except ImportError:
            _auto_register = False
    return _auto_register if _auto_register else None


# ============================================================================
# 유틸리티
# ============================================================================

def _is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.settimeout(1)
            s.connect(("127.0.0.1", port))
            return True
        except (ConnectionRefusedError, OSError, socket.timeout):
            return False


def _load_components() -> list:
    if COMPONENTS_FILE.exists():
        with open(COMPONENTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def _ensure_pid_dir():
    MCP_PID_DIR.mkdir(exist_ok=True)


def _save_pid(name: str, pid: int):
    _ensure_pid_dir()
    with open(MCP_PID_DIR / f"{name}.pid", "w") as f:
        json.dump({"pid": pid, "timestamp": time.time()}, f)


def _load_pid(name: str) -> int:
    try:
        pidfile = MCP_PID_DIR / f"{name}.pid"
        if pidfile.exists():
            with open(pidfile, "r") as f:
                return json.load(f).get("pid", 0)
    except Exception:
        pass
    return 0


def _clear_pid(name: str):
    try:
        pidfile = MCP_PID_DIR / f"{name}.pid"
        if pidfile.exists():
            pidfile.unlink()
    except Exception:
        pass


def _is_mcp_started(name: str) -> bool:
    """MCP가 start한 프로세스인지 확인"""
    pid = _load_pid(name)
    if not pid:
        return False
    try:
        import psutil
        proc = psutil.Process(pid)
        return proc.is_running()
    except Exception:
        _clear_pid(name)
        return False


def _to_kebab(name: str) -> str:
    """PascalCase/snake_case → kebab-case"""
    s = re.sub(r'([A-Z])', r'-\1', name).lower().strip('-')
    return s.replace('_', '-').replace('--', '-')


def _to_pascal(kebab: str) -> str:
    """kebab-case → PascalCase"""
    return ''.join(w.capitalize() for w in kebab.split('-'))


# ============================================================================
# ACTION: status
# ============================================================================

def _action_status(**kwargs) -> str:
    lines = ["━━━ JSX React Vite 대시보드 상태 ━━━\n"]

    # 서버 상태
    for port, desc in [(FASTAPI_PORT, "FastAPI"), (VITE_PORT, "Vite Dev")]:
        running = _is_port_in_use(port)
        mcp_started = _is_mcp_started(desc.lower().replace(" ", "_"))
        icon = "🟢" if running else "🔴"
        source = " (MCP 기동)" if mcp_started else " (외부 기동)" if running else ""
        lines.append(f"{icon} {desc} (:{port}){source}")
        if running:
            lines.append(f"   📍 http://127.0.0.1:{port}")

    # 컴포넌트 통계
    comps = _load_components()
    lines.append(f"\n📦 등록 컴포넌트: {len(comps)}개")
    if comps:
        cats = {}
        for c in comps:
            cat = c.get("category", "기타")
            cats[cat] = cats.get(cat, 0) + 1
        for cat, cnt in sorted(cats.items(), key=lambda x: -x[1]):
            lines.append(f"   {cat}: {cnt}개")

    api_count = sum(1 for c in comps if c.get("hasAPI"))
    lines.append(f"   API 연동: {api_count}개")

    # 외부 API 서버 상태
    external_ports = {p: d for p, d in KNOWN_PORTS.items() if p not in (FASTAPI_PORT, VITE_PORT)}
    active_external = []
    for port, desc in external_ports.items():
        if _is_port_in_use(port):
            active_external.append(f"   🟢 {desc} (:{port})")

    if active_external:
        lines.append(f"\n🔌 외부 API 서버:")
        lines.extend(active_external)

    return "\n".join(lines)


# ============================================================================
# ACTION: start
# ============================================================================

def _action_start(target="both", open_browser=True, **kwargs) -> str:
    lines = []

    # FastAPI
    if target in ("both", "fastapi"):
        if _is_port_in_use(FASTAPI_PORT):
            lines.append(f"✅ FastAPI 이미 실행 중 (:{FASTAPI_PORT}) — 기동 생략")
        else:
            try:
                proc = subprocess.Popen(
                    [sys.executable, "jsx_dashboard.py"],
                    cwd=str(PROJECT_DIR),
                    stdout=open(str(PROJECT_DIR / "_mcp_fastapi_log.txt"), "w", encoding="utf-8"),
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                _save_pid("fastapi", proc.pid)

                # 포트 대기 (최대 25초)
                for _ in range(50):
                    time.sleep(0.5)
                    if _is_port_in_use(FASTAPI_PORT):
                        break

                if _is_port_in_use(FASTAPI_PORT):
                    lines.append(f"🚀 FastAPI 시작 완료 (:{FASTAPI_PORT}, PID:{proc.pid})")
                else:
                    lines.append(f"⚠️ FastAPI 시작됨 (PID:{proc.pid}) — 포트 응답 대기 중, 잠시 후 확인 필요")
            except Exception as e:
                lines.append(f"❌ FastAPI 시작 실패: {e}")

    # Vite
    if target in ("both", "vite"):
        if _is_port_in_use(VITE_PORT):
            lines.append(f"✅ Vite 이미 실행 중 (:{VITE_PORT}) — 기동 생략")
        else:
            try:
                proc = subprocess.Popen(
                    ["npm", "run", "dev", "--", "--port", str(VITE_PORT), "--host", "0.0.0.0"],
                    cwd=str(PROJECT_DIR),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    shell=True,
                )
                _save_pid("vite", proc.pid)

                for _ in range(30):
                    time.sleep(0.5)
                    if _is_port_in_use(VITE_PORT):
                        break

                if _is_port_in_use(VITE_PORT):
                    lines.append(f"🚀 Vite Dev 시작 완료 (:{VITE_PORT}, PID:{proc.pid})")
                else:
                    lines.append(f"⚠️ Vite 시작됨 (PID:{proc.pid}) — 포트 응답 대기 중")
            except Exception as e:
                lines.append(f"❌ Vite 시작 실패: {e}")

    # 브라우저 열기
    if open_browser and _is_port_in_use(FASTAPI_PORT):
        url = f"http://127.0.0.1:{FASTAPI_PORT}"
        webbrowser.open(url)
        lines.append(f"\n🌐 대시보드: {url}")

    return "\n".join(lines) if lines else "ℹ️ 서버가 모두 이미 실행 중입니다."


# ============================================================================
# ACTION: stop (MCP가 기동한 프로세스만)
# ============================================================================

def _action_stop(target="both", **kwargs) -> str:
    lines = []

    try:
        import psutil
    except ImportError:
        return "❌ psutil 패키지 필요: pip install psutil"

    for name, port in [("fastapi", FASTAPI_PORT), ("vite", VITE_PORT)]:
        if target not in ("both", name):
            continue

        pid = _load_pid(name)
        if not pid:
            if _is_port_in_use(port):
                lines.append(f"ℹ️ {name} (:{port}) 실행 중이나 MCP 기동이 아님 — 종료하지 않음")
            else:
                lines.append(f"ℹ️ {name} (:{port}) 실행 중 아님")
            continue

        try:
            proc = psutil.Process(pid)
            # 자식 프로세스 포함 종료
            children = proc.children(recursive=True)
            for child in children:
                try:
                    child.terminate()
                except Exception:
                    pass
            proc.terminate()
            proc.wait(timeout=5)
            _clear_pid(name)
            lines.append(f"✅ {name} 종료 완료 (PID:{pid})")
        except psutil.NoSuchProcess:
            _clear_pid(name)
            lines.append(f"ℹ️ {name} 프로세스 이미 종료됨 (PID:{pid})")
        except psutil.TimeoutExpired:
            try:
                proc.kill()
                _clear_pid(name)
                lines.append(f"⚠️ {name} 강제 종료 (PID:{pid})")
            except Exception as e:
                lines.append(f"❌ {name} 종료 실패: {e}")
        except Exception as e:
            _clear_pid(name)
            lines.append(f"❌ {name} 종료 실패: {e}")

    return "\n".join(lines)


# ============================================================================
# ACTION: list
# ============================================================================

def _action_list(category=None, has_api=None, **kwargs) -> str:
    comps = _load_components()
    if not comps:
        return "📭 등록된 컴포넌트가 없습니다."

    # 필터링
    if category:
        comps = [c for c in comps if c.get("category", "").lower() == category.lower()]
    if has_api is not None:
        comps = [c for c in comps if c.get("hasAPI", False) == has_api]

    if not comps:
        return f"📭 조건에 맞는 컴포넌트가 없습니다."

    # 카테고리별 그룹핑
    groups = {}
    for c in comps:
        cat = c.get("category", "기타")
        groups.setdefault(cat, []).append(c)

    lines = [f"📦 컴포넌트 목록 ({len(comps)}개)\n"]
    for cat, items in sorted(groups.items()):
        lines.append(f"━━━ {cat} ({len(items)}개) ━━━")
        for c in items:
            icon = c.get("icon", "📄")
            api_badge = " 🔗API" if c.get("hasAPI") else ""
            port_info = f" :{c['apiPort']}" if c.get("apiPort") and c.get("hasAPI") else ""
            lines.append(f"  {icon} {c.get('title', c['id'])}{api_badge}{port_info}")
            lines.append(f"     id: {c['id']}  |  file: {c.get('file', '?')}")
        lines.append("")

    return "\n".join(lines)


# ============================================================================
# ACTION: search
# ============================================================================

def _action_search(query=None, **kwargs) -> str:
    if not query:
        return "❌ query 파라미터가 필요합니다."

    comps = _load_components()
    q = query.lower()
    results = []
    for c in comps:
        searchable = f"{c.get('id','')} {c.get('title','')} {c.get('description','')} {c.get('file','')} {c.get('category','')}".lower()
        if q in searchable:
            results.append(c)

    if not results:
        return f"🔍 '{query}'에 대한 검색 결과가 없습니다."

    lines = [f"🔍 '{query}' 검색 결과 ({len(results)}개)\n"]
    for c in results:
        icon = c.get("icon", "📄")
        lines.append(f"  {icon} {c.get('title', c['id'])}")
        lines.append(f"     id: {c['id']}  |  category: {c.get('category','?')}  |  file: {c.get('file','?')}")
        if c.get("description"):
            lines.append(f"     {c['description']}")
        lines.append("")

    return "\n".join(lines)


# ============================================================================
# ACTION: detail
# ============================================================================

def _action_detail(component_id=None, **kwargs) -> str:
    if not component_id:
        return "❌ component_id 파라미터가 필요합니다."

    comps = _load_components()
    comp = next((c for c in comps if c["id"] == component_id), None)
    if not comp:
        # 부분 매칭 시도
        matches = [c for c in comps if component_id.lower() in c["id"].lower()]
        if matches:
            suggestions = ", ".join(c["id"] for c in matches[:5])
            return f"❌ '{component_id}' 없음. 유사 항목: {suggestions}"
        return f"❌ '{component_id}' 컴포넌트를 찾을 수 없습니다."

    lines = [f"━━━ {comp.get('icon','')} {comp.get('title', comp['id'])} ━━━\n"]
    lines.append(f"  ID:          {comp['id']}")
    lines.append(f"  컴포넌트명:   {comp.get('name', '?')}")
    lines.append(f"  파일:        src/{comp.get('file', '?')}")
    lines.append(f"  카테고리:     {comp.get('category', '?')}")
    lines.append(f"  색상:        {comp.get('color', '?')}")
    if comp.get("description"):
        lines.append(f"  설명:        {comp['description']}")

    # API 정보
    if comp.get("hasAPI"):
        port = comp.get("apiPort", 8000)
        lines.append(f"\n  🔗 API 연동: 포트 {port}")
        running = _is_port_in_use(port)
        lines.append(f"     서버 상태: {'🟢 실행 중' if running else '🔴 중지'}")
        if comp.get("apiEndpoints"):
            lines.append(f"     엔드포인트:")
            for ep in comp["apiEndpoints"]:
                lines.append(f"       • {ep}")
    else:
        lines.append(f"\n  📊 정적 데이터 (API 없음)")

    # 서비스 파일 확인
    service_name = comp.get("_service", "")
    if not service_name:
        # ID 기반 서비스 파일 추정
        base = comp["id"].replace("-", "_")
        candidates = [
            SERVICES_DIR / f"{base}_service.py",
            SERVICES_DIR / f"{base.replace('_dashboard','')}_service.py",
        ]
        for cand in candidates:
            if cand.exists():
                service_name = cand.stem
                break

    if service_name:
        svc_path = SERVICES_DIR / f"{service_name}.py"
        if svc_path.exists():
            size_kb = svc_path.stat().st_size / 1024
            lines.append(f"\n  🐍 서비스: services/{service_name}.py ({size_kb:.1f}KB)")

    # JSX 파일 크기
    jsx_path = SRC_DIR / comp.get("file", "")
    if jsx_path.exists():
        size_kb = jsx_path.stat().st_size / 1024
        lines.append(f"  📄 JSX: {size_kb:.1f}KB")

    # 접속 URL
    if _is_port_in_use(FASTAPI_PORT):
        lines.append(f"\n  🌐 http://127.0.0.1:{FASTAPI_PORT}/component/{comp['id']}")

    return "\n".join(lines)


# ============================================================================
# ACTION: categories
# ============================================================================

def _action_categories(**kwargs) -> str:
    comps = _load_components()
    if not comps:
        return "📭 등록된 컴포넌트가 없습니다."

    cats = {}
    for c in comps:
        cat = c.get("category", "기타")
        if cat not in cats:
            cats[cat] = {"total": 0, "api": 0, "icons": set()}
        cats[cat]["total"] += 1
        if c.get("hasAPI"):
            cats[cat]["api"] += 1
        cats[cat]["icons"].add(c.get("icon", "📄"))

    lines = [f"📊 카테고리별 통계 (총 {len(comps)}개 컴포넌트)\n"]
    for cat, info in sorted(cats.items(), key=lambda x: -x[1]["total"]):
        icons = "".join(sorted(info["icons"])[:3])
        api_info = f" (API:{info['api']})" if info["api"] else ""
        lines.append(f"  {icons} {cat}: {info['total']}개{api_info}")

    return "\n".join(lines)


# ============================================================================
# ACTION: unregistered
# ============================================================================

def _action_unregistered(**kwargs) -> str:
    comps = _load_components()
    registered_files = {c.get("file", "") for c in comps}

    if not SRC_DIR.exists():
        return "❌ src/ 디렉토리를 찾을 수 없습니다."

    all_jsx = {f.name for f in SRC_DIR.glob("*.jsx")
               if f.name not in ("main.jsx", "ComponentLoader.jsx")}
    unregistered = sorted(all_jsx - registered_files)

    if not unregistered:
        return "✅ 모든 JSX 파일이 등록되어 있습니다."

    lines = [f"📋 미등록 JSX 파일 ({len(unregistered)}개)\n"]
    lines.append("@meta 블록을 추가하면 자동 등록됩니다.\n")
    for name in unregistered:
        size_kb = (SRC_DIR / name).stat().st_size / 1024
        lines.append(f"  📄 {name} ({size_kb:.1f}KB)")

    return "\n".join(lines)


# ============================================================================
# ACTION: sync
# ============================================================================

def _action_sync(**kwargs) -> str:
    ar = _get_auto_register()
    if ar:
        added, updated = ar.sync_components_json()
        total = len(_load_components())
        return (
            f"🔄 components.json 동기화 완료\n"
            f"   추가: {added}개\n"
            f"   갱신: {updated}개\n"
            f"   전체: {total}개"
        )
    else:
        return "❌ auto_register.py를 import할 수 없습니다. 프로젝트 경로를 확인하세요."


# ============================================================================
# ACTION: open
# ============================================================================

def _action_open(component_id=None, open_browser=True, **kwargs) -> str:
    if not component_id:
        # 대시보드 홈 열기
        if _is_port_in_use(FASTAPI_PORT):
            url = f"http://127.0.0.1:{FASTAPI_PORT}"
            if open_browser:
                webbrowser.open(url)
            return f"🌐 대시보드 홈: {url}"
        return "❌ FastAPI 서버가 실행 중이 아닙니다. 서버를 먼저 시작하세요."

    # 특정 컴포넌트 열기
    comps = _load_components()
    comp = next((c for c in comps if c["id"] == component_id), None)
    if not comp:
        return f"❌ '{component_id}' 컴포넌트를 찾을 수 없습니다."

    if not _is_port_in_use(FASTAPI_PORT):
        return f"❌ FastAPI 서버가 실행 중이 아닙니다. 서버를 먼저 시작하세요."

    url = f"http://127.0.0.1:{FASTAPI_PORT}/component/{component_id}"
    if open_browser:
        webbrowser.open(url)
    return f"🌐 {comp.get('title', component_id)}: {url}"


# ============================================================================
# ACTION: api_call
# ============================================================================

def _action_api_call(endpoint=None, method="GET", params=None, port=8000, max_rows=50, **kwargs) -> str:
    if not endpoint:
        return "❌ endpoint 파라미터가 필요합니다. (예: /api/v1/tdf-focus/funds)"

    if not _is_port_in_use(port):
        return f"❌ 포트 {port} 서버가 실행 중이 아닙니다. 서버를 먼저 시작하세요."

    url = f"http://127.0.0.1:{port}{endpoint}"

    # 쿼리 파라미터 추가
    if params:
        try:
            param_dict = json.loads(params)
            query_str = "&".join(f"{k}={v}" for k, v in param_dict.items())
            url += f"?{query_str}"
        except json.JSONDecodeError:
            return f"❌ params JSON 파싱 실패: {params}"

    try:
        req = urllib.request.Request(url, method=method)
        req.add_header("Accept", "application/json")

        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            data = json.loads(raw)

        # 결과 포매팅
        lines = [f"✅ {method} {endpoint} → {resp.status}\n"]

        if isinstance(data, list):
            total = len(data)
            if total > max_rows:
                data = data[:max_rows]
                lines.append(f"📊 전체 {total}건 중 {max_rows}건 표시\n")
            else:
                lines.append(f"📊 {total}건\n")
            lines.append(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        elif isinstance(data, dict):
            # dict 내부에 리스트가 있으면 제한
            for k, v in data.items():
                if isinstance(v, list) and len(v) > max_rows:
                    data[k] = v[:max_rows]
                    data[f"_{k}_total"] = len(v)
                    data[f"_{k}_truncated"] = True
            lines.append(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        else:
            lines.append(str(data))

        return "\n".join(lines)

    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        return f"❌ HTTP {e.code}: {e.reason}\n{body}"
    except urllib.error.URLError as e:
        return f"❌ 연결 실패: {e.reason}"
    except Exception as e:
        return f"❌ API 호출 실패: {e}"


# ============================================================================
# ACTION: endpoints
# ============================================================================

def _action_endpoints(**kwargs) -> str:
    comps = _load_components()
    api_comps = [c for c in comps if c.get("hasAPI")]

    if not api_comps:
        return "📭 API 연동 컴포넌트가 없습니다."

    lines = [f"🔌 API 엔드포인트 목록 ({len(api_comps)}개 컴포넌트)\n"]

    # 포트별 그룹핑
    port_groups = {}
    for c in api_comps:
        port = c.get("apiPort", 8000)
        port_groups.setdefault(port, []).append(c)

    for port in sorted(port_groups.keys()):
        running = _is_port_in_use(port)
        status = "🟢" if running else "🔴"
        desc = KNOWN_PORTS.get(port, "")
        lines.append(f"{status} 포트 {port} {desc}")

        for c in port_groups[port]:
            lines.append(f"  {c.get('icon','')} {c.get('title', c['id'])}")
            if c.get("apiEndpoints"):
                for ep in c["apiEndpoints"]:
                    lines.append(f"     • {ep}")
            else:
                lines.append(f"     • (엔드포인트 미지정)")
        lines.append("")

    return "\n".join(lines)


# ============================================================================
# ACTION: scaffold
# ============================================================================

def _action_scaffold(
    component_id=None, title=None, component_name=None,
    description="", scaffold_category="사용자정의",
    icon="📊", color="#4E79A7",
    api_prefix=None, scaffold_endpoints="/data",
    scaffold_mode="full", **kwargs
) -> str:
    if not component_id:
        return "❌ component_id 파라미터가 필요합니다. (kebab-case, 예: my-new-dashboard)"
    if not title:
        return "❌ title 파라미터가 필요합니다."

    # 이름 자동 생성
    if not component_name:
        component_name = _to_pascal(component_id)

    # API prefix 자동 생성
    if not api_prefix:
        api_prefix = f"/api/v1/{component_id}"

    # 엔드포인트 파싱
    eps = [ep.strip() for ep in scaffold_endpoints.split(",") if ep.strip()]
    full_eps = [f"{api_prefix}{ep}" for ep in eps]

    lines = []

    # ── meta_only: @meta 블록만 출력 ──
    if scaffold_mode == "meta_only":
        ar = _get_auto_register()
        if ar:
            header = ar.generate_jsx_meta_header(
                comp_id=component_id, name=component_name, title=title,
                description=description, category=scaffold_category,
                icon=icon, color=color, api_prefix=api_prefix,
                endpoints=full_eps, service_name=component_id.replace("-", "_")
            )
            return f"📋 @meta 블록:\n\n{header}"
        else:
            return "❌ auto_register.py import 실패"

    # ── service_only: 서비스 파일만 생성 ──
    if scaffold_mode == "service_only":
        svc_name = component_id.replace("-", "_")
        ar = _get_auto_register()
        if ar:
            endpoint_defs = []
            for ep in eps:
                func_name = f"get_{ep.strip('/').replace('-','_').replace('/','_')}"
                endpoint_defs.append({
                    "method": "get", "path": ep,
                    "func": func_name, "desc": f"{title} {ep}"
                })
            filepath = ar.create_service_file(svc_name, api_prefix, endpoint_defs)
            return f"✅ 서비스 파일 생성: {filepath}"
        else:
            return "❌ auto_register.py import 실패"

    # ── jsx_only: JSX 파일만 생성 ──
    if scaffold_mode == "jsx_only":
        jsx_code = _generate_jsx_boilerplate(
            component_id, component_name, title, description,
            scaffold_category, icon, color, api_prefix, eps, full_eps
        )
        jsx_path = SRC_DIR / f"{component_name}.jsx"
        if jsx_path.exists():
            return f"⚠️ 파일 이미 존재: {jsx_path}\n기존 파일을 덮어쓰려면 수동으로 삭제 후 재시도하세요."
        jsx_path.write_text(jsx_code, encoding="utf-8")
        lines.append(f"✅ JSX 생성: src/{component_name}.jsx")

        # components.json 동기화
        ar = _get_auto_register()
        if ar:
            added, updated = ar.sync_components_json()
            lines.append(f"🔄 components.json 동기화: +{added} ~{updated}")
        return "\n".join(lines)

    # ── full: JSX + Service + 동기화 ──
    # 1) JSX 파일
    jsx_code = _generate_jsx_boilerplate(
        component_id, component_name, title, description,
        scaffold_category, icon, color, api_prefix, eps, full_eps
    )
    jsx_path = SRC_DIR / f"{component_name}.jsx"
    if jsx_path.exists():
        return f"⚠️ JSX 파일 이미 존재: {jsx_path}"
    jsx_path.write_text(jsx_code, encoding="utf-8")
    lines.append(f"✅ JSX 생성: src/{component_name}.jsx ({len(jsx_code)} bytes)")

    # 2) 서비스 파일
    svc_name = component_id.replace("-", "_")
    ar = _get_auto_register()
    if ar:
        endpoint_defs = []
        for ep in eps:
            func_name = f"get_{ep.strip('/').replace('-','_').replace('/','_')}"
            endpoint_defs.append({
                "method": "get", "path": ep,
                "func": func_name, "desc": f"{title} {ep}"
            })
        svc_path = ar.create_service_file(svc_name, api_prefix, endpoint_defs)
        lines.append(f"✅ 서비스 생성: {svc_path.name}")

        # 3) components.json 동기화
        added, updated = ar.sync_components_json()
        lines.append(f"🔄 components.json 동기화: +{added} ~{updated}")
    else:
        lines.append("⚠️ auto_register.py 없음 — 서비스 파일은 수동 생성 필요")

    lines.append(f"\n📁 생성된 파일:")
    lines.append(f"   src/{component_name}.jsx")
    lines.append(f"   services/{svc_name}_service.py")
    lines.append(f"\n💡 서버가 실행 중이면 HMR로 즉시 반영됩니다.")
    if _is_port_in_use(FASTAPI_PORT):
        lines.append(f"🌐 http://127.0.0.1:{FASTAPI_PORT}/component/{component_id}")

    return "\n".join(lines)


def _generate_jsx_boilerplate(
    comp_id, name, title, description,
    category, icon, color, api_prefix, eps, full_eps
) -> str:
    """JSX_STYLE_GUIDE 준수 보일러플레이트 생성"""

    endpoints_str = ", ".join(full_eps)
    service_name = comp_id.replace("-", "_")

    # API fetch 코드 생성
    fetch_calls = []
    state_lines = []
    for ep in eps:
        var_name = ep.strip("/").replace("-", "_").replace("/", "_") or "data"
        fetch_calls.append(
            f"      fetch(`${{API_BASE_URL}}/{api_prefix.strip('/')}{ep}`)\n"
            f"        .then(r => r.json())\n"
            f"        .then(d => set{_to_pascal(var_name)}(d))\n"
            f"        .catch(e => console.error('{ep} error:', e))"
        )
        state_lines.append(f"  const [{var_name}, set{_to_pascal(var_name)}] = useState(null);")

    fetch_block = ";\n\n".join(fetch_calls) + ";"
    states_block = "\n".join(state_lines)

    return f'''/**
 * @meta
 * @id            {comp_id}
 * @name          {name}
 * @title         {title}
 * @description   {description}
 * @category      {category}
 * @icon          {icon}
 * @color         {color}
 * @hasAPI        true
 * @apiPort       8000
 * @apiEndpoints  {endpoints_str}
 * @service       {service_name}
 */

import React, {{ useState, useEffect }} from 'react';
import {{
  LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer, PieChart, Pie, Cell
}} from 'recharts';

const API_BASE_URL = 'http://localhost:8000/api/v1';

const COLORS = {{
  blue: '#4E79A7',    orange: '#F28E2B',  red: '#E15759',
  teal: '#76B7B2',    green: '#59A14F',   yellow: '#EDC948',
  brown: '#9C755F',   pink: '#FF9DA7',    gray: '#BAB0AC',
}};
const COLOR_LIST = Object.values(COLORS);

const styles = {{
  container: {{
    fontFamily: "'Pretendard', 'Noto Sans KR', -apple-system, sans-serif",
    background: 'linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)',
    minHeight: '100vh',
    padding: '32px',
    color: '#e8e8e8',
  }},
  header: {{
    textAlign: 'center',
    marginBottom: '40px',
    background: 'rgba(255,255,255,0.05)',
    borderRadius: '16px',
    padding: '32px',
    backdropFilter: 'blur(10px)',
    border: '1px solid rgba(255,255,255,0.1)',
  }},
  title: {{
    fontSize: '2.5rem',
    fontWeight: '800',
    background: 'linear-gradient(135deg, {color}, #76B7B2)',
    WebkitBackgroundClip: 'text',
    WebkitTextFillColor: 'transparent',
    marginBottom: '12px',
  }},
  subtitle: {{ color: '#aaa', fontSize: '1.1rem', margin: 0 }},
  card: {{
    background: 'rgba(255,255,255,0.05)',
    borderRadius: '16px',
    padding: '24px',
    border: '1px solid rgba(255,255,255,0.1)',
    marginBottom: '24px',
  }},
  cardTitle: {{
    fontSize: '1.2rem',
    fontWeight: '700',
    color: '#e8e8e8',
    marginBottom: '16px',
  }},
  grid: {{
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(500px, 1fr))',
    gap: '24px',
  }},
  tooltip: {{
    background: 'rgba(26, 26, 46, 0.95)',
    border: '1px solid rgba(255,255,255,0.2)',
    borderRadius: '8px',
    color: '#e8e8e8',
  }},
  footer: {{
    textAlign: 'center',
    padding: '24px 0',
    marginTop: '24px',
    borderTop: '1px solid rgba(255,255,255,0.1)',
    color: '#888',
    fontSize: '0.85rem',
  }},
  loading: {{
    display: 'flex',
    justifyContent: 'center',
    alignItems: 'center',
    minHeight: '100vh',
    fontSize: '1.2rem',
    color: '#aaa',
  }},
}};

export default function {name}() {{
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
{states_block}

  useEffect(() => {{
    Promise.allSettled([
{fetch_block}
    ]).finally(() => setLoading(false));
  }}, []);

  if (loading) {{
    return (
      <div style={{styles.loading}}>
        <span>⏳ 데이터 로딩 중...</span>
      </div>
    );
  }}

  return (
    <div style={{styles.container}}>
      <div style={{styles.header}}>
        <h1 style={{styles.title}}>{title}</h1>
        <p style={{styles.subtitle}}>{description}</p>
      </div>

      <div style={{styles.grid}}>
        <div style={{styles.card}}>
          <h3 style={{styles.cardTitle}}>📊 데이터</h3>
          {{/* TODO: 차트/테이블 구현 */}}
          <p style={{{{ color: '#aaa' }}}}>컴포넌트 내용을 구현하세요.</p>
        </div>
      </div>

      <div style={{styles.footer}}>
        {title} &bull; 작성자: Covenant Seo &bull; {{new Date().toLocaleDateString()}}
      </div>
    </div>
  );
}}
'''


# ============================================================================
# ACTION: build
# ============================================================================

def _action_build(**kwargs) -> str:
    if not PROJECT_DIR.exists():
        return f"❌ 프로젝트 디렉토리를 찾을 수 없습니다: {PROJECT_DIR}"

    lines = ["🔨 Vite 프로덕션 빌드 시작...\n"]

    try:
        result = subprocess.run(
            ["npm", "run", "build"],
            cwd=str(PROJECT_DIR),
            capture_output=True,
            text=True,
            timeout=120,
            shell=True,
        )

        if result.returncode == 0:
            dist_dir = PROJECT_DIR / "dist"
            if dist_dir.exists():
                # dist/ 크기 계산
                total_size = sum(f.stat().st_size for f in dist_dir.rglob("*") if f.is_file())
                file_count = sum(1 for _ in dist_dir.rglob("*") if _.is_file())
                lines.append(f"✅ 빌드 성공!")
                lines.append(f"   📁 dist/: {file_count}개 파일, {total_size/1024:.1f}KB")
            else:
                lines.append(f"✅ 빌드 완료 (dist/ 디렉토리 미확인)")
        else:
            lines.append(f"❌ 빌드 실패 (exit code: {result.returncode})")
            if result.stderr:
                lines.append(f"\n에러:\n{result.stderr[:1000]}")

    except subprocess.TimeoutExpired:
        lines.append("❌ 빌드 타임아웃 (120초 초과)")
    except Exception as e:
        lines.append(f"❌ 빌드 실행 실패: {e}")

    return "\n".join(lines)


# ============================================================================
# 메인 라우터
# ============================================================================

ACTION_MAP = {
    "status": _action_status,
    "start": _action_start,
    "stop": _action_stop,
    "list": _action_list,
    "search": _action_search,
    "detail": _action_detail,
    "categories": _action_categories,
    "unregistered": _action_unregistered,
    "sync": _action_sync,
    "open": _action_open,
    "api_call": _action_api_call,
    "endpoints": _action_endpoints,
    "scaffold": _action_scaffold,
    "build": _action_build,
}


def main(action: str, **kwargs) -> str:
    """JSX React Vite 통합 대시보드 관리

    Args:
        action: 실행 동작
            서버: status, start, stop
            컴포넌트: list, search, detail, categories, unregistered, sync, open
            API: api_call, endpoints
            개발: scaffold, build

    Returns:
        실행 결과 메시지
    """
    action = action.lower().strip()

    handler = ACTION_MAP.get(action)
    if handler:
        try:
            return handler(**kwargs)
        except Exception as e:
            return f"❌ {action} 실행 중 오류: {e}"
    else:
        valid = ", ".join(sorted(ACTION_MAP.keys()))
        return f"❌ 알 수 없는 action: '{action}'\n사용 가능: {valid}"
