# Talking Video Factory

基于「人物模板视频 + 文案 + CosyVoice 声音克隆 + MuseTalk 口型同步 + ffmpeg 合成」批量生成同一人物的口播视频。

本仓库只做控制器，不包含 CosyVoice、MuseTalk 源码和模型权重。推荐目录：

```text
ai-video-workspace/
  CosyVoice/
  MuseTalk/
  talking_video_factory/
```

Windows / Ubuntu 的完整安装、模型权重、运行和迁移说明见 [docs/install_windows_ubuntu.md](docs/install_windows_ubuntu.md)。

## 安装控制器

### macOS / Linux

```bash
cd ai-video-workspace/talking_video_factory
conda create -n tvf -y python=3.10
conda activate tvf
pip install -r requirements.txt
pip install -e .
```

### Windows

```powershell
cd ai-video-workspace\talking_video_factory
conda create -n tvf -y python=3.10
conda activate tvf
pip install -r requirements.txt
pip install -e .
```

确保 `ffmpeg` 和 `ffprobe` 已加入 `PATH`：

```bash
ffmpeg -version
ffprobe -version
```

## 安装 CosyVoice

```bash
cd ai-video-workspace
git clone --recursive https://github.com/FunAudioLLM/CosyVoice.git
cd CosyVoice
conda create -n cosyvoice -y python=3.10
conda activate cosyvoice
pip install -r requirements.txt
```

下载 Fun-CosyVoice3 模型到配置中的目录：

```bash
python - <<'PY'
from modelscope import snapshot_download
snapshot_download(
    "FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
    local_dir="pretrained_models/Fun-CosyVoice3-0.5B",
)
PY
```

准备 10 到 30 秒干净参考音频 `assets/prompt.wav`，并在 `config.yaml` 里填写对应的 `prompt_text`。

## 安装 MuseTalk

```bash
cd ai-video-workspace
git clone https://github.com/TMElyralab/MuseTalk.git
cd MuseTalk
conda create -n musetalk -y python=3.10
conda activate musetalk
pip install -r requirements.txt
```

按 MuseTalk 官方说明下载 1.5 模型文件，确保存在：

```text
MuseTalk/models/musetalkV15/unet.pth
MuseTalk/models/musetalkV15/musetalk.json
```

Windows 下如果 MuseTalk 找不到 ffmpeg，可在 `config.yaml` 的 `musetalk.ffmpeg_path` 填 ffmpeg 的 `bin` 目录；为空时本项目不会把该参数传给 MuseTalk。

## 配置

```bash
cp config.example.yaml config.yaml
```

示例：

```yaml
cosyvoice:
  repo: "../CosyVoice"
  conda_env: "cosyvoice"
  python: ""
  mode: "zero_shot"
  model_dir: "pretrained_models/Fun-CosyVoice3-0.5B"
  prompt_audio: "assets/prompt.wav"
  prompt_text: "这里填写参考音频的准确原文。"
  instruct_prefix: "You are a helpful assistant.<|endofprompt|>"
  auto_speed:
    enabled: true
    min_speed: 0.85
    max_speed: 1.20
    min_change: 0.05
    fallback_chars_per_second: 4.2
  pause:
    enabled: true
    min_segment_chars: 24
    comma_ms: 180
    colon_ms: 220
    semicolon_ms: 260
    sentence_ms: 420
    ellipsis_ms: 650
    paragraph_ms: 700

musetalk:
  repo: "../MuseTalk"
  conda_env: "musetalk"
  python: ""
  unet_model_path: "models/musetalkV15/unet.pth"
  unet_config: "models/musetalkV15/musetalk.json"
  version: "v15"
  ffmpeg_path: ""
  extra_margin: 10
  parsing_mode: "jaw"
  left_cheek_width: 90
  right_cheek_width: 90
  batch_size: 8
  use_float16: false

video:
  fps: 25
  work_width: 720
  work_height: 1280
  output_width: 1080
  output_height: 1920
  output_scale_after_musetalk: true
  mode: "cover"
  add_subtitle: true
  overlong_policy: "reject"
  max_tts_avatar_ratio: 1.20

subtitle:
  max_chars_per_line: 18
  seconds_per_line: 3.0
  font_name: "Arial"
  font_size: 42
  primary_color: "&H00FFFFFF"
  outline_color: "&H00000000"
  outline: 2
  margin_v: 60
```

