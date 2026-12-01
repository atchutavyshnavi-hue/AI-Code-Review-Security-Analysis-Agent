from app.submission.validator import language_from_filename, validate


# ---------- Python ----------

def test_valid_python():
    assert validate("def add(a, b):\n    return a + b\n", "python").is_valid


def test_python_syntax_error_reports_line():
    result = validate("x = 1\ndef f(:\n    pass\n", "python")
    assert not result.is_valid
    assert result.error.line == 2
    assert "SyntaxError" in result.error.message


def test_python_indentation_error():
    result = validate("def f():\nreturn 1\n", "python")
    assert not result.is_valid
    assert result.error.line == 2
    assert "IndentationError" in result.error.message


# ---------- Java ----------

def test_valid_java_file():
    code = "public class Hello {\n  public static void main(String[] args) {\n    System.out.println(1);\n  }\n}"
    result = validate(code, "java")
    assert result.is_valid and result.java_mode == "file"


def test_valid_java_method_snippet():
    result = validate("public int add(int a, int b) { return a + b; }", "java")
    assert result.is_valid and result.java_mode == "class_body"


def test_valid_java_statements_snippet():
    result = validate("int x = 1;\nSystem.out.println(x);", "java")
    assert result.is_valid and result.java_mode == "statements"


def test_java_syntax_error_reports_line_and_column():
    code = "public class A {\n  void f() {\n    int x = ;\n  }\n}"
    result = validate(code, "java")
    assert not result.is_valid
    assert result.error.line == 3
    assert result.error.column is not None


def test_java_unterminated_string():
    result = validate('class A {\n  String s = "abc;\n}', "java")
    assert not result.is_valid
    assert result.error.line == 2
    assert "LexerError" in result.error.message


def test_java_missing_closing_brace():
    result = validate("class A {\n  void f() {}\n", "java")
    assert not result.is_valid
    assert result.error.line is not None


# ---------- helpers ----------

def test_language_from_filename():
    assert language_from_filename("login.py") == "python"
    assert language_from_filename("Main.JAVA") == "java"
    assert language_from_filename("notes.txt") is None
