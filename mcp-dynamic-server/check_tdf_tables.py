import pymysql

# 데이터베이스 연결
conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='solution',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

# TDF/디폴트옵션 관련 테이블 조회
print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("📊 TDF/디폴트옵션 관련 테이블")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

cursor.execute("""
    SELECT TABLE_NAME 
    FROM information_schema.TABLES 
    WHERE TABLE_SCHEMA='dt' 
    AND (TABLE_NAME LIKE '%TDF%' 
         OR TABLE_NAME LIKE '%DEFAULT%' 
         OR TABLE_NAME LIKE '%OPTION%'
         OR TABLE_NAME LIKE '%FUND%')
    ORDER BY TABLE_NAME
""")

tables = cursor.fetchall()
for table in tables:
    print(f"  ✓ {table[0]}")

# BMW_FUND_MASTER 테이블 구조 확인
print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("📋 BMW_FUND_MASTER 테이블 구조")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

cursor.execute("DESCRIBE BMW_FUND_MASTER")
columns = cursor.fetchall()
for col in columns:
    print(f"  • {col[0]:30} {col[1]:20} {col[2]}")

# 디폴트옵션 관련 컬럼 확인
print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
print("🔍 디폴트옵션 관련 데이터 샘플")
print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

cursor.execute("""
    SELECT COLUMN_NAME 
    FROM information_schema.COLUMNS 
    WHERE TABLE_SCHEMA='dt' 
    AND TABLE_NAME='BMW_FUND_MASTER'
    AND (COLUMN_NAME LIKE '%DEFAULT%' 
         OR COLUMN_NAME LIKE '%OPTION%'
         OR COLUMN_NAME LIKE '%디폴트%'
         OR COLUMN_NAME LIKE '%옵션%')
""")

default_columns = cursor.fetchall()
if default_columns:
    print("발견된 디폴트옵션 관련 컬럼:")
    for col in default_columns:
        print(f"  ✓ {col[0]}")
    
    # 샘플 데이터 조회
    col_names = ', '.join([col[0] for col in default_columns])
    cursor.execute(f"""
        SELECT FUND_NM, {col_names}
        FROM BMW_FUND_MASTER 
        WHERE FUND_NM LIKE '%TDF%'
        LIMIT 5
    """)
    samples = cursor.fetchall()
    print("\n샘플 데이터:")
    for row in samples:
        print(f"  {row}")
else:
    print("❌ 디폴트옵션 관련 컬럼을 찾을 수 없습니다.")
    print("\nTDF 펀드명 샘플:")
    cursor.execute("""
        SELECT FUND_NM, BASE_DT, TOT_NAV
        FROM BMW_FUND_MASTER 
        WHERE FUND_NM LIKE '%TDF%'
        ORDER BY BASE_DT DESC
        LIMIT 10
    """)
    samples = cursor.fetchall()
    for row in samples:
        print(f"  • {row[0]} | {row[1]} | {row[2]:,.0f}원")

cursor.close()
conn.close()
