import os
import pymysql
import pandas as pd

conn = pymysql.connect(
    host=os.environ.get("DB_HOST", "localhost"),
    user=os.environ.get("DB_USER", ""),
    password=os.environ.get("DB_PASS", ""),
    database='dt',
    charset='utf8mb4'
)

# FD로 시작하는 테이블들 확인
fd_tables = ['FDTFN001', 'FDTFN201', 'FDTPF301']

for table in fd_tables:
    print(f"\n{'='*80}")
    print(f"[TABLE] {table}")
    print(f"{'='*80}\n")
    
    cursor = conn.cursor()
    cursor.execute(f"DESCRIBE {table}")
    columns = cursor.fetchall()
    
    print("컬럼 구조:")
    for col in columns:
        print(f"  - {col[0]:30s} {col[1]:20s}")
    
    # 샘플 데이터
    try:
        query = f"SELECT * FROM {table} LIMIT 3"
        df = pd.read_sql(query, conn)
        print(f"\n샘플 데이터 ({len(df)}건):")
        if not df.empty:
            print(df.to_string())
    except Exception as e:
        print(f"샘플 조회 실패: {e}")
    
    cursor.close()

conn.close()
