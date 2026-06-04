# Windows / Ubuntu 安装与运行说明

本文档基于当前工作区结构：

```text
ai-video-workspace/
  CosyVoice/
  MuseTalk/
  talking_video_factory/
```

`talking_video_factory` 只是控制器，真实推理由 CosyVoice、MuseTalk 和 ffmpeg 完成。迁移到 Windows 或 Ubuntu 时，不要复制 macOS 下的 `.venv/`、`envs/`、`.cache/`，这些环境需要在目标机器重新安装。可以复制源码、配置、素材、模型权重。

推荐生产环境优先使用 Ubuntu + NVIDIA GPU。Windows 可以运行，但 OpenMMLab / mmcv / CUDA / MSVC 的兼容维护成本更高。

## 1. 硬件建议

最低可跑：

```text
CPU: 8 核
RAM: 32 GB
GPU: NVIDIA 4 GB VRAM
Disk: 80 GB SSD
```

推荐 Web 服务：

```text
CPU: 12-16 核
RAM: 64 GB+
GPU: NVIDIA 12 GB VRAM+
Disk: 150 GB NVMe+
OS: Ubuntu 22.04 LTS
```

生产更稳：

```text
CPU: 16-32 核
RAM: 128 GB
GPU: NVIDIA 24 GB VRAM
Disk: 300 GB NVMe+
```

MuseTalk 是主要性能瓶颈。不要在一张中低端 GPU 上并发跑多个视频生成任务，建议队列化，一次只跑 1 个 worker。

## 2. 通用准备

### 2.1 安装基础工具

Ubuntu:

```bash
sudo apt update
sudo apt install -y git git-lfs ffmpeg curl wget build-essential python3-dev
git lfs install
ffmpeg -version
ffprobe -version
```

Windows:

1. 安装 NVIDIA Driver。
2. 安装 Git for Windows。
3. 安装 Miniconda 或 Anaconda。
4. 安装 ffmpeg，并把 `ffmpeg.exe`、`ffprobe.exe` 所在目录加入 `PATH`。
5. 如 mmcv 需要源码编译，安装 Visual Studio Build Tools 2022，勾选 C++ build tools。

PowerShell 检查：

```powershell
git --version
conda --version
ffmpeg -version
ffprobe -version
nvidia-smi
```

### 2.2 获取代码

如果从零开始：

Ubuntu:

```bash
mkdir -p ~/ai-video-workspace
cd ~/ai-video-workspace
git clone --recursive https://github.com/FunAudioLLM/CosyVoice.git
git clone https://github.com/TMElyralab/MuseTalk.git
git clone <your-talking-video-factory-repo-url> talking_video_factory
```

Windows PowerShell:

```powershell
mkdir C:\ai-video-workspace
cd C:\ai-video-workspace
git clone --recursive https://github.com/FunAudioLLM/CosyVoice.git
git clone https://github.com/TMElyralab/MuseTalk.git
git clone <your-talking-video-factory-repo-url> talking_video_factory
```

如果已经有当前机器上的项目，可以复制这些目录到目标服务器：

```text
CosyVoice/
MuseTalk/
talking_video_factory/
```

不要复制：

```text
talking_video_factory/.venv/
envs/
.cache/
talking_video_factory/work/
```

`outputs/` 是否复制取决于你是否要保留旧结果。

## 3. 安装 talking_video_factory 控制器

Ubuntu:

```bash
cd ~/ai-video-workspace/talking_video_factory
conda create -n tvf -y python=3.10
conda activate tvf
pip install -r requirements.txt
pip install -e .
tvf --help
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\talking_video_factory
conda create -n tvf -y python=3.10
conda activate tvf
pip install -r requirements.txt
pip install -e .
tvf --help
```

`tvf` 是 Python console script，本质等价于用 `tvf` 环境里的 Python 调用 `talking_video_factory` CLI。

## 4. 安装 CosyVoice 环境

CosyVoice 和 MuseTalk 依赖差异较大，必须分开环境。

Ubuntu:

```bash
cd ~/ai-video-workspace/CosyVoice
conda create -n cosyvoice -y python=3.10
conda activate cosyvoice
pip install -r requirements.txt
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\CosyVoice
conda create -n cosyvoice -y python=3.10
conda activate cosyvoice
pip install -r requirements.txt
```

CosyVoice `requirements.txt` 会安装 `torch==2.3.1`。Linux 下默认走 CUDA 12.1 相关 wheel，确认服务器 NVIDIA Driver 支持对应 CUDA 运行时。

### 4.1 下载 CosyVoice 权重

目标目录：

```text
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B
```

Hugging Face 下载：

Ubuntu:

