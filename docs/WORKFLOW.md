# 二创常见做法（照抄命令）

下面的命令都以工具根目录 `<YSC_STUDIO_DIR>` 为当前目录，基座用官方中文的 `out\t01_cn.scn`。
每个流程都按「改 → 校验 → 装机 → 回退」走一遍，装机后记得 `restore`。

## 0. 先体检

```powershell
python ysc.py doctor
python ysc.py hash out\t01_cn.scn      # 记住基线 sha256，回退时核对
```

`doctor` 12 项全 OK 再往下做；游戏开着会导致写文件失败，先退出游戏。

## 1. 只改一句台词

```powershell
python ysc.py settext out\t01_cn.scn --scene '*chapter1-1' --idx 1 --lang cn --text '改过的第一句。' --out out\my.scn
python ysc.py check out\my.scn
python ysc.py deploy out\my.scn --name 'x_【共通】01.ks.scn'
# 进游戏「从头开始」看第一句
python ysc.py restore "<GAME_DIR>\unencrypted\x_【共通】01.ks.scn"
```

`settext` 只动 cn 轨，有 `isolation: OK (jp, en, tw untouched)` 才算对；英文/日文不会变。

## 2. 插一句 / 删一句

```powershell
# 在第 2 句后面插一句（texts 809 -> 810）
python ysc.py addline out\t01_cn.scn --scene '*chapter1-1' --idx 2 --text '插队的一句。' --out out\add.scn
# 删掉第 2 句的播放引用（texts 条目留着，避免下标位移）
python ysc.py delline out\t01_cn.scn --scene '*chapter1-1' --idx 2 --out out\del.scn
```

两个命令都会打印 `gate`/`isolation`，再用 `check` 确认；`script --scene L` 能看到结果。

## 3. 加一个新场景并接线

```powershell
python ysc.py newscene out\t01_cn.scn --label '*my_branch' --text '新分支第一句。' --next '*dummy2' --out out\ns.scn
python ysc.py retarget out\ns.scn --scene '*dummy1' --to '*my_branch' --out out\ns2.scn
python ysc.py flowdiff out\t01_cn.scn out\ns2.scn   # 应只多出新场景和两条边
python ysc.py check out\ns2.scn
```

## 4. 写一场戏（文本 → 场景）

```powershell
python ysc.py play work\my.play --scn out\t01_cn.scn --attach '*dummy1' --out out\my.scn
```

格式与指令表见 `docs/PLAY.md`；现成例子 `examples/starter/`。多幕、`@choice`、`@bg/@bgm/@show/@voice/@wait/@cmd` 都支持。
原地替换已有场景用 `--replace '*chapter1-1'`（保留 firstLine 和其它语言轨）。

## 5. 批量翻译（整包表格）

```powershell
# 78 个 .scn → 78 张 TSV（约 3.95 MB / 46,048 行）
python ysc.py export '<EXTRACTED_DIR>dult' --outdir work\sheets --lang cn
# 用 Excel 改 text 列后回灌；先 dry-run
python ysc.py import '<EXTRACTED_DIR>dult' --tsvdir work\sheets --outdir out\patched --dry-run
python ysc.py import '<EXTRACTED_DIR>dult' --tsvdir work\sheets --outdir out\patched --bulk
# 只验一张表也行
python ysc.py import out\t01_cn.scn --tsv work\sheets\x_【共通】01.ks.tsv --dry-run
```

表格是 UTF-8 BOM；Excel 存成 GBK 也能读（会提示按 GB18030 解码）。回灌前先 `--dry-run` 看 `writes`/`same`/`changes`。
看某条语言还差多少句：`python ysc.py coverage '<EXTRACTED_DIR>dult' --langs cn,tw`。

## 6. 改演出（背景 / 表情 / 立绘 / 语音）

```powershell
python ysc.py stage out\t01_cn.scn --scene '*chapter1-1' --line 1        # 先看这一行有什么
python ysc.py stageset out\t01_cn.scn --scene '*chapter1-1' --line 1 --obj 由月 --set redraw.imageFile.options.face=02 --out out\st.scn
python ysc.py lineset out\t01_cn.scn --scene '*chapter1-1' --line 2 --find hide --value show --out out\ls.scn
```

`stageset` 的结构化路径（`--set/--add/--del/--sync`）在 `stage --help` 和 README 里；改完照样 `check`。

## 7. 装机、验证、回退

```powershell
python ysc.py deploy out\my.scn --name 'x_【共通】01.ks.scn'   # 自动备份 <目标>.orig
python ysc.py deployed                                        # 看还有哪些没回退
python ysc.py deployed --restore                              # 一键全部回退
python ysc.py restore "<GAME_DIR>\unencrypted\x_【共通】01.ks.scn"  # 单个回退
```

- 游戏开着时写文件会报 `cannot write ... close the game first`。
- 装机后打「从头开始」验证；存档/读档用 `F2`/`F3`，`F5` 是回想，`ESC` 会退出。
- 所有存档在 `savedata\datasu.ksd`；动存档实验前先整目录备份。

## 8. 进游戏 A/B 的最小闭环

1. `settext`/`play` 改一处，`check` 通过；
2. `deploy` 装机；
3. 启动游戏 → 注意页 → 从头开始 → 看到改动；
4. `restore` 回退，`hash` 核对回基线 sha256。

自动化截图可以照 `tools\ab_stage.ps1` 改：它负责启动、过注意页、点「从头开始」、逐句截图。