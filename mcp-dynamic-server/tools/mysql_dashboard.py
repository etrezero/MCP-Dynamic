"""
MySQL Analytics Dashboard Pro - MCP Tool Wrapper
DB 쿼리, 피봇 테이블, 시각화 대시보드 서버 관리
"""
import subprocess
import socket
import os
import signal
import json
import webbrowser
import time
import psutil

# 대시보드 스크립트 경로
DASHBOARD_SCRIPT = r"D:\Covenant\Docker_app\MySQL\DB_mySQL_Pivot_시각화.py"
DEFAULT_PORT = 9004
PID_FILE = os.path.join(os.path.dirname(__file__), ".mysql_dashboard.pid")


def _is_port_in_use(port: int) -> bool:
    """포트 사용 중 여부 확인"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.settimeout(1)
            s.connect(("127.0.0.1", port))
            return True
        except (ConnectionRefusedError, OSError, socket.timeout):
            return False


def _find_dashboard_process(port: int):
    """해당 포트에서 실행 중인 대시보드 프로세스 찾기"""
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmdline = proc.info.get('cmdline') or []
            cmdline_str = ' '.join(cmdline)
            if 'DB_mySQL_Pivot' in cmdline_str or 'mysql_dashboard' in cmdline_str.lower():
                # 포트 확인
                connections = proc.net_connections()
                for conn in connections:
                    if conn.laddr.port == port and conn.status == 'LISTEN':
                        return proc
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return None


def _save_pid(pid: int):
    """PID 파일 저장"""
    with open(PID_FILE, 'w') as f:
        json.dump({'pid': pid, 'timestamp': time.time()}, f)


def _load_pid() -> int:
    """PID 파일 로드"""
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, 'r') as f:
                data = json.load(f)
                return data.get('pid', 0)
    except Exception:
        pass
    return 0


def _clear_pid():
    """PID 파일 삭제"""
    try:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception:
        pass


def _start_dashboard(port: int, open_browser: bool) -> str:
    """대시보드 서버 시작"""
    # 이미 실행 중인지 확인
    if _is_port_in_use(port):
        url = f"http://127.0.0.1:{port}"
        return (
            f"✅ MySQL Dashboard가 이미 실행 중입니다.\n"
            f"📍 URL: {url}\n"
            f"ℹ️  중지하려면 action='stop'을 사용하세요."
        )

    # 스크립트 존재 확인
    if not os.path.exists(DASHBOARD_SCRIPT):
        return f"❌ 대시보드 스크립트를 찾을 수 없습니다: {DASHBOARD_SCRIPT}"

    # 백그라운드로 서버 시작
    try:
        process = subprocess.Popen(
            ["python", DASHBOARD_SCRIPT],
            cwd=os.path.dirname(DASHBOARD_SCRIPT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        )
        _save_pid(process.pid)

        # 서버 시작 대기 (최대 15초)
        url = f"http://127.0.0.1:{port}"
        for i in range(30):
            time.sleep(0.5)
            if _is_port_in_use(port):
                if open_browser:
                    webbrowser.open(url)
                return (
                    f"✅ MySQL Analytics Dashboard 시작 완료!\n"
                    f"📍 URL: {url}\n"
                    f"🔑 PID: {process.pid}\n"
                    f"📊 기능: DB 쿼리, 피봇 테이블, 차트 시각화, Excel 내보내기\n"
                    f"💾 Redis 캐시 지원\n"
                    f"🌐 브라우저 열기: {'예' if open_browser else '아니오'}"
                )

        return (
            f"⚠️ 서버가 시작되었으나 응답을 기다리는 중입니다.\n"
            f"📍 URL: {url}\n"
            f"🔑 PID: {process.pid}\n"
            f"ℹ️  잠시 후 브라우저에서 접속해보세요."
        )

    except Exception as e:
        return f"❌ 서버 시작 실패: {str(e)}"


def _stop_dashboard(port: int) -> str:
    """대시보드 서버 중지"""
    stopped = False

    # 1) PID 파일로 프로세스 종료 시도
    pid = _load_pid()
    if pid:
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            proc.wait(timeout=5)
            stopped = True
        except (psutil.NoSuchProcess, psutil.TimeoutExpired, psutil.AccessDenied):
            pass

    # 2) 포트 기반으로 프로세스 찾아 종료
    if not stopped:
        proc = _find_dashboard_process(port)
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=5)
                stopped = True
            except (psutil.NoSuchProcess, psutil.TimeoutExpired, psutil.AccessDenied):
                try:
                    proc.kill()
                    stopped = True
                except Exception:
                    pass

    _clear_pid()

    if stopped:
        return (
            f"✅ MySQL Dashboard 서버가 중지되었습니다.\n"
            f"📍 포트 {port} 해제 완료"
        )
    elif not _is_port_in_use(port):
        return f"ℹ️  포트 {port}에서 실행 중인 대시보드가 없습니다."
    else:
        return f"⚠️ 포트 {port}의 프로세스를 중지하지 못했습니다. 수동 종료가 필요합니다."


def _get_status(port: int) -> str:
    """대시보드 상태 확인"""
    is_running = _is_port_in_use(port)
    pid = _load_pid()

    if is_running:
        proc = _find_dashboard_process(port)
        proc_info = ""
        if proc:
            try:
                mem = proc.memory_info().rss / (1024 * 1024)
                cpu = proc.cpu_percent(interval=0.5)
                uptime = time.time() - proc.create_time()
                hours, remainder = divmod(int(uptime), 3600)
                minutes, seconds = divmod(remainder, 60)
                proc_info = (
                    f"  🔑 PID: {proc.pid}\n"
                    f"  💾 메모리: {mem:.1f} MB\n"
                    f"  ⚡ CPU: {cpu:.1f}%\n"
                    f"  ⏱️  가동시간: {hours}h {minutes}m {seconds}s\n"
                )
            except Exception:
                proc_info = f"  🔑 PID: {pid or 'unknown'}\n"

        return (
            f"🟢 MySQL Dashboard 실행 중\n"
            f"📍 URL: http://127.0.0.1:{port}\n"
            f"{proc_info}"
            f"📊 기능: 쿼리 빌더, 피봇 테이블, 차트, Excel 내보내기\n"
            f"💾 Redis 캐시: 포트 6379"
        )
    else:
        return (
            f"🔴 MySQL Dashboard 중지됨\n"
            f"📍 포트: {port}\n"
            f"ℹ️  시작하려면 action='start'를 사용하세요."
        )


def main(action: str, port: int = 9004, open_browser: bool = True) -> str:
    """MySQL Analytics Dashboard 관리

    Args:
        action: 실행 동작 (start/stop/status)
        port: 서버 포트 (기본값 9004)
        open_browser: 브라우저 자동 열기 여부

    Returns:
        실행 결과 메시지
    """
    action = action.lower().strip()

    if action == "start":
        return _start_dashboard(port, open_browser)
    elif action == "stop":
        return _stop_dashboard(port)
    elif action == "status":
        return _get_status(port)
    else:
        return (
            f"❌ 알 수 없는 action: '{action}'\n"
            f"사용 가능한 action: start, stop, status"
        )