```bash
cd ~/ai-video-workspace/CosyVoice
conda activate cosyvoice
python - <<'PY'
from huggingface_hub import snapshot_download

snapshot_download(
    "FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
    local_dir="pretrained_models/Fun-CosyVoice3-0.5B",
    local_dir_use_symlinks=False,
)
PY
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\CosyVoice
conda activate cosyvoice
python -c "from huggingface_hub import snapshot_download; snapshot_download('FunAudioLLM/Fun-CosyVoice3-0.5B-2512', local_dir='pretrained_models/Fun-CosyVoice3-0.5B', local_dir_use_symlinks=False)"
```

中国大陆服务器也可以用 ModelScope：

```python
from modelscope import snapshot_download

snapshot_download(
    "FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
    local_dir="pretrained_models/Fun-CosyVoice3-0.5B",
)
```

检查关键文件：

```text
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/cosyvoice3.yaml
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/llm.pt
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/flow.pt
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/hift.pt
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/CosyVoice-BlankEN/model.safetensors
```

## 5. 安装 MuseTalk 环境

MuseTalk 官方推荐 Python 3.10、CUDA 11.7/11.8、PyTorch 2.0.1。

Ubuntu:

```bash
cd ~/ai-video-workspace/MuseTalk
conda create -n musetalk -y python=3.10
conda activate musetalk

pip install torch==2.0.1 torchvision==0.15.2 torchaudio==2.0.2 --index-url https://download.pytorch.org/whl/cu118
pip install -r requirements.txt

pip install --no-cache-dir -U openmim
mim install mmengine
mim install "mmcv==2.0.1"
mim install "mmdet==3.1.0"
mim install "mmpose==1.1.0"
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\MuseTalk
conda create -n musetalk -y python=3.10
conda activate musetalk

pip install torch==2.0.1 torchvision==0.15.2 torchaudio==2.0.2 --index-url https://download.pytorch.org/whl/cu118
pip install -r requirements.txt

pip install --no-cache-dir -U openmim
mim install mmengine
mim install "mmcv==2.0.1"
mim install "mmdet==3.1.0"
mim install "mmpose==1.1.0"
```

如果 Windows 下 `mmcv` 进入源码编译并失败，优先改用 Ubuntu 部署。Windows 可以跑实验，但不是最推荐的 Web 生产环境。

### 5.1 下载 MuseTalk 权重

目标目录：

```text
MuseTalk/models/
```

Ubuntu 可直接用官方脚本：

```bash
cd ~/ai-video-workspace/MuseTalk
conda activate musetalk
bash download_weights.sh
```

如不使用 `hf-mirror.com`，编辑 `download_weights.sh` 删除或修改：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

Windows PowerShell 可手动下载：

```powershell
cd C:\ai-video-workspace\MuseTalk
conda activate musetalk
pip install -U "huggingface_hub[cli]" gdown

$dirs = @(
  "models\musetalk",
  "models\musetalkV15",
  "models\syncnet",
  "models\dwpose",
  "models\face-parse-bisent",
  "models\sd-vae",
  "models\whisper"
)
New-Item -ItemType Directory -Force -Path $dirs | Out-Null

huggingface-cli download TMElyralab/MuseTalk --local-dir models --include "musetalk/musetalk.json" "musetalk/pytorch_model.bin"
huggingface-cli download TMElyralab/MuseTalk --local-dir models --include "musetalkV15/musetalk.json" "musetalkV15/unet.pth"
huggingface-cli download stabilityai/sd-vae-ft-mse --local-dir models\sd-vae --include "config.json" "diffusion_pytorch_model.bin"
huggingface-cli download openai/whisper-tiny --local-dir models\whisper --include "config.json" "pytorch_model.bin" "preprocessor_config.json"
huggingface-cli download yzd-v/DWPose --local-dir models\dwpose --include "dw-ll_ucoco_384.pth"
huggingface-cli download ByteDance/LatentSync --local-dir models\syncnet --include "latentsync_syncnet.pt"

gdown --id 154JgKpzCPW82qINcVieuPH3fZ2e0P812 -O models\face-parse-bisent\79999_iter.pth
curl.exe -L https://download.pytorch.org/models/resnet18-5c106cde.pth -o models\face-parse-bisent\resnet18-5c106cde.pth
```

检查关键文件：

```text
MuseTalk/models/musetalkV15/unet.pth
MuseTalk/models/musetalkV15/musetalk.json
MuseTalk/models/sd-vae/config.json
MuseTalk/models/sd-vae/diffusion_pytorch_model.bin
MuseTalk/models/whisper/config.json
MuseTalk/models/whisper/pytorch_model.bin
MuseTalk/models/whisper/preprocessor_config.json
MuseTalk/models/dwpose/dw-ll_ucoco_384.pth
MuseTalk/models/syncnet/latentsync_syncnet.pt
MuseTalk/models/face-parse-bisent/79999_iter.pth
MuseTalk/models/face-parse-bisent/resnet18-5c106cde.pth
```

