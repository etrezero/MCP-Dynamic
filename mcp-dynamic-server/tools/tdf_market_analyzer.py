"""현재 운용 원장을 사용하는 TDF 시장 분석 도구."""

import os
import pymysql
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

# 한글 폰트 설정
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

SOURCE_TABLES = "DWPM10510 + DWPI10011"


def get_db_config() -> Dict[str, Any]:
    return {
        'host': os.getenv('COVENANT_DB_HOST', '192.168.195.55'),
        'user': os.getenv('COVENANT_DB_USER', 'solution'),
        'password': os.getenv('COVENANT_DB_PASSWORD', 'Solution123!'),
        'database': os.getenv('COVENANT_DB_NAME', 'dt'),
        'port': int(os.getenv('COVENANT_DB_PORT', '3306')),
        'charset': 'utf8mb4',
        'connect_timeout': 5,
        'read_timeout': 20,
        'write_timeout': 10,
    }


def execute_query(query: str, db_config: Dict, params: Optional[Sequence[Any]] = None) -> pd.DataFrame:
    """읽기 전용 파라미터 쿼리 실행."""
    conn = pymysql.connect(**db_config)
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(query, params)
            return pd.DataFrame(cursor.fetchall())
    finally:
        conn.close()

def fetch_tdf_market_data(start_date: str, end_date: str, db_config: Dict, default_option_only: bool = False) -> pd.DataFrame:
    """TDF 시장 데이터를 현재 기준가 원장과 펀드 마스터에서 조회."""
    query = """
    SELECT 
        a.STD_DT AS date,
        a.FUND_CD AS fund_code,
        COALESCE(NULLIF(b.FUND_NM, ''), a.FUND_CD) AS fund_name,
        a.MOD_STPR AS nav,
        COALESCE(b.FUND_TP_DS_CD, '') AS fund_type,
        COALESCE(NULLIF(b.IMC_CD, ''), NULLIF(a.IMC_CD, ''), '미분류') AS sales_company,
        COALESCE(a.NAST_AMT, 0) AS net_assets
    FROM DWPM10510 a
    LEFT JOIN (
        SELECT FUND_CD, MAX(FUND_NM) AS FUND_NM,
               MAX(FUND_TP_DS_CD) AS FUND_TP_DS_CD, MAX(IMC_CD) AS IMC_CD
        FROM DWPI10011 GROUP BY FUND_CD
    ) b ON b.FUND_CD = a.FUND_CD
    WHERE a.STD_DT BETWEEN %s AND %s
      AND COALESCE(b.FUND_NM, '') LIKE %s
    ORDER BY a.STD_DT, a.FUND_CD
    """
    df = execute_query(query, db_config, (start_date, end_date, '%TDF%'))
    
    # 디폴트옵션 필터링 (펀드명에 'O' 포함)
    if default_option_only and not df.empty:
        df = df[df['fund_name'].str.contains('O', na=False)]
    
    return df

def calculate_market_share(df: pd.DataFrame) -> pd.DataFrame:
    """시장 점유율 계산"""
    if df.empty:
        return pd.DataFrame()
    
    # 최신 데이터만 사용
    latest_date = df['date'].max()
    latest_df = df[df['date'] == latest_date].copy()
    
    # 총 설정순자산
    total_assets = latest_df['net_assets'].sum()
    if total_assets <= 0:
        return pd.DataFrame()
    
    # 펀드별 점유율
    latest_df['market_share'] = (latest_df['net_assets'] / total_assets * 100)
    
    return latest_df.sort_values('market_share', ascending=False)

def analyze_sales_company(df: pd.DataFrame) -> pd.DataFrame:
    """판매회사별 분석"""
    if df.empty:
        return pd.DataFrame()
    
    # 판매회사별 집계
    sales_summary = df.groupby('sales_company').agg({
        'net_assets': 'sum',
        'fund_code': 'count'
    }).reset_index()
    
    sales_summary.columns = ['sales_company', 'total_assets', 'fund_count']
    
    # 점유율 계산
    total = sales_summary['total_assets'].sum()
    if total <= 0:
        return pd.DataFrame()
    sales_summary['market_share'] = (sales_summary['total_assets'] / total * 100)
    
    return sales_summary.sort_values('market_share', ascending=False)

def analyze_trend(df: pd.DataFrame) -> pd.DataFrame:
    """시장 트렌드 분석"""
    if df.empty:
        return pd.DataFrame()
    
    # 일별 총 설정순자산
    daily_trend = df.groupby('date').agg({
        'net_assets': 'sum',
        'fund_code': 'nunique'
    }).reset_index()
    
    daily_trend.columns = ['date', 'total_net_assets', 'fund_count']
    
    # 증감률 계산
    daily_trend['growth_rate'] = daily_trend['total_net_assets'].pct_change() * 100
    
    return daily_trend

