# Dynamic MCP Tool Registry# Dynamic MCP Tool Registry Server



🚀 **Hot Reload를 지원하는 동적 MCP 도구 레지스트리 서버**로컬 파일들을 MCP 도구로 동적으로 사용하는 서버입니다.



로컬 Python 스크립트를 MCP 도구로 자동 등록하고, 파일 변경 시 실시간으로 도구를 업데이트합니다.## 특징



## ✨ 주요 기능- 📁 **파일 드롭 = 도구 등록**: `tools/` 디렉토리에 `.tool.yaml` 파일을 드롭하면 자동으로 MCP 도구로 등록됩니다

- 🔄 **자동 리로드**: 파일 수정 시 자동으로 도구가 업데이트됩니다

### 🔄 Hot Reload- 🐍 **멀티 런타임**: Python, JavaScript, Shell 명령어 실행 지원

- ✅ 새 도구 추가 시 **자동 등록** (서버 재시작 불필요)- ⚡ **Zero Configuration**: 복잡한 설정 없이 바로 사용 가능

- ✅ 기존 도구 수정 시 **자동 재로드**

- ✅ 도구 삭제 시 **자동 제거**## 설치

- ✅ MCP `notifications/tools/list_changed` 알림 지원

### 1. 의존성 설치

### 📁 간단한 구조

- YAML 파일로 도구 정의 (`.tool.yaml`)```bash

- Python/JavaScript/Shell 스크립트 실행 지원pip install mcp pyyaml watchdog

- `tools/` 폴더에 파일만 추가하면 끝!```



### 🎯 사용자 친화적### 2. 서버 실행 (개발용)

- `welcome` 도구: 빠른 시작 가이드

- `help` 도구: 상세 사용법 및 예시```bash

- 도구 등록 템플릿 제공python server.py

```

## 📦 설치

## 도구 정의 방법

### 1. 필수 패키지 설치

`tools/` 디렉토리에 `.tool.yaml` 파일을 생성하세요.

```bash

pip install mcp pyyaml watchdog### 예제 1: Python 도구

```

**파일**: `tools/hello.tool.yaml`

### 2. Claude Desktop 설정

```yaml

`C:\Users\USER\AppData\Roaming\Claude\claude_desktop_config.json` 파일 수정:name: hello_world

version: "1.0.0"

```jsondescription: "간단한 인사말을 반환합니다"

{tags:

  "mcpServers": {  - example

    "dynamic-tools-hotreload": {  - greeting

      "command": "C:\\Users\\USER\\AppData\\Local\\Microsoft\\WindowsApps\\python3.12.exe",

      "args": [executor:

        "c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server_hotreload.py"  type: python

      ]  entry: ./hello.py

    }  function: main

  }

}input_schema:

```  type: object

  properties:

**중요**: Claude Desktop을 **종료한 상태**에서 설정 파일을 수정하세요.    name:

      type: string

### 3. Claude Desktop 재시작      description: "인사할 대상의 이름"

  required:

설정을 저장한 후 Claude Desktop을 재시작하면 자동으로 서버가 연결됩니다.    - name

```

## 🚀 빠른 시작

**파일**: `tools/hello.py`

### 1. 환영 메시지 확인

```python

Claude Desktop에서 `welcome` 도구를 호출하면 전체 가이드가 표시됩니다.def main(name: str) -> str:

    return f"안녕하세요, {name}님!"

### 2. 새 도구 등록```



Claude에게 이렇게 요청하세요:### 예제 2: JavaScript 도구



```**파일**: `tools/calculate.tool.yaml`

이 Python 스크립트를 MCP 도구로 등록해줘.

```yaml

tools/ 폴더에 .tool.yaml과 .py 파일 생성해주고,name: calculator

필요한 입력 파라미터도 자동으로 분석해서 만들어줘.description: "간단한 계산을 수행합니다"

```

executor:

**Python 파일을 첨부**하거나 **경로를 제공**하면 Claude가 자동으로:  type: javascript

- `.tool.yaml` 파일 생성  entry: ./calculate.js

- `input_schema` 자동 분석

- 도구 설명 작성input_schema:

- 저장 즉시 Hot Reload로 등록!  type: object

  properties:

### 3. 도구 사용    a:

      type: number

파일을 저장하면 **즉시** Claude Desktop에서 새 도구를 사용할 수 있습니다.    b:

      type: number

## 📚 도구 정의 형식    operation:

      type: string

### YAML 파일 (`.tool.yaml`)      enum: ["add", "subtract", "multiply", "divide"]

  required:

```yaml    - a

