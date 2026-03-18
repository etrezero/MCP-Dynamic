"""
MySQL Query Tool - MCP 도구
DB 쿼리 실행, 테이블/컬럼 조회, 필터링 지원
"""
import pymysql
import pandas as pd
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

# ─── DB Table JSON 경로 ──────────────────────────────────
if os.path.exists('/app/0.DB_Table.json'):
    PATH_DB_JSON = '/app/0.DB_Table.json'
else:
    PATH_DB_JSON = r'C:\Covenant\Docker_app\MySQL\0.DB_Table.json'

# ─── Redis 설정 ──────────────────────────────────────────
REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_DB = int(os.getenv('REDIS_DB', 0))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', None)
REDIS_PREFIX = 'mcp_query:'
CACHE_TTL = 3600

# Redis 초기화
try:
    import redis
    import pickle
    _redis = redis.Redis(
        host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB,
        password=REDIS_PASSWORD, decode_responses=False,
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
    if not REDIS_OK:
        return None
    try:
        data = _redis.get(key)
        return pickle.loads(data) if data else None
    except Exception:
        return None

def _cache_set(key, data, ttl=CACHE_TTL):
    if not REDIS_OK:
        return
    try:
        _redis.setex(key, ttl, pickle.dumps(data))
    except Exception:
        pass


def _load_db_meta():
    """DB 테이블 메타데이터 로드"""
    try:
        with open(PATH_DB_JSON, 'r', encoding='utf-8') as f:
            data = json.load(f)
        df = pd.DataFrame(data)
        return df[['테이블한글명', '테이블영문명', '칼럼명(한글)', '칼럼명(영문)']]
    except Exception as e:
        return None


def _get_connection():
    """MySQL 연결 생성"""
    return pymysql.connect(**DB_CONFIG)


def _mode_tables():
    """테이블 목록 조회"""
    df = _load_db_meta()
    if df is None:
        return "❌ DB 메타데이터(0.DB_Table.json)를 로드할 수 없습니다."
    
    tables = df[['테이블한글명', '테이블영문명']].drop_duplicates()
    lines = ["📋 **사용 가능한 테이블 목록**", ""]
    lines.append(f"{'한글명':<25} {'영문명':<30}")
    lines.append("─" * 60)
    for _, row in tables.iterrows():
        lines.append(f"{row['테이블한글명']:<25} {row['테이블영문명']:<30}")
    lines.append(f"\n총 {len(tables)}개 테이블")
    return '\n'.join(lines)


def _mode_columns(table: str):
    """특정 테이블의 컬럼 조회"""
    df = _load_db_meta()
    if df is None:
        return "❌ DB 메타데이터를 로드할 수 없습니다."
    
    filtered = df[df['테이블영문명'] == table]
    if filtered.empty:
        # 한글명으로도 검색
        filtered = df[df['테이블한글명'].str.contains(table, na=False)]
    
    if filtered.empty:
        return f"❌ 테이블 '{table}'을 찾을 수 없습니다. mode='tables'로 목록을 확인하세요."
    
    table_kr = filtered.iloc[0]['테이블한글명']
    table_en = filtered.iloc[0]['테이블영문명']
    
    lines = [f"📊 **{table_kr}** ({table_en}) 컬럼 목록", ""]
    lines.append(f"{'한글명':<25} {'영문명':<30}")
    lines.append("─" * 60)
    for _, row in filtered.iterrows():
        lines.append(f"{row['칼럼명(한글)']:<25} {row['칼럼명(영문)']:<30}")
    lines.append(f"\n총 {len(filtered)}개 컬럼")
    return '\n'.join(lines)


def _mode_sql(sql: str, limit: int = 500, use_cache: bool = True):
    """직접 SQL 실행"""
    if not sql or not sql.strip():
        return "❌ SQL 쿼리를 입력해주세요."
    
    # 보안 체크: DROP, DELETE, UPDATE, INSERT 차단
    dangerous = ['DROP ', 'DELETE ', 'UPDATE ', 'INSERT ', 'ALTER ', 'TRUNCATE ']
    sql_upper = sql.upper().strip()
    for d in dangerous:
        if sql_upper.startswith(d):
            return f"❌ 안전 제한: {d.strip()} 명령은 실행할 수 없습니다. SELECT만 가능합니다."
    
    # LIMIT 자동 추가
    if 'LIMIT' not in sql_upper:
        sql = sql.rstrip(';') + f" LIMIT {limit}"
    
    # 캐시 확인
    if use_cache:
        ck = _cache_key('sql', sql)
        cached = _cache_get(ck)
        if cached is not None:
            return _format_result(cached, f"(캐시 결과, {len(cached)}행)")
    
    try:
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(sql)
            result = cursor.fetchall()
        conn.close()
        
        df = pd.DataFrame(result)
        
        if use_cache and not df.empty:
            _cache_set(_cache_key('sql', sql), df)
        
        return _format_result(df, f"SQL 실행 완료 ({len(df)}행)")
    except Exception as e:
        return f"❌ SQL 실행 오류: {str(e)}"


def _mode_builder(table, columns, start_date, end_date, date_column,
                  filter_column, include_and, include_or, exclude,
                  limit, use_cache):
    """쿼리 빌더 모드"""
    if not table:
        return "❌ table 파라미터가 필요합니다. mode='tables'로 목록을 확인하세요."
    
    # 컬럼 파싱
    if columns:
        col_list = [c.strip() for c in columns.split(',') if c.strip()]
    else:
        col_list = ['*']
    
    # 날짜 기본값
    if not end_date:
        end_date = (datetime.today() - timedelta(days=1)).strftime('%Y%m%d')
    if not start_date:
        start_date = (datetime.today() - timedelta(days=30)).strftime('%Y%m%d')
    
    # 날짜 형식 통일 (- 제거)
    start_date = start_date.replace('-', '')
    end_date = end_date.replace('-', '')
    
    # 날짜 컬럼 결정
    if not date_column:
        date_column = col_list[0] if col_list[0] != '*' else 'STD_DT'
    
    # SQL 생성
    col_str = ', '.join(col_list)
    sql = f"SELECT {col_str} FROM {table}"
    sql += f" WHERE {date_column} >= '{start_date}' AND {date_column} <= '{end_date}'"
    
    # Include AND 필터
    if include_and and filter_column:
        conds = [f"{filter_column} LIKE '%{kw.strip()}%'" 
                 for kw in include_and.split(',') if kw.strip()]
        if conds:
            sql += " AND (" + " AND ".join(conds) + ")"
    
    # Include OR 필터
    if include_or and filter_column:
        conds = [f"{filter_column} LIKE '%{kw.strip()}%'" 
                 for kw in include_or.split(',') if kw.strip()]
        if conds:
            sql += " AND (" + " OR ".join(conds) + ")"
    
    # Exclude 필터
    if exclude and filter_column:
        conds = [f"{filter_column} NOT LIKE '%{exc.strip()}%'" 
                 for exc in exclude.split(',') if exc.strip()]
        if conds:
            sql += " AND (" + " AND ".join(conds) + ")"
    
    sql += f" LIMIT {limit}"
    
    # 캐시 확인
    if use_cache:
        ck = _cache_key('builder', sql)
        cached = _cache_get(ck)
        if cached is not None:
            info = f"캐시 결과 | {table} | {len(cached)}행"
            return _format_result(cached, info)
    
    # 실행
    try:
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(sql)
            result = cursor.fetchall()
        conn.close()
        
        df = pd.DataFrame(result)
        
        if use_cache and not df.empty:
            _cache_set(_cache_key('builder', sql), df)
        
        info = f"{table} | {len(df)}행 × {len(df.columns)}열"
        return _format_result(df, info)
    except Exception as e:
        return f"❌ 쿼리 실행 오류: {str(e)}\n\n생성된 SQL:\n{sql}"


def _format_result(df, info=""):
    """DataFrame → 문자열 포맷"""
    if df is None or df.empty:
        return f"ℹ️  조회 결과가 없습니다. {info}"
    
    lines = [f"✅ **{info}**", ""]
    
    # 컬럼 정보
    lines.append(f"📊 컬럼: {', '.join(df.columns.tolist())}")
    lines.append(f"📝 행: {len(df)}, 열: {len(df.columns)}")
    lines.append("")
    
    # 데이터 미리보기 (최대 30행)
    preview = df.head(30)
    lines.append(preview.to_string(index=False, max_colwidth=30))
    
    if len(df) > 30:
        lines.append(f"\n... 외 {len(df) - 30}행 생략")
    
    # 수치형 컬럼 요약
    numeric_cols = df.select_dtypes(include=['number']).columns
    if len(numeric_cols) > 0:
        lines.append(f"\n📈 수치형 컬럼 요약:")
        for col in numeric_cols[:5]:
            lines.append(f"  • {col}: min={df[col].min():.2f}, max={df[col].max():.2f}, mean={df[col].mean():.2f}")
    
    return '\n'.join(lines)


def main(mode: str = "builder", table: str = None, columns: str = None,
         start_date: str = None, end_date: str = None, date_column: str = None,
         filter_column: str = None, include_and: str = None, include_or: str = None,
         exclude: str = None, sql: str = None, limit: int = 500,
         use_cache: bool = True) -> str:
    """MySQL 쿼리 실행 도구
    
    Args:
        mode: 실행 모드 (builder/sql/tables/columns)
        table: 테이블명
        columns: 컬럼 목록 (쉼표 구분)
        start_date: 시작일
        end_date: 종료일
        date_column: 날짜 컬럼
        filter_column: 필터 컬럼
        include_and: AND 포함 필터
        include_or: OR 포함 필터
        exclude: 제외 필터
        sql: 직접 SQL
        limit: 최대 행 수
        use_cache: 캐시 사용
    
    Returns:
        쿼리 결과 문자열
    """
    mode = (mode or "builder").lower().strip()
    
    if mode == "tables":
        return _mode_tables()
    elif mode == "columns":
        return _mode_columns(table or "")
    elif mode == "sql":
        return _mode_sql(sql or "", limit, use_cache)
    elif mode == "builder":
        return _mode_builder(table, columns, start_date, end_date, date_column,
                            filter_column, include_and, include_or, exclude,
                            limit, use_cache)
    else:
        return f"❌ 알 수 없는 모드: '{mode}'. 사용 가능: builder, sql, tables, columns"
