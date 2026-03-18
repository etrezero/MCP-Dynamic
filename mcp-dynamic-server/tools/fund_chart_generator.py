"""펀드 리포트용 차트 생성기"""

import os
import pymysql
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from pathlib import Path
from typing import List, Dict

# 한글 폰트 설정
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

def execute_query(query: str, db_config: Dict) -> pd.DataFrame:
    """SQL 쿼리 실행"""
    conn = pymysql.connect(**db_config)
    try:
        return pd.read_sql(query, conn)
    finally:
        conn.close()

def create_portfolio_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    """포트폴리오 구성 차트 (파이 차트)"""
    if df.empty:
        return "데이터 없음"
    
    fig, ax = plt.subplots(figsize=(10, 8))
    
    # 최신 데이터만 사용
    latest = df[df['date'] == df['date'].max()]
    
    ax.pie(
        latest['weight'],
        labels=latest['asset_class'],
        autopct='%1.1f%%',
        startangle=90
    )
    ax.set_title(f'{fund_code} 포트폴리오 구성', fontsize=16, pad=20)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def create_performance_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    """성과 차트 (선 그래프)"""
    if df.empty:
        return "데이터 없음"
    
    fig, ax = plt.subplots(figsize=(12, 6))
    
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date')
    
    # 수익률 누적
    df['cumulative_return'] = (1 + df['daily_return'] / 100).cumprod() - 1
    
    ax.plot(df['date'], df['cumulative_return'] * 100, linewidth=2, label='누적수익률')
    ax.axhline(y=0, color='r', linestyle='--', alpha=0.3)
    ax.set_xlabel('날짜', fontsize=12)
    ax.set_ylabel('수익률 (%)', fontsize=12)
    ax.set_title(f'{fund_code} 누적수익률 추이', fontsize=16, pad=20)
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def create_contribution_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    """기여도 차트 (막대 그래프)"""
    if df.empty:
        return "데이터 없음"
    
    fig, ax = plt.subplots(figsize=(10, 6))
    
    # 자산군별 기여도 정렬
    df_sorted = df.sort_values('contribution', ascending=True)
    
    colors = ['green' if x >= 0 else 'red' for x in df_sorted['contribution']]
    
    ax.barh(df_sorted['asset_class'], df_sorted['contribution'], color=colors)
    ax.axvline(x=0, color='black', linestyle='-', linewidth=0.8)
    ax.set_xlabel('기여수익률 (%)', fontsize=12)
    ax.set_title(f'{fund_code} 자산군별 기여수익률', fontsize=16, pad=20)
    ax.grid(True, alpha=0.3, axis='x')
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def create_nav_trend_chart(df: pd.DataFrame, fund_code: str, output_path: str) -> str:
    """NAV 추세 차트 (선 그래프)"""
    if df.empty:
        return "데이터 없음"
    
    fig, ax = plt.subplots(figsize=(12, 6))
    
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date')
    
    ax.plot(df['date'], df['nav'], linewidth=2, color='blue')
    ax.set_xlabel('날짜', fontsize=12)
    ax.set_ylabel('NAV (원)', fontsize=12)
    ax.set_title(f'{fund_code} NAV 추이', fontsize=16, pad=20)
    ax.grid(True, alpha=0.3)
    
    # Y축 포맷팅
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{int(x):,}'))
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()
    
    return output_path

def generate_charts(
    fund_code: str,
    start_date: str,
    end_date: str,
    chart_types: List[str] = None,
    output_dir: str = "./output/charts"
) -> str:
    """
    펀드 리포트용 차트 생성
    
    Args:
        fund_code: 펀드 코드
        start_date: 시작일
        end_date: 종료일
        chart_types: 생성할 차트 목록
        output_dir: 저장 디렉토리
        
    Returns:
        생성 결과 문자열
    """
    
    if chart_types is None:
        chart_types = ["portfolio", "performance", "nav_trend"]
    
    # 출력 디렉토리 생성
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    db_config = {
        'host': '192.168.195.55',
        'user': 'solution',
        'password': 'Solution123!',
        'database': 'dt',
        'charset': 'utf8mb4'
    }
    
    result = f"""
📊 차트 생성 결과

펀드코드: {fund_code}
기간: {start_date} ~ {end_date}
생성 유형: {', '.join(chart_types)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
    
    generated_files = []
    
    try:
        # 포트폴리오 차트
        if "portfolio" in chart_types:
            query = f"""
            SELECT 
                DATE_FORMAT(BASE_DT, '%Y-%m-%d') as date,
                ASSET_TY as asset_class,
                PV_W as weight
            FROM BMW_PV
            WHERE FUND_CD = '{fund_code}'
                AND BASE_DT BETWEEN '{start_date}' AND '{end_date}'
            """
            df = execute_query(query, db_config)
            file_path = str(output_path / f"{fund_code}_portfolio.png")
            create_portfolio_chart(df, fund_code, file_path)
            generated_files.append(f"✓ 포트폴리오 구성: {file_path}")
        
        # NAV 추세 차트
        if "nav_trend" in chart_types:
            query = f"""
            SELECT 
                DATE_FORMAT(BASE_DT, '%Y-%m-%d') as date,
                NAV as nav
            FROM BMW_FUND_MASTER
            WHERE FUND_CD = '{fund_code}'
                AND BASE_DT BETWEEN '{start_date}' AND '{end_date}'
            ORDER BY BASE_DT
            """
            df = execute_query(query, db_config)
            file_path = str(output_path / f"{fund_code}_nav_trend.png")
            create_nav_trend_chart(df, fund_code, file_path)
            generated_files.append(f"✓ NAV 추세: {file_path}")
        
        for file_info in generated_files:
            result += f"{file_info}\n"
        
        result += f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ 총 {len(generated_files)}개 차트 생성 완료!
💾 저장 위치: {output_dir}
"""
        
    except Exception as e:
        result += f"\n❌ 오류 발생: {str(e)}"
    
    return result
