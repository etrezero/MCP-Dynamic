"""Dynamic MCP Tool Registry 도움말"""

def show_help(topic: str = "all") -> str:
    """
    사용 방법 및 도구 등록 가이드 제공
    
    Args:
        topic: 도움말 주제 (usage, register, examples, all)
        
    Returns:
        도움말 문자열
    """
    
    help_content = {
        "usage": """
🔧 Dynamic MCP Tool Registry 사용법

이 서버는 tools/ 폴더의 .tool.yaml 파일을 자동으로 감지하여
MCP 도구로 등록합니다.

✅ Hot Reload 기능:
- 새 도구 추가 시 자동 등록
- 기존 도구 수정 시 자동 재로드
- 도구 삭제 시 자동 제거
- 서버 재시작 불필요!

📁 파일 구조:
tools/
  ├── your_tool.tool.yaml  (도구 정의)
  └── your_tool.py         (실행 스크립트)
""",
        
        "register": """
📝 새 도구 등록 방법

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🎯 추천 요청 메시지 (복사해서 사용하세요):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"이 Python 스크립트를 MCP 도구로 등록해줘.

tools/ 폴더에 .tool.yaml과 .py 파일 생성해주고,
필요한 입력 파라미터도 자동으로 분석해서 만들어줘."

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📎 방법 1: 파일 첨부
- Python 파일을 첨부하고 위 메시지 입력
- Claude가 자동으로 분석하여 .tool.yaml 생성

💬 방법 2: 경로 지정
- "C:\\경로\\파일.py를 MCP 도구로 등록해줘"
- 도구 이름, 설명, 파라미터 등 구체적으로 요청

✍️ 방법 3: 직접 작성 요청
- "MySQL 쿼리 실행 도구를 만들어줘"
- 필요한 기능 설명하면 Claude가 도구 생성

🔄 저장 즉시 Hot Reload!
- .tool.yaml 파일 저장 순간 자동 등록
- 바로 새 도구 사용 가능
""",
        
        "examples": """
📚 도구 등록 예시

예시 1: 기존 스크립트 등록
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"D:\\Covenant\\Docker_app\\MySQL\\DB_mySQL_Pivot_시각화.py 파일을
MCP 도구로 등록해줘.

도구 이름: mysql_pivot_visualizer
설명: MySQL 데이터를 피벗하고 시각화
입력 파라미터:
  - query: SQL 쿼리 (필수)
  - database: 데이터베이스 이름 (필수)
  - host: DB 호스트 (선택, 기본값: localhost)"

예시 2: 새 도구 생성
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"웹 스크래핑 도구를 만들어줘:

기능: 특정 URL의 HTML을 가져와서 파싱
입력:
  - url: 스크래핑할 URL
  - selector: CSS 셀렉터 (선택)
출력: 추출된 텍스트 또는 HTML"

예시 3: 파일 첨부 후 요청
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📎 my_script.py

"이 스크립트를 MCP 도구로 등록해줘.
함수 시그니처를 분석해서 input_schema 자동 생성하고,
tools/ 폴더에 파일 만들어줘."

🎯 핵심 팁:
- 구체적일수록 정확한 도구 생성
- 파라미터 타입과 설명 명시 권장
- 기존 코드 재사용 가능
"""
    }
    
    if topic == "all":
        return f"""
{'='*60}
🚀 Dynamic MCP Tool Registry - 도움말
{'='*60}

{help_content['usage']}

{help_content['register']}

{help_content['examples']}

{'='*60}
💡 더 자세한 내용은 topic 파라미터를 사용하세요:
   - help(topic="usage")
   - help(topic="register")
   - help(topic="examples")
{'='*60}
"""
    elif topic in help_content:
        return f"""
{'='*60}
{help_content[topic]}
{'='*60}
"""
    else:
        return f"❌ 알 수 없는 주제: {topic}\n사용 가능한 주제: usage, register, examples, all"
