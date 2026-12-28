# aigc-video-director

**确定性程序化视频生产系统**：从一段故事提示词出发，规划精确时间轴、生成结构化分镜、用纯代码渲染矢量画面，再由 FFmpeg 合成 MP4 与 SRT 字幕。

不依赖图像/视频生成 API、不消耗积分、**画面内严格无文字**（字幕走独立 SRT 轨道）。可选的 LLM 后端只用于剧本分镜增强，失败自动降级到本地确定性拆解。

## 和上一版的区别

| 上一版 (v4) | 现在 (v5) |
|---|---|
| API key 写死在 `config.py` | 密钥只来自 `ARK_API_KEY`，产物与配置输出全部脱敏 |
| 依赖文件写成 `requirement.txt`，文档与代码不一致 | `pyproject.toml` 统一依赖与打包，`pip install -e .` 即可 |
| 时长规划只支持 `[4,5]` 硬编码 | 精确 DP 规划器，支持任意合法单镜时长与节奏偏好，保留旧接口 |
| 依赖外部 Nginx 图片目录与视频生成服务 | 纯 PIL 矢量渲染 + 本地 FFmpeg 合成，完全离线可跑 |
| 无测试（仅一个手跑脚本）、无类型检查 | 完整 pytest 离线测试集 + `mypy --strict` |
| 无状态管理 | SQLite WAL checkpoint、事件日志、内容寻址素材台账、可续跑 |

## 快速开始

```bash
pip install -e ".[dev]"
aigc-director styles                  # 12 种视觉风格
aigc-director plan --target 30        # 只看时长规划
aigc-director demo --shots 4          # 离线端到端：真实帧 + SRT + MP4
```

自定义故事：

```bash
aigc-director render \
  --script "雨夜的旧书馆里，艾琳翻开一面古镜，镜中映出的却不是她的倒影。" \
  --theme "古镜之门" --style dark --rhythm manju --target 30 --max-segments 10
```

输出目录（默认 `./outputs/<output_name-or-job_id>/`）：

- `frames/shot_001.png` …：纯几何矢量画面，同一输入永远同一画面
- `clips/shot_001.mp4` …：逐镜定长片段
- `subtitles.srt`：精确对齐时间轴的旁白字幕
- `final.mp4` / `final_subtitled.mp4`：合成成片（若 FFmpeg 带 libass 则同时烧录字幕）
- `manifest.json`：分镜、时间轴、质检分数与全部素材 SHA-256（配置脱敏）

## 架构

```text
src/aigc_director/
├── domain/       Pydantic v2 强类型模型、枚举、异常层次
├── timeline/     精确 DP 时长规划器、毫秒时间轴、SRT 生成
├── script/       12 种风格色板/提示词、三幕剧分镜拆解、规则质检、可选 LLM
├── render/       PIL 矢量分镜帧渲染、FFmpeg 片段/拼接/烧录/尾帧提取
├── assets/       SHA-256 内容寻址素材注册表
├── storage/      SQLite WAL 作业 checkpoint 与素材索引
├── engine/       created → planned → storyboarded → rendering → completed 状态机
└── cli.py        Typer + Rich 命令行
```

### 确定性时长规划

`plan_duration()` 在 `[target - tolerance, target + tolerance]` 内用动态规划枚举镜头数与逐镜组合，按「命中容差 → 距目标最近 → 长镜聚集最少 → 节奏偏好」排序，再把长镜头均匀分散，避免堆在片头。`plan_segment_durations()` 保留旧签名兼容调用方。

### 尾帧续接

镜头 `transition=tailframe_continue` 时，渲染器提取上一镜尾帧并与本镜 first frame 按 0.82 权重混合，形成视觉连续性；所有交接帧登记进素材台账。

## 配置

复制 `.env.example` 为 `.env`。全部可选，默认离线运行：

| 变量 | 说明 |
|---|---|
| `ARK_API_KEY` | 可选，启用 LLM 剧本增强 |
| `ARK_API_BASE` / `ARK_CHAT_MODEL` | 模型端点与名称 |
| `DIRECTOR_DATA_DIR` | SQLite 与素材库目录，默认 `./data` |
| `DIRECTOR_OUTPUT_DIR` | 产物目录，默认 `./outputs` |
| `DIRECTOR_TARGET_DURATION` / `DIRECTOR_TOLERANCE` | 目标总时长与容差 |
| `DIRECTOR_SEGMENT_OPTIONS` | 允许的逐镜时长，默认 `4,5` |
| `DIRECTOR_STYLE` / `DIRECTOR_RHYTHM` / `DIRECTOR_ASPECT` | CLI 未显式指定时的默认风格 / 节奏（`manju`/`movie`）/ 画幅（`9:16`/`16:9`/`1:1`） |
| `DIRECTOR_FPS` | 帧率，默认 24 |

## 验证

```bash
ruff check src tests
python3 -m mypy src
python3 -m pytest -q
```

GitHub Actions CI 在 Python 3.11 / 3.12 矩阵上自动执行上述全部检查。

## License

MIT
