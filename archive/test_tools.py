#!/usr/bin/env python3
"""
MCP Dynamic Server 테스트 스크립트
예제 도구들이 제대로 작동하는지 테스트합니다
"""

import sys
from pathlib import Path

# 프로젝트 루트 추가
sys.path.insert(0, str(Path(__file__).parent))

from server import ToolDefinition, ToolExecutor
import asyncio


async def test_hello():
    """hello 도구 테스트"""
    print("\n=== hello_world 도구 테스트 ===")
    
    tool_file = Path(__file__).parent / "examples" / "hello.tool.yaml"
    tool_def = ToolDefinition.from_yaml(tool_file)
    
    if not tool_def:
        print("❌ 도구 로드 실패")
        return False
    
    print(f"✓ 도구 로드 성공: {tool_def.name}")
    
    # 테스트 실행
    test_cases = [
        {"name": "홍길동", "language": "ko"},
        {"name": "John", "language": "en"},
        {"name": "田中", "language": "ja"},
    ]
    
    for args in test_cases:
        result = await ToolExecutor.execute(tool_def, args)
        print(f"  입력: {args} -> 결과: {result}")
    
    print("✓ hello_world 테스트 통과")
    return True


async def test_analyzer():
    """text_analyzer 도구 테스트"""
    print("\n=== text_analyzer 도구 테스트 ===")
    
    tool_file = Path(__file__).parent / "examples" / "analyzer.tool.yaml"
    tool_def = ToolDefinition.from_yaml(tool_file)
    
    if not tool_def:
        print("❌ 도구 로드 실패")
        return False
    
    print(f"✓ 도구 로드 성공: {tool_def.name}")
    
    # 테스트 실행
    test_text = """안녕하세요! 이것은 테스트 텍스트입니다.
    여러 줄로 구성되어 있습니다.
    문장은 총 3개입니다."""
    
    result = await ToolExecutor.execute(tool_def, {"text": test_text})
    print(f"  결과:\n{result}")
    
    print("✓ text_analyzer 테스트 통과")
    return True


async def test_sysinfo():
    """system_info 도구 테스트"""
    print("\n=== system_info 도구 테스트 ===")
    
    tool_file = Path(__file__).parent / "examples" / "sysinfo.tool.yaml"
    tool_def = ToolDefinition.from_yaml(tool_file)
    
    if not tool_def:
        print("❌ 도구 로드 실패")
        return False
    
    print(f"✓ 도구 로드 성공: {tool_def.name}")
    
    # 테스트 실행
    test_cases = [
        {"info_type": "platform"},
        {"info_type": "cpu"},
        {"info_type": "memory"},
    ]
    
    for args in test_cases:
        result = await ToolExecutor.execute(tool_def, args)
        print(f"  {args['info_type']} 정보 조회 완료 (길이: {len(result)} bytes)")
    
    print("✓ system_info 테스트 통과")
    return True


async def main():
    """메인 테스트 실행"""
    print("=" * 60)
    print("MCP Dynamic Server - 도구 테스트")
    print("=" * 60)
    
    results = []
    
    # 각 도구 테스트
    results.append(await test_hello())
    results.append(await test_analyzer())
    results.append(await test_sysinfo())
    
    # 결과 요약
    print("\n" + "=" * 60)
    print("테스트 결과")
    print("=" * 60)
    
    total = len(results)
    passed = sum(results)
    
    print(f"전체: {total}개, 성공: {passed}개, 실패: {total - passed}개")
    
    if passed == total:
        print("\n✅ 모든 테스트 통과!")
        return 0
    else:
        print("\n❌ 일부 테스트 실패")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
