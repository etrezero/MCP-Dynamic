"""텍스트 분석 도구"""

def analyze_text(text: str) -> str:
    """
    텍스트를 분석하여 통계 정보를 반환합니다
    
    Args:
        text: 분석할 텍스트
        
    Returns:
        분석 결과 문자열
    """
    lines = text.split('\n')
    words = text.split()
    
    # 문장 수 계산 (간단하게 마침표, 물음표, 느낌표로 구분)
    sentences = sum(1 for char in text if char in '.!?')
    
    # 고유 단어 수
    unique_words = len(set(word.lower().strip('.,!?;:') for word in words))
    
    # 평균 단어 길이
    avg_word_length = sum(len(word) for word in words) / len(words) if words else 0
    
    # 결과 포맷팅
    result = f"""📊 텍스트 분석 결과:

📝 기본 통계:
- 총 문자 수: {len(text)}
- 공백 제외 문자 수: {len(text.replace(' ', '').replace('\n', ''))}
- 줄 수: {len(lines)}
- 단어 수: {len(words)}
- 고유 단어 수: {unique_words}
- 문장 수: {sentences}

📈 평균값:
- 평균 단어 길이: {avg_word_length:.2f} 글자
- 줄당 평균 단어 수: {len(words) / len(lines) if lines else 0:.2f}

🔤 단어 빈도 TOP 5:
"""
    
    # 단어 빈도 계산
    word_freq = {}
    for word in words:
        clean_word = word.lower().strip('.,!?;:')
        if len(clean_word) > 2:  # 2글자 이상만 카운트
            word_freq[clean_word] = word_freq.get(clean_word, 0) + 1
    
    # TOP 5 단어
    top_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:5]
    for i, (word, count) in enumerate(top_words, 1):
        result += f"{i}. '{word}': {count}회\n"
    
    return result
