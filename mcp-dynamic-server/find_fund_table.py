import pymysql

conn = pymysql.connect(
    host='192.168.195.55',
    user='solution',
    password='Solution123!',
    database='dt',
    charset='utf8mb4'
)

cursor = conn.cursor()

print("\n=== 전체 테이블 목록 ===\n")

cursor.execute("SHOW TABLES")
all_tables = cursor.fetchall()

print(f"총 {len(all_tables)}개 테이블 발견\n")

for idx, table in enumerate(all_tables, 1):
    print(f"{idx:2d}. {table[0]}")

cursor.close()
conn.close()
