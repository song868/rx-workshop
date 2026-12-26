# 二创上手：从「看懂剧情」到「装机 A/B」

这份教程按真实操作顺序走一遍，命令都在 `<YSC_STUDIO_DIR>` 下执行。
所有写盘命令都先落 `out\`，确认没问题再 `deploy`；装机随时可 `restore`。

## 0. 开工前 30 秒

```bash
python ysc.py doctor
# result : 12 ok, 0 warn, 0 fail  → 环境就绪
python ysc.py hash "<GAME_DIR>\unencrypted\x_【共通】01.ks.scn"
# 记下 sha256；以后 restore / deployed 用它对照
```

改代码前拍快照：`powershell -File tools\snap.ps1`。

## 1. 先看懂：三件套

```bash
# 全库场景图（谁跳到谁、选择支在哪）
python ysc.py graph '<EXTRACTED_DIR>dult' --out out\graph_all.html

# 只要某场景附近（±2 跳）
python ysc.py graph '<EXTRACTED_DIR>dult' --focus '*chapter1-1' --depth 2 --out out\g1.html

# 整包剧本（可搜索、中日对照）
python ysc.py book '<EXTRACTED_DIR>dult' --lang cn --alt jp --out out\book_all.html

# 命令行读一场（不想开浏览器）
python ysc.py script "...\x_【共通】01.ks.scn" --scene '*chapter1-1' --lang cn
```

## 2. 改一句台词

```bash
python ysc.py settext "...\x_【共通】01.ks.scn" --scene '*chapter1-1' --idx 1 --lang cn \
    --text '这句是我改的。' --out out\t1.scn
python ysc.py check out\t1.scn
```

`settext` 只动 cn 轨；jp / en / tw 原样保留（输出里 `isolation: OK`）。

## 3. 插一句 / 删一句

```bash
python ysc.py addline out\t1.scn --scene '*chapter1-1' --idx 1 \
    --text '【二创】插在第一句后面。' --out out\t2.scn

python ysc.py delline out\t2.scn --scene '*chapter1-1' --idx 2 --out out\t3.scn
```

- `addline` 找不到裸 int 时会补一条（新场景也能加第二句）。
- `delline` 只删播放引用，`texts` 条目保留，避免后面句子下标整体位移。

## 4. 改流程：重接入口 / 新场景 / 选择支

```bash
# 把 *dummy1 的下一步改成 *chapter1-1 之外的场景
python ysc.py retarget out\t3.scn --scene '*dummy1' --to '*chapter1-1' --out out\f1.scn

# 建一个带选择支的新场景
python ysc.py newscene out\f1.scn --label '*ysc_choice' --choice \
    --opt '看序章|*chapter1-1' --opt '看新场景|*ysc_demo' --out out\f2.scn
```

完整可跑的组合见 `examples\demo_choice_stage.py`（含 CHAPTER 横幅开关）。

## 5. 写一场新戏（推荐：play 文本）

`work\my.play`：

```text
# ysc-play 1
scene *ysc_my
title 我的二创场景
lang cn
@bg 空_昼 400
@bgm bgm24
@show 由月 face=01
【李空】第一次用 play 写戏。
旁白：背景、音乐、立绘都在。
@voice v001|0
【由月】语音也能挂。
@hide 由月
@cmd ["wait", 150]
@choice
- 去找乃爱 -> *chapter1-1
- 留在这里 -> *dummy2
```

```bash
python ysc.py play work\my.play --scn out\f1.scn --attach '*dummy1' --out out\p1.scn
python ysc.py check out\p1.scn
python ysc.py script out\p1.scn --scene '*ysc_my' --commands
```

要点：

- `@bg`/`@bgm` 的字段形状从**同一文件已有指令**克隆；该文件里没有对应指令就会报错。
- 有 `@choice` 时场景末尾的 `next` 会被忽略，引擎会先生成 `<label>_sel` 纯选择场景。
- 一个 `.play` 文件里可以继续写第二个 `scene *ysc_b` 块，按文件顺序编译，块之间能互相 `next` / 选项引用。
- 想覆盖已有场景而不是追加：`--replace '*chapter1-1'`（会保留 firstLine 与其它语言轨）。
- 只有 `@choice` 的场景编译成纯选择场景（进场景立刻弹选项）；完整语法、选项修饰符和报错表见 `docs/PLAY.md`。

## 6. 演出微调

```bash
# 打开/关闭 CHAPTER 横幅
python ysc.py lineset out\p1.scn --scene '*chapter1-1' --line 2 --find hide --value show --out out\p2.scn

# 看某场景的指令序列
python ysc.py script out\p2.scn --scene '*chapter1-1' --commands --limit 30
```

## 7. 校验 → 装机 → 看结果

```bash
python ysc.py check out\p2.scn
python ysc.py deploy out\p2.scn --name 'x_【共通】01.ks.scn'
# 启动游戏：从头开始，看第一句
```

装机后可跳过前面剧情：游戏里 `F5` 打开 BACK LOG，或进流程图（`F...`/菜单）跳场景；
读档/存档用 `F2` / `F3`，菜单只吃键盘（方向键 + `ENTER`），`ESC` 会退出。

## 8. 回退

```bash
python ysc.py deployed              # 看 unencrypted 里哪些被改过
python ysc.py deployed --restore    # 全部还原并删 .orig
# 或者只还原一个：
python ysc.py restore "...\unencrypted\x_【共通】01.ks.scn"
```

## 9. 整包翻译（交给别人翻）

```bash
python ysc.py export '<EXTRACTED_DIR>dult' --outdir work\sheets --lang cn --all-texts
# 改完
python ysc.py import '<EXTRACTED_DIR>dult' --tsvdir work\sheets --lang cn \
    --outdir out\patched
```

每张表只改 `text` 列；编解码自动认 UTF-8 / UTF-16 / GB18030。

## 10. 想要一个能跑的开场

`examples\starter\` 是现成的「插在原作第一章之前」的开场：背景、BGM、立绘、两个选项，播完自动接回 `*chapter1-1`。

```powershell
cd <YSC_STUDIO_DIR>
powershell -NoProfile -ExecutionPolicy Bypass -File examples\starter\build.ps1
# 想直接装机：加 -Deploy
```

改 `starter.play` 里的台词/选项即可；细节见 `examples\starter\README.md`。

## 11. 常见坑

| 现象 | 原因 / 处理 |
|---|---|
| `cannot write ... (being used)` | 游戏开着锁住 `.scn`：先关游戏再 deploy/restore |
| `bad index header` | 官方 `.xp3` 是加密包；从解包副本或 `out\seed\` 补种 |
| 额外补丁 `.xp3` 不生效 | 该构建只认自带包，P2 补丁包路线已放弃 |
| 存档读回旧内容 | 存档按「场景 + 文本位置」定位；改文本/删句不影响，改了场景顺序才会 |
| 换语言后空白 | `play` 会把台词写进所有轨；只改中文用 `settext` / 表格 |
| 流程图跳转失效 | 用 `check` 看悬空 target；`graph` 确认连通 |

更多逐条命令：`docs\CHEATSHEET.md`；完整实测输出：`README.md`。