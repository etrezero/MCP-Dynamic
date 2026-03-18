import re
import json


def analyze(text: str) -> str:
    """텍스트를 분석합니다"""
    
    # 기본 통계
    char_count = len(text)
    char_count_no_spaces = len(text.replace(" ", "").replace("\n", "").replace("\t", ""))
    
    # 단어 수 (공백 기준)
    words = text.split()
    word_count = len(words)
    
    # 문장 수 (마침표, 느낌표, 물음표 기준)
    sentences = re.split(r'[.!?]+', text)
    sentence_count = len([s for s in sentences if s.strip()])
    
    # 줄 수
    lines = text.split('\n')
    line_count = len(lines)
    
    # 평균값 계산
    avg_word_length = char_count_no_spaces / word_count if word_count > 0 else 0
    avg_sentence_length = word_count / sentence_count if sentence_count > 0 else 0
    
    result = {
        "문자 수 (공백 포함)": char_count,
        "문자 수 (공백 제외)": char_count_no_spaces,
        "단어 수": word_count,
        "문장 수": sentence_count,
        "줄 수": line_count,
        "평균 단어 길이": round(avg_word_length, 2),
        "평균 문장 길이 (단어 수)": round(avg_sentence_length, 2)
    }
    
    return json.dumps(result, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    # 테스트
    sample = """안녕하세요! 이것은 테스트 텍스트입니다.
    여러 줄로 구성되어 있습니다.
    문장은 총 3개입니다."""
    
    print(analyze(sample))
