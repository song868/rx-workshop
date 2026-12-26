# YSC Studio

<p align="center">
  <b>视觉小说 `.scn`（PSB v3）/ KAG 离线流程编译器 & 积木式二创工坊</b><br>
  PSB v3 / KAG Intermediate Representation · Declarative Patching (YSP) · `.play` Screenplay Compiler · Visual Web Studio
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg">
  <img alt="Python 3.8+" src="https://img.shields.io/badge/Python-3.8%2B-3776AB.svg">
  <img alt="Format: PSB v3 / XP3 / KAG" src="https://img.shields.io/badge/Formats-PSB%20v3%20%7C%20XP3%20%7C%20KAG-6c5ce7.svg">
</p>

> **声明 / Notice**：本工具面向**正版游戏用户的个人二创、多语言研究与剧情脚本工程化编辑**，不包含任何商业游戏的剧本、立绘、CG、音频或可执行文件。使用前请先阅读 [`DISCLAIMER.md`](DISCLAIMER.md) 与 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。

---

## 核心能力 / Features

### 1. 积木式 Web 二创工坊（`ysc_serve.py` + `ysc_studio.html`）
- **可视化三栏积木编排**：拖拽对白、旁白、背景、BGM、立绘、表情、移动、隐藏、分支选项与等待，右侧 16:9 舞台实时预览。
- **无框 · 原色 · 等比例半身头像**：自动裁剪透明 RGBA 半身头像（支持简繁角色别名解析），无外框、不变色、不拉伸。
- **明暗双主题 & 全套工具栏**：支持完整暗黑模式、跨幕查找替换（`Ctrl+F`）、一键导出 UTF-8-BOM 配音台本 CSV（`📊 台本`）、`.play` 代码实时预览、多分支即时试玩与撤销/重做栈。
- **与伴生仓库 [`krkr-studio`](../krkr-studio) 联动**：可选将积木作品一键导出为 `.kproj.json` 或直接编译为独立的 KirikiriZ 游戏目录。

### 2. 工业级 `.scn`（PSB v3）& KAG 命令行编译器（`ysc.py` / `kag.py`）
- **保真 PSB v3 读写（内置 `psb.py` / `psbw.py`）**：严格区分 `float32` / `float64`，通过语义差分闸门（`semantic_equal`）保证未修改字段零漂移。
- **多语言安全通道（`--lang`）**：独立读写指定语言轨（如 `cn` / `jp` / `en`），不误伤其余语言轨。
- **`.play` 剧本双向编译**：支持将简洁的人类可读 `.play` 剧本（含选择支、立绘/背景/BGM/语音演出指令）编译进新场景，或将现有 `.scn` 反编译（`unplay`）为 `.play`。
- **可视化与审计工具**：流程拓扑图（`graph`）、结构差分（`flowdiff`）、故事 HTML 阅读器（`book`）、双列对比书（`diffbook`）、舞台状态追踪（`stage`）与安全可回滚覆盖部署（`deploy` / `restore`，自动留 `.orig` / `.ysc-bak` 备份）。
- **纯 Python KAG 解析编辑器（`kag.py`）**：零依赖处理传统 `.ks` 剧本（`kag_parse.py` / `kag_edit.py`）。

---

## 架构概览

```mermaid
flowchart LR
  WEB["Web Studio<br/>ysc_studio.html"] --> SRV["ysc_serve.py<br/>ThreadingHTTPServer"]
  SRV --> STU["ysc_studio.py<br/>Project · Avatar · CSV · Preview"]
  CLI["ysc.py CLI"] --> CORE["ysc_play · ysc_patch · ysc_graph · ysc_book"]
  CORE --> IO["ysc_io.py<br/>Vendored psb.py / psbw.py (MIT)"]
  CORE --> PACK["ysc_pack.py & ysc_xp3.py<br/>Safe Backup & XP3 Archive"]
  STU -. "Optional YSC_KRKR_ROOT" .-> KRKR["Companion krkr-studio"]
```

---

## 快速开始 / Quick Start

### 1. 安装依赖（Python 3.8+）

```bash
git clone https://github.com/<your-username>/ysc-studio.git
cd ysc-studio
pip install -r requirements.txt
```

### 2. 启动积木式 Web 二创工坊

```bash
python ysc.py serve --port 8765
```

浏览器打开 `http://127.0.0.1:8765/`，点击 **「✨ 载入示例」** 即可体验多分支积木编排、舞台试玩、暗黑模式与配音台本 CSV 导出（Windows 也可直接运行 `start_ysc_studio.bat`）。

### 3. 可选：绑定本地正版游戏 / 解包素材 / KRKR Studio

复制 `ysc_config.example.json` 为 `ysc_config.local.json`（已被 `.gitignore` 忽略），或设置环境变量：

| 环境变量 | `ysc_config.local.json` 键 | 说明 |
| :--- | :--- | :--- |
| `YSC_GAME_DIR` | `game_dir` | 可选：本地正版游戏安装目录（用于 `doctor` / `deploy` / `restore`） |
| `YSC_ASSETS_DIR` | `assets_dir` | 可选：用户自备正版解包素材目录（只读，供舞台背景与音频试听） |
| `YSC_SCN_DIR` | `scn_dir` | 可选：默认 `.scn` 目录（默认 `./out`） |
| `YSC_KRKR_ROOT` | `krkr_root` | 可选：伴生 [`krkr-studio`](../krkr-studio) 仓库路径（自动检测同级 `../krkr-studio`） |
| `YSC_PYTHON` | `python` | 可选：启动器使用的 Python 路径 |

### 4. 常用 CLI 命令示例

```bash
# 环境体检
python ysc.py doctor

# 检索与提取剧本台词
python ysc.py find path/to/scene.scn --text 关键词 --lang cn
python ysc.py export path/to/scene.scn --lang cn --out out/lines.tsv

# 双向 .play 剧本编译与反编译
python ysc.py unplay path/to/scene.scn --scene *label --lang cn --out out/scene.play
python ysc.py play out/scene.play --scn path/to/base.scn --out out/rebuilt.scn

# 结构图谱与故事书 HTML
python ysc.py graph path/to/scene.scn --out out/graph.html
python ysc.py book path/to/scene.scn --lang cn --out out/book.html
```

更多详细教程请查看 [`docs/TUTORIAL.md`](docs/TUTORIAL.md)、[`docs/PLAY.md`](docs/PLAY.md)、[`docs/CHEATSHEET.md`](docs/CHEATSHEET.md) 和 [`docs/WORKFLOW.md`](docs/WORKFLOW.md)。

---

## 运行测试 / Tests

```bash
python -m unittest tests/test_kag.py -v
python -m unittest tests/test_ysc_oss.py -v
python ysc.py doctor
```

---

## 许可证 / License

- 本项目原创代码采用 [**MIT License**](LICENSE) 开源。
- 内置 `psb.py` / `psbw.py` 移植自 [`emote-psb`](https://github.com/storycraft/emote-psb)（MIT License），详见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。
- 法律与正版自备声明详见 [`DISCLAIMER.md`](DISCLAIMER.md)。
