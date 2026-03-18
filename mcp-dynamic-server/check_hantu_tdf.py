"""한국투자 TDF 디폴트옵션 펀드 설정액 조회"""

import pymysql
import pandas as pd
from datetime import datetime

# 데이터베이스 연결
db_config = {
    'host': '192.168.195.55',
    'user': 'solution',
    'password': 'Solution123!',
    'database': 'dt',
    'charset': 'utf8mb4'
}

conn = pymysql.connect(**db_config)

print("\n" + "="*80)
print("📊 한국투자 TDF 디폴트옵션 펀드 설정액 분석")
print("="*80 + "\n")

# 1. 최신 데이터 조회
query = """
SELECT 
    BASE_DT as 기준일,
    FUND_CD as 펀드코드,
    FUND_NM as 펀드명,
    NET_ASSETS as 설정순자산,
    NAV as 기준가,
    SALES_CO as 판매회사
FROM BMW_FUND_MASTER
WHERE FUND_NM LIKE '%한국투자%'
    AND FUND_NM LIKE '%TDF%'
    AND FUND_NM LIKE '%O%'
    AND BASE_DT = (SELECT MAX(BASE_DT) FROM BMW_FUND_MASTER)
ORDER BY NET_ASSETS DESC
"""

df = pd.read_sql(query, conn)

if not df.empty:
    print(f"📅 기준일: {df['기준일'].iloc[0]}\n")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🏢 한국투자 TDF 디폴트옵션 펀드 목록")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")
    
    total_assets = 0
    
    for idx, row in df.iterrows():
        assets_billion = row['설정순자산'] / 1e8
        total_assets += row['설정순자산']
        
        print(f"{idx+1:2d}. {row['펀드명']}")
        print(f"    💰 설정순자산: {assets_billion:>10,.0f} 억원")
        print(f"    📈 기준가: {row['기준가']:>10,.2f}원")
        print(f"    🏪 판매회사: {row['판매회사']}")
        print()
    
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("📊 요약")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")
    print(f"✓ 총 펀드 수: {len(df)}개")
    print(f"✓ 총 설정순자산: {total_assets / 1e8:,.0f} 억원 ({total_assets / 1e12:,.2f} 조원)")
    print(f"✓ 평균 설정순자산: {(total_assets / len(df)) / 1e8:,.0f} 억원")
    
    # 2. 최근 1년 추이 조회
    print("\n" + "="*80)
    print("📈 최근 1년 추이 분석")
    print("="*80 + "\n")
    
    trend_query = """
    SELECT 
        BASE_DT as 기준일,
        SUM(NET_ASSETS) as 총설정순자산,
        COUNT(DISTINCT FUND_CD) as 펀드수
    FROM BMW_FUND_MASTER
    WHERE FUND_NM LIKE '%한국투자%'
        AND FUND_NM LIKE '%TDF%'
        AND FUND_NM LIKE '%O%'
        AND BASE_DT >= DATE_SUB((SELECT MAX(BASE_DT) FROM BMW_FUND_MASTER), INTERVAL 12 MONTH)
    GROUP BY BASE_DT
    ORDER BY BASE_DT
    """
    
    trend_df = pd.read_sql(trend_query, conn)
    
    if not trend_df.empty and len(trend_df) > 1:
        # 시작/종료 데이터
        start_data = trend_df.iloc[0]
        end_data = trend_df.iloc[-1]
        
        start_assets = start_data['총설정순자산']
        end_assets = end_data['총설정순자산']
        
        change_amount = end_assets - start_assets
        change_rate = (change_amount / start_assets) * 100
        
        print(f"📅 분석 기간: {start_data['기준일']} ~ {end_data['기준일']}\n")
        print(f"• 기초 설정순자산: {start_assets / 1e8:>12,.0f} 억원")
        print(f"• 기말 설정순자산: {end_assets / 1e8:>12,.0f} 억원")
        print(f"• 증감액: {change_amount / 1e8:>12,.0f} 억원 ({change_rate:+.2f}%)")
        print(f"• 기초 펀드 수: {start_data['펀드수']:>12}개")
        print(f"• 기말 펀드 수: {end_data['펀드수']:>12}개")
        
        # 월별 평균 증감
        monthly_avg = change_amount / 12 / 1e8
        print(f"• 월평균 증감: {monthly_avg:>12,.0f} 억원")
        
        # 최고/최저 시점
        max_row = trend_df.loc[trend_df['총설정순자산'].idxmax()]
        min_row = trend_df.loc[trend_df['총설정순자산'].idxmin()]
        
        print(f"\n📈 최고 시점: {max_row['기준일']} - {max_row['총설정순자산'] / 1e8:,.0f} 억원")
        print(f"📉 최저 시점: {min_row['기준일']} - {min_row['총설정순자산'] / 1e8:,.0f} 억원")
        
        # 최근 3개월 추이
        recent_3m = trend_df.tail(90)
        if len(recent_3m) > 1:
            recent_change = recent_3m.iloc[-1]['총설정순자산'] - recent_3m.iloc[0]['총설정순자산']
            recent_rate = (recent_change / recent_3m.iloc[0]['총설정순자산']) * 100
            print(f"\n📊 최근 3개월 변화: {recent_change / 1e8:+,.0f} 억원 ({recent_rate:+.2f}%)")
    
    # 3. 판매회사별 분포
    print("\n" + "="*80)
    print("🏪 판매회사별 분포")
    print("="*80 + "\n")
    
    sales_summary = df.groupby('판매회사').agg({
        '설정순자산': 'sum',
        '펀드코드': 'count'
    }).reset_index()
    
    sales_summary.columns = ['판매회사', '총설정순자산', '펀드수']
    sales_summary = sales_summary.sort_values('총설정순자산', ascending=False)
    
    for idx, row in sales_summary.iterrows():
        share = (row['총설정순자산'] / total_assets) * 100
        print(f"• {row['판매회사']:20s}: {row['총설정순자산'] / 1e8:>10,.0f} 억원 ({share:5.2f}%) - {row['펀드수']}개 펀드")

else:
    print("❌ 한국투자 TDF 디폴트옵션 펀드 데이터를 찾을 수 없습니다.")

conn.close()

print("\n" + "="*80)
print("✅ 분석 완료")
print("="*80 + "\n")