name: my_tool    - b

version: 1.0.0    - operation

description: 도구 설명```

tags:

  - category1**파일**: `tools/calculate.js`

  - category2

```javascript

executor:const args = JSON.parse(process.argv[2]);

  type: python  # python, javascript, shellconst { a, b, operation } = args;

  entry: ./my_tool.py

  function: main  # Python 함수 이름let result;

switch (operation) {

input_schema:  case 'add':

  type: object    result = a + b;

  properties:    break;

    param1:  case 'subtract':

      type: string    result = a - b;

      description: 파라미터 설명    break;

    param2:  case 'multiply':

      type: number    result = a * b;

      description: 숫자 파라미터    break;

  required:  case 'divide':

    - param1    result = a / b;

```    break;

}

### Python 스크립트 (`.py`)

console.log(result);

```python```

def main(param1: str, param2: int = 10) -> str:

    """도구 실행 함수"""### 예제 3: Shell 명령어

    result = f"처리 결과: {param1}, {param2}"

    return result**파일**: `tools/disk_usage.tool.yaml`

```

```yaml

## 🔧 기본 제공 도구name: disk_usage

description: "디스크 사용량을 확인합니다"

| 도구 | 설명 |

|------|------|executor:

| `welcome` | 환영 메시지 및 빠른 시작 가이드 |  type: shell

| `help` | 상세 사용법, 도구 등록 방법, 예시 |  command: "df -h {path}"

| `hello_world` | 간단한 인사 도구 (예시) |

| `text_analyzer` | 텍스트 분석 (단어 수, 빈도 등) |input_schema:

  type: object

## 📖 예시  properties:

    path:

### 기존 스크립트 등록      type: string

      description: "확인할 경로"

```      default: "/"

C:\Covenant\Docker_app\MySQL\DB_mySQL_Pivot_시각화.py를 ```

MCP 도구로 등록해줘.

## Claude Desktop에 서버 추가

도구 이름: mysql_pivot_visualizer

설명: MySQL 데이터를 피벗하고 시각화하는 도구### Windows

입력 파라미터:

  - query: SQL 쿼리 (필수)`%APPDATA%\Claude\claude_desktop_config.json` 파일을 편집:

  - database: 데이터베이스 이름 (필수)

  - host: DB 호스트 (선택, 기본값: localhost)```json

```{

  "mcpServers": {

### 새 도구 생성    "dynamic-tools": {

      "command": "python",

```      "args": [

웹 스크래핑 도구를 만들어줘:        "c:\\Covenant\\Docker_app\\MCP_Dynamic\\mcp-dynamic-server\\server.py"

      ]

기능: 특정 URL의 HTML을 가져와서 파싱    }

입력:  }

  - url: 스크래핑할 URL}

  - selector: CSS 셀렉터 (선택)```

출력: 추출된 텍스트 또는 HTML

```### macOS/Linux



## 🛠️ 프로젝트 구조`~/Library/Application Support/Claude/claude_desktop_config.json` 파일을 편집:



``````json

MCP_Dynamic/{

├── mcp-dynamic-server/           # 메인 서버 디렉토리  "mcpServers": {

│   ├── server_hotreload.py       # Hot Reload 서버 (최신)    "dynamic-tools": {

│   ├── tools/                    # 도구 정의 및 스크립트      "command": "python3",

│   │   ├── welcome.tool.yaml     # 환영 메시지 도구      "args": [

│   │   ├── welcome.py        "/path/to/mcp-dynamic-server/server.py"

│   │   ├── help.tool.yaml        # 도움말 도구      ]

│   │   ├── help.py    }

│   │   ├── hello.tool.yaml       # 예시 도구  }

│   │   ├── hello.py}

│   │   ├── text_analyzer.tool.yaml```

│   │   └── text_analyzer.py

│   └── mcp-dynamic-server-hotreload.log  # 서버 로그## 사용 방법

├── archive/                      # 레거시 파일 보관

├── requirements.txt              # Python 패키지 목록1. Claude Desktop을 재시작하세요

└── README.md                     # 이 파일2. Claude에게 물어보세요: "사용 가능한 도구가 뭐야?"

```3. 등록된 도구들을 볼 수 있습니다

4. `tools/` 디렉토리에 새 `.tool.yaml` 파일을 추가하면 자동으로 등록됩니다

## 🔍 로그 확인