def create_market_share_chart(df: pd.DataFrame, output_path: str, is_default_option: bool = False) -> str:
    """시장 점유율 차트 생성"""
    if df.empty:
        return "데이터 없음"
    
    fig, ax = plt.subplots(figsize=(12, 8))
    
    # 상위 10개 펀드
    top10 = df.head(10)
    
    colors = plt.cm.Set3(range(len(top10)))
    wedges, texts, autotexts = ax.pie(
        top10['market_share'],
        labels=top10['fund_name'],
        autopct='%1.1f%%',
        startangle=90,
        colors=colors
    )
    
    # 텍스트 크기 조정
    for text in texts:
        text.set_fontsize(10)
    for autotext in autotexts:
        autotext.set_color('white')
        autotext.set_fontsize(9)
        autotext.set_weight('bold')
    
    title_suffix = " - 디폴트옵션" if is_default_option else ""
    ax.set_title(f'TDF 시장 점유율 (상위 10개){title_suffix}', fontsize=16, pad=20)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def create_trend_chart(df: pd.DataFrame, output_path: str, is_default_option: bool = False) -> str:
    """트렌드 차트 생성"""
    if df.empty:
        return "데이터 없음"
    
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10))
    
    df['date'] = pd.to_datetime(df['date'])
    
    title_suffix = " - 디폴트옵션" if is_default_option else ""
    
    # 설정순자산 추이
    ax1.plot(df['date'], df['total_net_assets'] / 1e8, linewidth=2, color='blue')
    ax1.set_xlabel('날짜', fontsize=12)
    ax1.set_ylabel('설정순자산 (억원)', fontsize=12)
    ax1.set_title(f'TDF 시장 설정순자산 추이{title_suffix}', fontsize=16, pad=20)
    ax1.grid(True, alpha=0.3)
    ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))
    
    # 펀드 수 추이
    ax2.plot(df['date'], df['fund_count'], linewidth=2, color='green', marker='o', markersize=4)
    ax2.set_xlabel('날짜', fontsize=12)
    ax2.set_ylabel('펀드 수', fontsize=12)
    ax2.set_title(f'TDF 펀드 수 추이{title_suffix}', fontsize=16, pad=20)
    ax2.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def analyze_market(
    analysis_type: str = "comprehensive",
    start_date: str = None,
    end_date: str = None,
    fund_type: str = "all",
    generate_chart: bool = True,
    output_dir: str = "./output/tdf_analysis",
    default_option_only: bool = False
) -> str:
    """
    TDF 시장 분석 실행
    
    Args:
        analysis_type: 분석 유형
        start_date: 시작일
        end_date: 종료일
        fund_type: 펀드 유형
        generate_chart: 차트 생성 여부
        output_dir: 출력 디렉토리
        default_option_only: 디폴트옵션만 분석 (펀드명에 'O' 포함)
        
    Returns:
        분석 결과 문자열
    """
    
    # 날짜 기본값 설정 및 검증
    if end_date is None:
        end_date = datetime.now().strftime('%Y-%m-%d')
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=365)).strftime('%Y-%m-%d')
    try:
        start_value = datetime.strptime(start_date, '%Y-%m-%d')
        end_value = datetime.strptime(end_date, '%Y-%m-%d')
    except (TypeError, ValueError):
        return "❌ [INVALID_INPUT] 날짜는 YYYY-MM-DD 형식이어야 합니다."
    if start_value > end_value:
        return "❌ [INVALID_INPUT] 시작일은 종료일보다 늦을 수 없습니다."
    query_start = start_value.strftime('%Y%m%d')
    query_end = end_value.strftime('%Y%m%d')
    
    # 출력 디렉토리 생성
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    db_config = get_db_config()
    
    # 디폴트옵션 표시
    scope_text = "디폴트옵션 (펀드명 'O' 포함)" if default_option_only else "전체 TDF"
    
    result = f"""
╔═══════════════════════════════════════════════════════════╗
║                                                           ║
║              📊 TDF 시장 분석 리포트                       ║
║                                                           ║
╚═══════════════════════════════════════════════════════════╝

분석 대상: {scope_text}
분석 유형: {analysis_type.upper()}
분석 기간: {start_date} ~ {end_date}
생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
    
    try:
        # 데이터 조회
        df = fetch_tdf_market_data(query_start, query_end, db_config, default_option_only)
        if fund_type != "all" and not df.empty:
            df = df[df['fund_type'].astype(str).str.lower() == str(fund_type).lower()]
        
        if df.empty:
            return result + "❌ [DATA_NOT_FOUND] 해당 기간의 TDF 데이터가 없습니다."

        result += f"🛡️ 데이터 소스: {SOURCE_TABLES} (BMW_FUND_MASTER 자동복구)\n"
        
        result += f"📈 조회된 데이터: {len(df):,}건\n"
        result += f"📁 펀드 수: {df['fund_code'].nunique()}개\n"
        result += f"💰 총 설정순자산: {df['net_assets'].sum() / 1e8:,.0f} 억원\n\n"
        
        # 시장 점유율 분석
        if analysis_type in ["market_share", "comprehensive"]:
            result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 1. 시장 점유율 분석
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
            market_share_df = calculate_market_share(df)
            
            result += "▶ 상위 10개 펀드:\n\n"
            for idx, row in market_share_df.head(10).iterrows():
                result += f"{idx + 1:2d}. {row['fund_name'][:30]:30s}  "
                result += f"{row['market_share']:5.2f}%  "
                result += f"({row['net_assets'] / 1e8:,.0f}억원)\n"
            
            if generate_chart:
                chart_path = str(output_path / "tdf_market_share.png")
                create_market_share_chart(market_share_df, chart_path, default_option_only)
                result += f"\n💾 차트 저장: {chart_path}\n"
        
        # 운용사별 분석 (현재 원장의 IMC_CD 기준)
        if analysis_type in ["sales_company", "comprehensive"]:
            result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🏢 2. 운용사별 분석
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
            sales_df = analyze_sales_company(df[df['date'] == df['date'].max()])
            
            if not sales_df.empty:
                result += "▶ 운용사별 점유율:\n\n"
                for idx, row in sales_df.head(10).iterrows():
                    result += f"• {row['sales_company']:20s}  "
                    result += f"{row['market_share']:5.2f}%  "
                    result += f"({row['fund_count']:2d}개 펀드)\n"
        
        # 트렌드 분석
        if analysis_type in ["trend_analysis", "comprehensive"]:
            result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📈 3. 시장 트렌드 분석
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
            trend_df = analyze_trend(df)
            
            if not trend_df.empty:
                # 최근 변화
                recent = trend_df.tail(30)
                avg_growth = recent['growth_rate'].mean()
                
                result += f"▶ 최근 30일 평균 증감률: {avg_growth:+.2f}%\n"
                result += f"▶ 기초 설정순자산: {trend_df.iloc[0]['total_net_assets'] / 1e8:,.0f} 억원\n"
                result += f"▶ 기말 설정순자산: {trend_df.iloc[-1]['total_net_assets'] / 1e8:,.0f} 억원\n"
                result += f"▶ 기간 변화율: {((trend_df.iloc[-1]['total_net_assets'] / trend_df.iloc[0]['total_net_assets']) - 1) * 100:+.2f}%\n"
                
                if generate_chart:
                    chart_path = str(output_path / "tdf_trend.png")
                    create_trend_chart(trend_df, chart_path, default_option_only)
                    result += f"\n💾 차트 저장: {chart_path}\n"
        
        result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ TDF 시장 분석 완료

💡 추가 분석 가능 항목:
  • analysis_type="market_share" : 점유율 상세 분석
  • analysis_type="sales_company" : 판매회사 분석
  • analysis_type="trend_analysis" : 트렌드 분석
  • analysis_type="comprehensive" : 종합 분석 (기본값)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
        
    except pymysql.MySQLError as e:
        result += f"\n❌ [DB_ERROR] TDF 원천 데이터 조회 실패: {str(e)}"
    except Exception as e:
        result += f"\n❌ [ANALYSIS_ERROR] TDF 분석 실패: {str(e)}"
    
    return result


def health_check() -> Dict[str, str]:
    """자동감시용 경량 스키마 프로브."""
    try:
        frame = execute_query(
            """
            SELECT TABLE_NAME, COUNT(*) AS column_count
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND ((TABLE_NAME = 'DWPM10510' AND COLUMN_NAME IN ('STD_DT','FUND_CD','MOD_STPR','NAST_AMT'))
                OR (TABLE_NAME = 'DWPI10011' AND COLUMN_NAME IN ('FUND_CD','FUND_NM','FUND_TP_DS_CD','IMC_CD')))
            GROUP BY TABLE_NAME
            """,
            get_db_config(),
        )
        counts = {str(row['TABLE_NAME']): int(row['column_count']) for _, row in frame.iterrows()}
        if counts.get('DWPM10510') != 4 or counts.get('DWPI10011') != 4:
            return {'status': 'unhealthy', 'source': SOURCE_TABLES, 'error': '필수 테이블 또는 컬럼 누락'}
        return {'status': 'healthy', 'source': SOURCE_TABLES, 'repair': 'BMW_FUND_MASTER → current ledgers'}
    except Exception as exc:
        return {'status': 'unhealthy', 'source': SOURCE_TABLES, 'error': str(exc)}
