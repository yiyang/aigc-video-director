"""AVD CLI — project, script, alignment, incremental render and workbench."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from avd.audio.align import check_alignment, parse_word_cues
from avd.compose.qc import run_qc
from avd.config.models import ProjectConfig, load_config, save_config
from avd.config.presets import get_preset
from avd.domain.dsl import apply_render_config, load_project, save_project
from avd.domain.scene import Project
from avd.orchestration.engine import RenderEngine
from avd.storage.assets import AssetLibrary
from avd.storage.db import Database
from avd.timeline.builder import build_timeline
from avd.timeline.script import parse_script

app = typer.Typer(no_args_is_help=True, add_completion=False, help="AVD 视频生产工作台")
console = Console()


def _project_paths(project_arg: str) -> tuple[Path, Path, Path]:
    root = Path(project_arg).resolve()
    config_path = root / "config.json"
    project_path = root / "project.json"
    cfg = load_config(config_path)
    proj = load_project(project_path)
    # The config is authoritative for output geometry; keep the project in step.
    apply_render_config(proj, cfg)
    return root, cfg, proj


def _sync_render_settings(proj: Project, cfg: ProjectConfig) -> Project:
    """Keep the project's geometry in step with the config."""
    return apply_render_config(proj, cfg)


@app.command()
def init(
    name: str,
    directory: Path | None = typer.Option(None, "--dir", "-d"),
    preset: str = typer.Option("knowledge_portrait", "--preset"),
) -> None:
    """Create a new editable project directory."""
    root = directory or Path(name)
    if (root / "config.json").exists() or (root / "project.json").exists():
        raise typer.BadParameter(f"目录已有工程文件，拒绝覆盖: {root}")
    cfg = get_preset(preset, name)
    proj = Project(id=name, name=name, width=cfg.render.width, height=cfg.render.height, fps=cfg.render.fps)
    save_config(cfg, root / "config.json")
    save_project(proj, root / "project.json")
    console.print(f"[green]已创建工程[/green] {root}（预设 {preset}）")


@app.command()
def script(
    project_arg: str = typer.Argument(..., help="工程目录"),
    file: Path | None = typer.Option(None, "--file", "-f", help="脚本文本文件"),
    text: str | None = typer.Option(None, "--text", "-t", help="直接传入脚本文本"),
) -> None:
    """Import a plain-text script into editable narration lines and shots."""
    root, cfg, proj = _project_paths(project_arg)
    source = file.read_text(encoding="utf-8") if file else text
    if not source:
        raise typer.BadParameter("请提供 --file 或 --text")
    lines, shots = parse_script(
        source,
        default_source=cfg.sources.default_source,
        group_lines_per_shot=cfg.timeline.group_lines_per_shot,
    )
    proj.script = source
    proj.narrations = lines
    proj.shots = shots
    build_timeline(proj, cfg)
    save_project(proj, root / "project.json")
    console.print(f"[green]已导入[/green] {len(lines)} 句旁白，{len(shots)} 个分镜")


@app.command()
def align(
    project_arg: str,
    cues_file: Path,
    apply: bool = typer.Option(False, "--apply", help="通过校验后写回时间轴"),
) -> None:
    """Validate word-level alignment cues and optionally apply exact timings."""
    root, cfg, proj = _project_paths(project_arg)
    payload = json.loads(cues_file.read_text(encoding="utf-8"))
    cues = parse_word_cues(payload)
    report = check_alignment(proj.narrations, cues, tolerance_ms=cfg.timeline.align_tolerance_ms)
    console.print(report.summary())
    for err in report.errors:
        console.print(f"  [red]✗[/red] {err}")
    for warn in report.warnings:
        console.print(f"  [yellow]![/yellow] {warn}")
    if not report.ok:
        raise typer.Exit(1)
    if apply:
        by_line: dict[str, list] = {}
        for c in cues:
            key = c.line_id or ""
            by_line.setdefault(key, []).append(c)
        for line in proj.narrations:
            matched = by_line.get(line.id) or [c for c in cues if line.start_ms <= c.start_ms <= line.end_ms]
            if matched:
                line.start_ms = min(c.start_ms for c in matched)
                line.end_ms = max(c.end_ms for c in matched)
        build_timeline(proj, cfg)
        save_project(proj, root / "project.json")
        console.print("[green]已写回精确时间轴[/green]")


