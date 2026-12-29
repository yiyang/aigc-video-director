# AVD · 可编辑的多模态视频生产工作台

> 以脚本与毫秒级时间轴为唯一事实源，混合程序化信息图、真实素材与 AI 氛围镜头；先声后画，逐镜可编辑、可回滚、增量重渲，确定性交付。
>
> 产品定义与取舍见 [`PRODUCT.md`](PRODUCT.md)。旧版「30 秒 / 4-5 秒硬约束 / 纯视觉无字」实现已归档在 [`legacy/`](legacy/)。

## 快速开始

```bash
export PYTHONPATH=src                 # 或 pip install -e ".[dev]"
python3 -m avd.cli.app init my_video --preset knowledge_portrait
python3 -m avd.cli.app script my_video --file script.txt
python3 -m avd.cli.app voice my_video        # 合成真实配音，按实测时长重建时间轴
python3 -m avd.cli.app timeline my_video
python3 -m avd.cli.app render my_video
python3 -m avd.cli.app preview my_video --port 8765
```

渲染产物：`my_video/output/<id>.mp4`、`.srt`，以及 `output/bundle/`（工程包：`project.json` + `config.json` + `subtitles.srt` + `manifest.json`）。

> `voice` 需要联网调用 TTS（默认 edge-tts）。离线环境把 `audio.tts_backend` 设为 `silent`，流程其余部分不变。

> **前置依赖**：`voice` / `render` 需要 `ffmpeg` 与 `ffprobe` 在 `PATH` 上，且所用 ffmpeg 构建需**自带 H.264 编码器**。
> 发行版自带的 ffmpeg 包不保证包含 `libx264`（部分 Ubuntu 版本即缺失），缺失时报错为
> `Error selecting an encoder / Encoder not found`。可用 `ffmpeg -hide_banner -encoders | grep libx264` 自检；
> 若缺失，装 `libx264-dev`（apt）或改用自带编码器的静态构建。默认 `compose.video_codec` 为 `libx264`；
> `libopenh264` 需另行安装 Cisco 的 OpenH264 库，`h264_nvenc` 需 NVIDIA GPU。

## 工作流

```
脚本文本 ──► 旁白 + 分镜（可人工增删改）──► 真实配音 + 边界对齐（先定时间）
                                                │
                    ┌───────────────────────────┴───────────────────────────┐
                    ▼                           ▼                           ▼
             vector 程序化                stock 真实素材              generated AI 镜头
          数字准 · 中文排版清晰           哈希去重 · 裁切入库           采纳即快照，不再调用模型
                    └───────────────────────────┬───────────────────────────┘
                                                ▼
                              毫秒级时间轴（唯一事实源，无黑帧间隙）
                                                ▼
                     内容哈希增量重渲 ──► 质检闸 ──► MP4 / SRT / 工程包
```

## 命令一览

| 命令 | 作用 |
| --- | --- |
| `init <name> --preset` | 创建工程，预设：`knowledge_portrait` / `knowledge_landscape` / `draft_fast` |
| `draft <topic> [--apply]` | 用 LLM 从选题生成口播稿草案（只出文字，不锁时间轴） |
| `script --file` / `--text` | 导入脚本，拆分为旁白与分镜草案 |
| `voice [--refresh] [--gap]` | 合成真实配音，实测每句时长后写回时间轴并重建镜头边界 |
| `mix <shot_id> --asset <id>` | 把真实/AI 素材叠到镜头背景层，与矢量信息图共存 |
| `style [preset] [--list]` | 切换视觉方向（16 种，含中文知识类风格） |
| `align <cues.json> [--apply]` | 校验外部字级对齐 cue，拼回原稿一致后写回精确时间轴 |
| `timeline` | 查看当前时间轴（镜头、来源、起止、旁白） |
| `asset add <file> --source stock\|generated --shot <id>` | 素材入库去重，或采纳 AI 快照并绑定到分镜 |
| `render` | 只重渲内容哈希变化的镜头，合成成片与工程包 |
| `preview --port` | 启动本地工作台（时间轴 + 逐帧预览 + 单镜编辑 + 背景层 + 增量渲染） |
| `qc <file.mp4>` | 对成片执行 ffprobe 质检 |

