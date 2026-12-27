# RX 二创工坊 (RX Workshop)

<p align="center">
  <b>轻量级积木式 Galgame 二创工坊 & 工业级 `.scn`（PSB v3）/ KAG 离线流程编译器</b><br>
  Visual Web Studio · PSB v3 / KAG Intermediate Representation · `.play` Bidirectional Compiler · One-Click Bridge to RX Editor
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg">
  <img alt="Python 3.8+" src="https://img.shields.io/badge/Python-3.8%2B-3776AB.svg">
  <img alt="Format: PSB v3 / XP3 / KAG" src="https://img.shields.io/badge/Formats-PSB%20v3%20%7C%20XP3%20%7C%20KAG-6c5ce7.svg">
  <img alt="AI Agent Ready" src="https://img.shields.io/badge/AI%20Agent-AGENTS.md%20Ready-10b981.svg">
</p>

> **联合开源声明**：本项目由 **松原瑞雪 × DeepSeek × Gemini** 共同制作，采用 **MIT 协议 100% 开源**，面向**正版游戏用户的个人二创、多语言研究与剧情脚本工程化编辑**，不包含任何商业游戏的剧本、立绘、CG、音频或可执行文件。使用前请阅读 [`DISCLAIMER.md`](DISCLAIMER.md) 与 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。
>
> 🔗 伴生核心 IDE：**[RX 编辑器 (rx-editor)](https://github.com/song868/rx-editor)**（纯 KirikiriZ KAG3/TJS2 现代双模式 IDE + 19 套原生演出插件 + 独立桌面版）

---

## 核心能力 / Features

### 1. 积木式 Web 二创工坊（`ysc_serve.py` + `ysc_studio.html`）
- **可视化三栏积木编排**：拖拽对白、旁白、背景、BGM、立绘、表情、移动、隐藏、分支选项与等待，右侧 16:9 舞台实时预览。
- **柚子风半透明对话框 + 无框原色头像**：轻薄柔和的半透明渐隐对话框，搭配无外框、不变色、不拉伸的透明 RGBA 半身头像（支持简繁角色别名解析）。
- **明暗双主题 & 全套实用工具**：支持暗黑模式、跨幕查找替换（`Ctrl+F`）、一键导出 UTF-8-BOM 配音台本 CSV（`📊 台本`）、`.play` 代码实时预览、多分支即时试玩与撤销/重做栈。
- **一键贯通 [RX 编辑器 (`rx-editor`)](https://github.com/song868/rx-editor)**：可将积木作品一键导出为 `.kproj.json`，或直接构建为独立的纯 KirikiriZ 游戏目录。

### 2. 工业级 `.scn`（PSB v3）& KAG 命令行编译器（`ysc.py` / `kag.py`）
- **保真 PSB v3 读写（内置 `psb.py` / `psbw.py`）**：严格区分 `float32` / `float64`，通过语义差分闸门（`semantic_equal`）保证未修改字段零漂移。
- **多语言安全通道（`--lang`）**：独立读写指定语言轨（`cn` / `jp` / `en`），不误伤其余语言轨。
- **`.play` 剧本双向编译**：将简洁易读的 `.play` 剧本编译进新场景，或将现有 `.scn` 反编译（`unplay`）为 `.play`。
- **可视化与审计套件**：流程拓扑图（`graph`）、结构差分（`flowdiff`）、故事 HTML 阅读器（`book`）、双列对比书（`diffbook`）、舞台状态追踪（`stage`）与安全可回滚部署（`deploy` / `restore`）。
- **纯 Python KAG 解析编辑器（`kag.py`）**：零依赖解析与编辑传统 `.ks` 剧本。

---

## 快速开始 / Quick Start

### 1. 安装依赖（Python 3.8+）

```bash
git clone https://github.com/song868/rx-workshop.git
cd rx-workshop
pip install -r requirements.txt
```

### 2. 启动 RX 二创工坊（Web 版）

```bash
python ysc.py serve --port 8765
```

浏览器打开 `http://127.0.0.1:8765/`，点击 **「✨ 载入示例」** 即可体验多分支积木编排、网页试玩、暗黑模式与配音台本 CSV 导出（Windows 也可直接双击 `start_rx_workshop.bat`）。

### 3. 可选：绑定本地正版素材或伴生仓库 RX 编辑器

复制 `ysc_config.example.json` 为 `ysc_config.local.json`（已被 `.gitignore` 忽略），或设置环境变量：

| 环境变量 | `ysc_config.local.json` 键 | 说明 |
| :--- | :--- | :--- |
| `YSC_GAME_DIR` | `game_dir` | 可选：本地正版游戏安装目录（用于 `doctor` / `deploy` / `restore`） |
| `YSC_ASSETS_DIR` | `assets_dir` | 可选：用户自备正版解包素材目录（只读，供舞台背景与音频试听） |
| `YSC_SCN_DIR` | `scn_dir` | 可选：默认 `.scn` 目录（默认 `./out`） |
| `YSC_KRKR_ROOT` | `krkr_root` | 可选：伴生 [`rx-editor`](https://github.com/song868/rx-editor) 目录路径 |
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

更多教程见 [`docs/TUTORIAL.md`](docs/TUTORIAL.md)、[`docs/PLAY.md`](docs/PLAY.md)、[`docs/CHEATSHEET.md`](docs/CHEATSHEET.md)、[`docs/WORKFLOW.md`](docs/WORKFLOW.md) 与人机双可读指南 [`AGENTS.md`](AGENTS.md)。

---

## 运行测试 / Tests

```bash
python -m unittest tests/test_kag.py -v
python -m unittest tests/test_ysc_oss.py -v
python ysc.py doctor
```

---

## 许可证与致谢 / License & Credits

- **共同制作**：松原瑞雪（[GitHub @song868](https://github.com/song868)）× DeepSeek × Gemini
- 本项目原创代码采用 [**MIT License**](LICENSE) 开源。
- 内置 `psb.py` / `psbw.py` 移植自 [`emote-psb`](https://github.com/storycraft/emote-psb)（MIT License），详见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。
- 法律与正版自备声明见 [`DISCLAIMER.md`](DISCLAIMER.md)。