## 6. 配置 talking_video_factory

进入控制器目录：

Ubuntu:

```bash
cd ~/ai-video-workspace/talking_video_factory
cp config.example.yaml config.yaml
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\talking_video_factory
copy config.example.yaml config.yaml
```

推荐在服务器上把 `python` 写成外部环境解释器的绝对路径。这样 Web 服务或后台任务不依赖 `conda activate`。

Ubuntu 示例：

```yaml
cosyvoice:
  repo: "../CosyVoice"
  conda_env: "cosyvoice"
  python: "/home/ubuntu/miniconda3/envs/cosyvoice/bin/python"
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
  python: "/home/ubuntu/miniconda3/envs/musetalk/bin/python"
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
```

Windows 示例，建议使用正斜杠或双反斜杠：

```yaml
cosyvoice:
  repo: "../CosyVoice"
  conda_env: "cosyvoice"
  python: "C:/Users/Administrator/miniconda3/envs/cosyvoice/python.exe"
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
  python: "C:/Users/Administrator/miniconda3/envs/musetalk/python.exe"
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
```

如果 `python` 留空，`tvf` 会使用：

```bash
conda run --no-capture-output -n <conda_env> python ...
```

这适合手动命令行运行，但 Web 服务里更推荐写绝对 Python 路径。

`cosyvoice.mode` 支持 `zero_shot` 和 `cross_lingual`。如果 `prompt_text` 能精确匹配 `prompt_audio`，用 `zero_shot`；如果是公开视频裁出来的参考音频、没有逐字转写，优先用 `cross_lingual`，避免 prompt_text 不准导致音频时长失控。

`cosyvoice.auto_speed` 默认按字数和模板时长估算 speed：

```text
目标字速 = 文案有效字数 / 模板视频时长
参考字速 = prompt_text 有效字数 / prompt_audio 时长
speed = 目标字速 / 参考字速
```

如果无法从 `prompt_text + prompt_audio` 计算参考字速，则使用 `fallback_chars_per_second`。如果计算值在 `min_speed` 到 `max_speed` 之间，会按该 speed 生成正式音频；如果超出范围，会保持自然语速。这样可以避免为了硬贴模板时长把声音压得过快或拖得过慢。

`video.overlong_policy` 默认是 `reject`。真实生成会在 TTS 完成后检查音频时长，如果 `TTS 时长 > 模板视频时长 * max_tts_avatar_ratio`，会在进入 MuseTalk 前拒绝生成并提示“方案太长”。如果确实要让长音频使用循环模板视频，可把 `overlong_policy` 改为 `loop`。

当 TTS 比模板视频短时，流程会给 TTS 尾部补静音到模板时长，并使用完整模板视频进入 MuseTalk，避免把模板动作裁短后看起来节奏偏快。

`video.work_width/height` 是 MuseTalk 前的工作尺寸。MuseTalk 会把人脸裁块缩到 256x256 生成口型再贴回画面；如果模板本身是 720x1280，建议工作尺寸保持 720x1280。`video.output_width/height` 是最终交付尺寸，需要 1080x1920 时会在 MuseTalk 后对整条成片整体放大。

`cosyvoice.pause` 默认会按中文/英文标点切分文案，但会先把短句合并到至少 `min_segment_chars` 个有效字，避免 CosyVoice 把过短片段异常拉长；合并后的片段之间会插入静音。MuseTalk 本身不读取文本，但会跟随这个带停顿的 wav 做口型同步。

## 7. 准备测试素材

如果已有素材，可以直接复制：

```text
talking_video_factory/assets/avatar.mp4
talking_video_factory/assets/prompt.wav
talking_video_factory/assets/prompt.txt
talking_video_factory/examples/texts/001.txt
```

也可以生成本地 fallback：

Ubuntu:

```bash
cd ~/ai-video-workspace/talking_video_factory
conda activate tvf
tvf prepare-assets --config config.yaml --source fallback
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\talking_video_factory
conda activate tvf
tvf prepare-assets --config config.yaml --source fallback
```

注意：fallback 视频只用于 ffmpeg / dry-run / smoke test，不保证 MuseTalk 能检测真人脸。要让 MuseTalk 正常生成口型，需要正脸、嘴部清楚、光线稳定的人像视频。

## 8. 环境检查

Ubuntu:

```bash
cd ~/ai-video-workspace/talking_video_factory
conda activate tvf
tvf doctor --config config.yaml --avatar assets/avatar.mp4
```

Windows PowerShell:

```powershell
cd C:\ai-video-workspace\talking_video_factory
conda activate tvf
tvf doctor --config config.yaml --avatar assets\avatar.mp4
```

全部显示 `OK` 后再继续。

## 9. Dry Run

Dry-run 只检查路径和打印命令，不执行 CosyVoice / MuseTalk / ffmpeg：

