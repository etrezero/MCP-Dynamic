---
name: tdf-market-brief
description: TDF 시장 규모, 빈티지, 운용사 점유율과 시장 변화를 현재 운용원장으로 점검하고 브리핑합니다. TDF 시장 분석, 경쟁사 비교 또는 운용회의 브리핑에 사용합니다.
compatibility: Requires DWPM10510 and DWPI10011 access through Covenant MCP
metadata:
  author: covenant
  version: "1.0"
  covenant.tools: "tdf_market_analyzer"
  covenant.task-mode: "adaptive"
---

# TDF 시장 브리핑

## 절차

1. 기준일, 비교 기간, 관심 운용사 또는 빈티지가 있는지 확인한다.
2. `tdf_market_analyzer`로 시장 규모와 운용사·빈티지 구성을 조회한다.
3. 데이터 소스가 `DWPM10510 + DWPI10011`인지 확인한다.
4. 규모와 점유율의 기준 단위 및 기준일을 결과에 명시한다.
5. 단순 조회는 즉시 실행하고, 복수 기준일 비교나 정기 브리핑 생성은 Task로 위임한다.

## 해석 규칙

- 데이터에 없는 성장률이나 순위를 추정하지 않는다.
- 기준일이 다른 수치를 직접 비교하지 않는다.
- 원장이 대체되었거나 일부 데이터가 누락되면 결과 첫 부분에 표시한다.

## 완료 조건

- 기준일과 데이터 원장이 명시된다.
- 시장 규모, 점유율 또는 빈티지 중 사용자가 요구한 지표가 포함된다.
- 계산값과 원본값을 구분해 설명한다.
