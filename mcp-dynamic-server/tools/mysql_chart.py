"""
MySQL Chart Tool - MCP 도구
쿼리 → 피벗(선택) → 차트 생성 → PNG/HTML 저장
Tableau 컬러 팔레트 적용, 보라색 계열 제외
"""
import pymysql
import pandas as pd
import numpy as np
import plotly.graph_objs as go
import plotly.express as px
import plotly.io as pio
import json
import os
import hashlib
from datetime import datetime, timedelta

# ─── Tableau 컬러 팔레트 (보라색 제외) ────────────────────
TABLEAU_COLORS = [
    '#4E79A7',  # Steel Blue
    '#F28E2B',  # Orange
    '#E15759',  # Red
    '#76B7B2',  # Teal
    '#59A14F',  # Green
    '#EDC948',  # Yellow
    '#B07AA1',  # Mauve (연한 톤이라 허용)
    '#FF9DA7',  # Pink
    '#9C755F',  # Brown
    '#BAB0AC',  # Gray
]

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

# ─── 출력 경로 ───────────────────────────────────────────
DEFAULT_OUTPUT = r'D:\Covenant\Data\charts'


def _fetch_data(table=None, columns=None, start_date=None, end_date=None,
                filter_column=None, include_and=None, include_or=None,
                exclude=None, sql=None, limit=5000):
    """데이터 조회 (mysql_query와 동일 로직)"""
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
        return df, None  # 피벗 없이 원본 반환
    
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
        return pivot, None
    except Exception as e:
        return None, f"❌ 피벗 오류: {str(e)}"


def _style_layout(fig, title, width, height):
    """공통 레이아웃 스타일링"""
    fig.update_layout(
        title=dict(text=title, font=dict(size=18, color='#2d3436'), x=0.5),
        font=dict(family='-apple-system, BlinkMacSystemFont, "Segoe UI", Arial', size=13),
        plot_bgcolor='rgba(248,249,250,1)',
        paper_bgcolor='white',
        width=width,
        height=height,
        margin=dict(t=80, b=60, l=60, r=40),
        legend=dict(
            orientation='h', yanchor='bottom', y=1.02,
            xanchor='right', x=1, font=dict(size=11)
        ),
        xaxis=dict(gridcolor='rgba(0,0,0,0.08)', zeroline=False),
        yaxis=dict(gridcolor='rgba(0,0,0,0.08)', zeroline=True,
                   zerolinecolor='rgba(0,0,0,0.2)')
    )
    return fig


def _create_line(df, title, width, height):
    """라인 차트"""
    fig = go.Figure()
    idx_col = df.columns[0]
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    for i, col in enumerate(value_cols):
        fig.add_trace(go.Scatter(
            x=df[idx_col], y=df[col], name=col,
            mode='lines+markers',
            line=dict(color=TABLEAU_COLORS[i % len(TABLEAU_COLORS)], width=2.5),
            marker=dict(size=5)
        ))
    
    return _style_layout(fig, title, width, height)


def _create_bar(df, title, width, height):
    """바 차트"""
    fig = go.Figure()
    idx_col = df.columns[0]
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    for i, col in enumerate(value_cols):
        fig.add_trace(go.Bar(
            x=df[idx_col], y=df[col], name=col,
            marker=dict(color=TABLEAU_COLORS[i % len(TABLEAU_COLORS)]),
            text=df[col].apply(lambda x: f'{x:,.0f}' if abs(x) >= 1 else f'{x:.2f}'),
            textposition='outside', textfont=dict(size=10)
        ))
    
    fig.update_layout(barmode='group', bargap=0.2)
    return _style_layout(fig, title, width, height)


def _create_stacked_bar(df, title, width, height):
    """스택 바 차트"""
    fig = go.Figure()
    idx_col = df.columns[0]
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    for i, col in enumerate(value_cols):
        fig.add_trace(go.Bar(
            x=df[idx_col], y=df[col], name=col,
            marker=dict(color=TABLEAU_COLORS[i % len(TABLEAU_COLORS)])
        ))
    
    fig.update_layout(barmode='stack', bargap=0.15)
    return _style_layout(fig, title, width, height)


def _create_pie(df, title, width, height):
    """파이 차트 (마지막 행 기준)"""
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    if not value_cols:
        return _empty_chart("수치형 컬럼이 없습니다", width, height)
    
    last_row = df.iloc[-1]
    labels = value_cols
    values = [float(last_row[c]) for c in value_cols]
    
    fig = go.Figure(data=[go.Pie(
        labels=labels, values=values,
        marker=dict(colors=TABLEAU_COLORS[:len(labels)]),
        textinfo='label+percent',
        textfont=dict(size=12),
        hole=0.35
    )])
    
    return _style_layout(fig, title, width, height)


