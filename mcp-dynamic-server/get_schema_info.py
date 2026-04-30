# -*- coding: utf-8 -*-
"""DB 스키마 정보 수집 스크립트"""

import pymysql
import json
import sys

# stdout 버퍼링 해제
sys.stdout.reconfigure(encoding='utf-8')

conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='Solution123!',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

# 1. 전체 테이블 목록
cursor.execute("SHOW TABLES")
all_tables = [t[0] for t in cursor.fetchall()]
print(f"전체 테이블 수: {len(all_tables)}")

# 2. TDF 펀드 샘플
print("\n=== TDF 펀드 샘플 ===")
cursor.execute("""
    SELECT fund_cd, fund_fnm, haeji_gb 
    FROM FDTFN001 
    WHERE fund_fnm LIKE '%TDF%' 
    LIMIT 5
""")
for row in cursor.fetchall():
    print(row)

# 3. 펀드 일별 데이터 샘플
print("\n=== 펀드 일별 데이터 샘플 ===")
cursor.execute("""
    SELECT gijun_ymd, fund_cd, seolj_aek, gijun_ga, nav
    FROM FDTFN201 
    ORDER BY gijun_ymd DESC
    LIMIT 5
""")
for row in cursor.fetchall():
    print(row)

# 4. 최신 기준일
print("\n=== 최신 기준일 ===")
cursor.execute("SELECT MAX(gijun_ymd) FROM FDTFN201")
max_date = cursor.fetchone()[0]
print(f"최신 기준일: {max_date}")

# 5. BB_TDF0JG 샘플
print("\n=== BB_TDF0JG 샘플 ===")
cursor.execute("SELECT * FROM BB_TDF0JG LIMIT 5")
for row in cursor.fetchall():
    print(row)

cursor.close()
conn.close()
