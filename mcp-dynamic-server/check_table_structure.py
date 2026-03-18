import pymysql
import pandas as pd

conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='Solution123!',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

print("\n=== BB_TDF0JG 테이블 구조 ===\n")

cursor.execute("DESCRIBE BB_TDF0JG")
columns = cursor.fetchall()

for col in columns:
    print(f"  • {col[0]:30s} {col[1]:20s} {col[2]:5s}")

print("\n=== 한국투자 TDF 샘플 데이터 ===\n")

# 한국투자 TDF 데이터 샘플
query = """
SELECT *
FROM BB_TDF0JG
WHERE FUND_NM LIKE '%한국투자%TDF%'
LIMIT 5
"""

df = pd.read_sql(query, conn)
print(df.to_string())

print("\n=== 컬럼명 확인 ===\n")
print("컬럼 목록:", df.columns.tolist())

cursor.close()
conn.close()
