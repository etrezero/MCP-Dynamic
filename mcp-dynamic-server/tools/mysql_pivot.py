"""
MySQL Pivot Tool - MCP 도구
쿼리 실행 → 피벗 테이블 변환 → 결과 반환 원스텝 처리
"""
import pymysql
import pandas as pd
import numpy as np
import json
import os
import hashlib
from datetime import datetime, timedelta

# ─── DB 설정 ─────────────────────────────────────────────
DB_CONFIG = {
    'host': '192.168.195.55',
    'user': 'solution',
    'password': 'Solution123!',
    'database': 'dt',
    'port': 3306,
    'cursorclass': pymysql.cursors.DictCursor,
    'connect_timeout': 10,
    'read_timeout': 60
}

# ─── Redis 캐시 ──────────────────────────────────────────
REDIS_PREFIX = 'mcp_pivot:'
try:
    import redis
    import pickle
    _redis = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=int(os.getenv('REDIS_DB', 0)),
        decode_responses=False,
        socket_connect_timeout=3, socket_timeout=5
    )
    _redis.ping()
    REDIS_OK = True
except Exception:
    _redis = None
    REDIS_OK = False


def _cache_key(*args):
    h = hashlib.md5(':'.join(str(a) for a in args).encode()).hexdigest()
    return f"{REDIS_PREFIX}{h}"

def _cache_get(key):
    if not REDIS_OK: return None
    try:
        data = _redis.get(key)
        return pickle.loads(data) if data else None
    except: return None

def _cache_set(key, data, ttl=3600):
    if not REDIS_OK: return
    try: _redis.setex(key, ttl, pickle.dumps(data))
    except: pass


def _fetch_data(table=None, columns=None, start_date=None, end_date=None,
                filter_column=None, include_and=None, include_or=None,
                exclude=None, sql=None, limit=5000):
    """데이터 조회"""
    if sql:
        query = sql
        if 'LIMIT' not in sql.upper():
            query = sql.rstrip(';') + f" LIMIT {limit}"
    else:
        if not table:
            return None, "❌ table 또는 sql 파라미터가 필요합니다."
        
        col_list = [c.strip() for c in columns.split(',')] if columns else ['*']
        
        if not end_date:
            end_date = (datetime.today() - timedelta(days=1)).strftime('%Y%m%d')
        if not start_date:
            start_date = (datetime.today() - timedelta(days=30)).strftime('%Y%m%d')
        
        start_date = start_date.replace('-', '')
        end_date = end_date.replace('-', '')
        date_col = col_list[0] if col_list[0] != '*' else 'STD_DT'
        
        query = f"SELECT {', '.join(col_list)} FROM {table}"
        query += f" WHERE {date_col} >= '{start_date}' AND {date_col} <= '{end_date}'"
        
        if include_and and filter_column:
            conds = [f"{filter_column} LIKE '%{k.strip()}%'" for k in include_and.split(',') if k.strip()]
            if conds: query += " AND (" + " AND ".join(conds) + ")"
        
        if include_or and filter_column:
            conds = [f"{filter_column} LIKE '%{k.strip()}%'" for k in include_or.split(',') if k.strip()]
            if conds: query += " AND (" + " OR ".join(conds) + ")"
        
        if exclude and filter_column:
            conds = [f"{filter_column} NOT LIKE '%{k.strip()}%'" for k in exclude.split(',') if k.strip()]
            if conds: query += " AND (" + " AND ".join(conds) + ")"
        
        query += f" LIMIT {limit}"
    
    # 캐시 확인
    ck = _cache_key('fetch', query)
    cached = _cache_get(ck)
    if cached is not None:
        return cached, None
    
    try:
        conn = pymysql.connect(**DB_CONFIG)
        with conn.cursor() as cursor:
            cursor.execute(query)
            result = cursor.fetchall()
        conn.close()
        
        df = pd.DataFrame(result)
        if not df.empty:
            _cache_set(ck, df)
        return df, None
    except Exception as e:
        return None, f"❌ 쿼리 오류: {str(e)}\nSQL: {query}"


