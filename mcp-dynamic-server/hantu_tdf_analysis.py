# -*- coding: utf-8 -*-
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
print("[한국투자 TDF 디폴트옵션 펀드 설정액 분석]")
print("="*80 + "\n")

# 1. 최신 데이터 조회
query = """
SELECT 
    n.gijun_ymd as 기준일,
    f.fund_cd as 펀드코드,
    f.fund_fnm as 펀드명,
    n.seolj_aek as 설정순자산,
    n.gijun_ga as 기준가,
    n.nav as NAV
FROM FDTFN001 f
JOIN FDTFN201 n ON f.fund_cd = n.fund_cd
WHERE f.fund_fnm LIKE '%한국투자%'
    AND f.fund_fnm LIKE '%TDF%'
    AND f.fund_fnm LIKE '%O%'
    AND f.haeji_gb = '1'
    AND n.gijun_ymd = (SELECT MAX(gijun_ymd) FROM FDTFN201)
ORDER BY n.seolj_aek DESC
"""

df = pd.read_sql(query, conn)

if not df.empty:
    gijun_ymd = df['기준일'].iloc[0]
    print(f"[기준일] {gijun_ymd[:4]}-{gijun_ymd[4:6]}-{gijun_ymd[6:]}\n")
    print("="*80)
    print("[한국투자 TDF 디폴트옵션 펀드 목록]")
    print("="*80 + "\n")
    
    total_assets = 0
    
    for idx, row in df.iterrows():
        assets_billion = row['설정순자산'] / 1e8
        total_assets += row['설정순자산']
        
        fund_name = row['펀드명']
        if len(fund_name) > 50:
            fund_name = fund_name[:47] + "..."
        
        print(f"{idx+1:2d}. {fund_name}")
        print(f"    설정순자산: {assets_billion:>12,.0f} 억원")
        print(f"    기준가: {row['기준가']:>12,.2f}원")
        print(f"    NAV: {row['NAV'] / 1e8:>12,.0f} 억원")
        print()
    
    print("="*80)
    print("[요약]")
    print("="*80 + "\n")
    print(f"총 펀드 수: {len(df)}개")
    print(f"총 설정순자산: {total_assets / 1e8:,.0f} 억원 ({total_assets / 1e12:,.2f} 조원)")
    print(f"평균 설정순자산: {(total_assets / len(df)) / 1e8:,.0f} 억원")
    
    # 2. 최근 1년 추이 조회
    print("\n" + "="*80)
    print("[최근 1년 추이 분석]")
    print("="*80 + "\n")
    
    trend_query = """
    SELECT 
        n.gijun_ymd as 기준일,
        SUM(n.seolj_aek) as 총설정순자산,
        COUNT(DISTINCT f.fund_cd) as 펀드수
    FROM FDTFN001 f
    JOIN FDTFN201 n ON f.fund_cd = n.fund_cd
    WHERE f.fund_fnm LIKE '%한국투자%'
        AND f.fund_fnm LIKE '%TDF%'
        AND f.fund_fnm LIKE '%O%'
        AND f.haeji_gb = '1'
        AND n.gijun_ymd >= DATE_FORMAT(DATE_SUB(STR_TO_DATE((SELECT MAX(gijun_ymd) FROM FDTFN201), '%Y%m%d'), INTERVAL 12 MONTH), '%Y%m%d')
    GROUP BY n.gijun_ymd
    ORDER BY n.gijun_ymd
    """
    
    trend_df = pd.read_sql(trend_query, conn)
    
    if not trend_df.empty and len(trend_df) > 1:
        # 시작/종료 데이터
        start_data = trend_df.iloc[0]
        end_data = trend_df.iloc[-1]
        
        start_ymd = start_data['기준일']
        end_ymd = end_data['기준일']
        
        start_assets = start_data['총설정순자산']
        end_assets = end_data['총설정순자산']
        
        change_amount = end_assets - start_assets
        change_rate = (change_amount / start_assets) * 100
        
        print(f"[분석 기간] {start_ymd[:4]}-{start_ymd[4:6]}-{start_ymd[6:]} ~ {end_ymd[:4]}-{end_ymd[4:6]}-{end_ymd[6:]}\n")
        print(f"기초 설정순자산: {start_assets / 1e8:>12,.0f} 억원")
        print(f"기말 설정순자산: {end_assets / 1e8:>12,.0f} 억원")
        print(f"증감액: {change_amount / 1e8:>12,.0f} 억원 ({change_rate:+.2f}%)")
        print(f"기초 펀드 수: {start_data['펀드수']:>12}개")
        print(f"기말 펀드 수: {end_data['펀드수']:>12}개")
        
        # 월별 평균 증감
        monthly_avg = change_amount / 12 / 1e8
        print(f"월평균 증감: {monthly_avg:>12,.0f} 억원")
        
        # 최고/최저 시점
        max_row = trend_df.loc[trend_df['총설정순자산'].idxmax()]
        min_row = trend_df.loc[trend_df['총설정순자산'].idxmin()]
        
        max_ymd = max_row['기준일']
        min_ymd = min_row['기준일']
        
        print(f"\n최고 시점: {max_ymd[:4]}-{max_ymd[4:6]}-{max_ymd[6:]} - {max_row['총설정순자산'] / 1e8:,.0f} 억원")
        print(f"최저 시점: {min_ymd[:4]}-{min_ymd[4:6]}-{min_ymd[6:]} - {min_row['총설정순자산'] / 1e8:,.0f} 억원")
        
        # 최근 3개월 추이
        recent_3m = trend_df.tail(90)
        if len(recent_3m) > 1:
            recent_change = recent_3m.iloc[-1]['총설정순자산'] - recent_3m.iloc[0]['총설정순자산']
            recent_rate = (recent_change / recent_3m.iloc[0]['총설정순자산']) * 100
            print(f"\n최근 3개월 변화: {recent_change / 1e8:+,.0f} 억원 ({recent_rate:+.2f}%)")

else:
    print("[오류] 한국투자 TDF 디폴트옵션 펀드 데이터를 찾을 수 없습니다.")

conn.close()

print("\n" + "="*80)
print("[분석 완료]")
print("="*80 + "\n")