## 도구 스키마 상세

서버 동작을 확인하려면 로그 파일을 확인하세요:

### 필수 필드

```powershell

# 실시간 로그 모니터링- `name`: 도구의 고유 이름 (영문, 밑줄, 숫자만)

Get-Content mcp-dynamic-server\mcp-dynamic-server-hotreload.log -Wait- `description`: 도구에 대한 설명

- `executor`: 실행 방식 정의

# 최근 20줄 확인- `input_schema`: JSON Schema 형식의 입력 스키마

Get-Content mcp-dynamic-server\mcp-dynamic-server-hotreload.log -Tail 20

```### executor 타입



### 주요 로그 메시지#### Python



``````yaml

[START] Dynamic MCP Tool Registry Server (Hot Reload v2.0) 시작executor:

[OK] 도구 등록 완료: welcome  type: python

[WATCH] 파일 감시 시작  entry: ./script.py      # Python 파일 경로 (상대/절대)

[NEW] 새 도구 파일 감지: tools/new_tool.tool.yaml  function: main          # 호출할 함수명 (기본값: main)

[NOTIFY] MCP tools/list_changed 알림 전송 완료!  venv: ./venv            # 가상환경 경로 (선택)

[READY] STDIO 서버 연결됨```

```

#### JavaScript

## ⚙️ 고급 설정

```yaml

### 지원하는 실행 타입executor:

  type: javascript

#### Python  entry: ./script.js      # JS 파일 경로

```yaml  runtime: node           # node|deno|bun (기본값: node)

executor:```

  type: python

  entry: ./script.py#### Shell

  function: main

``````yaml

executor:

#### JavaScript (Node.js)  type: shell

```yaml  command: "echo {message}"  # {변수명}으로 인자 치환

executor:  shell: bash                # bash|zsh|powershell (선택)

  type: javascript```

  entry: ./script.js

```## 로깅



#### Shell서버는 다음 위치에 로그를 남깁니다:

```yaml

executor:- `mcp-dynamic-server.log` (현재 디렉토리)

  type: shell- 콘솔 출력 (stderr)

  command: "echo {arg1} {arg2}"

```## 문제 해결



### 디바운스 (Debounce)### 도구가 등록되지 않을 때



파일 저장 시 중복 이벤트를 방지하기 위해 0.5초 디바운스가 적용됩니다.1. `.tool.yaml` 파일이 `tools/` 디렉토리에 있는지 확인

2. YAML 문법이 올바른지 확인

## 🐛 문제 해결3. 로그 파일 확인: `mcp-dynamic-server.log`



### 도구가 인식되지 않음### 도구 실행이 안 될 때



1. **로그 확인**: `mcp-dynamic-server-hotreload.log`에서 오류 확인1. Python 스크립트 경로가 올바른지 확인 (상대 경로는 `.tool.yaml` 파일 기준)

2. **YAML 문법**: `.tool.yaml` 파일 문법 확인2. 함수명이 정확한지 확인

3. **파일 경로**: `entry` 경로가 올바른지 확인3. 필수 인자가 모두 전달되었는지 확인

4. **Claude Desktop 재시작**: 처음 연결 시에는 재시작 필요

### Claude Desktop에서 도구가 안 보일 때

### Hot Reload가 작동하지 않음

1. Claude Desktop을 완전히 종료하고 재시작

1. **로그에서 `[WATCH]` 확인**: 파일 감시자가 시작되었는지 확인2. `claude_desktop_config.json` 파일 경로가 올바른지 확인

2. **`[NOTIFY]` 메시지 확인**: MCP 알림이 전송되는지 확인3. JSON 문법 오류가 없는지 확인

3. **파일 이름**: `*.tool.yaml` 또는 `*.tool.yml` 형식인지 확인

## 라이선스

### MCP 알림 실패

MIT License

```

[NOTIFY] 아직 클라이언트 세션이 없습니다 (연결 전)## 기여

```

→ 정상입니다. Claude Desktop 연결 전에는 알림을 보낼 수 없습니다.이슈와 PR을 환영합니다!


## 📝 개발 히스토리

- **v2.0**: Hot Reload + MCP notifications/tools/list_changed 알림
- **v1.0**: FastMCP 기반 기본 구현 (레거시)

## 🤝 기여

도구 등록 예시나 개선 사항이 있으면 이슈를 열어주세요!

## 📄 라이선스

MIT License

---

**Made with ❤️ for Claude Desktop MCP**