def _create_pivot(df, pivot_index, pivot_columns, pivot_values, aggfunc='sum', fill_value=0):
    """피벗 테이블 생성"""
    idx = [c.strip() for c in pivot_index.split(',') if c.strip()]
    cols = [c.strip() for c in pivot_columns.split(',') if c.strip()]
    vals = [c.strip() for c in pivot_values.split(',') if c.strip()]
    
    # 검증
    all_needed = idx + cols + vals
    missing = [c for c in all_needed if c not in df.columns]
    if missing:
        return None, f"❌ 데이터에 없는 컬럼: {', '.join(missing)}\n사용 가능: {', '.join(df.columns.tolist())}"
    
    # 값 컬럼 숫자 변환
    for v in vals:
        df[v] = pd.to_numeric(df[v], errors='coerce')
    
    # 집계 함수 매핑
    agg_map = {
        'sum': 'sum', 'mean': 'mean', 'count': 'count',
        'min': 'min', 'max': 'max', 'std': 'std'
    }
    agg = agg_map.get(aggfunc, 'sum')
    
    try:
        pivot = pd.pivot_table(
            df,
            index=idx,
            columns=cols,
            values=vals,
            aggfunc=agg,
            fill_value=fill_value
        )
        
        # MultiIndex 컬럼을 단순 문자열로 변환
        if isinstance(pivot.columns, pd.MultiIndex):
            pivot.columns = ['_'.join(str(c) for c in col).strip('_') for col in pivot.columns]
        else:
            pivot.columns = [str(c) for c in pivot.columns]
        
        pivot = pivot.reset_index()
        return pivot, None
    except Exception as e:
        return None, f"❌ 피벗 생성 오류: {str(e)}"


def _format_pivot(df, info=""):
    """피벗 결과 포맷"""
    if df is None or df.empty:
        return f"ℹ️  피벗 결과가 없습니다. {info}"
    
    lines = [f"✅ **피벗 테이블 {info}**", ""]
    lines.append(f"📊 shape: {df.shape[0]}행 × {df.shape[1]}열")
    lines.append(f"📝 컬럼: {', '.join(df.columns.tolist())}")
    lines.append("")
    
    # 데이터 출력 (최대 50행)
    preview = df.head(50)
    
    # 숫자 포맷
    for col in preview.select_dtypes(include=['number']).columns:
        if preview[col].abs().max() >= 1:
            preview[col] = preview[col].apply(lambda x: f"{x:,.0f}" if pd.notna(x) else "")
        else:
            preview[col] = preview[col].apply(lambda x: f"{x:.4f}" if pd.notna(x) else "")
    
    lines.append(preview.to_string(index=False, max_colwidth=25))
    
    if len(df) > 50:
        lines.append(f"\n... 외 {len(df) - 50}행 생략")
    
    return '\n'.join(lines)


def main(table: str = None, columns: str = None, start_date: str = None,
         end_date: str = None, filter_column: str = None,
         include_and: str = None, include_or: str = None, exclude: str = None,
         pivot_index: str = "", pivot_columns: str = "", pivot_values: str = "",
         aggfunc: str = "sum", fill_value: float = 0,
         sql: str = None, limit: int = 5000) -> str:
    """MySQL 피벗 테이블 도구
    
    Args:
        table: 테이블명
        columns: SELECT 컬럼 (쉼표 구분)
        start_date/end_date: 날짜 범위
        filter_column: 필터 컬럼
        include_and/include_or/exclude: 필터 값
        pivot_index: 피벗 행 컬럼 (쉼표 구분)
        pivot_columns: 피벗 열 컬럼 (쉼표 구분)
        pivot_values: 피벗 값 컬럼 (쉼표 구분)
        aggfunc: 집계 함수
        fill_value: 결측값 대체
        sql: 직접 SQL
        limit: 최대 행 수
    
    Returns:
        피벗 테이블 결과
    """
    if not pivot_index or not pivot_columns or not pivot_values:
        return (
            "❌ 필수 파라미터가 누락되었습니다.\n\n"
            "필수: pivot_index, pivot_columns, pivot_values\n"
            "예시:\n"
            "  pivot_index: 'STD_DT'\n"
            "  pivot_columns: 'ITEM_NM'\n"
            "  pivot_values: 'NAST_TAMT_AGNST_WGH'\n"
            "  aggfunc: 'sum'"
        )
    
    # 1. 데이터 조회
    df, err = _fetch_data(table, columns, start_date, end_date,
                          filter_column, include_and, include_or, exclude,
                          sql, limit)
    if err:
        return err
    if df is None or df.empty:
        return "ℹ️  조회 결과가 없습니다. 필터 조건을 확인하세요."
    
    # 2. 피벗 생성
    pivot_df, err = _create_pivot(df, pivot_index, pivot_columns, pivot_values, aggfunc, fill_value)
    if err:
        return err
    
    # 3. 결과 포맷
    info = f"| {aggfunc.upper()} | {pivot_df.shape[0]}행 × {pivot_df.shape[1]}열"
    return _format_pivot(pivot_df, info)