相对路径规则：`cosyvoice.repo`、`musetalk.repo`、`prompt_audio` 按 `config.yaml` 所在目录解析；模型文件路径按各自外部仓库目录解析。

`cosyvoice.mode` 支持 `zero_shot` 和 `cross_lingual`。如果 `prompt_text` 能精确匹配 `prompt_audio`，用 `zero_shot`；如果是公开视频裁出来的参考音频、没有逐字转写，优先用 `cross_lingual`，避免 prompt_text 不准导致音频时长失控。

`cosyvoice.auto_speed` 默认按 `文案有效字数 / 模板视频时长` 估算 CosyVoice speed。参考语速优先由 `prompt_text` 的有效字数和 `prompt_audio` 的时长计算；如果无法计算，才使用 `fallback_chars_per_second`。只有计算值落在 `min_speed` 到 `max_speed` 之间，才会应用该 speed；超出范围时保持自然语速。

`video.overlong_policy` 默认是 `reject`。真实生成会在 TTS 完成后检查音频时长，如果 `TTS 时长 > 模板视频时长 * max_tts_avatar_ratio`，会在进入 MuseTalk 前拒绝生成并提示“方案太长”。如果确实要让长音频使用循环模板视频，可把 `overlong_policy` 改为 `loop`。

当 TTS 比模板视频短时，流程会给 TTS 尾部补静音到模板时长，并使用完整模板视频进入 MuseTalk，避免把模板动作裁短后看起来节奏偏快。

`video.work_width/height` 是 MuseTalk 前的工作尺寸。MuseTalk 会把人脸裁块缩到 256x256 生成口型再贴回画面；如果模板本身是 720x1280，建议工作尺寸保持 720x1280。`video.output_width/height` 是最终交付尺寸，需要 1080x1920 时会在 MuseTalk 后对整条成片整体放大，避免嘴部区域先被单独放大得像块状马赛克。

`cosyvoice.pause` 默认会按中文/英文标点切分文案，但会先把短句合并到至少 `min_segment_chars` 个有效字，避免 CosyVoice 把过短片段异常拉长；合并后的片段之间会插入静音。MuseTalk 不读取文本，但会跟随这个带停顿的 wav 做口型同步。

## 准备测试素材

自动准备 smoke test 所需文件：

```bash
tvf prepare-assets --config config.yaml
```

默认策略是先扫描本地目录，再尝试公开素材 API，最后生成本地 fallback：

```text
assets/
../MuseTalk/assets/
../MuseTalk/testdata/
../CosyVoice/examples/
```

也可以指定来源：

```bash
tvf prepare-assets --config config.yaml --source local
tvf prepare-assets --config config.yaml --source web
tvf prepare-assets --config config.yaml --source fallback
```

`--source web` 只使用公开素材 API，不爬取网站、不绕过下载限制；如需启用，配置 `PEXELS_API_KEY` 或 `PIXABAY_API_KEY`。无法确认可安全测试使用的网络素材时，会生成本地 synthetic fallback。fallback 视频只用于 ffmpeg、dry-run 和 smoke test，不保证 MuseTalk 能检测真人脸。

命令会生成或更新：

```text
assets/avatar.mp4
assets/prompt.wav
assets/prompt.txt
assets/assets_report.json
examples/texts/001.txt
```

其中 `assets/prompt.txt` 和 `config.yaml` 中的 `cosyvoice.prompt_text` 会写为：

```text
大家好，这是测试音频。
```

## 检查环境

```bash
tvf doctor --config config.yaml
```

可额外检查模板视频：

```bash
tvf doctor --config config.yaml --avatar assets/avatar.mp4
```

## Dry Run