@app.command()
def draft(
    project_arg: str,
    topic: str = typer.Argument(..., help="选题，如「费曼路径积分」"),
    extra: str = typer.Option("", "--extra", help="补充要求"),
    lines: int = typer.Option(9, "--lines", help="期望的口播句数"),
    apply: bool = typer.Option(False, "--apply", help="直接写入工程（否则只打印）"),
) -> None:
    """Generate a narration draft from a topic with an LLM.

    The model only proposes the words — shot boundaries and timings still
    come from the measured voice, so a draft never locks the timeline.
    """
    from avd.script.llm import ScriptGenerationError, generate_script

    root, cfg, proj = _project_paths(project_arg)
    try:
        result = generate_script(topic, cfg.backends, extra=extra, line_target=lines)
    except ScriptGenerationError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(1) from exc

    console.print(f"[green]{result.title or '未命名选题'}[/green]")
    for idx, line in enumerate(result.lines, start=1):
        console.print(f"  {idx:>2}. {line}")
    if result.notes:
        console.print(f"[muted]{result.notes}[/muted]")

    if apply:
        script_text = result.to_script()
        narration, shots = parse_script(
            script_text,
            default_source=cfg.sources.default_source,
            group_lines_per_shot=cfg.timeline.group_lines_per_shot,
        )
        if result.shot_titles:
            for shot, title in zip(shots, result.shot_titles):
                shot.title = title
        proj.script = script_text
        proj.narrations = narration
        proj.shots = shots
        build_timeline(proj, cfg)
        save_project(proj, root / "project.json")
        console.print(f"[green]已写入[/green] {len(narration)} 句旁白，{len(shots)} 个分镜")


@app.command()
def style(
    project_arg: str,
    preset: str | None = typer.Argument(None, help="风格 key，见 avd style --list"),
    list_styles: bool = typer.Option(False, "--list", help="列出全部风格"),
    no_palette: bool = typer.Option(False, "--no-palette", help="只切换风格，不改配色"),
) -> None:
    """Switch the project's visual direction."""
    from avd.style.presets import UnknownStyleError, get_style, list_styles as all_styles, style_palette

    if list_styles:
        for st in all_styles():
            console.print(f"  [bold]{st.key}[/bold]  {st.name}  [muted]{'/'.join(st.tags)}[/muted]")
        return

    root, cfg, proj = _project_paths(project_arg)
    key = preset or cfg.style.preset
    try:
        st = get_style(key)
    except UnknownStyleError as exc:
        console.print(f"[red]✗[/red] {exc}")
        raise typer.Exit(1) from exc

    cfg.style.preset = st.key
    cfg.style.apply_palette = not no_palette
    save_config(cfg, root / "config.json")

    if not no_palette:
        proj.style.colors.update(style_palette(st))
    proj.metadata["style_preset"] = st.key
    save_project(proj, root / "project.json")
    console.print(f"[green]已切换风格[/green] {st.name} ({st.key})")


@app.command()
def mix(
    project_arg: str,
    shot_id: str = typer.Argument(..., help="目标分镜 id"),
    asset_id: str | None = typer.Option(None, "--asset", help="作为背景的素材 id"),
    clear: bool = typer.Option(False, "--clear", help="移除背景，回到纯矢量"),
    opacity: float = typer.Option(1.0, "--opacity", help="背景不透明度 0-1"),
    scrim: float = typer.Option(0.35, "--scrim", help="背景蒙版浓度 0-1，保证文字可读"),
) -> None:
    """Mix a real or AI image behind a shot's vector layer.

    This is the mixed-source mode: atmosphere from a photo or an AI snapshot,
    precision from the code-drawn card on top.
    """
    root, cfg, proj = _project_paths(project_arg)
    shot = next((s for s in proj.shots if s.id == shot_id), None)
    if shot is None:
        console.print(f"[red]✗[/red] 分镜不存在: {shot_id}")
        raise typer.Exit(1)

    if clear:
        shot.background_asset_id = None
        shot.background_opacity = 1.0
        shot.background_scrim = 0.0
    else:
        if not asset_id:
            raise typer.BadParameter("请用 --asset 指定素材 id，或用 --clear 移除背景")
        if asset_id not in proj.assets:
            console.print(f"[red]✗[/red] 素材不存在: {asset_id}")
            raise typer.Exit(1)
        asset = proj.assets[asset_id]
        shot.background_asset_id = asset_id
        shot.background_opacity = opacity
        shot.background_scrim = scrim
        # The background's own origin is recorded so the workbench can show
        # which route produced this frame.
        shot.source = asset.source
        console.print(
            f"[green]已混排[/green] {shot_id} ← {asset_id} ({asset.source})，蒙版 {scrim:.2f}"
        )

    build_timeline(proj, cfg)
    save_project(proj, root / "project.json")
    console.print(f"分镜 {shot_id} 来源: {shot.source} | 背景: {shot.background_asset_id or '无'}")


