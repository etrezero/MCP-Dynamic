"""
MySQL Export Tool - MCP 도구
쿼리/피벗 결과를 Excel(.xlsx) 또는 CSV로 내보내기
작성자: Covenant Seo
"""
import pymysql
import pandas as pd
import numpy as np
import os
from datetime import datetime, timedelta
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

# ─── DB 설정 ─────────────────────────────────────────────
DB_CONFIG = {
    'host': '192.168.195.55',
    'user': 'solution',
    'password': 'Solution123!',
    'database': 'dt',
    'port': 3306,
    'cursorclass': pymysql.cursors.DictCursor,
    'connect_timeout': 10,
    'read_timeout': 60
}

DEFAULT_OUTPUT = r'D:\Covenant\Data\exports'

# ─── Tableau 색상 (헤더용) ───────────────────────────────
HEADER_BG = '4E79A7'
HEADER_FG = 'FFFFFF'


def _fetch_data(table=None, columns=None, start_date=None, end_date=None,
                filter_column=None, include_and=None, include_or=None,
                exclude=None, sql=None, limit=10000):
    """데이터 조회"""
    if sql:
        query = sql
        if 'LIMIT' not in sql.upper():
            query = sql.rstrip(';') + f" LIMIT {limit}"
    elif table:
        col_list = [c.strip() for c in columns.split(',')] if columns else ['*']
        end_dt = (end_date or (datetime.today() - timedelta(days=1)).strftime('%Y%m%d')).replace('-', '')
        start_dt = (start_date or (datetime.today() - timedelta(days=30)).strftime('%Y%m%d')).replace('-', '')
        date_col = col_list[0] if col_list[0] != '*' else 'STD_DT'
        
        query = f"SELECT {', '.join(col_list)} FROM {table}"
        query += f" WHERE {date_col} >= '{start_dt}' AND {date_col} <= '{end_dt}'"
        
        if include_and and filter_column:
            conds = [f"{filter_column} LIKE '%{k.strip()}%'" for k in include_and.split(',') if k.strip()]
            if conds: query += " AND (" + " AND ".join(conds) + ")"
        if include_or and filter_column:
            conds = [f"{filter_column} LIKE '%{k.strip()}%'" for k in include_or.split(',') if k.strip()]
            if conds: query += " AND (" + " OR ".join(conds) + ")"
        if exclude and filter_column:
            conds = [f"{filter_column} NOT LIKE '%{k.strip()}%'" for k in exclude.split(',') if k.strip()]
            if conds: query += " AND (" + " AND ".join(conds) + ")"
        
        query += f" LIMIT {limit}"
    else:
        return None, "❌ table 또는 sql 파라미터가 필요합니다."
    
    try:
        conn = pymysql.connect(**DB_CONFIG)
        with conn.cursor() as cursor:
            cursor.execute(query)
            result = cursor.fetchall()
        conn.close()
        return pd.DataFrame(result), None
    except Exception as e:
        return None, f"❌ 쿼리 오류: {str(e)}"


def _make_pivot(df, pivot_index, pivot_columns, pivot_values, aggfunc='sum'):
    """피벗 테이블 생성"""
    if not pivot_index or not pivot_columns or not pivot_values:
        return df, False
    
    idx = [c.strip() for c in pivot_index.split(',')]
    cols = [c.strip() for c in pivot_columns.split(',')]
    vals = [c.strip() for c in pivot_values.split(',')]
    
    for v in vals:
        if v in df.columns:
            df[v] = pd.to_numeric(df[v], errors='coerce')
    
    try:
        pivot = pd.pivot_table(df, index=idx, columns=cols, values=vals,
                               aggfunc=aggfunc, fill_value=0)
        if isinstance(pivot.columns, pd.MultiIndex):
            pivot.columns = ['_'.join(str(c) for c in col).strip('_') for col in pivot.columns]
        pivot = pivot.reset_index()
        return pivot, True
    except Exception as e:
        return df, False


