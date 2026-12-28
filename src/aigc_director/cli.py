"""命令行入口：规划、分镜、渲染、作业检索与离线演练。"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from aigc_director.domain.enums import AspectRatio, RhythmStyle
from aigc_director.domain.errors import DirectorError
from aigc_director.domain.models import StoryInput
from aigc_director.engine.orchestrator import DirectorEngine
from aigc_director.script.composer import validate_storyboard
from aigc_director.script.styles import list_styles
from aigc_director.settings import Settings
from aigc_director.timeline.planner import plan_duration
from aigc_director.timeline.timeline import render_srt

app = typer.Typer(help="确定性程序化视频生产系统", no_args_is_help=True)
console = Console()

DEMO_SCRIPT = (
    "雨夜的旧书馆里，探险家艾琳翻开一面蒙尘的古镜。"
    "镜中映出的不是她的倒影，而是一双沉睡百年的眼睛。"
    "烛火骤暗，镜面裂开一道细缝，冰凉的手穿过玻璃握住了她的手腕。"
    "她没有后退，反而把掌心贴上裂纹，唤出了镜后那个被囚禁的名字。"
    "整座书馆的书架缓缓转向，真正的门第一次出现在月光之下。"
)


def _engine(settings: Settings | None = None) -> DirectorEngine:
    return DirectorEngine(settings=settings)


@app.command()
def styles() -> None:
    """列出全部视觉风格与色板。"""
    table = Table(title="视觉风格")
    for col in ("key", "name", "accent", "palette"):
        table.add_column(col)
    for style in list_styles():
        table.add_row(style.key, style.name, style.accent, " ".join(style.palette))
    console.print(table)


@app.command()
def plan(
    target: int = typer.Option(30, "--target", help="目标总时长（秒）"),
    tolerance: int = typer.Option(2, "--tolerance", help="容差（秒）"),
    max_segments: int = typer.Option(10, "--max-segments", help="最大镜头数"),
    rhythm: RhythmStyle = typer.Option(RhythmStyle.MANJU, "--rhythm"),
    options: str = typer.Option("4,5", "--options", help="允许的逐镜时长，逗号分隔"),
) -> None:
    """只做时长规划，不渲染。"""
    allowed = [int(x.strip()) for x in options.split(",") if x.strip()]
    result = plan_duration(
        target_total_sec=target,
        tolerance_sec=tolerance,
        allowed_durations=allowed,
        min_duration_sec=4,
        max_segments=max_segments,
        prefer_more_cuts=rhythm is RhythmStyle.MANJU,
    )
    console.print(
        f"镜头数 [bold]{result.segment_count}[/bold]，逐镜时长 {list(result.durations)}，"
        f"总时长 [bold]{result.planned_total}s[/bold]，命中容差: {result.in_tolerance}"
    )


@app.command()
def storyboard(
    script: str = typer.Option(..., "--script", "-s", help="剧本提示词"),
    theme: str = typer.Option("未命名故事", "--theme"),
    style: str | None = typer.Option(None, "--style", help="视觉风格，默认取 DIRECTOR_STYLE"),
    rhythm: RhythmStyle | None = typer.Option(None, "--rhythm", help="默认取 DIRECTOR_RHYTHM"),
    target: int = typer.Option(30, "--target"),
    max_segments: int = typer.Option(10, "--max-segments"),
    srt_out: Path | None = typer.Option(None, "--srt-out", help="输出 SRT 路径"),
) -> None:
    """生成分镜与质检报告（纯离线，不渲染）。"""
    settings = Settings.from_env()
    story = StoryInput(
        theme=theme, summary=script[:200], script_prompt=script,
        style=style or settings.default_style,
        rhythm_style=rhythm or settings.default_rhythm,
        aspect_ratio=settings.default_aspect,
        target_duration_sec=target, max_segments=max_segments,
    )
    engine = _engine(settings)
    job = engine.create_job(story)
    board = engine.storyboard(job.job_id)
    job = engine.get_job(job.job_id)
    assert job.timeline is not None
    quality = validate_storyboard(board, target, 2, job.timeline.in_tolerance)

    table = Table(title=f"分镜 · {board.overall_title} ({board.total_duration_sec}s)")
    for col in ("#", "幕/类型", "时长", "转场", "钩子"):
        table.add_column(col)
    for shot in board.shots:
        table.add_row(
            str(shot.number), f"{shot.title[:10]} / {shot.kind.value}",
            f"{shot.duration_sec}s", shot.transition.value, shot.golden_hook[:38],
        )
    console.print(table)
    console.print(
        f"质检 [bold]{quality.score:.0f}[/bold] 分，"
        f"通过: {quality.passed}，总时长: {job.timeline.total_sec}s"
    )
    if srt_out:
        srt_out.parent.mkdir(parents=True, exist_ok=True)
        srt_out.write_text(render_srt(job.timeline), encoding="utf-8")
        console.print(f"SRT 已写入 {srt_out}")


@app.command()
def render(
    script: str = typer.Option(..., "--script", "-s"),
    theme: str = typer.Option("未命名故事", "--theme"),
    style: str | None = typer.Option(None, "--style", help="视觉风格，默认取 DIRECTOR_STYLE"),
    rhythm: RhythmStyle | None = typer.Option(None, "--rhythm", help="默认取 DIRECTOR_RHYTHM"),
    aspect: AspectRatio | None = typer.Option(None, "--aspect", help="默认取 DIRECTOR_ASPECT"),
    target: int = typer.Option(30, "--target"),
    max_segments: int = typer.Option(10, "--max-segments"),
    output_name: str | None = typer.Option(None, "--output-name"),
    burn_srt: bool = typer.Option(True, "--burn-srt/--no-burn-srt"),
) -> None:
    """端到端渲染：分镜 → 矢量帧 → 片段 → 合成 MP4 + SRT + manifest。"""
    settings = Settings.from_env()
    story = StoryInput(
        theme=theme, summary=script[:200], script_prompt=script,
        style=style or settings.default_style,
        rhythm_style=rhythm or settings.default_rhythm,
        aspect_ratio=aspect or settings.default_aspect,
        target_duration_sec=target,
        max_segments=max_segments, output_name=output_name,
    )
    job = _engine(settings).run(story, burn_srt=burn_srt)
    console.print(f"作业 [bold]{job.job_id}[/bold] 状态: {job.status.value}")
    for artifact in job.artifacts:
        if artifact.kind.value == "video":
            console.print(f"  成片: {artifact.path} ({artifact.size_bytes / 1024:.0f} KB)")


@app.command()
def demo(
    shots: int = typer.Option(4, "--shots", min=1, max=10, help="限定分镜数（便于快速演练）"),
    no_render: bool = typer.Option(False, "--no-render", help="只生成分镜与时间轴"),
    burn_srt: bool = typer.Option(True, "--burn-srt/--no-burn-srt"),
) -> None:
    """离线演练：无需任何密钥，产出真实帧、SRT 与 MP4。"""
    story = StoryInput(
        theme="古镜之门",
        summary=DEMO_SCRIPT[:200],
        script_prompt=DEMO_SCRIPT,
        style="dark",
        rhythm_style=RhythmStyle.MANJU,
        max_segments=shots,
        target_duration_sec=min(30, shots * 5),
        output_name="demo_gold_mirror",
    )
    engine = _engine()
    job = engine.create_job(story)
    board = engine.storyboard(job.job_id)
    current = engine.get_job(job.job_id)
    assert current.quality is not None
    console.print(f"演练分镜 {len(board.shots)} 镜，{board.total_duration_sec}s，质检 {current.quality.score:.0f} 分")
    if not no_render:
        finished = engine.render(job.job_id, burn_srt=burn_srt)
        console.print(f"完成: {finished.status.value}，产物 {len(finished.artifacts)} 件")
        for artifact in finished.artifacts:
            if artifact.kind.value == "video" and "final" in artifact.path:
                console.print(f"  成片: {artifact.path}")


@app.command()
def jobs(limit: int = typer.Option(20, "--limit")) -> None:
    """列出历史作业。"""
    table = Table(title="作业台账")
    for col in ("job_id", "status", "stage", "updated_at"):
        table.add_column(col)
    for job in _engine().list_jobs(limit):
        table.add_row(job.job_id, job.status.value, job.stage, job.updated_at.isoformat())
    console.print(table)


@app.command()
def show(job_id: str) -> None:
    """查看单个作业详情（脱敏输出）。"""
    job = _engine().get_job(job_id)
    console.print(json.dumps({
        "job_id": job.job_id,
        "status": job.status.value,
        "stage": job.stage,
        "input": job.input.model_dump(mode="json", exclude={"script_prompt"}),
        "timeline_total_sec": job.timeline.total_sec if job.timeline else None,
        "quality_score": job.quality.score if job.quality else None,
        "artifacts": [a.model_dump(mode="json") for a in job.artifacts],
        "error": job.error,
    }, ensure_ascii=False, indent=2))


@app.command()
def config() -> None:
    """查看脱敏后的运行配置。"""
    console.print_json(json.dumps(Settings.from_env().redacted(), ensure_ascii=False, default=str))


def main() -> None:
    try:
        app()
    except DirectorError as exc:
        console.print(f"[red]错误:[/red] {exc}")
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":
    main()
