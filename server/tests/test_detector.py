from app.submission.detector import detect_language

PY_CODE = """import os

def greet(name):
    print("hi " + name)
    return name
"""

JAVA_CODE = """public class Hello {
    public static void main(String[] args) {
        System.out.println("hi");
    }
}
"""


def test_detects_valid_python():
    result = detect_language(PY_CODE)
    assert result.language == "python" and result.confidence == "high"


def test_detects_valid_java_file():
    result = detect_language(JAVA_CODE)
    assert result.language == "java" and result.confidence == "high"


def test_broken_python_is_still_recognised_by_keywords():
    broken = "def greet(name)\n    print(name)\n"  # missing colon
    result = detect_language(broken)
    assert result.language == "python"
    # Only two lines of evidence, so the detector is honest that it is not sure.
    assert result.confidence == "low"


def test_broken_java_is_still_recognised_by_keywords():
    broken = "public class Hello {\n    public void run() {\n        System.out.println(\"x\")\n    }\n}\n"
    result = detect_language(broken)
    assert result.language == "java"


def test_empty_code_gives_no_language():
    result = detect_language("   \n")
    assert result.language is None and result.confidence == "none"


def test_unclear_text_asks_the_user():
    result = detect_language("hello world")
    assert result.language is None and result.confidence == "none"
