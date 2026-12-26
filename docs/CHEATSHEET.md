# YSC 速查表（二创作者版）

> 在 `<YSC_STUDIO_DIR>` 下执行；`<文件>` 指某个 `.scn`（本地副本）。
> 改完先 `check`，再 `deploy`；`deploy` 会留 `<文件>.orig`，`restore` 一键回退。

## 0. 找东西

| 想做的事 | 命令 |
|---|---|
| 找一句台词 | `python ysc.py find <文件或目录> --text 关键词 --lang cn` |
| 列某场景全部台词 | `python ysc.py texts <文件> --scene '*chapter1-1' --lang cn` |
| 读成剧本（可写 md）| `python ysc.py script <文件> --scene '*chapter1-1' --lang cn --out work\s.md` |
| 看一段的演出指令 | `python ysc.py script <文件> --scene '*chapter1-1' --commands --limit 80` |
| 看某句时的舞台状态 | `python ysc.py stage <文件> --scene '*chapter1-1' --line 120`（`--at 120` 同义）|
| 查跳转是否悬空 | `python ysc.py refs <文件或目录>` |
| 体检一个文件 | `python ysc.py check <文件>` |
| 体检整个环境 | `python ysc.py doctor`（换机器/overlay 没解出来时先跑）|
| 用网页改（推荐新手）| `python ysc.py serve --port 8765 --dir out` → 浏览器开 `http://127.0.0.1:8765/` |
| 网页里看素材/分支/差分 | 右栏「素材」弹出背景/立绘/BGM/语音（点名字插入指令）；「分支图」「差分」生成 HTML 新标签打开 |
| 网页里试编译 | play 编辑框写好点「预览」＝`play --dry-run`（不落盘）；「保存项目」把 文件+场景+play 存成 `_project.json`，换机器「载入项目」|
| 网页里加/删句 | 点中一句，编辑行里「插入下句」（四语同文）/「删除本句」（真删，后面的句号前移）|
| 网页里搜台词 | 左栏输入框搜当前文件；点结果跳到那句并填入编辑行 |
| 看两个舞台状态差在哪 | `python ysc.py stagediff <文件>:*chapter1-1:120 <文件>:*chapter1-1:200`（或 `stage diff ...`）|
| 收集指令样本库 | `python ysc.py stagecat <文件或目录> --kind bg --out out\stage_samples.json`（`play` 用它克隆真实指令）|

## 1. 改文本

| 想做的事 | 命令 |
|---|---|
| 改一句（只动中文）| `python ysc.py settext <文件> --scene '*chapter1-1' --idx 8 --lang cn --text '新台词' --out out\a.scn` |
| 插一句旁白 | `python ysc.py addline <文件> --scene L --idx 8 --lang cn --text '插入的一句。' --out out\a.scn` |
| 插一句带说话人 | `python ysc.py addline <文件> --scene L --idx 8 --lang cn --speaker 辉耶 --text '「诶？」' --out out\a.scn` |
| 删一句（不挪下标，只停播）| `python ysc.py delline <文件> --scene L --idx 8 --out out\a.scn` |
| 真删一句（后面的下标前移）| `python ysc.py deltext <文件> --scene L --idx 8 --out out\a.scn` |
| 单文件批量换词 | `python ysc.py replace <文件> --old '旧词' --new '新词' --lang cn --dry-run`（确认后去掉 `--dry-run`，加 `--out`）|

## 2. 批量翻译（表格）

```bash
python ysc.py export <文件> --lang cn --out work\cn.tsv
# 用 Excel 改 text 列，存回 UTF-8
python ysc.py import <文件> --tsv work\cn.tsv --dry-run
python ysc.py import <文件> --tsv work\cn.tsv --out out\a.scn
# 整包：每个 .scn 一张表，翻完一次回灌
python ysc.py export <游戏目录> --outdir work\sheets --lang cn --all-texts
python ysc.py import <游戏目录> --tsvdir work\sheets --lang cn --outdir out\patched
```

- 超过 50 行加 `--bulk`；`--strict` 有坏行中止；空单元格默认跳过（`--allow-empty` 才清空）；改说话人要 `--allow-speaker`。

## 3. 语言轨

| 想做的事 | 命令 |
|---|---|
| 用 cn 补 tw | `python ysc.py filllang <文件> --from cn --to tw --only-missing --out out\a.scn` |
| 补全部语言 | `python ysc.py filllang <文件> --from cn --out out\a.scn` |
| 看翻译进度 | `python ysc.py coverage <文件> --langs cn,tw --detail 10 --out work\gaps.tsv` |
| 只改一条语言轨（保留其余）| `python ysc.py play work\cn.play --scn out\t01_cn.scn --replace '*chapter1-1' --lang cn`（其它语言按句继承）|

## 4. 改流程

