# `play` 剧本格式参考

把一个纯文本剧本编译成 `.scn` 里的新场景（或原地替换旧场景）。面向二创：不用碰二进制，写完用 `play` 编译、`check` 校验、`deploy` 装机。

```powershell
python ysc.py play my.play --scn out\t01_cn.scn --attach '*dummy1' --out out\my.scn
python ysc.py check out\my.scn
python ysc.py deploy out\my.scn --name 'x_【共通】01.ks.scn'
```

现成可跑的例子：`examples/starter/`（开场 → 选择支 → 接回原作第一章）。

## 1. 文件骨架

```text
# ysc-play 1
scene *my_scene            # 必有；场景标签，按 * 开头
title 我的场景              # 可选；章节/场景标题
lang cn                    # 台词写进哪条语言轨（默认 cn）
next *chapter1-1           # 可选；场景结束跳到哪；有 @choice 时忽略

【李空】「第一句。」        # 有说话人
一句旁白。                  # 没有【】就是旁白
```

- 一行一条，行首 `#` 是注释。
- 台词里的 `\n`、`\t`、`\\` 分别表示换行、制表符、反斜杠。
- 说话人写成 `【名字】`，后面紧跟正文；不要转义中文括号。
- 一行一句，句内换行/制表符写成 `\n` / `\t`；反斜杠写 `\\`，引号可写 `"`（`unplay` 导出时会自动转义回来）。
- 台词里想显示真正的反斜杠或引号就按上面转义；没写的反斜杠原样保留。

## 2. 一个文件写多幕

同一文件可以有多段 `scene *label`，按文件顺序编译：

```text
scene *my_a
【李空】第一幕。
next *my_b

scene *my_b
【由月】第二幕。
@choice
- 回第一幕 -> *my_a
- 结束 -> *chapter1-1
```

- 后面的块可以引用前面的块，前面的块也可以 `next` 到后面的块（编译时统一登记）。
- `--attach FROM` 只重写**第一块**之前的入口；`--replace` 只接受单块。

## 3. 选择支

```text
@choice
- 选项文字 -> *目标场景
- 另一个选项 -> *chapter1-1 {"icon": "heart"}
```

- `@choice` 必须是一幕的最后一条剧情指令；一幕只能有一个。
- 选项目标可以带 JSON 修饰符：`eval`（显示条件表达式，原样写进 `selects`）、`icon`（图标名）。
- 目标场景必须在**同一个 .scn** 里，或由同一文件里另一块生成；否则编译直接报错。
- 只有 `@choice`、没有台词的一幕会编译成**纯选择场景**（零售版选择支就是这种独立场景），进场景立刻弹选项；不会额外拆出 `_sel`。

## 4. 演出指令

| 指令 | 作用 | 例 |
| --- | --- | --- |
| `@wait MS` | 停顿毫秒 | `@wait 300` |
| `@bg 文件名 [MS]` | 换背景（默认转场 500ms）| `@bg 空_昼 400` |
| `@bgm 文件名` | 换 BGM | `@bgm bgm24` |
| `@voice 名字\|编号` | 给**上一句**挂语音 | `@voice v001\|0` |
| `@show 名字 [站位文件] [k=v …]` | 立绘出场 | `@show 由月 face=01 dress=制服` |
| `@hide 名字` | 立绘退场 | `@hide 由月` |
| `@cmd ["opcode", …]` | 原样插一条引擎指令 | `@cmd ["wait", 120]` |

- 这些指令会**克隆同一个 .scn 里已有的指令形状**（envupdate / playvoice / character），只换文件名和参数，所以写出来的字段一定是引擎认识的。文件里没有可克隆的原型时会报错并说明原因。
- `@voice` 必须紧跟在一句台词后面。
- `@show` 的站位文件缺省是 `<名字>.stand`；`face=`、`dress=` 会合并进 `redraw.imageFile.options`。
- 资源名拼错只 `warn`（同一 .scn 找不到该背景/BGM/立绘），不中断；素材在别的文件里时可忽略。
- `@cmd` 里的数字要区分类型时可以写 `{"$f32": 1.0}` / `{"$f64": 1.0}`（`unplay` 导出的文件会这样标）。

## 5. 语言轨与素材

- 新场景的台词会写进**所有语言轨**（cn/jp/en/tw），所以换语言不会空白。
- 只改一条轨用 `--replace --lang cn|en|tw|jp`：被替换场景的其它语言按句下标继承，只有目标轨换新文本；`--lang` 也覆盖 play 文件头的 `lang`。
- `--replace` 按句下标继承译文，插句/删句会让后面的语言轨错位；需要改结构时先 `settext` / `addline`（默认四语同写）。
- 素材名（背景/BGM/立绘）取自游戏解包目录；常用名字可以用 `stage` 命令从现有场景里查：

```powershell
python ysc.py stage out\t01_cn.scn --scene '*chapter1-1' --line 1
```

## 6. 三种接入方式

| 方式 | 命令 | 结果 |
| --- | --- | --- |
| 插在最前 | `--attach '*dummy1'` | 改写该场景 nexts，进游戏先演新戏 |
| 原地重写 | `--replace '*chapter1-1'` | 场景留在原下标，firstLine 保留；带选择支时 `_sel` 一起重写；其它语言轨按句继承 |
| 只追加 | 都不给 | 新场景追加到文件末尾，自己用 `retarget`/`flow` 接线 |

`--replace` 会保留原场景的 `firstLine`（引擎不透明行号，维持单调序、老存档仍落在同一场景），并继承 `preevals/postevals/jumplabels`；选择支 `_sel` 的 `firstLine` / `selectInfo._line` 也按原值对齐，选项翻译按 `target` 匹配继承。

## 7. 编译后检查

```powershell
python ysc.py check out\my.scn           # 结构自检：nexts/选项/llmap/firstLine 单调
python ysc.py script out\my.scn --scene '*my_scene' --lang cn   # 看台词与指令
python ysc.py flowdiff out\t01_cn.scn out\my.scn                # 结构差分
python ysc.py roundtrip out\my.scn       # dump→重编译，语义应 0 mismatch
```

## 8. 常见报错

| 报错 | 原因 | 处理 |
| --- | --- | --- |
| `next target not found: *x` | 目标不在同一 .scn | 改用同文件场景，或先 `newscene`/`play` 生成 |
| `option '...' points at a missing scene` | 选项目标不存在 | 同上 |
| `@bg needs a background change ... to copy the command shape from` | 文件里没有换背景的原型 | 先用 `stage`/`stageset` 给模板场景加一条背景，或换一个含背景的 `.scn` 作基座 |
| `@voice must follow a dialogue line` | 语音指令位置不对 | 挪到台词下一行 |
| `duplicate scene label` | 同一文件两块重名 | 改 label |

更完整的命令地图见 `docs/CHEATSHEET.md`，从零上手见 `docs/TUTORIAL.md`。