不会调用 CosyVoice、MuseTalk 或执行 ffmpeg，只检查路径、打印将要执行的命令，并生成 `work/<task>/musetalk.yaml` 预览：

```bash
tvf dry-run \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-file examples/texts/001.txt
```

多模板预览：

```bash
tvf dry-run \
  --config config.yaml \
  --avatar-dir assets/avatars \
  --text-file examples/texts/001.txt
```

## 单条生成

```bash
tvf single \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-file examples/texts/001.txt \
  --out outputs/001.mp4
```

也可以直接传文案：

```bash
tvf single \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text "大家好，今天给大家介绍一套 AI 口播视频自动生成流程。" \
  --out outputs/demo.mp4
```

使用模板目录随机选择一个 mp4：

```bash
tvf single \
  --config config.yaml \
  --avatar-dir assets/avatars \
  --text-file examples/texts/001.txt \
  --out outputs/001.mp4
```

## 批量生成

```bash
tvf batch \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-dir examples/texts \
  --out-dir outputs
```

从 `001.txt` 开始最多生成 10 条，已存在则跳过：

```bash
tvf batch \
  --config config.yaml \
  --avatar-dir assets/avatars \
  --text-dir examples/texts \
  --out-dir outputs \
  --start 001 \
  --limit 10 \
  --skip-existing
```

批量模式下单个任务失败不会中断后续任务。结果会写入：

```text
outputs/metadata.json
outputs/failed_tasks.json
work/<task>/metadata.json
```

## 素材拍摄规范

- 推荐正脸、嘴部清楚、光线稳定；工作尺寸尽量接近原素材，例如 720x1280。需要 1080x1920 交付时，建议先用 720x1280 生成，再整体放大成片。
- 人脸和嘴部清晰，避免口罩、手、麦克风遮挡嘴巴。
- 正脸或轻微侧脸，尽量不要大幅转头。
- 光线稳定，背景不要频繁闪烁。
- 模板视频建议 60 到 120 秒，动作自然但幅度不要太大。
- 参考音频建议 10 到 30 秒干净人声，`prompt_text` 必须和音频内容一致。

## 常见错误

### `tvf: command not found`

先确认在 `tvf` 环境中执行过：

```bash
pip install -e .
```

### `MISS CosyVoice repo` / `MISS MuseTalk repo`

检查外部仓库是否和本项目同级，或修正 `config.yaml` 中的 `repo`。

### 找不到模型文件

确认以下文件存在：

```text
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/
MuseTalk/models/musetalkV15/unet.pth
MuseTalk/models/musetalkV15/musetalk.json
```

### Windows 字幕烧录失败

本项目会优先使用 ffmpeg `subtitles` filter 烧录字幕；如果失败，会输出不带字幕版本并打印警告。常见原因是 ffmpeg 未启用 libass、字体名不存在或路径包含特殊字符。

### MuseTalk 找不到 ffmpeg

Windows 下在 `config.yaml` 设置：

```yaml
musetalk:
  ffmpeg_path: "D:/tools/ffmpeg/bin"
```

### 口型不准

检查 TTS 音频是否清晰、脸部是否过小、模板视频是否大幅转头。可以尝试：

```bash
tvf single \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-file examples/texts/001.txt \
  --out outputs/001.mp4 \
  --bbox-shift -7
```

## 运行流程

```text
config.yaml
  -> ffprobe 获取模板视频时长和 prompt_audio 时长
  -> 按 文案有效字数/模板视频时长 估算 CosyVoice speed
  -> CosyVoice 按计算后的 speed 生成音频
  -> 若 pause 开启，按标点逐段生成并插入静音
  -> ffmpeg 转正式 16k mono wav
  -> ffprobe 获取正式音频时长
  -> ffmpeg 循环/裁剪 avatar
  -> 生成 MuseTalk inference yaml
  -> MuseTalk 1.5 输出口型视频
  -> 生成 SRT
  -> ffmpeg 烧录字幕，失败则 fallback 到不带字幕版本
  -> final mp4
```
