"""AI 기반 펀드 운용코멘트 및 시장전망 생성기"""

import os
import json
from anthropic import Anthropic
from openai import OpenAI
from typing import Dict, Any

def load_api_keys() -> Dict[str, str]:
    """API 키 로드"""
    return {
        'claude': os.getenv('ANTHROPIC_API_KEY', ''),
        'openai': os.getenv('OPENAI_API_KEY', '')
    }

def call_claude_api(prompt: str, api_key: str) -> str:
    """Claude API 호출"""
    try:
        client = Anthropic(api_key=api_key)
        message = client.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=2000,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return message.content[0].text
    except Exception as e:
        return f"❌ Claude API 오류: {str(e)}"

def call_openai_api(prompt: str, api_key: str) -> str:
    """OpenAI GPT API 호출"""
    try:
        client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "당신은 펀드 운용 전문가입니다."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"❌ OpenAI API 오류: {str(e)}"

def create_operation_comment_prompt(fund_code: str, period_data: str) -> str:
    """운용코멘트 프롬프트 생성"""
    return f"""
다음 펀드의 운용코멘트를 작성해주세요.

펀드코드: {fund_code}
성과 데이터:
{period_data}

요구사항:
1. 펀드의 운용 전략 요약
2. 기간 중 주요 투자 결정 및 근거
3. 성과에 영향을 준 주요 요인
4. 리스크 관리 활동
5. 향후 운용 계획

전문적이고 객관적인 톤으로 작성하되, 투자자가 이해하기 쉽게 작성해주세요.
"""

def create_market_outlook_prompt(fund_code: str, period_data: str) -> str:
    """시장전망 프롬프트 생성"""
    return f"""
다음 펀드의 시장전망을 작성해주세요.

펀드코드: {fund_code}
현재 포트폴리오 현황:
{period_data}

요구사항:
1. 현재 시장 환경 분석
2. 주요 자산군별 전망 (주식, 채권, 대체투자 등)
3. 거시경제 전망 및 영향
4. 주요 리스크 요인
5. 투자 기회 및 전략

객관적이고 균형잡힌 시각으로 작성해주세요.
"""

def generate_comments(
    fund_code: str,
    period_data: str,
    ai_model: str = "claude",
    comment_type: str = "both"
) -> str:
    """
    AI 기반 펀드 코멘트 생성
    
    Args:
        fund_code: 펀드 코드
        period_data: 성과 데이터 (JSON 또는 텍스트)
        ai_model: AI 모델 선택 (claude/gpt)
        comment_type: 코멘트 유형 (operation/outlook/both)
        
    Returns:
        생성된 코멘트 문자열
    """
    
    # API 키 로드
    api_keys = load_api_keys()
    
    if ai_model == "claude" and not api_keys['claude']:
        return "❌ ANTHROPIC_API_KEY 환경변수가 설정되지 않았습니다."
    
    if ai_model == "gpt" and not api_keys['openai']:
        return "❌ OPENAI_API_KEY 환경변수가 설정되지 않았습니다."
    
    # AI 호출 함수 선택
    ai_call = call_claude_api if ai_model == "claude" else call_openai_api
    api_key = api_keys['claude'] if ai_model == "claude" else api_keys['openai']
    
    result = f"""
╔═══════════════════════════════════════════════════════════╗
║          📝 펀드 코멘트 생성 ({ai_model.upper()})          ║
╚═══════════════════════════════════════════════════════════╝

펀드코드: {fund_code}
생성 모델: {ai_model.upper()}
생성 시각: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

"""
    
    # 운용코멘트 생성
    if comment_type in ["operation", "both"]:
        result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 운용코멘트
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
        prompt = create_operation_comment_prompt(fund_code, period_data)
        operation_comment = ai_call(prompt, api_key)
        result += operation_comment + "\n"
    
    # 시장전망 생성
    if comment_type in ["outlook", "both"]:
        result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔮 시장전망
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
        prompt = create_market_outlook_prompt(fund_code, period_data)
        market_outlook = ai_call(prompt, api_key)
        result += market_outlook + "\n"
    
    result += """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ 생성 완료
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💡 주의사항:
- AI 생성 콘텐츠는 참고용이며, 반드시 검토 후 사용하세요
- 실제 운용보고서에는 펀드매니저의 확인이 필요합니다
- 규제 준수 여부를 확인하세요
"""
    
    return result
