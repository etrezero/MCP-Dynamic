"""현재 운용 원장을 사용하는 펀드 리포트 차트 생성기."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import matplotlib.font_manager as fm  # noqa: F401 - 배포 환경 폰트 초기화
import matplotlib.pyplot as plt
import pandas as pd
import pymysql


plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

SOURCE_TABLE = "DWPM10510"
_FUND_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _db_config() -> Dict[str, Any]:
    return {
        "host": os.getenv("COVENANT_DB_HOST", "192.168.195.55"),
        "user": os.getenv("COVENANT_DB_USER", "solution"),
        "password": os.getenv("COVENANT_DB_PASSWORD", "Solution123!"),
        "database": os.getenv("COVENANT_DB_NAME", "dt"),
        "port": int(os.getenv("COVENANT_DB_PORT", "3306")),
        "charset": "utf8mb4",
        "connect_timeout": 5,
        "read_timeout": 15,
        "write_timeout": 10,
    }


def _normalise_inputs(fund_code: str, start_date: str, end_date: str) -> tuple[str, str, str]:
    code = str(fund_code or "").strip().upper()
    if not _FUND_CODE_RE.fullmatch(code):
        raise ValueError("펀드 코드는 영문·숫자·밑줄·하이픈만 사용할 수 있습니다.")
    try:
        start = datetime.strptime(str(start_date), "%Y-%m-%d")
        end = datetime.strptime(str(end_date), "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다.") from exc
    if start > end:
        raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
    return code, start.strftime("%Y%m%d"), end.strftime("%Y%m%d")


def execute_query(query: str, db_config: Dict[str, Any], params: Optional[Sequence[Any]] = None) -> pd.DataFrame:
    """읽기 전용 파라미터 쿼리 실행."""
    connection = pymysql.connect(**db_config)
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(query, params)
            return pd.DataFrame(cursor.fetchall())
    finally:
        connection.close()


def _load_nav(fund_code: str, start_date: str, end_date: str) -> pd.DataFrame:
    return execute_query(
        """
        SELECT STD_DT AS date, MOD_STPR AS nav, DD1_ERN_RT AS daily_return
        FROM DWPM10510
        WHERE FUND_CD = %s AND STD_DT BETWEEN %s AND %s
          AND MOD_STPR IS NOT NULL
        ORDER BY STD_DT
        """,
        _db_config(),
        (fund_code, start_date, end_date),
    )


def _load_portfolio(fund_code: str, start_date: str, end_date: str) -> pd.DataFrame:
    frame = execute_query(
        """
        SELECT STD_DT AS date,
          COALESCE(STK_EVL_AMT,0)+COALESCE(STK_ETF_EVL_AMT,0)+COALESCE(OVS_STK_EVL_AMT,0) AS stock,
          COALESCE(BND_EVL_AMT,0)+COALESCE(BND_ETF_EVL_AMT,0)+COALESCE(OVS_BND_EVL_AMT,0)+COALESCE(CODP_CP_EVL_AMT,0) AS bond,
          COALESCE(BNF_EVL_AMT,0)+COALESCE(OVS_BNF_EVL_AMT,0) AS beneficiary,
          COALESCE(CASH_EVL_AMT,0)+COALESCE(OVS_CASH_EVL_AMT,0) AS cash,
          COALESCE(DRVT_EVL_AMT,0)+COALESCE(OVS_DRVT_EVL_AMT,0)+COALESCE(ETC_EVL_AMT,0)+COALESCE(OVS_ETC_EVL_AMT,0) AS other
        FROM DWPM10510
        WHERE FUND_CD = %s AND STD_DT BETWEEN %s AND %s
        ORDER BY STD_DT DESC LIMIT 1
        """,
        _db_config(),
        (fund_code, start_date, end_date),
    )
    if frame.empty:
        return pd.DataFrame(columns=["date", "asset_class", "weight"])
    row = frame.iloc[0]
    values = {
        "주식": float(row.get("stock") or 0),
        "채권": float(row.get("bond") or 0),
        "수익증권": float(row.get("beneficiary") or 0),
        "현금": float(row.get("cash") or 0),
        "기타": float(row.get("other") or 0),
    }
    total = sum(max(value, 0) for value in values.values())
    if total <= 0:
        return pd.DataFrame(columns=["date", "asset_class", "weight"])
    return pd.DataFrame(
        [
            {"date": row["date"], "asset_class": label, "weight": value / total * 100}
            for label, value in values.items()
            if value > 0
        ]
    )


def create_portfolio_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    if df.empty:
        return ""
    fig, ax = plt.subplots(figsize=(10, 8))
    latest = df[df["date"] == df["date"].max()]
    ax.pie(latest["weight"], labels=latest["asset_class"], autopct="%1.1f%%", startangle=90)
    ax.set_title(f"{fund_code} 포트폴리오 구성", fontsize=16, pad=20)
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return output_path


def create_performance_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    if df.empty:
        return ""
    chart = df.copy()
    chart["date"] = pd.to_datetime(chart["date"], format="%Y%m%d", errors="coerce")
    chart = chart.dropna(subset=["date", "nav"]).sort_values("date")
    if chart.empty:
        return ""
    chart["cumulative_return"] = chart["nav"] / chart["nav"].iloc[0] - 1
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(chart["date"], chart["cumulative_return"] * 100, linewidth=2, label="누적수익률")
    ax.axhline(y=0, color="r", linestyle="--", alpha=0.3)
    ax.set(xlabel="날짜", ylabel="수익률 (%)", title=f"{fund_code} 누적수익률 추이")
    ax.legend()
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return output_path


def create_nav_trend_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    if df.empty:
        return ""
    chart = df.copy()
    chart["date"] = pd.to_datetime(chart["date"], format="%Y%m%d", errors="coerce")
    chart = chart.dropna(subset=["date", "nav"]).sort_values("date")
    if chart.empty:
        return ""
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(chart["date"], chart["nav"], linewidth=2, color="blue")
    ax.set(xlabel="날짜", ylabel="NAV (원)", title=f"{fund_code} NAV 추이")
    ax.grid(True, alpha=0.3)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda value, _position: f"{int(value):,}"))
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return output_path


def generate_charts(
    fund_code: str,
    start_date: str,
    end_date: str,
    chart_types: Optional[List[str]] = None,
    output_dir: str = "./output/charts",
) -> str:
    """펀드 차트를 생성하며 폐기된 BMW 테이블은 사용하지 않는다."""
    try:
        code, start, end = _normalise_inputs(fund_code, start_date, end_date)
        requested = chart_types or ["portfolio", "performance", "nav_trend"]
        unknown = sorted(set(requested) - {"portfolio", "performance", "contribution", "nav_trend"})
        if unknown:
            return f"❌ [INVALID_INPUT] 지원하지 않는 차트 유형: {', '.join(unknown)}"

        output_path = Path(output_dir).expanduser().resolve()
        output_path.mkdir(parents=True, exist_ok=True)
        nav = _load_nav(code, start, end) if any(x in requested for x in ("performance", "nav_trend")) else pd.DataFrame()
        portfolio = _load_portfolio(code, start, end) if "portfolio" in requested else pd.DataFrame()
        generated: List[str] = []
        warnings: List[str] = []

        chart_jobs = {
            "portfolio": (create_portfolio_chart, portfolio, "portfolio", "포트폴리오 구성"),
            "performance": (create_performance_chart, nav, "performance", "누적수익률"),
            "nav_trend": (create_nav_trend_chart, nav, "nav_trend", "NAV 추세"),
        }
        for chart_type in requested:
            if chart_type == "contribution":
                warnings.append("기여도 원천 데이터가 없어 contribution 차트는 건너뜀")
                continue
            function, frame, suffix, label = chart_jobs[chart_type]
            path = str(output_path / f"{code}_{suffix}.png")
            if function(frame, code, path):
                generated.append(f"✓ {label}: {path}")
            else:
                warnings.append(f"{label} 데이터 없음")

        if not generated:
            return f"❌ [DATA_NOT_FOUND] {code}의 요청 기간 차트 원천 데이터가 없습니다."
        lines = [
            "📊 차트 생성 결과",
            "",
            f"펀드코드: {code}",
            f"기간: {start_date} ~ {end_date}",
            f"데이터 소스: {SOURCE_TABLE} (자동복구)",
            "",
            *generated,
        ]
        if warnings:
            lines.extend(["", *[f"⚠️ {warning}" for warning in warnings]])
        lines.extend(["", f"✅ 총 {len(generated)}개 차트 생성 완료", f"💾 저장 위치: {output_path}"])
        return "\n".join(lines)
    except ValueError as exc:
        return f"❌ [INVALID_INPUT] {exc}"
    except pymysql.MySQLError as exc:
        return f"❌ [DB_ERROR] 차트 원천 데이터 조회 실패: {exc}"
    except Exception as exc:
        return f"❌ [CHART_ERROR] 차트 생성 실패: {exc}"


def health_check() -> Dict[str, str]:
    """자동감시용 경량 스키마 프로브."""
    try:
        frame = execute_query(
            """
            SELECT COUNT(*) AS column_count
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
              AND COLUMN_NAME IN ('STD_DT','FUND_CD','MOD_STPR','NAST_AMT')
            """,
            _db_config(),
            (SOURCE_TABLE,),
        )
        count = int(frame.iloc[0]["column_count"]) if not frame.empty else 0
        if count < 4:
            return {"status": "unhealthy", "source": SOURCE_TABLE, "error": "필수 컬럼 누락"}
        return {"status": "healthy", "source": SOURCE_TABLE, "repair": "BMW_PV/BMW_FUND_MASTER → DWPM10510"}
    except Exception as exc:
        return {"status": "unhealthy", "source": SOURCE_TABLE, "error": str(exc)}
