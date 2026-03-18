"""펀드 성과 분석 도구 - 기간수익률, 기여수익률 계산"""

import pymysql
import pandas as pd
from datetime import datetime
from typing import Dict, Any

def execute_query(query: str, db_config: Dict[str, str]) -> pd.DataFrame:
    """SQL 쿼리 실행"""
    conn = pymysql.connect(
        host=db_config['host'],
        user=db_config['user'],
        password=db_config['password'],
        database=db_config['database'],
        charset='utf8mb4'
    )
    try:
        df = pd.read_sql(query, conn)
        return df
    finally:
        conn.close()

def calculate_period_return(df: pd.DataFrame, fund_code: str) -> Dict[str, float]:
    """기간수익률 계산"""
    if df.empty:
        return {"error": "데이터 없음"}
    
    # NAV 데이터로 수익률 계산
    start_nav = df.iloc[0]['nav']
    end_nav = df.iloc[-1]['nav']
    period_return = ((end_nav - start_nav) / start_nav) * 100
    
    return {
        "fund_code": fund_code,
        "start_nav": float(start_nav),
        "end_nav": float(end_nav),
        "period_return_pct": round(period_return, 2)
    }

def calculate_contribution_return(df: pd.DataFrame) -> pd.DataFrame:
    """기여수익률 계산 (자산별)"""
    if df.empty:
        return pd.DataFrame()
    
    # 자산별 기여도 계산
    # (자산 수익률 * 평균 비중)
    df['contribution'] = df['return_pct'] * df['avg_weight'] / 100
    
    result = df.groupby('asset_class').agg({
        'return_pct': 'mean',
        'avg_weight': 'mean',
        'contribution': 'sum'
    }).reset_index()
    
    return result

def analyze_performance(
    fund_code: str,
    start_date: str,
    end_date: str,
    db_host: str = "192.168.195.55",
    db_name: str = "dt"
) -> str:
    """
    펀드 성과 분석 실행
    
    Args:
        fund_code: 펀드 코드
        start_date: 시작일 (YYYY-MM-DD)
        end_date: 종료일 (YYYY-MM-DD)
        db_host: DB 호스트
        db_name: DB 이름
        
    Returns:
        분석 결과 문자열
    """
    
    db_config = {
        'host': db_host,
        'user': 'solution',
        'password': 'Solution123!',
        'database': db_name
    }
    
    try:
        # 1. NAV 데이터 조회
        nav_query = f"""
        SELECT 
            DATE_FORMAT(BASE_DT, '%Y-%m-%d') as date,
            FUND_CD as fund_code,
            NAV as nav
        FROM BMW_FUND_MASTER
        WHERE FUND_CD = '{fund_code}'
            AND BASE_DT BETWEEN '{start_date}' AND '{end_date}'
        ORDER BY BASE_DT
        """
        
        nav_df = execute_query(nav_query, db_config)
        
        if nav_df.empty:
            return f"❌ 펀드 코드 {fund_code}의 데이터를 찾을 수 없습니다."
        
        # 2. 기간수익률 계산
        period_return = calculate_period_return(nav_df, fund_code)
        
        # 3. 자산배분 데이터 조회
        allocation_query = f"""
        SELECT 
            DATE_FORMAT(BASE_DT, '%Y-%m-%d') as date,
            ASSET_TY as asset_class,
            PV_W as weight
        FROM BMW_PV
        WHERE FUND_CD = '{fund_code}'
            AND BASE_DT BETWEEN '{start_date}' AND '{end_date}'
        ORDER BY BASE_DT, ASSET_TY
        """
        
        allocation_df = execute_query(allocation_query, db_config)
        
        # 4. 결과 포맷팅
        result = f"""
📊 펀드 성과 분석 결과

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📈 1. 기간수익률
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• 펀드코드: {fund_code}
• 분석기간: {start_date} ~ {end_date}
• 기초NAV: {period_return['start_nav']:,.2f}원
• 기말NAV: {period_return['end_nav']:,.2f}원
• 기간수익률: {period_return['period_return_pct']:+.2f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 2. 자산배분 현황
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
        
        if not allocation_df.empty:
            latest_allocation = allocation_df[allocation_df['date'] == allocation_df['date'].max()]
            for _, row in latest_allocation.iterrows():
                result += f"\n• {row['asset_class']}: {row['weight']:.2f}%"
        else:
            result += "\n⚠️ 자산배분 데이터 없음"
        
        result += f"""

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📅 데이터 포인트
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• NAV 데이터: {len(nav_df)}일
• 자산배분 데이터: {len(allocation_df)}건

✅ 분석 완료
"""
        
        return result
        
    except Exception as e:
        return f"❌ 오류 발생: {str(e)}"
