"""펀드 성과 분석 도구.

운영 DB의 스키마 변경을 감지해 사용 가능한 NAV 소스를 자동 선택하고,
읽기 전용 쿼리만 실행한다. 오래된 BMW_* 테이블이 없어도 DWPM10510으로
자동 복구하며 선택 결과는 짧게 캐시한다.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Tuple

import pandas as pd
import pymysql


SCHEMA_CACHE_TTL = 300
NAV_SOURCES = (
    {"table": "BMW_FUND_MASTER", "date": "BASE_DT", "fund": "FUND_CD", "nav": "NAV"},
    {"table": "DWPM10510", "date": "STD_DT", "fund": "FUND_CD", "nav": "MOD_STPR"},
    {"table": "FDTFN201", "date": "GIJUN_YMD", "fund": "FUND_CD", "nav": "SUIK_JISU"},
)
DWPM_ASSET_COLUMNS = {
    "주식": ("STK_EVL_AMT", "STK_ETF_EVL_AMT", "OVS_STK_EVL_AMT"),
    "채권": ("BND_EVL_AMT", "BND_ETF_EVL_AMT", "OVS_BND_EVL_AMT", "CODP_CP_EVL_AMT"),
    "수익증권": ("BNF_EVL_AMT", "OVS_BNF_EVL_AMT"),
    "현금": ("CASH_EVL_AMT", "OVS_CASH_EVL_AMT"),
    "파생": ("DRVT_EVL_AMT", "OVS_DRVT_EVL_AMT"),
    "기타": ("ETC_EVL_AMT", "OVS_ETC_EVL_AMT"),
}

_schema_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
_schema_lock = threading.Lock()


def _db_config(db_host: str, db_name: str) -> Dict[str, Any]:
    return {
        "host": os.getenv("MCP_DB_HOST", db_host or "192.168.195.55"),
        "user": os.getenv("MCP_DB_USER", "solution"),
        "password": os.getenv("MCP_DB_PASSWORD", "Solution123!"),
        "database": os.getenv("MCP_DB_NAME", db_name or "dt"),
        "port": int(os.getenv("MCP_DB_PORT", "3306")),
        "charset": "utf8mb4",
        "connect_timeout": 5,
        "read_timeout": 15,
        "write_timeout": 10,
        "cursorclass": pymysql.cursors.DictCursor,
    }


def _connect(db_config: Dict[str, Any]):
    return pymysql.connect(**db_config)


def execute_query(query: str, db_config: Dict[str, Any], params: Iterable[Any] = ()) -> pd.DataFrame:
    """파라미터 바인딩된 SELECT를 실행한다."""
    conn = _connect(db_config)
    try:
        with conn.cursor() as cursor:
            cursor.execute(query, tuple(params))
            return pd.DataFrame(cursor.fetchall())
    finally:
        conn.close()


def _normalize_inputs(fund_code: str, start_date: str, end_date: str) -> Tuple[str, str, str]:
    code = str(fund_code or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{1,32}", code):
        raise ValueError("펀드 코드는 영문·숫자·밑줄·하이픈만 사용할 수 있습니다.")

    def parse_date(value: str) -> str:
        text = str(value or "").strip().replace("-", "")
        parsed = datetime.strptime(text, "%Y%m%d")
        return parsed.strftime("%Y%m%d")

    start = parse_date(start_date)
    end = parse_date(end_date)
    if start > end:
        raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
    return code, start, end


def _discover_schema(db_config: Dict[str, Any], force: bool = False) -> Dict[str, Any]:
    """후보 테이블/컬럼 존재 여부를 5분간 캐시한다."""
    key = (str(db_config["host"]), str(db_config["database"]))
    now = time.monotonic()
    with _schema_lock:
        cached = _schema_cache.get(key)
        if cached and not force and now - cached["checked_at"] < SCHEMA_CACHE_TTL:
            return cached

    tables = [source["table"] for source in NAV_SOURCES]
    placeholders = ",".join(["%s"] * len(tables))
    query = f"""
        SELECT TABLE_NAME, COLUMN_NAME
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN ({placeholders})
    """
    frame = execute_query(query, db_config, (db_config["database"], *tables))
    columns: Dict[str, set] = {}
    for row in frame.to_dict("records"):
        columns.setdefault(str(row["TABLE_NAME"]), set()).add(str(row["COLUMN_NAME"]))

    available: List[Dict[str, str]] = []
    for source in NAV_SOURCES:
        required = {source["date"], source["fund"], source["nav"]}
        if required.issubset(columns.get(source["table"], set())):
            available.append(source)
    snapshot = {
        "checked_at": now,
        "available": available,
        "columns": columns,
        "preferred": available[0]["table"] if available else None,
        "repair_applied": bool(available and available[0]["table"] != NAV_SOURCES[0]["table"]),
    }
    with _schema_lock:
        _schema_cache[key] = snapshot
    return snapshot


def _invalidate_schema(db_config: Dict[str, Any]) -> None:
    key = (str(db_config["host"]), str(db_config["database"]))
    with _schema_lock:
        _schema_cache.pop(key, None)


def _format_dates(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    raw = frame["raw_date"].astype(str).str.replace(r"\D", "", regex=True).str[:8]
    frame = frame.copy()
    frame["date"] = pd.to_datetime(raw, format="%Y%m%d", errors="coerce").dt.strftime("%Y-%m-%d")
    frame["nav"] = pd.to_numeric(frame["nav"], errors="coerce")
    return frame.dropna(subset=["date", "nav"]).loc[lambda data: data["nav"] != 0]


def _load_nav(
    db_config: Dict[str, Any], fund_code: str, start_date: str, end_date: str
) -> Tuple[pd.DataFrame, str, List[str]]:
    repairs: List[str] = []
    snapshot = _discover_schema(db_config)
    if not snapshot["available"]:
        raise RuntimeError("NAV_SOURCE_UNAVAILABLE: 사용 가능한 펀드 NAV 테이블이 없습니다.")

    for index, source in enumerate(snapshot["available"]):
        query = f"""
            SELECT `{source['date']}` AS raw_date,
                   `{source['fund']}` AS fund_code,
                   `{source['nav']}` AS nav
            FROM `{source['table']}`
            WHERE `{source['fund']}` = %s
              AND `{source['date']}` BETWEEN %s AND %s
            ORDER BY `{source['date']}`
            LIMIT 5000
        """
        try:
            frame = _format_dates(execute_query(query, db_config, (fund_code, start_date, end_date)))
        except pymysql.MySQLError as error:
            if error.args and error.args[0] in {1054, 1146}:
                _invalidate_schema(db_config)
                repairs.append(f"{source['table']} 스키마 불일치 감지")
                continue
            raise
        if not frame.empty:
            if source["table"] != "BMW_FUND_MASTER":
                repairs.insert(0, f"BMW_FUND_MASTER 미존재 → {source['table']} 자동 전환")
            if index:
                repairs.append(f"데이터가 있는 {source['table']} 소스 선택")
            return frame, source["table"], repairs
    return pd.DataFrame(), snapshot["preferred"] or "unknown", repairs


def _load_allocation(
    db_config: Dict[str, Any], fund_code: str, start_date: str, end_date: str
) -> Tuple[List[Tuple[str, float]], str | None]:
    """DWPM10510 최신 행의 평가금액으로 자산배분을 계산한다."""
    snapshot = _discover_schema(db_config)
    columns = snapshot["columns"].get("DWPM10510", set())
    required = {"STD_DT", "FUND_CD", *{column for group in DWPM_ASSET_COLUMNS.values() for column in group}}
    if not required.issubset(columns):
        return [], "자산배분 컬럼을 확인할 수 없어 NAV 분석만 제공"

    selected = sorted(required - {"STD_DT", "FUND_CD"})
    query = f"""
        SELECT {', '.join(f'`{column}`' for column in selected)}
        FROM `DWPM10510`
        WHERE `FUND_CD` = %s AND `STD_DT` BETWEEN %s AND %s
        ORDER BY `STD_DT` DESC
        LIMIT 1
    """
    try:
        frame = execute_query(query, db_config, (fund_code, start_date, end_date))
    except pymysql.MySQLError:
        return [], "자산배분 조회가 지연되어 NAV 분석만 제공"
    if frame.empty:
        return [], "해당 기간의 자산배분 데이터 없음"

    row = frame.iloc[0]
    amounts: List[Tuple[str, float]] = []
    for label, group in DWPM_ASSET_COLUMNS.items():
        amount = 0.0
        for column in group:
            value = pd.to_numeric(row.get(column), errors="coerce")
            if not pd.isna(value):
                amount += max(float(value), 0.0)
        if amount > 0:
            amounts.append((label, amount))
    total = sum(amount for _, amount in amounts)
    if total <= 0:
        return [], "자산 평가금액 합계가 0이라 배분 계산 생략"
    return [(label, amount / total * 100) for label, amount in amounts], None


def calculate_period_return(frame: pd.DataFrame, fund_code: str) -> Dict[str, float]:
    if frame.empty:
        raise ValueError("기간수익률 계산에 필요한 데이터가 없습니다.")
    start_nav = float(frame.iloc[0]["nav"])
    end_nav = float(frame.iloc[-1]["nav"])
    if start_nav == 0:
        raise ValueError("기초 NAV가 0이라 기간수익률을 계산할 수 없습니다.")
    return {
        "fund_code": fund_code,
        "start_nav": start_nav,
        "end_nav": end_nav,
        "period_return_pct": round((end_nav / start_nav - 1) * 100, 2),
    }


def health_check() -> Dict[str, Any]:
    """자동감시용 경량 스키마 점검. 데이터 행 전체를 조회하지 않는다."""
    config = _db_config(os.getenv("MCP_DB_HOST", "192.168.195.55"), os.getenv("MCP_DB_NAME", "dt"))
    try:
        snapshot = _discover_schema(config, force=True)
        if not snapshot["available"]:
            return {"status": "failed", "error": "NAV_SOURCE_UNAVAILABLE", "repair": None}
        preferred = snapshot["preferred"]
        return {
            "status": "healthy",
            "source": preferred,
            "repair": "BMW_FUND_MASTER → DWPM10510" if snapshot["repair_applied"] else None,
            "checked_at": datetime.now().isoformat(timespec="seconds"),
        }
    except Exception as error:
        return {"status": "failed", "error": f"{type(error).__name__}: {error}", "repair": None}


def analyze_performance(
    fund_code: str,
    start_date: str,
    end_date: str,
    db_host: str = "192.168.195.55",
    db_name: str = "dt",
) -> str:
    """펀드 기간수익률과 최신 자산배분을 조회한다."""
    try:
        code, start, end = _normalize_inputs(fund_code, start_date, end_date)
        config = _db_config(db_host, db_name)
        nav_frame, source, repairs = _load_nav(config, code, start, end)
        if nav_frame.empty:
            return f"❌ [DATA_NOT_FOUND] 펀드 코드 {code}의 해당 기간 데이터를 찾을 수 없습니다."

        period = calculate_period_return(nav_frame, code)
        allocation, allocation_warning = _load_allocation(config, code, start, end)
        start_label = nav_frame.iloc[0]["date"]
        end_label = nav_frame.iloc[-1]["date"]

        lines = [
            "📊 펀드 성과 분석 결과",
            "",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "📈 1. 기간수익률",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "",
            f"• 펀드코드: {code}",
            f"• 실제 분석기간: {start_label} ~ {end_label}",
            f"• 기초NAV: {period['start_nav']:,.2f}원",
            f"• 기말NAV: {period['end_nav']:,.2f}원",
            f"• 기간수익률: {period['period_return_pct']:+.2f}%",
            f"• 데이터 소스: {source}",
            "",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "📊 2. 자산배분 현황",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        ]
        if allocation:
            lines.extend(f"• {label}: {weight:.2f}%" for label, weight in allocation)
        else:
            lines.append(f"⚠️ {allocation_warning or '자산배분 데이터 없음'}")

        if repairs:
            lines.extend(["", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "🛡️ 자동복구 내역"])
            lines.extend(f"• {repair}" for repair in dict.fromkeys(repairs))

        lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "📅 데이터 포인트",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"• NAV 데이터: {len(nav_frame)}일",
            f"• 자산배분 항목: {len(allocation)}개",
            "",
            "✅ 분석 완료",
        ])
        return "\n".join(lines)
    except ValueError as error:
        return f"❌ [INVALID_INPUT] {error}"
    except pymysql.MySQLError as error:
        code = error.args[0] if error.args else "DB_ERROR"
        return f"❌ [DB_{code}] 데이터베이스 연결 또는 조회가 지연되고 있습니다. 잠시 후 다시 시도해 주세요."
    except Exception as error:
        return f"❌ [ANALYZER_ERROR] {type(error).__name__}: {error}"
