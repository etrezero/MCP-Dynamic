import pymysql

conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='Solution123!',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

print("\n=== 데이터베이스 테이블 목록 ===\n")

# FUND 관련 테이블
cursor.execute("SHOW TABLES LIKE '%FUND%'")
fund_tables = cursor.fetchall()
print("📊 FUND 관련 테이블:")
for table in fund_tables:
    print(f"  ✓ {table[0]}")

# TDF 관련 테이블
print("\n📊 TDF 관련 테이블:")
cursor.execute("SHOW TABLES LIKE '%TDF%'")
tdf_tables = cursor.fetchall()
for table in tdf_tables:
    print(f"  ✓ {table[0]}")

# BMW 관련 테이블
print("\n📊 BMW 관련 테이블:")
cursor.execute("SHOW TABLES LIKE '%BMW%'")
bmw_tables = cursor.fetchall()
for table in bmw_tables:
    print(f"  ✓ {table[0]}")

cursor.close()
conn.close()
