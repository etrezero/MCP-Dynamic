"""통합 운용보고서 생성기"""

from pathlib import Path
from datetime import datetime
from typing import Dict, Any

# 다른 도구 모듈 임포트 (같은 디렉토리)
try:
    from . import fund_performance_analyzer as perf
    from . import fund_comment_generator as comment
    from . import fund_chart_generator as chart
except ImportError:
    import fund_performance_analyzer as perf
    import fund_comment_generator as comment
    import fund_chart_generator as chart

def generate_full_report(
    fund_code: str,
    start_date: str,
    end_date: str,
    include_ai_comment: bool = True,
    include_charts: bool = True,
    ai_model: str = "claude",
    output_format: str = "markdown"
) -> str:
    """
    통합 운용보고서 생성
    
    Args:
        fund_code: 펀드 코드
        start_date: 시작일
        end_date: 종료일
        include_ai_comment: AI 코멘트 포함 여부
        include_charts: 차트 생성 여부
        ai_model: AI 모델 선택
        output_format: 출력 형식
        
    Returns:
        생성된 보고서 문자열
    """
    
    report = f"""
╔═══════════════════════════════════════════════════════════╗
║                                                           ║
║              📊 통합 운용보고서                            ║
║                                                           ║
╚═══════════════════════════════════════════════════════════╝

생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
펀드코드: {fund_code}
보고 기간: {start_date} ~ {end_date}
출력 형식: {output_format.upper()}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
    
    # 1. 성과 분석
    report += """
▣ SECTION 1: 성과 분석
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
    try:
        performance_result = perf.analyze_performance(
            fund_code=fund_code,
            start_date=start_date,
            end_date=end_date
        )
        report += performance_result + "\n"
    except Exception as e:
        report += f"❌ 성과 분석 오류: {str(e)}\n"
    
    # 2. 차트 생성
    if include_charts:
        report += """
▣ SECTION 2: 시각화 자료
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
        try:
            chart_result = chart.generate_charts(
                fund_code=fund_code,
                start_date=start_date,
                end_date=end_date,
                chart_types=["portfolio", "nav_trend"],
                output_dir=f"./output/reports/{fund_code}"
            )
            report += chart_result + "\n"
        except Exception as e:
            report += f"❌ 차트 생성 오류: {str(e)}\n"
    
    # 3. AI 코멘트
    if include_ai_comment:
        report += """
▣ SECTION 3: AI 생성 코멘트
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
        try:
            # 성과 데이터를 요약하여 AI에 전달
            period_summary = f"""
펀드코드: {fund_code}
분석기간: {start_date} ~ {end_date}
(성과 데이터는 위 Section 1 참조)
"""
            
            comment_result = comment.generate_comments(
                fund_code=fund_code,
                period_data=period_summary,
                ai_model=ai_model,
                comment_type="both"
            )
            report += comment_result + "\n"
        except Exception as e:
            report += f"❌ AI 코멘트 생성 오류: {str(e)}\n"
    
    # 4. 보고서 마무리
    report += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

▣ 보고서 생성 완료
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ 통합 운용보고서 생성이 완료되었습니다.

📋 생성된 섹션:
  • 성과 분석 (기간수익률, 자산배분)
"""
    
    if include_charts:
        report += "  • 시각화 자료 (포트폴리오, NAV 추세)\n"
    
    if include_ai_comment:
        report += f"  • AI 코멘트 (운용코멘트, 시장전망 - {ai_model.upper()})\n"
    
    report += f"""
💾 저장 위치: ./output/reports/{fund_code}/

⚠️ 주의사항:
  - AI 생성 콘텐츠는 참고용이며 검토가 필요합니다
  - 실제 보고서 작성 시 규제 준수를 확인하세요
  - 펀드매니저의 최종 확인이 필요합니다

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
    
    # 파일로 저장 (선택적)
    if output_format == "markdown":
        output_dir = Path(f"./output/reports/{fund_code}")
        output_dir.mkdir(parents=True, exist_ok=True)
        
        filename = f"{fund_code}_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        filepath = output_dir / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(report)
        
        report += f"\n📄 Markdown 파일 저장: {filepath}\n"
    
    return report