@app.command()
def voice(
    project_arg: str,
    refresh: bool = typer.Option(False, "--refresh", help="忽略缓存，重新合成全部语音"),
    gap_ms: int | None = typer.Option(None, "--gap", help="语音块之间的间隔（毫秒）"),
) -> None:
    """Synthesize real narration, measure its true length, and re-derive the timeline.

    This is the voice-first ground truth: shot boundaries come from the
    measured audio, not from a character-count estimate.
    """
    from avd.audio.synthesis import synthesize_narration

    root, cfg, proj = _project_paths(project_arg)
    audio_dir = root / cfg.storage.audio_dir
    result = synthesize_narration(
        proj.narrations,
        audio_dir,
        cfg.audio,
        cache_dir=audio_dir / "cache",
        gap_ms=cfg.audio.inter_block_gap_ms if gap_ms is None else gap_ms,
        reuse=not refresh,
    )
    if not result.blocks:
        raise typer.BadParameter("工程没有旁白内容，先执行 avd script")

    applied = 0
    for line in proj.narrations:
        timing = result.line_timings.get(line.id)
        if not timing:
            continue
        line.start_ms, line.end_ms = timing
        applied += 1

    build_timeline(proj, cfg)
    save_project(proj, root / "project.json")
    console.print(f"[green]已合成[/green] {result.summary()}")
    console.print(f"写回真实时长: {applied}/{len(proj.narrations)} 句 | 音轨: {result.master_path}")
    if applied < len(proj.narrations):
        console.print("[yellow]![/yellow] 部分旁白未能精确对齐，已按块内比例分配")


@app.command()
def timeline(project_arg: str) -> None:
    """Show the current voice-first timeline."""
    _, _, proj = _project_paths(project_arg)
    table = Table(title=f"{proj.name} · 时间轴 ({proj.duration_ms / 1000:.2f}s)")
    table.add_column("#", justify="right")
    table.add_column("镜头")
    table.add_column("来源")
    table.add_column("起止 (s)")
    table.add_column("时长 (s)", justify="right")
    table.add_column("旁白")
    visual = next((t for t in proj.tracks if t.id == "visual"), None)
    for idx, clip in enumerate(visual.clips if visual else [], start=1):
        shot = next((s for s in proj.shots if s.id == clip.shot_id), None)
        table.add_row(
            str(idx),
            (shot.title if shot else clip.id)[:28],
            clip.source,
            f"{clip.start_ms / 1000:.2f} → {clip.end_ms / 1000:.2f}",
            f"{clip.duration_ms / 1000:.2f}",
            " / ".join(ln.text[:18] for ln in proj.narrations if ln.id in clip.narration_ids),
        )
    console.print(table)


@app.command()
def asset(
    project_arg: str,
    file: Path,
    source: str = typer.Option("stock", "--source", "-s", help="stock | generated"),
    shot_id: str | None = typer.Option(None, "--shot", help="绑定到指定分镜"),
    prompt: str | None = typer.Option(None, "--prompt"),
    model: str | None = typer.Option(None, "--model"),
) -> None:
    """Register a stock asset or adopt a generated snapshot for a shot."""
    root, cfg, proj = _project_paths(project_arg)
    db = Database(root / cfg.storage.db_path, wal=cfg.storage.wal_mode)
    lib = AssetLibrary(db, root / cfg.storage.asset_dir, algorithm=cfg.storage.hash_algorithm)
    if source == "generated":
        if not shot_id:
            raise typer.BadParameter("generated 快照必须用 --shot 指定所属分镜")
        rec = lib.adopt_snapshot(shot_id, file, prompt=prompt, model=model)
    elif source == "stock":
        rec = lib.register(file, source="stock")
    else:
        raise typer.BadParameter("source 只能是 stock 或 generated")
    proj.assets[rec.id] = rec
    if shot_id:
        for shot in proj.shots:
            if shot.id == shot_id:
                if source == "generated":
                    shot.snapshot_id = rec.id
                else:
                    shot.asset_id = rec.id
                shot.source = source  # type: ignore[assignment]
        build_timeline(proj, cfg)
    save_project(proj, root / "project.json")
    console.print(f"[green]已入库[/green] {rec.id} ({source}, sha256={rec.sha256[:12]}…)")


@app.command()
def render(project_arg: str) -> None:
    """Render only changed clips, then assemble MP4 + SRT + project bundle."""
    root, cfg, proj = _project_paths(project_arg)
    engine = RenderEngine(proj, cfg, root)
    build_timeline(proj, cfg)
    # Persist the resolved geometry so the project file matches what was rendered.
    save_project(proj, root / "project.json")
    result = engine.run()
    console.print(
        f"[green]完成[/green] {result.output_mp4.name} | 帧 {result.frame_count} | "
        f"重渲 {len(result.dirty_clips)} 镜 / 复用 {len(result.cached_clips)} 镜"
    )
    if result.qc:
        console.print(result.qc.summary())
        for err in result.qc.errors:
            console.print(f"  [red]✗[/red] {err}")
    console.print(f"字幕: {result.srt_path}\n工程包: {result.bundle_dir}")


@app.command()
def qc(file: Path) -> None:
    """Inspect an existing video file."""
    report = run_qc(file, ProjectConfig().compose)
    console.print(report.summary())
    for err in report.errors:
        console.print(f"  [red]✗[/red] {err}")
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def preview(
    project_arg: str,
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
) -> None:
    """Launch the local timeline workbench."""
    import uvicorn

    from avd.web.app import create_app

    root, cfg, proj = _project_paths(project_arg)
    uvicorn.run(create_app(root, cfg, proj), host=host, port=port)


if __name__ == "__main__":
    app()
