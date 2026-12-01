from app import config


# ---------- paste ----------

def test_paste_valid_python(client):
    r = client.post("/api/submissions", json={"language": "python", "code": "print('hi')"})
    assert r.status_code == 201
    body = r.json()
    assert body["is_valid"] is True
    assert body["source"] == "paste"
    assert body["submission_id"].startswith("sub_")


def test_paste_language_is_case_insensitive(client):
    r = client.post("/api/submissions", json={"language": "Java", "code": "int x = 1;"})
    assert r.status_code == 201
    assert r.json()["language"] == "java"


def test_paste_invalid_code_returns_422_with_line(client):
    r = client.post("/api/submissions", json={"language": "python", "code": "if True\n    pass"})
    assert r.status_code == 422
    body = r.json()
    assert body["is_valid"] is False
    assert body["syntax_error"]["line"] == 1


def test_unsupported_language_returns_400(client):
    r = client.post("/api/submissions", json={"language": "ruby", "code": "puts 1"})
    assert r.status_code == 400
    assert "Python and Java" in r.json()["detail"]


def test_empty_code_returns_400(client):
    r = client.post("/api/submissions", json={"language": "python", "code": "   \n "})
    assert r.status_code == 400


def test_paste_too_large_returns_413(client):
    code = "x = 1\n" * (config.MAX_CODE_BYTES // 6 + 10)
    r = client.post("/api/submissions", json={"language": "python", "code": code})
    assert r.status_code == 413


# ---------- upload ----------

def test_upload_python_file(client, samples):
    with open(samples / "valid_login.py", "rb") as f:
        r = client.post("/api/submissions/upload", files={"file": ("valid_login.py", f, "text/x-python")})
    assert r.status_code == 201
    body = r.json()
    assert body["language"] == "python"
    assert body["filename"] == "valid_login.py"


def test_upload_java_file(client, samples):
    with open(samples / "UserService.java", "rb") as f:
        r = client.post("/api/submissions/upload", files={"file": ("UserService.java", f, "text/x-java")})
    assert r.status_code == 201
    assert r.json()["language"] == "java"


def test_upload_invalid_java_returns_422(client, samples):
    with open(samples / "Broken.java", "rb") as f:
        r = client.post("/api/submissions/upload", files={"file": ("Broken.java", f, "text/x-java")})
    assert r.status_code == 422
    assert r.json()["syntax_error"]["line"] == 4


def test_upload_wrong_extension_returns_415(client):
    r = client.post("/api/submissions/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 415


def test_upload_language_mismatch_returns_400(client):
    r = client.post(
        "/api/submissions/upload",
        files={"file": ("a.py", b"x = 1", "text/x-python")},
        data={"language": "java"},
    )
    assert r.status_code == 400


def test_upload_too_large_returns_413(client):
    big = b"x = 1\n" * (config.MAX_CODE_BYTES // 6 + 10)
    r = client.post("/api/submissions/upload", files={"file": ("big.py", big, "text/x-python")})
    assert r.status_code == 413


def test_upload_non_utf8_returns_400(client):
    r = client.post("/api/submissions/upload", files={"file": ("a.py", b"\xff\xfe\x00bad", "text/x-python")})
    assert r.status_code == 400


def test_upload_strips_folder_path_from_filename(client):
    r = client.post("/api/submissions/upload", files={"file": ("../../etc/a.py", b"x = 1", "text/x-python")})
    assert r.status_code == 201
    assert r.json()["filename"] == "a.py"


# ---------- get / delete ----------

def test_get_and_delete_submission(client):
    created = client.post("/api/submissions", json={"language": "python", "code": "x = 1"}).json()
    sid = created["submission_id"]

    r = client.get(f"/api/submissions/{sid}")
    assert r.status_code == 200
    assert r.json()["code"] == "x = 1"

    assert client.delete(f"/api/submissions/{sid}").status_code == 204
    assert client.get(f"/api/submissions/{sid}").status_code == 404


def test_get_unknown_submission_returns_404(client):
    assert client.get("/api/submissions/sub_doesnotexist").status_code == 404