def _style_excel(filepath, sheet_name):
    """Excel 스타일링 (헤더, 열 너비, 숫자 포맷)"""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(filepath)
        ws = wb[sheet_name]
        
        # 헤더 스타일
        header_fill = PatternFill(start_color=HEADER_BG, end_color=HEADER_BG, fill_type='solid')
        header_font = Font(name='맑은 고딕', bold=True, color=HEADER_FG, size=10)
        header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)
        thin_border = Border(
            left=Side(style='thin', color='CCCCCC'),
            right=Side(style='thin', color='CCCCCC'),
            top=Side(style='thin', color='CCCCCC'),
            bottom=Side(style='thin', color='CCCCCC')
        )
        
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align
            cell.border = thin_border
        
        # 열 너비 자동 조정
        for col_idx, col in enumerate(ws.columns, 1):
            max_length = 0
            col_letter = get_column_letter(col_idx)
            for cell in col:
                try:
                    length = len(str(cell.value)) if cell.value else 0
                    max_length = max(max_length, length)
                except:
                    pass
            ws.column_dimensions[col_letter].width = min(max(max_length + 2, 10), 35)
        
        # 데이터 행 스타일
        data_font = Font(name='맑은 고딕', size=9)
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
            for cell in row:
                cell.font = data_font
                cell.border = thin_border
                # 숫자 포맷
                if isinstance(cell.value, (int, float)):
                    if abs(cell.value) >= 1:
                        cell.number_format = '#,##0'
                    else:
                        cell.number_format = '0.0000'
                    cell.alignment = Alignment(horizontal='right')
        
        # 틀 고정
        ws.freeze_panes = 'A2'
        
        wb.save(filepath)
    except Exception as e:
        print(f"스타일 적용 오류: {e}")


def main(format: str = "xlsx", table: str = None, columns: str = None,
         start_date: str = None, end_date: str = None,
         filter_column: str = None, include_and: str = None,
         include_or: str = None, exclude: str = None,
         pivot_index: str = None, pivot_columns: str = None,
         pivot_values: str = None, aggfunc: str = "sum",
         sql: str = None, output_path: str = None,
         sheet_name: str = None, limit: int = 10000) -> str:
    """MySQL 데이터 내보내기 도구"""
    
    # 1. 데이터 조회
    df, err = _fetch_data(table, columns, start_date, end_date,
                          filter_column, include_and, include_or, exclude, sql, limit)
    if err:
        return err
    if df is None or df.empty:
        return "ℹ️  내보낼 데이터가 없습니다."
    
    # 2. 피벗 (선택)
    is_pivot = False
    if pivot_index and pivot_columns and pivot_values:
        df, is_pivot = _make_pivot(df, pivot_index, pivot_columns, pivot_values, aggfunc)
    
    # 3. 시트명/파일명
    if not sheet_name:
        sheet_name = "PivotResults" if is_pivot else "QueryResults"
    
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    if not output_path:
        os.makedirs(DEFAULT_OUTPUT, exist_ok=True)
        fname = f"{'pivot' if is_pivot else 'query'}_{ts}.{format}"
        output_path = os.path.join(DEFAULT_OUTPUT, fname)
    
    # 4. 저장
    try:
        if format == 'csv':
            df.to_csv(output_path, index=False, encoding='utf-8-sig')
        else:
            df.to_excel(output_path, sheet_name=sheet_name, index=False, engine='openpyxl')
            _style_excel(output_path, sheet_name)
        
        file_size = os.path.getsize(output_path) / 1024
        
        return (
            f"✅ **파일 내보내기 완료**\n\n"
            f"📁 경로: {output_path}\n"
            f"📊 형식: {format.upper()}\n"
            f"📝 데이터: {df.shape[0]}행 × {df.shape[1]}열\n"
            f"📐 크기: {file_size:.1f} KB\n"
            f"{'📋 피벗: ' + aggfunc.upper() if is_pivot else '📋 원본 쿼리 결과'}\n"
            f"📄 시트: {sheet_name}\n"
            f"👤 작성자: Covenant Seo"
        )
    except Exception as e:
        return f"❌ 저장 오류: {str(e)}"
