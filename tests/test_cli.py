"""命令行端到端测试。"""

from typer.testing import CliRunner

from aigc_director.cli import app

runner = CliRunner()


def test_styles_and_plan():
    r = runner.invoke(app, ["styles"])
    assert r.exit_code == 0 and "cinematic" in r.stdout
    r = runner.invoke(app, ["plan", "--target", "30", "--rhythm", "movie"])
    assert r.exit_code == 0 and "总时长" in r.stdout


def test_storyboard_and_srt(tmp_path, monkeypatch):
    monkeypatch.setenv("DIRECTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DIRECTOR_OUTPUT_DIR", str(tmp_path / "out"))
    srt = tmp_path / "out.srt"
    r = runner.invoke(app, [
        "storyboard", "--script", "雨夜古镜。镜中有人。她伸手触碰。",
        "--theme", "古镜", "--target", "16", "--max-segments", "4", "--srt-out", str(srt),
    ])
    assert r.exit_code == 0, r.output
    assert "质检" in r.stdout
    assert "00:00:00,000 -->" in srt.read_text(encoding="utf-8")


def test_config_redacted():
    r = runner.invoke(app, ["config"])
    assert r.exit_code == 0 and "ark_api_key_configured" in r.stdout


def test_demo_no_render(tmp_path, monkeypatch):
    monkeypatch.setenv("DIRECTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DIRECTOR_OUTPUT_DIR", str(tmp_path / "out"))
    r = runner.invoke(app, ["demo", "--shots", "3", "--no-render"])
    assert r.exit_code == 0, r.output
    assert "演练分镜" in r.stdout