| 想做的事 | 命令 |
|---|---|
| 改下一跳 | `python ysc.py retarget <文件> --scene '*dummy1' --to '*ysc_new' --out out\a.scn` |
| 场景图（HTML/SVG）| `python ysc.py graph <文件或目录> --out out\graph.html` |
| 只看某场景附近 | `python ysc.py graph <目录> --focus '*chapter2-2' --depth 2 --out out\g.html` |
| 只看台词/选择骨架 | `python ysc.py graph <目录> --only-text --out out\g.html` |
| 看某场景进出边 | `python ysc.py flow <文件> --scene '*chapter1-1'` |
| 改前改后结构差分 | `python ysc.py flowdiff 旧.scn 新.scn --check` |
| 用 play 文本写一场戏 | `python ysc.py play work\demo.play --scn out\t01_cn.scn --attach '*dummy1' --out out\play.scn
# 一个 play 文件可写多个 scene 块（按顺序编译、互相跳转；--replace 只能单块）` |
| 原地重写已有场景 | `python ysc.py play work\replace.play --scn out\t01_cn.scn --replace '*chapter1-1' --out out\replace.scn`（带选择支会连 `_sel` 一起重写）|
| 戏里换背景 / BGM / 语音 | play 文件里写 `@bg 空_昼 500` / `@bgm bgm24` / `@voice v001\|0`（语音紧跟在台词后）|
| 把现有剧情导成可改文本 | `unplay out\t01_cn.scn --scene '*chapter1-1' --lang cn --no-cmd --out work\ch11.play` → 改 → `play work\ch11.play --scn out\t01_cn.scn --replace '*chapter1-1'` |
| 立绘出场 / 退场 | `@show 由月 face=01`（站位文件缺省 `由月.stand`，可加 `dress=`）/ `@hide 由月`（文件里须已有立绘样本）|
| 新建场景 | `python ysc.py newscene <文件> --label '*ysc_ns' --text '第一句。' --next '*dummy2' --out out\a.scn` |
| 新场景带选择支 | `python ysc.py newscene <文件> --label '*ysc_ns' --choice --opt '选项一\|*a' --opt '选项二\|*b' --out out\a.scn` |
| 给已有选择支加选项 | `python ysc.py seladd <文件> --scene L --text '选项一' --to '*a' --out out\a.scn` |
| 改选项文字 | `python ysc.py seltext <文件> --scene L --idx 1 --text '新选项' --out out\a.scn` |

## 5. 改演出 / 语音

| 想做的事 | 命令 |
|---|---|
| 改某句的表情/位置 | `python ysc.py stageset <文件> --scene '*chapter1-1' --line 156 --obj '由月' --class msgwin --set zoomx=80 --sync --out out\a.scn` |
| 改 BGM | `python ysc.py stageset <文件> --scene L --line 6 --obj bgm --set replay.filename=bgm99 --sync --out out\a.scn` |
| 删一个演出参数 | `python ysc.py stageset <文件> --scene L --line 156 --obj '由月' --del zoomx --out out\a.scn` |
| 列出语音引用 | `python ysc.py voice <文件> --scene L --limit 40` |
| 换某句语音 | `python ysc.py voiceref <文件> --scene L --old 'ann_001_0005' --new 'my_voice_001.ogg' --out out\a.scn` |
| 给某句挂语音 | `python ysc.py addvoice <文件> --scene L --idx 2 --voice 'my_voice_001.ogg' --bus 'DSP_テレビ' --out out\a.scn` |

## 6. 插原始指令（进阶）

```text
# work\p.ysp
#YSP 2
entry x_【共通】01.ks.scn
scene *chapter1-1
cmd after 8 ["wait", 300]        # 第 8 句后停 300ms
cmd after 0 ["wait", 100]        # 场景开头停 100ms
```

```bash
python ysc.py patch <文件> work\p.ysp --out out\a.scn
```

`base <sha256>` 可锁版本（`python ysc.py hash <文件>` 生成），换版本直接拒绝。

## 7. 校验 / 部署 / 回退

```bash
python ysc.py check out\a.scn
python ysc.py check '<EXTRACTED_DIR>dult'   # 整个目录一起查（78 文件 all clean）
python ysc.py roundtrip '<EXTRACTED_DIR>dult'  # 自检 unplay→play 往返（999 场景 0 mismatch）
python ysc.py deploy out\a.scn --name 'x_【共通】01.ks.scn'
python ysc.py launch --wait 15
python ysc.py restore "<GAME_DIR>\unencrypted\x_【共通】01.ks.scn"
python ysc.py deploy out\tests\bout2   # 整目录一起装（各自留 .orig）
# play 一个文件可写多幕：每幕开头 scene *label，块之间用 next *另一幕
python ysc.py deployed                 # 改过哪些文件？
python ysc.py deployed --restore       # 一键全还原（并删 .orig）
```

- 官方中文包是加密的，`deploy` 的目标必须已存在（先让游戏跑一次，或用 `--seed 原版.scn`）。
- 游戏开着时 `deploy`/`restore` 会报 `cannot write ... close the game first`：先把游戏关掉再写。

## 8. 打包（日文副本 / 整包）

```bash
python ysc.py apply out\a.ysp --out out\patch.xp3     # 只编译
python ysc.py apply out\a.ysp --install                # 编译 + 装进 unencrypted.xp3（先备份）
python ysc.py uninstall
python ysc.py status
```

> 官方中文版不加载额外 xp3，只有整包替换或 `unencrypted\` 散文件两条路。

## 9. 浏览器三件套

| 工具 | 用途 | 命令 |
|---|---|---|
| `book` | 剧本搜索/中日对照 | `python ysc.py book <文件或目录> --lang cn --alt jp --out out\book.html` |
| `graph` | 场景/跳转/选择支全景 | `python ysc.py graph <目录> --out out\graph.html` |
| `diffbook` | 改前 vs 改后逐句对照 | `python ysc.py diffbook a.scn b.scn --lang cn --out out\diff.html` |
| `script --outdir` | 整包导出可读剧本 md | `python ysc.py script <目录> --lang cn --outdir out\scripts` |
| `unplay --all` | 整包导出可编辑 play 文本 | `python ysc.py unplay <目录> --all --out out\plays` |

## 10. 出问题先看这里

- `check` 报 `next ->  (no such scene)`：真悬空，用 `refs` 找源头。
- `check` 报 `llmap[...] has N entries`：手改 texts 但没同步 llmap（`deltext`/`addline` 会自动 ±3，正常不再出现）；只是 info。
- `import` 报 `refuse : N write(s)`：先 `--dry-run` 核对，再 `--bulk`。
- `patch` 报 `base anchor mismatch`：补丁不是给这个版本的。
- 部署报文件被占用：先关游戏。
