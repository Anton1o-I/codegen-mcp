import pytest

import files
from files import (
    FileAccessError,
    as_prompt,
    check_output_path,
    locate_quotes,
    read_files,
    write_new_file,
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    (tmp_path / "outside.txt").write_text("outside")
    return root


def test_reads_with_header(project):
    (project / "a.py").write_text("x = 1\ny = 2\n")
    assert as_prompt(read_files(["a.py"])) == "=== FILE: a.py ===\nx = 1\ny = 2\n"


def test_locates_quotes():
    contents = {"a.log": "ok\nERROR disk is full\nERROR disk is full\n"}
    result = locate_quotes("`ERROR disk is full` then `ERROR made this up`", contents)
    assert "`ERROR disk is full`: a.log:2, a.log:3" in result
    assert "`ERROR made this up`: NOT FOUND" in result
    assert "nothing in this answer was verified" in locate_quotes("no quotes", contents)


@pytest.mark.parametrize("name", [
    ".env", ".env.local", "prod.env", "server.pem", "google_token.json",
    "google_credentials.json", "Secrets.yaml", ".git/config",
])
def test_refuses_secrets(project, name):
    path = project / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("x")
    with pytest.raises(FileAccessError, match="secrets"):
        read_files([name])


@pytest.mark.parametrize("name", [".env.example", "tokenizer.py", "secrets.py"])
def test_allows_lookalikes(project, name):
    (project / name).write_text("ok")
    assert read_files([name]) == {name: "ok"}


def test_refuses_paths_outside_project(project):
    (project / "link.txt").symlink_to(project.parent / "outside.txt")
    for path in ("../outside.txt", str(project.parent / "outside.txt"), "link.txt"):
        with pytest.raises(FileAccessError, match="outside the project"):
            read_files([path])


def test_symlink_cannot_disguise_a_secret(project):
    (project / ".env").write_text("KEY=1")
    (project / "notes.txt").symlink_to(project / ".env")
    with pytest.raises(FileAccessError, match="secrets"):
        read_files(["notes.txt"])


def test_refuses_binary_and_oversized(project, monkeypatch):
    (project / "b.bin").write_bytes(b"a\0b")
    with pytest.raises(FileAccessError, match="binary"):
        read_files(["b.bin"])
    monkeypatch.setattr(files, "MAX_TOTAL_BYTES", 10)
    (project / "big.txt").write_text("x" * 11)
    with pytest.raises(FileAccessError, match="total more than"):
        read_files(["big.txt"])


def test_refuses_home_as_project(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for root in (tmp_path / "home", tmp_path):
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
        with pytest.raises(FileAccessError, match="home directory"):
            files.project_root()


def test_output_path_rules(project):
    (project / "exists.py").write_text("keep")
    for path in ("exists.py", "../new.py", ".git/hooks/pre-commit", ".claude/x.md", "no_dir/x.py"):
        with pytest.raises(FileAccessError):
            check_output_path(path)


def test_write_never_overwrites(project):
    target = check_output_path("new.py")
    write_new_file(target, "x = 1")
    assert target.read_text() == "x = 1\n"
    with pytest.raises(FileAccessError, match="already exists"):
        write_new_file(target, "y")
    assert target.read_text() == "x = 1\n"
