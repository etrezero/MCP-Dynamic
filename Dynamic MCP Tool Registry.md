# 🚀 Dynamic MCP Tool Registry - 구현 명세서

> **Project Codename**: `mcp-dynamic-registry`  
> **Author**: Covenant Seo  
> **Created**: 2025-02-04  
> **Target**: Rust + Python MCP Server with Dynamic Tool Discovery

---

## 📋 목차

1. [프로젝트 개요](#1-프로젝트-개요)
2. [시스템 아키텍처](#2-시스템-아키텍처)
3. [프로젝트 구조](#3-프로젝트-구조)
4. [Phase 1: Rust Core Engine](#4-phase-1-rust-core-engine)
5. [Phase 2: MCP Server Integration](#5-phase-2-mcp-server-integration)
6. [Phase 3: Multi-Runtime Executor](#6-phase-3-multi-runtime-executor)
7. [Phase 4: Intelligent Discovery](#7-phase-4-intelligent-discovery)
8. [Phase 5: CLI & Management](#8-phase-5-cli--management)
9. [테스트 요구사항](#9-테스트-요구사항)
10. [배포 및 패키징](#10-배포-및-패키징)

---

## 1. 프로젝트 개요

### 1.1 핵심 목표

파일 시스템 기반의 동적 MCP 도구 레지스트리 시스템 구축. 사용자가 지정된 디렉토리에 도구 정의 파일(`.tool.yaml`)을 드롭하면 자동으로 MCP 서버에 도구로 등록되어 즉시 사용 가능하게 만든다.

### 1.2 핵심 가치

```
파일 드롭 = 도구 등록 (Zero Configuration)
```

### 1.3 기술 스택

| 구분 | 기술 | 버전 |
|------|------|------|
| Core Engine | Rust | 1.75+ |
| Search Engine | Tantivy | 0.22+ |
| File Watcher | notify | 6.0+ |
| Async Runtime | Tokio | 1.35+ |
| MCP Protocol | mcp-rust-sdk 또는 자체 구현 | latest |
| Python Runtime | PyO3 / subprocess | 0.20+ |
| JS Runtime | deno_core 또는 subprocess | - |
| CLI | clap | 4.4+ |
| Config | serde + serde_yaml | 1.0+ |

### 1.4 성능 목표

| 메트릭 | 목표값 |
|--------|--------|
| 초기 스캔 (10,000 파일) | < 500ms |
| 파일 변경 → 등록 | < 10ms |
| 도구 검색 (자연어) | < 5ms |
| 도구 목록 반환 | < 1ms |
| 메모리 사용량 (1,000 도구) | < 100MB |

---

## 2. 시스템 아키텍처

### 2.1 고수준 아키텍처

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     Dynamic MCP Tool Registry                           │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐  │
│  │   FileSystemWatcher   │    │   ToolIndexer      │    │   McpServer        │  │
│  │   (notify crate)      │───▶│   (Tantivy)        │───▶│   (JSON-RPC)       │  │
│  └──────────────────┘    └──────────────────┘    └──────────────────┘  │
│           │                       │                       │             │
│           ▼                       ▼                       ▼             │
│  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐  │
│  │   ToolParser          │    │   ToolCache          │    │   ExecutorPool     │  │
│  │   (YAML/JSON/TOML)    │    │   (DashMap)          │    │   (Py/JS/Rust/HTTP)│  │
│  └──────────────────┘    └──────────────────┘    └──────────────────┘  │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    Event Bus (broadcast channel)                 │   │
│  │   ToolRegistered | ToolUnregistered | ToolUpdated | Error        │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 데이터 흐름

```
1. 파일 생성/수정/삭제 감지 (notify)
          │
          ▼
2. 도구 정의 파일 파싱 (serde_yaml)
          │
          ▼
3. 스키마 검증 (jsonschema)
          │
          ▼
4. 인메모리 캐시 업데이트 (DashMap)
          │
          ▼
5. 검색 인덱스 업데이트 (Tantivy)
          │
          ▼
6. 이벤트 브로드캐스트 (tokio::broadcast)
          │
          ▼
7. MCP 클라이언트에 tools/list_changed 알림
```

---

## 3. 프로젝트 구조

### 3.1 디렉토리 구조

```
mcp-dynamic-registry/
├── Cargo.toml                      # 워크스페이스 정의
├── Cargo.lock
├── README.md
├── LICENSE
├── .github/
│   └── workflows/
│       ├── ci.yml                  # CI 파이프라인
│       └── release.yml             # 릴리즈 자동화
│
├── crates/
│   ├── mcp-registry-core/          # 핵심 라이브러리
│   │   ├── Cargo.toml
│   │   └── src/
│   │       ├── lib.rs
│   │       ├── registry.rs         # DynamicToolRegistry
│   │       ├── watcher.rs          # FileSystemWatcher
│   │       ├── indexer.rs          # ToolIndexer (Tantivy)
│   │       ├── parser.rs           # ToolParser
│   │       ├── cache.rs            # ToolCache
│   │       ├── events.rs           # Event definitions
│   │       ├── error.rs            # Error types
│   │       └── types/
│   │           ├── mod.rs
│   │           ├── tool.rs         # ToolDefinition
│   │           ├── executor.rs     # ExecutorConfig
│   │           └── schema.rs       # JSON Schema types
│   │
│   ├── mcp-executor/               # 멀티 런타임 실행기
│   │   ├── Cargo.toml
│   │   └── src/
│   │       ├── lib.rs
│   │       ├── pool.rs             # ExecutorPool
│   │       ├── python.rs           # PythonExecutor
│   │       ├── javascript.rs       # JavaScriptExecutor
│   │       ├── rust_dylib.rs       # RustDylibExecutor
│   │       ├── shell.rs            # ShellExecutor
│   │       └── http.rs             # HttpExecutor
│   │
│   ├── mcp-server/                 # MCP 서버 구현
│   │   ├── Cargo.toml
│   │   └── src/
│   │       ├── lib.rs
│   │       ├── server.rs           # DynamicMcpServer
│   │       ├── protocol.rs         # MCP Protocol handlers
│   │       ├── transport/
│   │       │   ├── mod.rs
│   │       │   ├── stdio.rs        # STDIO transport
│   │       │   └── sse.rs          # SSE transport
│   │       └── handlers/
│   │           ├── mod.rs
│   │           ├── tools.rs        # tools/* handlers
│   │           └── resources.rs    # resources/* handlers
│   │
│   └── mcp-cli/                    # CLI 도구
│       ├── Cargo.toml
│       └── src/
│           ├── main.rs
│           ├── commands/
│           │   ├── mod.rs
│           │   ├── serve.rs        # 서버 시작
│           │   ├── scan.rs         # 수동 스캔
│           │   ├── list.rs         # 도구 목록
│           │   ├── search.rs       # 도구 검색
│           │   ├── validate.rs     # 도구 검증
│           │   └── init.rs         # 새 도구 생성
│           └── config.rs           # CLI 설정
│
├── python/                         # Python 유틸리티
│   ├── pyproject.toml
│   └── mcp_tools/
│       ├── __init__.py
│       ├── decorators.py           # @auto_register
│       └── schema_gen.py           # 스키마 자동 생성
│
├── examples/                       # 예제 도구들
│   ├── tools/
│   │   ├── hello_world.tool.yaml
│   │   ├── hello_world.py
│   │   ├── calculator.tool.yaml
│   │   ├── calculator.py
│   │   └── finance/
│   │       ├── stock_price.tool.yaml
│   │       └── stock_price.py
│   └── composite/
│       └── market_report.tool.yaml
│
├── tests/
│   ├── integration/
│   │   ├── test_registry.rs
│   │   ├── test_watcher.rs
│   │   └── test_mcp_server.rs
│   └── fixtures/
│       └── tools/
│
└── docs/
    ├── TOOL_SPEC.md                # 도구 정의 스펙
    ├── API.md                      # API 문서
    └── EXAMPLES.md                 # 사용 예제
```

### 3.2 Cargo.toml (Workspace)

```toml
[workspace]
resolver = "2"
members = [
    "crates/mcp-registry-core",
    "crates/mcp-executor",
    "crates/mcp-server",
    "crates/mcp-cli",
]

[workspace.package]
version = "0.1.0"
edition = "2021"
authors = ["Covenant Seo"]
license = "MIT"
repository = "https://github.com/covenantse/mcp-dynamic-registry"

[workspace.dependencies]
# Async
tokio = { version = "1.35", features = ["full"] }
async-trait = "0.1"
futures = "0.3"

# Serialization
serde = { version = "1.0", features = ["derive"] }
serde_json = "1.0"
serde_yaml = "0.9"
toml = "0.8"

# File system
notify = "6.1"
walkdir = "2.4"
globset = "0.4"

# Search
tantivy = "0.22"

# Concurrency
dashmap = "5.5"
parking_lot = "0.12"
crossbeam-channel = "0.5"

# Error handling
thiserror = "1.0"
anyhow = "1.0"

# Logging
tracing = "0.1"
tracing-subscriber = { version = "0.3", features = ["env-filter"] }

# CLI
clap = { version = "4.4", features = ["derive"] }

# Hashing
blake3 = "1.5"

# HTTP client (for HTTP executor)
reqwest = { version = "0.11", features = ["json"] }

# JSON Schema validation
jsonschema = "0.17"

# Process management
tokio-process = "0.2"

# Dynamic library loading
libloading = "0.8"
```

---

## 4. Phase 1: Rust Core Engine

### 4.1 Task 1.1: 기본 타입 정의

**파일**: `crates/mcp-registry-core/src/types/tool.rs`

```rust
// TODO: 다음 구조체들을 구현하세요

/// 도구 정의 - 파일에서 로드된 도구의 전체 정보
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ToolDefinition {
    /// 고유 도구 이름 (예: "kospi_analyzer")
    pub name: String,
    
    /// 도구 버전 (SemVer)
    pub version: String,
    
    /// 사람이 읽을 수 있는 설명
    pub description: String,
    
    /// 검색용 태그
    pub tags: Vec<String>,
    
    /// 실행 설정
    pub executor: ExecutorConfig,
    
    /// 입력 JSON Schema
    pub input_schema: serde_json::Value,
    
    /// 출력 JSON Schema (선택)
    pub output_schema: Option<serde_json::Value>,
    
    /// 소스 파일 경로
    pub file_path: PathBuf,
    
    /// 파일 해시 (변경 감지용, BLAKE3)
    pub file_hash: String,
    
    /// 마지막 수정 시간
    pub last_modified: SystemTime,
    
    /// 메타데이터
    pub meta: ToolMetadata,
}

/// 실행기 설정 - 도구가 어떻게 실행되는지 정의
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ExecutorConfig {
    /// Python 스크립트 실행
    Python {
        entry: String,           // 진입점 파일 (예: "analyzer.py")
        venv: Option<String>,    // 가상환경 경로 (선택)
        function: Option<String>, // 호출할 함수명 (기본: "main")
    },
    
    /// JavaScript/TypeScript 실행
    JavaScript {
        entry: String,
        runtime: JsRuntime,      // node | deno | bun
    },
    
    /// Rust 동적 라이브러리
    Rust {
        dylib: String,           // .so/.dll/.dylib 경로
        symbol: Option<String>,  // 심볼명 (기본: "mcp_tool_entry")
    },
    
    /// Shell 명령어
    Shell {
        command: String,
        shell: Option<String>,   // bash | zsh | powershell
    },
    
    /// HTTP 엔드포인트 호출
    Http {
        endpoint: String,
        method: HttpMethod,
        headers: Option<HashMap<String, String>>,
        timeout_ms: Option<u64>,
    },
}

/// JavaScript 런타임 종류
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum JsRuntime {
    Node,
    Deno,
    Bun,
}

/// HTTP 메서드
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum HttpMethod {
    Get,
    Post,
    Put,
    Patch,
    Delete,
}

/// 도구 메타데이터
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ToolMetadata {
    pub author: Option<String>,
    pub created: Option<String>,
    pub hot_reload: bool,           // 핫 리로드 지원 여부
    pub cache_ttl: Option<u64>,     // 캐시 TTL (초)
    pub timeout_ms: Option<u64>,    // 실행 타임아웃
    pub max_concurrent: Option<u32>, // 최대 동시 실행 수
}

/// 도구 실행 메트릭
#[derive(Debug, Default)]
pub struct ToolMetrics {
    pub invocation_count: AtomicU64,
    pub success_count: AtomicU64,
    pub error_count: AtomicU64,
    pub total_latency_ms: AtomicU64,
    pub last_invoked: AtomicI64,
}

impl ToolMetrics {
    pub fn record_success(&self, latency_ms: u64) {
        self.invocation_count.fetch_add(1, Ordering::Relaxed);
        self.success_count.fetch_add(1, Ordering::Relaxed);
        self.total_latency_ms.fetch_add(latency_ms, Ordering::Relaxed);
        self.last_invoked.store(
            SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs() as i64,
            Ordering::Relaxed
        );
    }
    
    pub fn record_error(&self) {
        self.invocation_count.fetch_add(1, Ordering::Relaxed);
        self.error_count.fetch_add(1, Ordering::Relaxed);
    }
    
    pub fn avg_latency_ms(&self) -> f64 {
        let count = self.success_count.load(Ordering::Relaxed);
        if count == 0 { return 0.0; }
        self.total_latency_ms.load(Ordering::Relaxed) as f64 / count as f64
    }
    
    pub fn success_rate(&self) -> f64 {
        let total = self.invocation_count.load(Ordering::Relaxed);
        if total == 0 { return 1.0; }
        self.success_count.load(Ordering::Relaxed) as f64 / total as f64
    }
}
```

**검증 포인트**:
- [ ] 모든 필드에 적절한 Serialize/Deserialize 구현
- [ ] ExecutorConfig의 각 variant가 올바르게 태그 기반 역직렬화 되는지 테스트
- [ ] ToolMetrics가 thread-safe한지 확인

---

### 4.2 Task 1.2: 파일 파서 구현

**파일**: `crates/mcp-registry-core/src/parser.rs`

```rust
// TODO: ToolParser 구현

use crate::types::{ToolDefinition, ExecutorConfig};
use std::path::Path;
use thiserror::Error;

#[derive(Error, Debug)]
pub enum ParseError {
    #[error("파일을 읽을 수 없음: {0}")]
    IoError(#[from] std::io::Error),
    
    #[error("YAML 파싱 실패: {0}")]
    YamlError(#[from] serde_yaml::Error),
    
    #[error("JSON 파싱 실패: {0}")]
    JsonError(#[from] serde_json::Error),
    
    #[error("TOML 파싱 실패: {0}")]
    TomlError(#[from] toml::de::Error),
    
    #[error("지원하지 않는 파일 형식: {0}")]
    UnsupportedFormat(String),
    
    #[error("스키마 검증 실패: {0}")]
    SchemaValidation(String),
    
    #[error("필수 필드 누락: {0}")]
    MissingField(String),
}

pub struct ToolParser {
    /// JSON Schema 검증기 (선택적)
    schema_validator: Option<jsonschema::JSONSchema>,
}

impl ToolParser {
    /// 새 파서 생성
    pub fn new() -> Self {
        Self {
            schema_validator: Self::load_tool_schema(),
        }
    }
    
    /// 도구 정의 스키마 로드
    fn load_tool_schema() -> Option<jsonschema::JSONSchema> {
        // 내장된 도구 정의 스키마를 로드
        let schema_json = include_str!("../schemas/tool_definition.json");
        let schema: serde_json::Value = serde_json::from_str(schema_json).ok()?;
        jsonschema::JSONSchema::compile(&schema).ok()
    }
    
    /// 파일 경로에서 도구 정의 파싱
    /// 
    /// 지원 형식: .yaml, .yml, .json, .toml
    pub fn parse_file(&self, path: &Path) -> Result<ToolDefinition, ParseError> {
        // 1. 파일 확장자로 형식 결정
        let extension = path.extension()
            .and_then(|e| e.to_str())
            .ok_or_else(|| ParseError::UnsupportedFormat("확장자 없음".into()))?;
        
        // 2. 파일 내용 읽기
        let content = std::fs::read_to_string(path)?;
        
        // 3. 파일 해시 계산 (BLAKE3)
        let file_hash = blake3::hash(content.as_bytes()).to_hex().to_string();
        
        // 4. 형식에 따라 파싱
        let mut tool: ToolDefinition = match extension.to_lowercase().as_str() {
            "yaml" | "yml" => serde_yaml::from_str(&content)?,
            "json" => serde_json::from_str(&content)?,
            "toml" => toml::from_str(&content)?,
            ext => return Err(ParseError::UnsupportedFormat(ext.to_string())),
        };
        
        // 5. 메타데이터 보강
        tool.file_path = path.to_path_buf();
        tool.file_hash = file_hash;
        tool.last_modified = std::fs::metadata(path)?.modified()?;
        
        // 6. 상대 경로를 절대 경로로 변환 (executor entry)
        self.resolve_executor_paths(&mut tool, path)?;
        
        // 7. 스키마 검증 (옵션)
        if let Some(validator) = &self.schema_validator {
            let tool_json = serde_json::to_value(&tool)?;
            if let Err(errors) = validator.validate(&tool_json) {
                let error_msgs: Vec<String> = errors
                    .map(|e| e.to_string())
                    .collect();
                return Err(ParseError::SchemaValidation(error_msgs.join("; ")));
            }
        }
        
        Ok(tool)
    }
    
    /// 실행기 경로를 절대 경로로 변환
    fn resolve_executor_paths(&self, tool: &mut ToolDefinition, base_path: &Path) -> Result<(), ParseError> {
        let base_dir = base_path.parent().unwrap_or(Path::new("."));
        
        match &mut tool.executor {
            ExecutorConfig::Python { entry, venv, .. } => {
                *entry = self.resolve_path(base_dir, entry);
                if let Some(v) = venv {
                    *v = self.resolve_path(base_dir, v);
                }
            }
            ExecutorConfig::JavaScript { entry, .. } => {
                *entry = self.resolve_path(base_dir, entry);
            }
            ExecutorConfig::Rust { dylib, .. } => {
                *dylib = self.resolve_path(base_dir, dylib);
            }
            ExecutorConfig::Shell { .. } | ExecutorConfig::Http { .. } => {
                // 경로 변환 불필요
            }
        }
        
        Ok(())
    }
    
    fn resolve_path(&self, base: &Path, path: &str) -> String {
        let p = Path::new(path);
        if p.is_absolute() {
            path.to_string()
        } else {
            base.join(p).to_string_lossy().to_string()
        }
    }
    
    /// 도구 파일 패턴 매칭
    pub fn is_tool_file(path: &Path) -> bool {
        let file_name = match path.file_name().and_then(|n| n.to_str()) {
            Some(name) => name,
            None => return false,
        };
        
        // 패턴 목록
        let patterns = [
            ".tool.yaml",
            ".tool.yml",
            ".tool.json",
            ".tool.toml",
        ];
        
        // tool.yaml, mcp-tool.yaml 등 특수 파일명
        let special_names = [
            "tool.yaml",
            "tool.yml",
            "mcp-tool.yaml",
            "mcp-tool.yml",
        ];
        
        patterns.iter().any(|p| file_name.ends_with(p)) ||
        special_names.iter().any(|n| file_name == *n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_parse_yaml_tool() {
        let yaml = r#"
            name: test_tool
            version: "1.0.0"
            description: "테스트 도구"
            tags: ["test"]
            executor:
              type: python
              entry: "./test.py"
            input_schema:
              type: object
              properties:
                input:
                  type: string
        "#;
        
        // 임시 파일 생성 후 파싱 테스트
        // TODO: 테스트 구현
    }
    
    #[test]
    fn test_is_tool_file() {
        assert!(ToolParser::is_tool_file(Path::new("analyzer.tool.yaml")));
        assert!(ToolParser::is_tool_file(Path::new("tool.yaml")));
        assert!(ToolParser::is_tool_file(Path::new("mcp-tool.yml")));
        assert!(!ToolParser::is_tool_file(Path::new("readme.md")));
        assert!(!ToolParser::is_tool_file(Path::new("script.py")));
    }
}
```

**구현 요구사항**:
1. YAML, JSON, TOML 세 가지 형식 모두 지원
2. 파일 해시는 BLAKE3 사용 (빠르고 안전)
3. 상대 경로는 도구 파일 기준으로 절대 경로 변환
4. JSON Schema 검증은 선택적으로 적용

---

### 4.3 Task 1.3: 파일 시스템 감시자 구현

**파일**: `crates/mcp-registry-core/src/watcher.rs`

```rust
// TODO: FileSystemWatcher 구현

use notify::{
    Config, Event, EventKind, RecommendedWatcher, RecursiveMode, Watcher,
    event::{CreateKind, ModifyKind, RemoveKind},
};
use std::path::PathBuf;
use std::time::Duration;
use tokio::sync::mpsc;
use tracing::{debug, error, info, warn};

/// 파일 시스템 이벤트
#[derive(Debug, Clone)]
pub enum FsEvent {
    /// 새 도구 파일 생성됨
    Created(PathBuf),
    /// 도구 파일 수정됨
    Modified(PathBuf),
    /// 도구 파일 삭제됨
    Removed(PathBuf),
    /// 감시 에러
    Error(String),
}

/// 파일 시스템 감시자
pub struct FileSystemWatcher {
    /// 내부 감시자
    watcher: RecommendedWatcher,
    /// 감시 중인 경로들
    watched_paths: Vec<PathBuf>,
    /// 이벤트 수신 채널
    event_rx: mpsc::Receiver<FsEvent>,
}

impl FileSystemWatcher {
    /// 새 감시자 생성
    /// 
    /// # Arguments
    /// * `paths` - 감시할 디렉토리 경로 목록
    /// * `debounce_ms` - 이벤트 디바운스 시간 (밀리초)
    pub fn new(paths: Vec<PathBuf>, debounce_ms: u64) -> Result<Self, notify::Error> {
        let (event_tx, event_rx) = mpsc::channel(1024);
        
        // notify 설정
        let config = Config::default()
            .with_poll_interval(Duration::from_millis(100))
            .with_compare_contents(false);  // 성능을 위해 내용 비교 비활성화
        
        let tx = event_tx.clone();
        let watcher = RecommendedWatcher::new(
            move |res: Result<Event, notify::Error>| {
                match res {
                    Ok(event) => {
                        if let Some(fs_event) = Self::convert_event(&event) {
                            // 비동기 채널에 전송 (blocking)
                            let _ = tx.blocking_send(fs_event);
                        }
                    }
                    Err(e) => {
                        error!("파일 감시 에러: {}", e);
                        let _ = tx.blocking_send(FsEvent::Error(e.to_string()));
                    }
                }
            },
            config,
        )?;
        
        let mut fs_watcher = Self {
            watcher,
            watched_paths: Vec::new(),
            event_rx,
        };
        
        // 경로 감시 시작
        for path in paths {
            fs_watcher.watch_path(&path)?;
        }
        
        Ok(fs_watcher)
    }
    
    /// 경로 감시 추가
    pub fn watch_path(&mut self, path: &PathBuf) -> Result<(), notify::Error> {
        info!("감시 시작: {:?}", path);
        self.watcher.watch(path, RecursiveMode::Recursive)?;
        self.watched_paths.push(path.clone());
        Ok(())
    }
    
    /// 경로 감시 중지
    pub fn unwatch_path(&mut self, path: &PathBuf) -> Result<(), notify::Error> {
        info!("감시 중지: {:?}", path);
        self.watcher.unwatch(path)?;
        self.watched_paths.retain(|p| p != path);
        Ok(())
    }
    
    /// 이벤트 수신 (async)
    pub async fn recv(&mut self) -> Option<FsEvent> {
        self.event_rx.recv().await
    }
    
    /// notify 이벤트를 FsEvent로 변환
    fn convert_event(event: &Event) -> Option<FsEvent> {
        // 도구 파일만 필터링
        let tool_paths: Vec<PathBuf> = event.paths.iter()
            .filter(|p| crate::parser::ToolParser::is_tool_file(p))
            .cloned()
            .collect();
        
        if tool_paths.is_empty() {
            return None;
        }
        
        // 첫 번째 경로만 처리 (보통 하나)
        let path = tool_paths.into_iter().next()?;
        
        match &event.kind {
            EventKind::Create(CreateKind::File) => {
                debug!("파일 생성: {:?}", path);
                Some(FsEvent::Created(path))
            }
            EventKind::Modify(ModifyKind::Data(_)) |
            EventKind::Modify(ModifyKind::Any) => {
                debug!("파일 수정: {:?}", path);
                Some(FsEvent::Modified(path))
            }
            EventKind::Remove(RemoveKind::File) => {
                debug!("파일 삭제: {:?}", path);
                Some(FsEvent::Removed(path))
            }
            _ => None,
        }
    }
    
    /// 감시 중인 경로 목록 반환
    pub fn watched_paths(&self) -> &[PathBuf] {
        &self.watched_paths
    }
}

/// 디바운서 - 연속 이벤트 병합
pub struct EventDebouncer {
    pending: dashmap::DashMap<PathBuf, (FsEvent, std::time::Instant)>,
    debounce_duration: Duration,
}

impl EventDebouncer {
    pub fn new(debounce_ms: u64) -> Self {
        Self {
            pending: dashmap::DashMap::new(),
            debounce_duration: Duration::from_millis(debounce_ms),
        }
    }
    
    /// 이벤트 추가 (디바운스 적용)
    pub fn push(&self, event: FsEvent) {
        let path = match &event {
            FsEvent::Created(p) | FsEvent::Modified(p) | FsEvent::Removed(p) => p.clone(),
            FsEvent::Error(_) => return,
        };
        
        self.pending.insert(path, (event, std::time::Instant::now()));
    }
    
    /// 디바운스 시간이 지난 이벤트 반환
    pub fn drain_ready(&self) -> Vec<FsEvent> {
        let now = std::time::Instant::now();
        let mut ready = Vec::new();
        
        self.pending.retain(|_, (event, timestamp)| {
            if now.duration_since(*timestamp) >= self.debounce_duration {
                ready.push(event.clone());
                false  // 제거
            } else {
                true   // 유지
            }
        });
        
        ready
    }
}
```

**구현 요구사항**:
1. `notify` 크레이트 사용하여 크로스 플랫폼 지원
2. 도구 파일 패턴(`.tool.yaml` 등)만 필터링
3. 이벤트 디바운싱으로 연속 저장 시 중복 처리 방지
4. 비동기 채널로 이벤트 전달

---

### 4.4 Task 1.4: 검색 인덱서 구현 (Tantivy)

**파일**: `crates/mcp-registry-core/src/indexer.rs`

```rust
// TODO: ToolIndexer 구현 (Tantivy 기반)

use tantivy::{
    collector::TopDocs,
    query::QueryParser,
    schema::*,
    Index, IndexReader, IndexWriter, TantivyError,
    doc,
};
use crate::types::ToolDefinition;
use std::sync::Arc;
use parking_lot::RwLock;

/// Tantivy 기반 도구 검색 인덱서
pub struct ToolIndexer {
    index: Index,
    reader: IndexReader,
    writer: Arc<RwLock<IndexWriter>>,
    schema: Schema,
    
    // 필드 참조
    field_name: Field,
    field_description: Field,
    field_tags: Field,
    field_path: Field,
}

impl ToolIndexer {
    /// 새 인덱서 생성 (인메모리)
    pub fn new_in_memory() -> Result<Self, TantivyError> {
        let schema = Self::build_schema();
        let index = Index::create_in_ram(schema.clone());
        
        let reader = index.reader_builder()
            .reload_policy(tantivy::ReloadPolicy::OnCommit)
            .try_into()?;
        
        let writer = index.writer(50_000_000)?; // 50MB 버퍼
        
        Ok(Self {
            index,
            reader,
            writer: Arc::new(RwLock::new(writer)),
            field_name: schema.get_field("name").unwrap(),
            field_description: schema.get_field("description").unwrap(),
            field_tags: schema.get_field("tags").unwrap(),
            field_path: schema.get_field("path").unwrap(),
            schema,
        })
    }
    
    /// 디스크 기반 인덱서 생성
    pub fn new_on_disk(path: &std::path::Path) -> Result<Self, TantivyError> {
        let schema = Self::build_schema();
        
        let index = if path.exists() {
            Index::open_in_dir(path)?
        } else {
            std::fs::create_dir_all(path)?;
            Index::create_in_dir(path, schema.clone())?
        };
        
        let reader = index.reader_builder()
            .reload_policy(tantivy::ReloadPolicy::OnCommit)
            .try_into()?;
        
        let writer = index.writer(50_000_000)?;
        
        Ok(Self {
            index,
            reader,
            writer: Arc::new(RwLock::new(writer)),
            field_name: schema.get_field("name").unwrap(),
            field_description: schema.get_field("description").unwrap(),
            field_tags: schema.get_field("tags").unwrap(),
            field_path: schema.get_field("path").unwrap(),
            schema,
        })
    }
    
    /// 스키마 정의
    fn build_schema() -> Schema {
        let mut schema_builder = Schema::builder();
        
        // 텍스트 필드 옵션 (인덱싱 + 저장)
        let text_options = TextOptions::default()
            .set_indexing_options(
                TextFieldIndexing::default()
                    .set_tokenizer("default")
                    .set_index_option(IndexRecordOption::WithFreqsAndPositions)
            )
            .set_stored();
        
        schema_builder.add_text_field("name", text_options.clone());
        schema_builder.add_text_field("description", text_options.clone());
        schema_builder.add_text_field("tags", text_options.clone());
        schema_builder.add_text_field("path", STORED);  // 저장만, 인덱싱 안함
        
        schema_builder.build()
    }
    
    /// 도구 인덱싱
    pub fn index_tool(&self, tool: &ToolDefinition) -> Result<(), TantivyError> {
        let mut writer = self.writer.write();
        
        // 기존 문서 삭제 (이름 기준)
        let name_term = tantivy::Term::from_field_text(self.field_name, &tool.name);
        writer.delete_term(name_term);
        
        // 새 문서 추가
        let doc = doc!(
            self.field_name => tool.name.clone(),
            self.field_description => tool.description.clone(),
            self.field_tags => tool.tags.join(" "),
            self.field_path => tool.file_path.to_string_lossy().to_string(),
        );
        
        writer.add_document(doc)?;
        writer.commit()?;
        
        Ok(())
    }
    
    /// 여러 도구 일괄 인덱싱 (초기 로딩용)
    pub fn bulk_index(&self, tools: &[ToolDefinition]) -> Result<(), TantivyError> {
        let mut writer = self.writer.write();
        
        for tool in tools {
            let doc = doc!(
                self.field_name => tool.name.clone(),
                self.field_description => tool.description.clone(),
                self.field_tags => tool.tags.join(" "),
                self.field_path => tool.file_path.to_string_lossy().to_string(),
            );
            writer.add_document(doc)?;
        }
        
        writer.commit()?;
        Ok(())
    }
    
    /// 도구 삭제
    pub fn remove_tool(&self, name: &str) -> Result<(), TantivyError> {
        let mut writer = self.writer.write();
        let term = tantivy::Term::from_field_text(self.field_name, name);
        writer.delete_term(term);
        writer.commit()?;
        Ok(())
    }
    
    /// 자연어 검색
    /// 
    /// # Arguments
    /// * `query` - 검색 쿼리 (자연어)
    /// * `limit` - 최대 결과 수
    /// 
    /// # Returns
    /// 도구 이름과 점수 목록
    pub fn search(&self, query: &str, limit: usize) -> Result<Vec<(String, f32)>, TantivyError> {
        let searcher = self.reader.searcher();
        
        // 쿼리 파서 (name, description, tags 필드 대상)
        let query_parser = QueryParser::for_index(
            &self.index,
            vec![self.field_name, self.field_description, self.field_tags],
        );
        
        // 쿼리 파싱 (에러 시 빈 결과)
        let query = match query_parser.parse_query(query) {
            Ok(q) => q,
            Err(_) => return Ok(vec![]),
        };
        
        // 검색 실행
        let top_docs = searcher.search(&query, &TopDocs::with_limit(limit))?;
        
        // 결과 추출
        let mut results = Vec::new();
        for (score, doc_addr) in top_docs {
            if let Ok(doc) = searcher.doc(doc_addr) {
                if let Some(name) = doc.get_first(self.field_name) {
                    if let Some(name_str) = name.as_text() {
                        results.push((name_str.to_string(), score));
                    }
                }
            }
        }
        
        Ok(results)
    }
    
    /// 태그로 검색
    pub fn search_by_tag(&self, tag: &str, limit: usize) -> Result<Vec<String>, TantivyError> {
        let query = format!("tags:{}", tag);
        let results = self.search(&query, limit)?;
        Ok(results.into_iter().map(|(name, _)| name).collect())
    }
    
    /// 전체 인덱스 초기화
    pub fn clear(&self) -> Result<(), TantivyError> {
        let mut writer = self.writer.write();
        writer.delete_all_documents()?;
        writer.commit()?;
        Ok(())
    }
    
    /// 인덱스된 문서 수
    pub fn doc_count(&self) -> u64 {
        self.reader.searcher().num_docs()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    
    fn create_test_tool(name: &str, desc: &str, tags: Vec<&str>) -> ToolDefinition {
        ToolDefinition {
            name: name.to_string(),
            version: "1.0.0".to_string(),
            description: desc.to_string(),
            tags: tags.into_iter().map(String::from).collect(),
            executor: crate::types::ExecutorConfig::Shell {
                command: "echo test".to_string(),
                shell: None,
            },
            input_schema: serde_json::json!({"type": "object"}),
            output_schema: None,
            file_path: std::path::PathBuf::from("/test"),
            file_hash: "abc123".to_string(),
            last_modified: std::time::SystemTime::now(),
            meta: Default::default(),
        }
    }
    
    #[test]
    fn test_index_and_search() {
        let indexer = ToolIndexer::new_in_memory().unwrap();
        
        let tools = vec![
            create_test_tool("kospi_analyzer", "KOSPI 지수 분석 도구", vec!["finance", "korea"]),
            create_test_tool("nasdaq_tracker", "NASDAQ 추적기", vec!["finance", "usa"]),
            create_test_tool("weather_api", "날씨 API", vec!["weather"]),
        ];
        
        indexer.bulk_index(&tools).unwrap();
        
        // 검색 테스트
        let results = indexer.search("finance", 10).unwrap();
        assert_eq!(results.len(), 2);
        
        let results = indexer.search("KOSPI", 10).unwrap();
        assert_eq!(results.len(), 1);
        assert_eq!(results[0].0, "kospi_analyzer");
    }
    
    #[test]
    fn test_search_by_tag() {
        let indexer = ToolIndexer::new_in_memory().unwrap();
        
        let tool = create_test_tool("test", "test tool", vec!["tag1", "tag2"]);
        indexer.index_tool(&tool).unwrap();
        
        let results = indexer.search_by_tag("tag1", 10).unwrap();
        assert_eq!(results, vec!["test"]);
    }
}
```

**구현 요구사항**:
1. Tantivy 인메모리 인덱스 사용 (선택적으로 디스크 저장 지원)
2. name, description, tags 필드 검색
3. 일괄 인덱싱으로 초기 로딩 최적화
4. 도구 업데이트 시 기존 문서 삭제 후 재인덱싱

---

### 4.5 Task 1.5: 메인 레지스트리 구현

**파일**: `crates/mcp-registry-core/src/registry.rs`

```rust
// TODO: DynamicToolRegistry 핵심 구현

use crate::{
    cache::ToolCache,
    events::{ToolEvent, EventBus},
    indexer::ToolIndexer,
    parser::ToolParser,
    watcher::{FileSystemWatcher, FsEvent, EventDebouncer},
    types::ToolDefinition,
};
use dashmap::DashMap;
use std::path::PathBuf;
use std::sync::Arc;
use tokio::sync::broadcast;
use tracing::{debug, error, info, warn};
use walkdir::WalkDir;
use rayon::prelude::*;

/// 동적 도구 레지스트리 설정
#[derive(Debug, Clone)]
pub struct RegistryConfig {
    /// 감시할 디렉토리 목록
    pub watch_paths: Vec<PathBuf>,
    /// 이벤트 디바운스 시간 (ms)
    pub debounce_ms: u64,
    /// 인덱스 저장 경로 (None이면 인메모리)
    pub index_path: Option<PathBuf>,
    /// 병렬 스캔 시 스레드 수 (0 = 자동)
    pub scan_threads: usize,
}

impl Default for RegistryConfig {
    fn default() -> Self {
        Self {
            watch_paths: vec![],
            debounce_ms: 100,
            index_path: None,
            scan_threads: 0,
        }
    }
}

/// 동적 도구 레지스트리
/// 
/// 파일 시스템의 도구 정의 파일을 자동으로 감지하고 등록하는 핵심 컴포넌트
pub struct DynamicToolRegistry {
    /// 도구 캐시 (O(1) 접근)
    cache: Arc<ToolCache>,
    
    /// 검색 인덱서
    indexer: Arc<ToolIndexer>,
    
    /// 파일 파서
    parser: Arc<ToolParser>,
    
    /// 이벤트 버스
    event_bus: Arc<EventBus>,
    
    /// 설정
    config: RegistryConfig,
}

impl DynamicToolRegistry {
    /// 새 레지스트리 생성 및 초기화
    pub async fn new(config: RegistryConfig) -> Result<Self, RegistryError> {
        info!("동적 도구 레지스트리 초기화 중...");
        
        // 컴포넌트 초기화
        let cache = Arc::new(ToolCache::new());
        let indexer = Arc::new(match &config.index_path {
            Some(path) => ToolIndexer::new_on_disk(path)?,
            None => ToolIndexer::new_in_memory()?,
        });
        let parser = Arc::new(ToolParser::new());
        let event_bus = Arc::new(EventBus::new(1024));
        
        let registry = Self {
            cache,
            indexer,
            parser,
            event_bus,
            config,
        };
        
        // 초기 전체 스캔
        registry.full_scan().await?;
        
        info!(
            "레지스트리 초기화 완료: {} 도구 로드됨",
            registry.cache.len()
        );
        
        Ok(registry)
    }
    
    /// 전체 디렉토리 스캔 (병렬)
    pub async fn full_scan(&self) -> Result<usize, RegistryError> {
        let start = std::time::Instant::now();
        
        // 1. 모든 도구 파일 경로 수집
        let tool_files: Vec<PathBuf> = self.config.watch_paths
            .par_iter()
            .flat_map(|path| {
                WalkDir::new(path)
                    .follow_links(true)
                    .into_iter()
                    .filter_map(|e| e.ok())
                    .filter(|e| e.file_type().is_file())
                    .filter(|e| ToolParser::is_tool_file(e.path()))
                    .map(|e| e.path().to_owned())
                    .collect::<Vec<_>>()
            })
            .collect();
        
        let file_count = tool_files.len();
        debug!("{} 도구 파일 발견", file_count);
        
        // 2. 병렬 파싱
        let parser = self.parser.clone();
        let tools: Vec<ToolDefinition> = tool_files
            .par_iter()
            .filter_map(|path| {
                match parser.parse_file(path) {
                    Ok(tool) => Some(tool),
                    Err(e) => {
                        warn!("도구 파싱 실패 {:?}: {}", path, e);
                        None
                    }
                }
            })
            .collect();
        
        let tool_count = tools.len();
        
        // 3. 캐시에 등록
        for tool in &tools {
            self.cache.insert(tool.clone());
        }
        
        // 4. 인덱스에 일괄 등록
        self.indexer.bulk_index(&tools)?;
        
        let elapsed = start.elapsed();
        info!(
            "전체 스캔 완료: {} 파일 → {} 도구, {:?} 소요",
            file_count, tool_count, elapsed
        );
        
        Ok(tool_count)
    }
    
    /// 파일 시스템 감시 시작 (백그라운드 태스크)
    pub async fn start_watching(self: Arc<Self>) -> Result<(), RegistryError> {
        let mut watcher = FileSystemWatcher::new(
            self.config.watch_paths.clone(),
            self.config.debounce_ms,
        )?;
        
        let debouncer = EventDebouncer::new(self.config.debounce_ms);
        let registry = self.clone();
        
        // 이벤트 처리 루프
        tokio::spawn(async move {
            loop {
                // 이벤트 수신
                if let Some(event) = watcher.recv().await {
                    debouncer.push(event);
                }
                
                // 디바운스된 이벤트 처리
                for event in debouncer.drain_ready() {
                    if let Err(e) = registry.handle_fs_event(event).await {
                        error!("파일 시스템 이벤트 처리 실패: {}", e);
                    }
                }
                
                // CPU 과부하 방지
                tokio::time::sleep(tokio::time::Duration::from_millis(10)).await;
            }
        });
        
        Ok(())
    }
    
    /// 파일 시스템 이벤트 처리
    async fn handle_fs_event(&self, event: FsEvent) -> Result<(), RegistryError> {
        match event {
            FsEvent::Created(path) | FsEvent::Modified(path) => {
                info!("도구 파일 변경 감지: {:?}", path);
                
                // 파싱
                let tool = self.parser.parse_file(&path)?;
                
                // 기존 도구 확인
                let is_update = self.cache.contains(&tool.name);
                
                // 캐시 업데이트
                self.cache.insert(tool.clone());
                
                // 인덱스 업데이트
                self.indexer.index_tool(&tool)?;
                
                // 이벤트 발송
                let event = if is_update {
                    ToolEvent::Updated(tool)
                } else {
                    ToolEvent::Registered(tool)
                };
                self.event_bus.send(event);
            }
            
            FsEvent::Removed(path) => {
                info!("도구 파일 삭제 감지: {:?}", path);
                
                // 경로로 도구 찾기
                if let Some(name) = self.cache.find_by_path(&path) {
                    // 캐시에서 제거
                    self.cache.remove(&name);
                    
                    // 인덱스에서 제거
                    self.indexer.remove_tool(&name)?;
                    
                    // 이벤트 발송
                    self.event_bus.send(ToolEvent::Unregistered(name));
                }
            }
            
            FsEvent::Error(msg) => {
                error!("파일 시스템 에러: {}", msg);
            }
        }
        
        Ok(())
    }
    
    // ========== 공개 API ==========
    
    /// 모든 도구 목록 반환
    pub fn list_tools(&self) -> Vec<ToolDefinition> {
        self.cache.list_all()
    }
    
    /// 이름으로 도구 조회
    pub fn get_tool(&self, name: &str) -> Option<ToolDefinition> {
        self.cache.get(name)
    }
    
    /// 도구 존재 여부 확인
    pub fn contains(&self, name: &str) -> bool {
        self.cache.contains(name)
    }
    
    /// 자연어로 도구 검색
    pub fn search(&self, query: &str, limit: usize) -> Vec<ToolDefinition> {
        match self.indexer.search(query, limit) {
            Ok(results) => results
                .into_iter()
                .filter_map(|(name, _score)| self.cache.get(&name))
                .collect(),
            Err(e) => {
                error!("검색 실패: {}", e);
                vec![]
            }
        }
    }
    
    /// 태그로 도구 검색
    pub fn search_by_tag(&self, tag: &str) -> Vec<ToolDefinition> {
        match self.indexer.search_by_tag(tag, 100) {
            Ok(names) => names
                .into_iter()
                .filter_map(|name| self.cache.get(&name))
                .collect(),
            Err(e) => {
                error!("태그 검색 실패: {}", e);
                vec![]
            }
        }
    }
    
    /// 이벤트 구독
    pub fn subscribe(&self) -> broadcast::Receiver<ToolEvent> {
        self.event_bus.subscribe()
    }
    
    /// 등록된 도구 수
    pub fn len(&self) -> usize {
        self.cache.len()
    }
    
    /// 빈 레지스트리 여부
    pub fn is_empty(&self) -> bool {
        self.cache.is_empty()
    }
    
    /// 통계 정보 반환
    pub fn stats(&self) -> RegistryStats {
        RegistryStats {
            tool_count: self.cache.len(),
            indexed_count: self.indexer.doc_count() as usize,
            watch_paths: self.config.watch_paths.clone(),
        }
    }
}

/// 레지스트리 통계
#[derive(Debug, Clone)]
pub struct RegistryStats {
    pub tool_count: usize,
    pub indexed_count: usize,
    pub watch_paths: Vec<PathBuf>,
}

/// 레지스트리 에러
#[derive(Debug, thiserror::Error)]
pub enum RegistryError {
    #[error("파싱 에러: {0}")]
    Parse(#[from] crate::parser::ParseError),
    
    #[error("인덱서 에러: {0}")]
    Index(#[from] tantivy::TantivyError),
    
    #[error("파일 감시 에러: {0}")]
    Watcher(#[from] notify::Error),
    
    #[error("IO 에러: {0}")]
    Io(#[from] std::io::Error),
}
```

---

## 5. Phase 2: MCP Server Integration

### 5.1 Task 2.1: MCP 프로토콜 핸들러

**파일**: `crates/mcp-server/src/protocol.rs`

```rust
// TODO: MCP JSON-RPC 프로토콜 구현

use serde::{Deserialize, Serialize};
use serde_json::Value;

/// MCP 요청
#[derive(Debug, Clone, Deserialize)]
pub struct McpRequest {
    pub jsonrpc: String,
    pub id: Option<Value>,
    pub method: String,
    #[serde(default)]
    pub params: Value,
}

/// MCP 응답
#[derive(Debug, Clone, Serialize)]
pub struct McpResponse {
    pub jsonrpc: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub id: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<McpError>,
}

/// MCP 에러
#[derive(Debug, Clone, Serialize)]
pub struct McpError {
    pub code: i32,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub data: Option<Value>,
}

/// MCP 알림 (클라이언트로 푸시)
#[derive(Debug, Clone, Serialize)]
pub struct McpNotification {
    pub jsonrpc: String,
    pub method: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub params: Option<Value>,
}

impl McpResponse {
    pub fn success(id: Option<Value>, result: Value) -> Self {
        Self {
            jsonrpc: "2.0".to_string(),
            id,
            result: Some(result),
            error: None,
        }
    }
    
    pub fn error(id: Option<Value>, code: i32, message: impl Into<String>) -> Self {
        Self {
            jsonrpc: "2.0".to_string(),
            id,
            result: None,
            error: Some(McpError {
                code,
                message: message.into(),
                data: None,
            }),
        }
    }
}

/// 도구 스키마 (MCP tools/list 응답용)
#[derive(Debug, Clone, Serialize)]
pub struct McpToolSchema {
    pub name: String,
    pub description: String,
    #[serde(rename = "inputSchema")]
    pub input_schema: Value,
}

/// 도구 실행 결과
#[derive(Debug, Clone, Serialize)]
pub struct ToolCallResult {
    pub content: Vec<ContentBlock>,
    #[serde(rename = "isError", skip_serializing_if = "Option::is_none")]
    pub is_error: Option<bool>,
}

/// 콘텐츠 블록
#[derive(Debug, Clone, Serialize)]
#[serde(tag = "type")]
pub enum ContentBlock {
    #[serde(rename = "text")]
    Text { text: String },
    
    #[serde(rename = "image")]
    Image {
        data: String,
        #[serde(rename = "mimeType")]
        mime_type: String,
    },
    
    #[serde(rename = "resource")]
    Resource {
        uri: String,
        #[serde(rename = "mimeType", skip_serializing_if = "Option::is_none")]
        mime_type: Option<String>,
        #[serde(skip_serializing_if = "Option::is_none")]
        text: Option<String>,
    },
}

/// MCP 에러 코드
pub mod error_codes {
    pub const PARSE_ERROR: i32 = -32700;
    pub const INVALID_REQUEST: i32 = -32600;
    pub const METHOD_NOT_FOUND: i32 = -32601;
    pub const INVALID_PARAMS: i32 = -32602;
    pub const INTERNAL_ERROR: i32 = -32603;
    
    // 커스텀 에러 코드
    pub const TOOL_NOT_FOUND: i32 = -32001;
    pub const TOOL_EXECUTION_ERROR: i32 = -32002;
    pub const TOOL_TIMEOUT: i32 = -32003;
}
```

### 5.2 Task 2.2: MCP 서버 구현

**파일**: `crates/mcp-server/src/server.rs`

```rust
// TODO: DynamicMcpServer 구현

use crate::protocol::*;
use mcp_registry_core::{DynamicToolRegistry, RegistryConfig};
use mcp_executor::ExecutorPool;
use std::sync::Arc;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tracing::{debug, error, info};

/// MCP 서버 설정
#[derive(Debug, Clone)]
pub struct ServerConfig {
    /// 레지스트리 설정
    pub registry: RegistryConfig,
    /// 서버 이름
    pub name: String,
    /// 서버 버전
    pub version: String,
    /// 도구 실행 타임아웃 (ms)
    pub tool_timeout_ms: u64,
}

/// 동적 MCP 서버
pub struct DynamicMcpServer {
    /// 도구 레지스트리
    registry: Arc<DynamicToolRegistry>,
    /// 실행기 풀
    executor: Arc<ExecutorPool>,
    /// 설정
    config: ServerConfig,
}

impl DynamicMcpServer {
    /// 서버 생성 및 초기화
    pub async fn new(config: ServerConfig) -> Result<Self, ServerError> {
        // 레지스트리 초기화
        let registry = Arc::new(
            DynamicToolRegistry::new(config.registry.clone()).await?
        );
        
        // 실행기 풀 초기화
        let executor = Arc::new(ExecutorPool::new());
        
        // 파일 감시 시작
        registry.clone().start_watching().await?;
        
        // 도구 변경 이벤트 구독
        let mut event_rx = registry.subscribe();
        tokio::spawn(async move {
            while let Ok(event) = event_rx.recv().await {
                match event {
                    mcp_registry_core::events::ToolEvent::Registered(tool) => {
                        info!("🔧 도구 등록됨: {}", tool.name);
                        // TODO: tools/list_changed 알림 전송
                    }
                    mcp_registry_core::events::ToolEvent::Updated(tool) => {
                        info!("🔄 도구 업데이트됨: {}", tool.name);
                    }
                    mcp_registry_core::events::ToolEvent::Unregistered(name) => {
                        info!("🗑️ 도구 제거됨: {}", name);
                    }
                }
            }
        });
        
        Ok(Self {
            registry,
            executor,
            config,
        })
    }
    
    /// STDIO 서버 시작
    pub async fn run_stdio(self) -> Result<(), ServerError> {
        let stdin = tokio::io::stdin();
        let mut stdout = tokio::io::stdout();
        let mut reader = BufReader::new(stdin);
        
        info!("MCP 서버 시작 (STDIO)");
        
        loop {
            let mut line = String::new();
            
            // 요청 읽기
            match reader.read_line(&mut line).await {
                Ok(0) => {
                    // EOF - 클라이언트 연결 종료
                    info!("클라이언트 연결 종료");
                    break;
                }
                Ok(_) => {
                    let line = line.trim();
                    if line.is_empty() {
                        continue;
                    }
                    
                    debug!("요청 수신: {}", line);
                    
                    // JSON 파싱
                    let response = match serde_json::from_str::<McpRequest>(line) {
                        Ok(request) => self.handle_request(request).await,
                        Err(e) => McpResponse::error(
                            None,
                            error_codes::PARSE_ERROR,
                            format!("JSON 파싱 실패: {}", e),
                        ),
                    };
                    
                    // 응답 전송
                    let response_json = serde_json::to_string(&response).unwrap();
                    debug!("응답 전송: {}", response_json);
                    
                    stdout.write_all(response_json.as_bytes()).await?;
                    stdout.write_all(b"\n").await?;
                    stdout.flush().await?;
                }
                Err(e) => {
                    error!("읽기 에러: {}", e);
                    break;
                }
            }
        }
        
        Ok(())
    }
    
    /// 요청 처리
    async fn handle_request(&self, request: McpRequest) -> McpResponse {
        match request.method.as_str() {
            // 초기화
            "initialize" => self.handle_initialize(request).await,
            
            // 도구 관련
            "tools/list" => self.handle_tools_list(request).await,
            "tools/call" => self.handle_tools_call(request).await,
            
            // 리소스 관련 (선택적 구현)
            "resources/list" => self.handle_resources_list(request).await,
            "resources/read" => self.handle_resources_read(request).await,
            
            // 알 수 없는 메서드
            _ => McpResponse::error(
                request.id,
                error_codes::METHOD_NOT_FOUND,
                format!("알 수 없는 메서드: {}", request.method),
            ),
        }
    }
    
    /// initialize 핸들러
    async fn handle_initialize(&self, request: McpRequest) -> McpResponse {
        let result = serde_json::json!({
            "protocolVersion": "2024-11-05",
            "serverInfo": {
                "name": self.config.name,
                "version": self.config.version,
            },
            "capabilities": {
                "tools": {
                    "listChanged": true  // 도구 목록 변경 알림 지원
                },
                "resources": {
                    "subscribe": false,
                    "listChanged": false
                }
            }
        });
        
        McpResponse::success(request.id, result)
    }
    
    /// tools/list 핸들러
    async fn handle_tools_list(&self, request: McpRequest) -> McpResponse {
        let tools: Vec<McpToolSchema> = self.registry
            .list_tools()
            .into_iter()
            .map(|t| McpToolSchema {
                name: t.name,
                description: t.description,
                input_schema: t.input_schema,
            })
            .collect();
        
        let result = serde_json::json!({ "tools": tools });
        McpResponse::success(request.id, result)
    }
    
    /// tools/call 핸들러
    async fn handle_tools_call(&self, request: McpRequest) -> McpResponse {
        // 파라미터 추출
        let name = match request.params.get("name").and_then(|v| v.as_str()) {
            Some(n) => n,
            None => return McpResponse::error(
                request.id,
                error_codes::INVALID_PARAMS,
                "도구 이름 누락",
            ),
        };
        
        let arguments = request.params
            .get("arguments")
            .cloned()
            .unwrap_or(serde_json::json!({}));
        
        // 도구 조회
        let tool = match self.registry.get_tool(name) {
            Some(t) => t,
            None => return McpResponse::error(
                request.id,
                error_codes::TOOL_NOT_FOUND,
                format!("도구를 찾을 수 없음: {}", name),
            ),
        };
        
        // 도구 실행
        match self.executor.execute(&tool.executor, arguments, self.config.tool_timeout_ms).await {
            Ok(output) => {
                let result = ToolCallResult {
                    content: vec![ContentBlock::Text { text: output }],
                    is_error: None,
                };
                McpResponse::success(request.id, serde_json::to_value(result).unwrap())
            }
            Err(e) => {
                let result = ToolCallResult {
                    content: vec![ContentBlock::Text { text: e.to_string() }],
                    is_error: Some(true),
                };
                McpResponse::success(request.id, serde_json::to_value(result).unwrap())
            }
        }
    }
    
    /// resources/list 핸들러 (선택적)
    async fn handle_resources_list(&self, request: McpRequest) -> McpResponse {
        McpResponse::success(request.id, serde_json::json!({ "resources": [] }))
    }
    
    /// resources/read 핸들러 (선택적)
    async fn handle_resources_read(&self, request: McpRequest) -> McpResponse {
        McpResponse::error(
            request.id,
            error_codes::METHOD_NOT_FOUND,
            "리소스 읽기 미구현",
        )
    }
}

#[derive(Debug, thiserror::Error)]
pub enum ServerError {
    #[error("레지스트리 에러: {0}")]
    Registry(#[from] mcp_registry_core::registry::RegistryError),
    
    #[error("IO 에러: {0}")]
    Io(#[from] std::io::Error),
    
    #[error("실행 에러: {0}")]
    Execution(String),
}
```

---

## 6. Phase 3: Multi-Runtime Executor

### 6.1 Task 3.1: 실행기 풀 구현

**파일**: `crates/mcp-executor/src/pool.rs`

```rust
// TODO: ExecutorPool 구현

use mcp_registry_core::types::ExecutorConfig;
use serde_json::Value;
use std::time::Duration;
use tokio::time::timeout;
use tracing::{debug, error, info};

/// 멀티 런타임 실행기 풀
pub struct ExecutorPool {
    python: PythonExecutor,
    javascript: JavaScriptExecutor,
    rust_dylib: RustDylibExecutor,
    shell: ShellExecutor,
    http: HttpExecutor,
}

impl ExecutorPool {
    pub fn new() -> Self {
        Self {
            python: PythonExecutor::new(),
            javascript: JavaScriptExecutor::new(),
            rust_dylib: RustDylibExecutor::new(),
            shell: ShellExecutor::new(),
            http: HttpExecutor::new(),
        }
    }
    
    /// 도구 실행
    pub async fn execute(
        &self,
        config: &ExecutorConfig,
        args: Value,
        timeout_ms: u64,
    ) -> Result<String, ExecutionError> {
        let future = match config {
            ExecutorConfig::Python { entry, venv, function } => {
                self.python.execute(entry, venv.as_deref(), function.as_deref(), args)
            }
            ExecutorConfig::JavaScript { entry, runtime } => {
                self.javascript.execute(entry, runtime, args)
            }
            ExecutorConfig::Rust { dylib, symbol } => {
                self.rust_dylib.execute(dylib, symbol.as_deref(), args)
            }
            ExecutorConfig::Shell { command, shell } => {
                self.shell.execute(command, shell.as_deref(), args)
            }
            ExecutorConfig::Http { endpoint, method, headers, timeout_ms: http_timeout } => {
                self.http.execute(endpoint, method, headers.as_ref(), args)
            }
        };
        
        // 타임아웃 적용
        match timeout(Duration::from_millis(timeout_ms), future).await {
            Ok(result) => result,
            Err(_) => Err(ExecutionError::Timeout(timeout_ms)),
        }
    }
}

#[derive(Debug, thiserror::Error)]
pub enum ExecutionError {
    #[error("실행 타임아웃: {0}ms")]
    Timeout(u64),
    
    #[error("프로세스 시작 실패: {0}")]
    SpawnError(String),
    
    #[error("실행 실패: {0}")]
    RuntimeError(String),
    
    #[error("출력 파싱 실패: {0}")]
    OutputError(String),
    
    #[error("HTTP 에러: {0}")]
    HttpError(String),
    
    #[error("동적 라이브러리 에러: {0}")]
    DylibError(String),
}
```

### 6.2 Task 3.2: Python 실행기

**파일**: `crates/mcp-executor/src/python.rs`

```rust
// TODO: PythonExecutor 구현

use super::ExecutionError;
use serde_json::Value;
use std::process::Stdio;
use tokio::process::Command;
use tracing::debug;

pub struct PythonExecutor {
    // 추후 프로세스 풀링을 위한 필드 예약
}

impl PythonExecutor {
    pub fn new() -> Self {
        Self {}
    }
    
    pub async fn execute(
        &self,
        entry: &str,
        venv: Option<&str>,
        function: Option<&str>,
        args: Value,
    ) -> Result<String, ExecutionError> {
        // Python 실행 경로 결정
        let python_path = match venv {
            Some(v) => {
                #[cfg(windows)]
                { format!("{}/Scripts/python.exe", v) }
                #[cfg(not(windows))]
                { format!("{}/bin/python", v) }
            }
            None => "python3".to_string(),
        };
        
        // 래퍼 스크립트 생성
        let wrapper_code = format!(r#"
import sys
import json

# 인자 파싱
args = json.loads(sys.argv[1])

# 대상 모듈 로드
import importlib.util
spec = importlib.util.spec_from_file_location("tool_module", "{entry}")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

# 함수 호출
func_name = "{function}"
if hasattr(module, func_name):
    result = getattr(module, func_name)(**args)
else:
    result = module.main(**args) if hasattr(module, 'main') else None

# 결과 출력
print(json.dumps(result, ensure_ascii=False, default=str))
"#,
            entry = entry,
            function = function.unwrap_or("main"),
        );
        
        debug!("Python 실행: {} (venv: {:?})", entry, venv);
        
        // 프로세스 실행
        let mut cmd = Command::new(&python_path);
        cmd.arg("-c")
            .arg(&wrapper_code)
            .arg(serde_json::to_string(&args).unwrap())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        
        let output = cmd.output().await
            .map_err(|e| ExecutionError::SpawnError(e.to_string()))?;
        
        if output.status.success() {
            let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
            Ok(stdout)
        } else {
            let stderr = String::from_utf8_lossy(&output.stderr).to_string();
            Err(ExecutionError::RuntimeError(stderr))
        }
    }
}
```

### 6.3 Task 3.3: Shell 실행기

**파일**: `crates/mcp-executor/src/shell.rs`

```rust
// TODO: ShellExecutor 구현

use super::ExecutionError;
use serde_json::Value;
use std::process::Stdio;
use tokio::process::Command;

pub struct ShellExecutor {}

impl ShellExecutor {
    pub fn new() -> Self {
        Self {}
    }
    
    pub async fn execute(
        &self,
        command: &str,
        shell: Option<&str>,
        args: Value,
    ) -> Result<String, ExecutionError> {
        // 환경 변수로 인자 전달
        let args_json = serde_json::to_string(&args).unwrap();
        
        #[cfg(windows)]
        let (shell_cmd, shell_arg) = match shell {
            Some("powershell") => ("powershell", "-Command"),
            _ => ("cmd", "/C"),
        };
        
        #[cfg(not(windows))]
        let (shell_cmd, shell_arg) = match shell {
            Some("zsh") => ("zsh", "-c"),
            Some("fish") => ("fish", "-c"),
            _ => ("bash", "-c"),
        };
        
        let mut cmd = Command::new(shell_cmd);
        cmd.arg(shell_arg)
            .arg(command)
            .env("MCP_ARGS", &args_json)
            .env("MCP_ARGS_JSON", &args_json)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        
        let output = cmd.output().await
            .map_err(|e| ExecutionError::SpawnError(e.to_string()))?;
        
        if output.status.success() {
            Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
        } else {
            let stderr = String::from_utf8_lossy(&output.stderr).to_string();
            Err(ExecutionError::RuntimeError(stderr))
        }
    }
}
```

### 6.4 Task 3.4: HTTP 실행기

**파일**: `crates/mcp-executor/src/http.rs`

```rust
// TODO: HttpExecutor 구현

use super::ExecutionError;
use mcp_registry_core::types::HttpMethod;
use reqwest::Client;
use serde_json::Value;
use std::collections::HashMap;

pub struct HttpExecutor {
    client: Client,
}

impl HttpExecutor {
    pub fn new() -> Self {
        Self {
            client: Client::new(),
        }
    }
    
    pub async fn execute(
        &self,
        endpoint: &str,
        method: &HttpMethod,
        headers: Option<&HashMap<String, String>>,
        args: Value,
    ) -> Result<String, ExecutionError> {
        let mut request = match method {
            HttpMethod::Get => self.client.get(endpoint),
            HttpMethod::Post => self.client.post(endpoint),
            HttpMethod::Put => self.client.put(endpoint),
            HttpMethod::Patch => self.client.patch(endpoint),
            HttpMethod::Delete => self.client.delete(endpoint),
        };
        
        // 헤더 추가
        if let Some(h) = headers {
            for (key, value) in h {
                request = request.header(key, value);
            }
        }
        
        // POST/PUT/PATCH는 JSON 바디 추가
        request = match method {
            HttpMethod::Get | HttpMethod::Delete => request.query(&args),
            _ => request.json(&args),
        };
        
        let response = request.send().await
            .map_err(|e| ExecutionError::HttpError(e.to_string()))?;
        
        if response.status().is_success() {
            let body = response.text().await
                .map_err(|e| ExecutionError::HttpError(e.to_string()))?;
            Ok(body)
        } else {
            Err(ExecutionError::HttpError(format!(
                "HTTP {}: {}",
                response.status(),
                response.text().await.unwrap_or_default()
            )))
        }
    }
}
```

### 6.5 Task 3.5: Rust 동적 라이브러리 실행기

**파일**: `crates/mcp-executor/src/rust_dylib.rs`

```rust
// TODO: RustDylibExecutor 구현 (가장 빠른 실행 방식)

use super::ExecutionError;
use dashmap::DashMap;
use libloading::{Library, Symbol};
use serde_json::Value;
use std::sync::Arc;

/// Rust 동적 라이브러리 실행기
/// 
/// .so/.dll/.dylib 파일을 로드하여 직접 호출
/// 가장 빠른 실행 방식 (서브프로세스 오버헤드 없음)
pub struct RustDylibExecutor {
    /// 로드된 라이브러리 캐시
    cache: DashMap<String, Arc<Library>>,
}

/// 도구 진입점 함수 시그니처
type ToolEntryFn = unsafe extern "C" fn(*const u8, usize, *mut u8, *mut usize) -> i32;

impl RustDylibExecutor {
    pub fn new() -> Self {
        Self {
            cache: DashMap::new(),
        }
    }
    
    pub async fn execute(
        &self,
        dylib: &str,
        symbol: Option<&str>,
        args: Value,
    ) -> Result<String, ExecutionError> {
        let symbol_name = symbol.unwrap_or("mcp_tool_entry");
        
        // 라이브러리 로드 (캐시 활용)
        let lib = self.get_or_load(dylib)?;
        
        // 심볼 로드
        let func: Symbol<ToolEntryFn> = unsafe {
            lib.get(symbol_name.as_bytes())
                .map_err(|e| ExecutionError::DylibError(format!("심볼 로드 실패: {}", e)))?
        };
        
        // 인자 직렬화
        let args_json = serde_json::to_string(&args).unwrap();
        let args_bytes = args_json.as_bytes();
        
        // 출력 버퍼 준비
        let mut output_buf = vec![0u8; 1024 * 1024];  // 1MB
        let mut output_len: usize = output_buf.len();
        
        // 함수 호출
        let result = unsafe {
            func(
                args_bytes.as_ptr(),
                args_bytes.len(),
                output_buf.as_mut_ptr(),
                &mut output_len,
            )
        };
        
        if result == 0 {
            output_buf.truncate(output_len);
            let output = String::from_utf8(output_buf)
                .map_err(|e| ExecutionError::OutputError(e.to_string()))?;
            Ok(output)
        } else {
            Err(ExecutionError::RuntimeError(format!("도구 반환 코드: {}", result)))
        }
    }
    
    fn get_or_load(&self, path: &str) -> Result<Arc<Library>, ExecutionError> {
        if let Some(lib) = self.cache.get(path) {
            return Ok(lib.clone());
        }
        
        let lib = unsafe {
            Library::new(path)
                .map_err(|e| ExecutionError::DylibError(format!("라이브러리 로드 실패: {}", e)))?
        };
        
        let lib = Arc::new(lib);
        self.cache.insert(path.to_string(), lib.clone());
        Ok(lib)
    }
    
    /// 캐시 비우기
    pub fn clear_cache(&self) {
        self.cache.clear();
    }
}

// === Rust 도구 작성 가이드 ===
// 
// 도구를 Rust 동적 라이브러리로 작성하려면:
// 
// ```rust
// // lib.rs
// use std::slice;
// 
// #[no_mangle]
// pub unsafe extern "C" fn mcp_tool_entry(
//     args_ptr: *const u8,
//     args_len: usize,
//     output_ptr: *mut u8,
//     output_len: *mut usize,
// ) -> i32 {
//     // 인자 역직렬화
//     let args_bytes = slice::from_raw_parts(args_ptr, args_len);
//     let args: serde_json::Value = match serde_json::from_slice(args_bytes) {
//         Ok(v) => v,
//         Err(_) => return -1,
//     };
//     
//     // 비즈니스 로직
//     let result = my_tool_logic(&args);
//     
//     // 결과 직렬화
//     let result_json = serde_json::to_string(&result).unwrap();
//     let result_bytes = result_json.as_bytes();
//     
//     if result_bytes.len() > *output_len {
//         return -2;  // 버퍼 부족
//     }
//     
//     std::ptr::copy_nonoverlapping(
//         result_bytes.as_ptr(),
//         output_ptr,
//         result_bytes.len(),
//     );
//     *output_len = result_bytes.len();
//     
//     0  // 성공
// }
// ```
// 
// Cargo.toml:
// ```toml
// [lib]
// crate-type = ["cdylib"]
// ```
```

---

## 7. Phase 4: Intelligent Discovery

### 7.1 Task 4.1: 벡터 임베딩 기반 검색 (선택적)

**파일**: `crates/mcp-registry-core/src/vector_search.rs`

```rust
// TODO: (선택적) 벡터 기반 시맨틱 검색

// 이 기능은 선택적입니다.
// 로컬 임베딩 모델(예: all-MiniLM-L6-v2)을 사용하여
// 자연어 쿼리와 도구 설명 간의 시맨틱 유사도를 계산합니다.

// 구현 시 고려사항:
// - rust-bert 또는 candle 크레이트 사용
// - ONNX 런타임 활용
// - 임베딩 캐싱
```

### 7.2 Task 4.2: 도구 체인 추론 (선택적)

**파일**: `crates/mcp-registry-core/src/chain_builder.rs`

```rust
// TODO: (선택적) 도구 체인 자동 구성

// 여러 도구를 연결하여 복합 작업을 수행하는 기능
// 입출력 스키마를 분석하여 호환 가능한 도구 체인 제안
```

---

## 8. Phase 5: CLI & Management

### 8.1 Task 5.1: CLI 메인

**파일**: `crates/mcp-cli/src/main.rs`

```rust
// TODO: CLI 메인 진입점

use clap::{Parser, Subcommand};

#[derive(Parser)]
#[command(name = "mcp-registry")]
#[command(about = "동적 MCP 도구 레지스트리", long_about = None)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// MCP 서버 시작
    Serve {
        /// 감시할 디렉토리 (여러 개 지정 가능)
        #[arg(short, long)]
        watch: Vec<String>,
        
        /// 설정 파일 경로
        #[arg(short, long)]
        config: Option<String>,
    },
    
    /// 디렉토리 스캔하여 도구 목록 출력
    Scan {
        /// 스캔할 디렉토리
        #[arg(short, long)]
        path: String,
    },
    
    /// 등록된 도구 목록
    List {
        /// 태그로 필터
        #[arg(short, long)]
        tag: Option<String>,
        
        /// JSON 형식 출력
        #[arg(long)]
        json: bool,
    },
    
    /// 도구 검색
    Search {
        /// 검색 쿼리
        query: String,
        
        /// 최대 결과 수
        #[arg(short, long, default_value = "10")]
        limit: usize,
    },
    
    /// 도구 정의 파일 검증
    Validate {
        /// 검증할 파일 경로
        path: String,
    },
    
    /// 새 도구 템플릿 생성
    Init {
        /// 도구 이름
        name: String,
        
        /// 실행기 타입
        #[arg(short, long, default_value = "python")]
        executor: String,
        
        /// 출력 디렉토리
        #[arg(short, long, default_value = ".")]
        output: String,
    },
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    // 로깅 초기화
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env())
        .init();
    
    let cli = Cli::parse();
    
    match cli.command {
        Commands::Serve { watch, config } => {
            commands::serve::run(watch, config).await?;
        }
        Commands::Scan { path } => {
            commands::scan::run(&path).await?;
        }
        Commands::List { tag, json } => {
            commands::list::run(tag.as_deref(), json).await?;
        }
        Commands::Search { query, limit } => {
            commands::search::run(&query, limit).await?;
        }
        Commands::Validate { path } => {
            commands::validate::run(&path)?;
        }
        Commands::Init { name, executor, output } => {
            commands::init::run(&name, &executor, &output)?;
        }
    }
    
    Ok(())
}
```

### 8.2 Task 5.2: serve 명령어

**파일**: `crates/mcp-cli/src/commands/serve.rs`

```rust
// TODO: serve 명령어 구현

use mcp_server::{DynamicMcpServer, ServerConfig};
use mcp_registry_core::RegistryConfig;
use std::path::PathBuf;

pub async fn run(watch: Vec<String>, config_path: Option<String>) -> anyhow::Result<()> {
    let watch_paths: Vec<PathBuf> = if watch.is_empty() {
        // 기본 경로
        vec![
            dirs::home_dir().unwrap().join(".mcp-tools"),
        ]
    } else {
        watch.into_iter().map(PathBuf::from).collect()
    };
    
    let config = ServerConfig {
        registry: RegistryConfig {
            watch_paths,
            debounce_ms: 100,
            index_path: None,
            scan_threads: 0,
        },
        name: "mcp-dynamic-registry".to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        tool_timeout_ms: 30000,
    };
    
    let server = DynamicMcpServer::new(config).await?;
    server.run_stdio().await?;
    
    Ok(())
}
```

---

## 9. 테스트 요구사항

### 9.1 단위 테스트

각 모듈에 대한 단위 테스트 필수:

```rust
#[cfg(test)]
mod tests {
    // 각 공개 함수에 대해 최소 2개 이상의 테스트 케이스
    // 정상 케이스 + 에러 케이스
}
```

### 9.2 통합 테스트

**파일**: `tests/integration/`

```rust
// 전체 시스템 통합 테스트
// - 도구 파일 생성 → 자동 등록 확인
// - 도구 파일 수정 → 업데이트 확인
// - 도구 파일 삭제 → 제거 확인
// - MCP 프로토콜 전체 흐름
```

### 9.3 벤치마크

**파일**: `benches/`

```rust
// 성능 벤치마크
// - 대량 파일 스캔 성능
// - 검색 성능
// - 도구 실행 오버헤드
```

---

## 10. 배포 및 패키징

### 10.1 빌드

```bash
# 릴리즈 빌드
cargo build --release

# 크로스 컴파일 (선택)
cross build --target x86_64-unknown-linux-musl --release
cross build --target x86_64-pc-windows-gnu --release
cross build --target aarch64-apple-darwin --release
```

### 10.2 설치

```bash
# Cargo로 설치
cargo install --path crates/mcp-cli

# 또는 바이너리 직접 복사
cp target/release/mcp-registry ~/.local/bin/
```

### 10.3 Claude Desktop 설정

**파일**: `~/.config/claude/claude_desktop_config.json` (macOS/Linux)
**파일**: `%APPDATA%\Claude\claude_desktop_config.json` (Windows)

```json
{
  "mcpServers": {
    "dynamic-tools": {
      "command": "mcp-registry",
      "args": [
        "serve",
        "--watch", "~/.mcp-tools",
        "--watch", "~/projects/my-tools"
      ]
    }
  }
}
```

---

## 📝 체크리스트

### Phase 1: Core Engine
- [ ] 타입 정의 (ToolDefinition, ExecutorConfig 등)
- [ ] 파일 파서 (YAML, JSON, TOML)
- [ ] 파일 시스템 감시자
- [ ] Tantivy 검색 인덱서
- [ ] 메인 레지스트리

### Phase 2: MCP Server
- [ ] JSON-RPC 프로토콜 구현
- [ ] initialize 핸들러
- [ ] tools/list 핸들러
- [ ] tools/call 핸들러
- [ ] STDIO 트랜스포트

### Phase 3: Executors
- [ ] ExecutorPool
- [ ] PythonExecutor
- [ ] JavaScriptExecutor
- [ ] ShellExecutor
- [ ] HttpExecutor
- [ ] RustDylibExecutor

### Phase 4: Intelligent Features (선택)
- [ ] 벡터 임베딩 검색
- [ ] 도구 체인 추론

### Phase 5: CLI
- [ ] serve 명령어
- [ ] scan 명령어
- [ ] list 명령어
- [ ] search 명령어
- [ ] validate 명령어
- [ ] init 명령어

### 테스트 & 문서
- [ ] 단위 테스트
- [ ] 통합 테스트
- [ ] 벤치마크
- [ ] README.md
- [ ] 도구 정의 스펙 문서

---

## 🚀 시작하기

```bash
# 1. 프로젝트 생성
cargo new mcp-dynamic-registry
cd mcp-dynamic-registry

# 2. 워크스페이스 구조 설정
mkdir -p crates/{mcp-registry-core,mcp-executor,mcp-server,mcp-cli}/src

# 3. 의존성 설치 및 빌드
cargo build

# 4. 테스트 실행
cargo test

# 5. 서버 실행
cargo run --bin mcp-cli -- serve --watch ~/.mcp-tools
```

---

**End of Specification**

*Generated by Claude | Covenant Seo | 2025-02-04*