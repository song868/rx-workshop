# CLAUDE.md — RX 二创工坊 (RX Workshop)

请优先阅读根目录的 [`AGENTS.md`](AGENTS.md) 与 `docs/` 目录教程文档。

## 核心提醒
1. 保持 PSB v3 `float32`/`float64` 保真与 `semantic_equal` 校验，不误伤非目标 `--lang` 语言轨。
2. 不硬编码本机绝对路径，不向仓库提交任何商业游戏资产或密钥。
3. 修改后请执行验证：
   ```bash
   python -m unittest tests/test_kag.py -v
   python -m unittest tests/test_ysc_oss.py -v
   python ysc.py doctor
   ```
