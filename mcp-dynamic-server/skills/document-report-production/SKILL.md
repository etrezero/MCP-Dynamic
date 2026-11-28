---
name: document-report-production
description: 검증된 MCP 분석 결과를 표, 차트, 설명이 포함된 업무 보고서로 제작합니다. 문서 생성, 보고서 패키징 또는 장시간 파일 작업에 사용합니다.
compatibility: Requires Covenant document bridge and writable report workspace
metadata:
  author: covenant
  version: "1.0"
  covenant.tools: "document_bridge,fund_report_generator"
  covenant.task-mode: "recommended"
---

# 문서·보고서 제작

## 사전 조건

보고서에 들어갈 수치와 서술은 검증된 도구 결과여야 한다. 분석이 실패했거나 데이터 출처가 불명확하면 문서 생성을 시작하지 않는다.

## 절차

1. 보고서 목적, 독자, 형식과 필수 섹션을 확인한다.
2. 분석 결과에서 핵심 지표, 데이터 출처, 기준일과 자동복구 내역을 분리한다.
3. `fund_report_generator` 또는 `document_bridge`에 구조화된 입력을 전달한다.
4. 파일 생성은 Task로 위임하고 Task ID를 보관한다.
5. 완료 결과에서 파일명, MIME 유형, 크기와 다운로드 위치를 확인한다.
6. 사용자에게 문서 요약과 함께 다운로드 가능한 결과를 제공한다.

## 오류 처리

- 원본 분석 실패: 문서 생성을 중단한다.
- 출력 경로 또는 파일 잠금: 자동복구 결과를 확인하고 한 번만 재실행한다.
- 사용자 승인이 필요한 덮어쓰기: `input_required`로 전환하고 응답을 기다린다.

## 완료 조건

- 문서가 실제로 생성되고 다시 열 수 있다.
- 데이터 출처와 기준일이 문서에 포함된다.
- 생성 결과와 실패 원인이 Task 상태에 남는다.