def _create_heatmap(df, title, width, height):
    """히트맵"""
    idx_col = df.columns[0]
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    fig = go.Figure(data=go.Heatmap(
        z=df[value_cols].values,
        x=value_cols,
        y=df[idx_col].astype(str),
        colorscale='RdYlBu_r',
        text=np.round(df[value_cols].values, 2),
        texttemplate='%{text}',
        textfont=dict(size=9)
    ))
    
    return _style_layout(fig, title, width, height)


def _create_scatter(df, title, width, height):
    """스캐터 차트"""
    value_cols = df.select_dtypes(include=['number']).columns.tolist()
    if len(value_cols) < 2:
        return _empty_chart("스캐터 차트에는 최소 2개 수치형 컬럼 필요", width, height)
    
    fig = go.Figure(data=go.Scatter(
        x=df[value_cols[0]], y=df[value_cols[1]],
        mode='markers',
        marker=dict(
            size=10, color=TABLEAU_COLORS[0],
            line=dict(width=1, color='white')
        ),
        text=df[df.columns[0]].astype(str)
    ))
    
    fig.update_layout(
        xaxis_title=value_cols[0],
        yaxis_title=value_cols[1]
    )
    return _style_layout(fig, title, width, height)


def _empty_chart(msg, width, height):
    """빈 차트"""
    fig = go.Figure()
    fig.add_annotation(text=msg, x=0.5, y=0.5, showarrow=False, font=dict(size=16, color='gray'))
    fig.update_layout(xaxis=dict(visible=False), yaxis=dict(visible=False),
                      width=width, height=height, plot_bgcolor='white', paper_bgcolor='white')
    return fig


def _save_chart(fig, output_path, output_format, chart_type):
    """차트 저장"""
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else DEFAULT_OUTPUT, exist_ok=True)
    
    results = []
    
    if output_format in ('png', 'both'):
        png_path = output_path if output_path.endswith('.png') else f"{output_path}.png"
        try:
            pio.write_image(fig, png_path, scale=2)
            results.append(f"📸 PNG: {png_path}")
        except Exception as e:
            # kaleido가 없으면 HTML만 저장
            results.append(f"⚠️ PNG 저장 실패 (kaleido 필요): {e}")
    
    if output_format in ('html', 'both'):
        html_path = output_path.replace('.png', '.html') if output_path.endswith('.png') else f"{output_path}.html"
        pio.write_html(fig, html_path, auto_open=False)
        results.append(f"🌐 HTML: {html_path}")
    
    return '\n'.join(results)


def main(chart_type: str = "line", table: str = None, columns: str = None,
         start_date: str = None, end_date: str = None,
         filter_column: str = None, include_and: str = None,
         include_or: str = None, exclude: str = None,
         pivot_index: str = None, pivot_columns: str = None,
         pivot_values: str = None, aggfunc: str = "sum",
         sql: str = None, title: str = None,
         output_format: str = "png", output_path: str = None,
         width: int = 1200, height: int = 600) -> str:
    """MySQL 차트 생성 도구"""
    
    # 1. 데이터 조회
    df, err = _fetch_data(table, columns, start_date, end_date,
                          filter_column, include_and, include_or, exclude, sql)
    if err:
        return err
    if df is None or df.empty:
        return "ℹ️  데이터가 없습니다."
    
    # 2. 피벗 (선택)
    if pivot_index and pivot_columns and pivot_values:
        df, err = _make_pivot(df, pivot_index, pivot_columns, pivot_values, aggfunc)
        if err:
            return err
    
    # 3. 차트 제목
    if not title:
        title = f"{chart_type.upper()} Chart"
        if table:
            title += f" | {table}"
    
    # 4. 차트 생성
    creators = {
        'line': _create_line,
        'bar': _create_bar,
        'stacked_bar': _create_stacked_bar,
        'pie': _create_pie,
        'heatmap': _create_heatmap,
        'scatter': _create_scatter,
    }
    
    creator = creators.get(chart_type, _create_line)
    fig = creator(df, title, width, height)
    
    # 5. 저장
    if not output_path:
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        os.makedirs(DEFAULT_OUTPUT, exist_ok=True)
        output_path = os.path.join(DEFAULT_OUTPUT, f"{chart_type}_{ts}")
    
    save_result = _save_chart(fig, output_path, output_format, chart_type)
    
    return (
        f"✅ **차트 생성 완료**\n\n"
        f"📊 유형: {chart_type}\n"
        f"📐 크기: {width}×{height}px\n"
        f"📝 데이터: {df.shape[0]}행 × {df.shape[1]}열\n\n"
        f"{save_result}"
    )