## 三态混合镜头

一个镜头不只有一种来源。`Shot.background_asset_id` 把真实素材或 AI 快照放在矢量层**底下**，于是同一屏里既有氛围（照片）也有精确（信息图）。

```
z = -10   背景素材层   真实照片 / AI 采纳快照
z =  -9   蒙版层       半透明遮罩，保证文字可读
z =   0   矢量层       标题、正文、图表、进度条
```

- `avd mix <shot_id> --asset <id> --scrim 0.4` 在命令行设置；
- 工作台右侧可直接选背景素材、调不透明度与蒙版浓度；
- 蒙版浓度是文字可读性的关键：照片越花，浓度越高。

## 真实配音链路

`avd voice` 是「先声后画」的地基——镜头边界来自**实测语音时长**，不是按字数估算。

1. **分块合成**：旁白按 `audio.tts_unit`（`sentence` / `block` / `act`）与 `block_chars` 切成合成单元，改一句只重合成受影响的块。
2. **内容哈希缓存**：缓存键是 `sha256(块文本 | 音色 | 语速)`，未变的块不重复请求。
3. **边界回写**：TTS 返回的句级边界映射回旁白行，写入真实 `start_ms` / `end_ms`。中文音色返回句级边界，实测与音频真实时长偏差 < 15 ms。
4. **主轨合成**：各块按绝对偏移写入同一条 PCM 母带，块间空隙即为停顿，成片音画严格对齐。

音色与语速在 `config.json` 的 `audio` 段：`voice`（如 `zh-CN-XiaoxiaoNeural`）、`speed`、`tts_backend`（`edge` / `volc` / `silent`）。

## 工作台

`avd preview my_video` 后打开 `http://127.0.0.1:8765`：

- 底部时间轴按素材来源着色（`vector` 蓝 / `stock` 绿 / `generated` 紫），点击镜头定点预览；
- 右侧可改标题、模板、来源与参数（JSON），并为镜头挑选背景素材、调背景不透明度与蒙版浓度；
- 「增量渲染」只重算变更镜头，并展示 dirty / cached 与 QC 结果。

## 核心设计

- **先声后画**：镜头边界由旁白对齐时间推导，不写死秒数；两遍算法延展边界消除黑帧间隙。
- **全局帧对齐**：编码帧按项目绝对时间采样，成片时长与时间轴一致（误差 ≤ 半帧），同时按镜头做缓存键。
- **帧内容寻址**：光栅化前按 SVG 内容哈希去重，静态卡片多帧只光栅化一次——40 秒成片全量重渲约 10 秒。
- **三态来源平等 + 可叠加**：`Shot.source` 统一声明来源；AI 分镜必须 `snapshot_id` 入库后才可通过 DSL 校验；`background_asset_id` 让素材层与矢量层共存。
- **自包含帧**：图片以 data URI 内联进 SVG，帧不依赖文件系统布局，可复现。
- **配置即真相**：`config.render` 是输出几何的唯一权威，改配置即刻生效并写回工程文件。
- **PVK 内核复用**：矢量排版、中文折行、音频对齐与质检沿用 `procedural-video-kit` 的已验证方案，不重复造图形后端。
- **配置可迁移**：`config_version` 从旧版 v1/v2 自动迁移到 v3，历史 4/5 秒参数仅作为 `tags` 溯源，不再约束时间轴。

## 测试

```bash
PYTHONPATH=src python3 -m pytest -q -p no:pylama
```

含 43 项断言，覆盖配置与迁移、DSL 校验、先声后画时间轴、中文排版、SRT/对齐、素材去重与快照、增量渲染端到端、工作台 API、真实配音合成与缓存、三态混排与图层顺序。

## 示例样片

`examples/path_integral/` 是一条真实物理科普选题（费曼路径积分），9 镜 / 40.87s / 1080×1920，真实中文配音，其中 2 镜使用三态混合（氛围素材打底 + 矢量信息图压上），已跑通 MP4 + SRT + 工程包。
