---
name: fund-performance-review
description: 펀드 코드와 기간을 기준으로 NAV 성과, 자산배분, 차트와 보고서 근거를 일관된 순서로 검증합니다. 펀드 성과 분석, 운용보고, 수익자 요청자료 또는 기간수익률 비교에 사용합니다.
compatibility: Requires Covenant fund ledger access through Dynamic MCP
metadata:
  author: covenant
  version: "1.0"
  covenant.tools: "fund_performance_analyzer,fund_chart_generator,fund_comment_generator,fund_report_generator"
  covenant.task-mode: "recommended"
---

# 펀드 성과 검토

## 입력

- 펀드 코드
- 시작일과 종료일
- 선택: 보고서 형식 또는 비교 기준

날짜는 `YYYY-MM-DD`로 정규화하고 시작일이 종료일보다 늦지 않은지 먼저 확인한다.

## 기본 흐름

1. `fund_performance_analyzer`로 NAV 소스, 실제 분석기간, 기간수익률과 자산배분을 조회한다.
2. 결과에 표시된 실제 데이터 소스와 자동 대체 경로를 확인한다.
3. 시각 자료가 필요하면 동일한 펀드 코드와 기간으로 `fund_chart_generator`를 실행한다.
4. 서술형 해석이 필요하면 수익률·변동성·자산배분의 확인된 수치만 `fund_comment_generator`에 전달한다.
5. 완성 문서가 필요하면 검증된 결과를 `fund_report_generator`에 전달한다.

## Task 사용

단일 성과 조회는 즉시 실행할 수 있다. 차트·코멘트·보고서를 함께 만들거나 여러 펀드를 비교하는 요청은 Task로 위임한다. Task ID를 보관하고 완료될 때까지 서버가 제안한 간격으로 조회한다.

## 오류 처리

- `[INVALID_INPUT]`: 잘못된 입력을 정확히 알려주고 실행을 멈춘다.
- `[DATA_NOT_FOUND]`: 기간과 펀드 코드를 확인한다. 자동복구하지 않는다.
- 스키마 또는 연결 오류: 서버의 안전 자동복구 결과를 기다리고 최대 1회 재실행 결과를 확인한다.

## 완료 조건

- 실제 분석기간, 데이터 소스와 데이터 포인트 수가 있다.
- 수익률과 자산배분 수치가 원본 결과와 일치한다.
- 대체 원장을 사용했다면 그 사실을 결과에 밝힌다.
- 보고서 생성은 원본 분석 성공 후에만 진행한다.