Ubuntu:

```bash
tvf dry-run \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-file examples/texts/001.txt
```

Windows PowerShell:

```powershell
tvf dry-run `
  --config config.yaml `
  --avatar assets\avatar.mp4 `
  --text-file examples\texts\001.txt
```

## 10. Smoke Test

建议先用短文案和低帧率配置验证链路，减少等待时间。

Ubuntu:

```bash
tvf single \
  --config config.smoke.yaml \
  --avatar assets/avatar.mp4 \
  --text "大家好，这是测试。" \
  --out outputs/smoke_real.mp4
```

Windows PowerShell:

```powershell
tvf single `
  --config config.smoke.yaml `
  --avatar assets\avatar.mp4 `
  --text "大家好，这是测试。" `
  --out outputs\smoke_real.mp4
```

检查输出：

```bash
ffprobe -v error -show_entries format=duration,size:stream=codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels -of json outputs/smoke_real.mp4
```

## 11. 正式生成

Ubuntu:

```bash
tvf single \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --text-file examples/texts/001.txt \
  --out outputs/001.mp4
```

Windows PowerShell:

```powershell
tvf single `
  --config config.yaml `
  --avatar assets\avatar.mp4 `
  --text-file examples\texts\001.txt `
  --out outputs\001.mp4
```

批量生成：

```bash
tvf batch \
  --config config.yaml \
  --avatar assets/avatar.mp4 \
  --texts-dir examples/texts \
  --out-dir outputs
```

如果是 Windows PowerShell，把路径换成反斜杠，并用反引号换行。

## 12. Web 服务调用建议

Web 端不要同步等待视频生成完成。建议：

```text
POST /api/videos
  -> 写入任务参数和上传文件
  -> 返回 job_id

后台 worker
  -> 调用 tvf single
  -> 写日志和状态
  -> 生成 outputs/{job_id}.mp4

GET /api/videos/{job_id}
  -> 返回 queued / running / done / failed

GET /api/videos/{job_id}/result
  -> 下载 mp4
```

推荐后端：

```text
FastAPI + SQLite/Redis + 单 GPU 单 worker
```

不要把多个 MuseTalk 任务直接并发跑在同一张 GPU 上。任务多时排队。

## 13. 常见问题

### 13.1 为什么会请求 www.modelscope.cn？

CosyVoice 官方 `AutoModel` 会导入 ModelScope，并在 `model_dir` 不存在时调用 `snapshot_download()`。如果你希望完全离线：

1. 确认 `config.yaml` 的 `cosyvoice.model_dir` 指向已存在的本地目录。
2. 确认目录里有 `cosyvoice3.yaml`、`llm.pt`、`flow.pt`、`hift.pt`。
3. 可按需把 CosyVoice 代码里的 `modelscope` 导入改成懒加载。

### 13.2 mmcv / OpenMMLab 兼容问题

Ubuntu + NVIDIA CUDA 是最推荐环境。MuseTalk 依赖：

```text
mmengine
mmcv==2.0.1
mmdet==3.1.0
mmpose==1.1.0
```

如果 `mim install "mmcv==2.0.1"` 失败：

1. 先确认 PyTorch CUDA 版本是否和 mmcv wheel 匹配。
2. 优先使用 Ubuntu，不建议在 macOS 生产部署。
3. Windows 需要 MSVC Build Tools；如果进入源码编译且报错，建议换 Ubuntu。

### 13.3 生成很慢

主要慢在 MuseTalk：

```text
视频秒数 × fps = 需要处理的帧数
```

例如 22 秒、25fps 就是 550 帧。Web 服务建议：

```text
缩短模板视频
控制输出时长
降低 smoke 配置 fps
使用 NVIDIA GPU
按任务排队
```

### 13.4 Prompt 音频和 prompt_text

`assets/prompt.wav` 是参考音色音频，`assets/prompt.txt` 和 `config.yaml` 的 `cosyvoice.prompt_text` 必须填写参考音频的准确原文。文本越不匹配，克隆音色越不稳定。

### 13.5 Windows 路径问题

YAML 中建议使用正斜杠：

```yaml
python: "C:/Users/Administrator/miniconda3/envs/musetalk/python.exe"
```

不要写未转义的单反斜杠，例如 `C:\Users\...`，容易被 YAML 当成转义字符。

## 14. 迁移清单

必须有：

```text
CosyVoice/
MuseTalk/
talking_video_factory/
CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B/
MuseTalk/models/
talking_video_factory/assets/avatar.mp4
talking_video_factory/assets/prompt.wav
talking_video_factory/assets/prompt.txt
talking_video_factory/examples/texts/001.txt
```

目标机器重新创建：

```text
tvf conda env
cosyvoice conda env
musetalk conda env
```

不建议迁移：

```text
.venv/
envs/
.cache/
work/
__pycache__/
```
