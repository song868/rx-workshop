# AGENTS.md — RX 二创工坊 (RX Workshop) 人类 & AI Agent 联合交接指南

> 本文件同时面向 **AI Agent（Antigravity / Cursor / Claude Code / Codex / DeepSeek）** 与 **人类开发者**，帮助快速看懂 RX 二创工坊（`https://github.com/song868/rx-workshop`）的架构、安全红线与验收命令。

## 1. 模块地图

| 文件 | 职责说明 |
| :--- | :--- |
| `ysc_serve.py` & `ysc_studio.py` & `ysc_studio.html` | 轻量 Web 积木工坊（三栏编排、16:9 柚子风半透明对话框与无框头像预览、分支即时试玩、配音台本 CSV 导出、暗黑模式） |
| `ysc.py` & `ysc_cmds.py` | 命令行总入口（`doctor` / `find` / `export` / `play` / `unplay` / `graph` / `book` / `flowdiff` / `deploy` / `restore`） |
| `psb.py` / `psbw.py` / `ysc_io.py` | MIT 移植的保真 PSB v3（`.scn`）二进制编解码器与 `semantic_equal` 语义差分安全闸门 |
| `ysc_play.py` / `ysc_patch.py` / `ysc_lang.py` | `.play` 人类可读剧本双向编译、声明式补丁（YSP）与多语言轨道隔离（`--lang`） |
| `kag.py` / `kag_parse.py` / `kag_edit.py` / `kag_io.py` | 零依赖纯 Python KAG（`.ks`）剧本解析与安全编辑工具 |
| `ysc_pack.py` & `ysc_xp3.py` | 安全备份回滚部署与纯 Python XP3 打包 |
| `ysc_config.py` | 外部路径加载（仅通过 `ysc_config.local.json` 或 `YSC_*` 环境变量，严禁硬编码个人路径） |

## 2. 核心开发铁律

1. **PSB v3 数值保真**：写回 `.scn` 时必须严格保留原始 `float32` / `float64` 精度，未改动子树必须通过 `semantic_equal` 验证零漂移。
2. **多语言安全通道**：编辑台词时只修改 `--lang` 指定轨道，禁止覆盖或破坏其他语言轨。
3. **无损可回滚**：任何部署/写入必须自动留存 `.orig` / `.ysc-bak` 备份，支持一键 `restore`。
4. **视觉与合规红线**：Web 预览保持柚子风柔和半透明对话框 + 无框原色头像；严禁向 MIT 仓库提交商业游戏素材、`.scn`/`.xp3` 或密钥。
5. **与伴生仓库联动**：通过 `YSC_KRKR_ROOT` 衔接 [RX 编辑器 (`rx-editor`)](https://github.com/song868/rx-editor)，支持一键导出 `.kproj.json` 与纯 KRKR 构建。

## 3. 修改后必跑验证

```bash
python -m unittest tests/test_kag.py -v
python -m unittest tests/test_ysc_oss.py -v
python ysc.py doctor
```
