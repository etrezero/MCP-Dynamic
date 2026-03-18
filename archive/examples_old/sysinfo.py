import platform
import psutil
import json
from datetime import datetime


def get_system_info(info_type: str = "all") -> str:
    """시스템 정보를 반환합니다"""
    
    result = {}
    
    if info_type in ["all", "platform"]:
        result["플랫폼"] = {
            "시스템": platform.system(),
            "노드명": platform.node(),
            "릴리스": platform.release(),
            "버전": platform.version(),
            "머신": platform.machine(),
            "프로세서": platform.processor(),
            "Python 버전": platform.python_version()
        }
    
    if info_type in ["all", "cpu"]:
        result["CPU"] = {
            "물리 코어 수": psutil.cpu_count(logical=False),
            "논리 코어 수": psutil.cpu_count(logical=True),
            "CPU 사용률 (%)": psutil.cpu_percent(interval=1),
            "코어별 사용률 (%)": psutil.cpu_percent(interval=1, percpu=True)
        }
    
    if info_type in ["all", "memory"]:
        mem = psutil.virtual_memory()
        result["메모리"] = {
            "전체 (GB)": round(mem.total / (1024**3), 2),
            "사용 가능 (GB)": round(mem.available / (1024**3), 2),
            "사용 중 (GB)": round(mem.used / (1024**3), 2),
            "사용률 (%)": mem.percent
        }
        
        swap = psutil.swap_memory()
        result["스왑"] = {
            "전체 (GB)": round(swap.total / (1024**3), 2),
            "사용 중 (GB)": round(swap.used / (1024**3), 2),
            "사용률 (%)": swap.percent
        }
    
    if info_type in ["all", "disk"]:
        partitions = psutil.disk_partitions()
        result["디스크"] = []
        
        for partition in partitions:
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                result["디스크"].append({
                    "장치": partition.device,
                    "마운트포인트": partition.mountpoint,
                    "파일시스템": partition.fstype,
                    "전체 (GB)": round(usage.total / (1024**3), 2),
                    "사용 중 (GB)": round(usage.used / (1024**3), 2),
                    "사용 가능 (GB)": round(usage.free / (1024**3), 2),
                    "사용률 (%)": usage.percent
                })
            except PermissionError:
                continue
    
    result["조회 시간"] = datetime.now().isoformat()
    
    return json.dumps(result, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    # 테스트
    print(get_system_info("all"))
