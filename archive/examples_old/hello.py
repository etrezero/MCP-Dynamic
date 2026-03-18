def main(name: str, language: str = "ko") -> str:
    """다국어 인사말을 반환합니다"""
    
    greetings = {
        "ko": f"안녕하세요, {name}님!",
        "en": f"Hello, {name}!",
        "ja": f"こんにちは、{name}さん！"
    }
    
    return greetings.get(language, greetings["ko"])


if __name__ == "__main__":
    # 테스트
    print(main("홍길동", "ko"))
    print(main("John", "en"))
    print(main("田中", "ja"))
