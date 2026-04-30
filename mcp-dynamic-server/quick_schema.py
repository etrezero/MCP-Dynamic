# -*- coding: utf-8 -*-
import pymysql
import sys

# Force flush
print("Starting...", flush=True)

conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='Solution123!',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

# TDF 펀드 샘플
print("=== TDF Fund Samples ===", flush=True)
cursor.execute("SELECT fund_cd, fund_fnm FROM FDTFN001 WHERE fund_fnm LIKE '%TDF%' LIMIT 5")
for row in cursor.fetchall():
    print(f"  {row[0]} | {row[1]}", flush=True)

# 펀드 일별 데이터
print("\n=== Daily Fund Data ===", flush=True)
cursor.execute("SELECT gijun_ymd, fund_cd, seolj_aek, gijun_ga FROM FDTFN201 ORDER BY gijun_ymd DESC LIMIT 5")
for row in cursor.fetchall():
    print(f"  {row}", flush=True)

# 최신일
cursor.execute("SELECT MAX(gijun_ymd) FROM FDTFN201")
result = cursor.fetchone()
print(f"\nLatest date: {result[0] if result else 'N/A'}", flush=True)

# BB_TDF0JG
print("\n=== BB_TDF0JG Samples ===", flush=True)
cursor.execute("SELECT * FROM BB_TDF0JG LIMIT 3")
for row in cursor.fetchall():
    print(f"  {row}", flush=True)

cursor.close()
conn.close()
print("Done!", flush=True)
