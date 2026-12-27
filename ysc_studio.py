# -*- coding: utf-8 -*-
"""YSC Studio backend: Scratch-style visual story editor helpers.

Owns the friendly project format (*.ysproj.json), converts it to YSC play
text, compiles it onto the Chinese overlay and exposes save/load/list helpers.
The HTML lives in ysc_studio.html so it can be reloaded without restarting.
"""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import hashlib

import ysc_config

HERE = os.path.dirname(os.path.abspath(__file__))
YSC = os.path.join(HERE, 'ysc.py')
OUT_DIR = os.path.join(HERE, 'out')
STUDIO_DIR = os.path.join(OUT_DIR, 'studio')
SERVE_DIR = os.path.join(OUT_DIR, 'serve')
DEFAULT_BASE = os.path.join(OUT_DIR, 't01_cn.scn')
DEFAULT_TARGET = 'x_【共通】01.ks.scn'
DEFAULT_ATTACH = '*dummy1'
DEFAULT_RETURN = '*chapter1-1'
KRKR_ROOT = ysc_config.get_krkr_root()
GAME_DIR = ysc_config.get_game_dir()
GAME_EXE = ysc_config.get_game_exe()


def _read_html():
    path = os.path.join(HERE, 'ysc_studio.html')
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def _slug(name):
    name = str(name or 'my_story').strip()
    s = re.sub(r'[^0-9A-Za-z_\u4e00-\u9fff-]+', '_', name).strip('._-')
    return s[:40] or 'my_story'


def _run(argv, timeout=240):
    cmd = [sys.executable, YSC] + [str(x) for x in argv]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding='utf-8', errors='replace')
    except subprocess.TimeoutExpired:
        return 124, 'timeout after %ss' % timeout
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def _esc(s):
    s = str(s if s is not None else '')
    s = s.replace('\\', '\\\\').replace('\r\n', '\n').replace('\r', '\n')
    s = s.replace('\n', '\\n').replace('\t', '\\t')
    return s


def _clean_name(s, fallback=''):
    s = str(s if s is not None else '').strip()
    return s or fallback


def _new_id(seen, base='s'):
    n = 1
    while '%s%d' % (base, n) in seen:
        n += 1
    seen.add('%s%d' % (base, n))
    return '%s%d' % (base, n)


def normalize_project(project):
    """Return a sanitized copy with stable scene ids and block lists."""
    if not isinstance(project, dict):
        raise ValueError('project must be an object')
    out = {
        'version': 1,
        'name': _clean_name(project.get('name'), '我的二创故事'),
        'baseScn': project.get('baseScn') or DEFAULT_BASE,
        'target': project.get('target') or DEFAULT_TARGET,
        'attach': project.get('attach') or DEFAULT_ATTACH,
        'lang': project.get('lang') or 'cn',
        'returnLabel': project.get('returnLabel') or DEFAULT_RETURN,
        'scenes': [],
        'start': '',
    }
    seen = set()
    raw_scenes = project.get('scenes') if isinstance(project.get('scenes'), list) else []
    for sc in raw_scenes:
        if not isinstance(sc, dict):
            continue
        sid = _clean_name(sc.get('id'))
        if not sid or sid in seen:
            sid = _new_id(seen)
        seen.add(sid)
        blocks = []
        used_bids = set()
        for b in sc.get('blocks') or []:
            if not isinstance(b, dict):
                continue
            t = b.get('type')
            if t not in ('say', 'bg', 'bgm', 'show', 'hide', 'face', 'move', 'wait', 'choice'):
                continue
            bid = _clean_name(b.get('id'))
            if not bid or bid in used_bids:
                k = len(blocks) + 1
                while 'b%d' % k in used_bids:
                    k += 1
                bid = 'b%d' % k
            used_bids.add(bid)
            item = {'id': bid, 'type': t}
            if t == 'say':
                item['speaker'] = _clean_name(b.get('speaker'))
                item['text'] = str(b.get('text') if b.get('text') is not None else '')
                item['voice'] = _clean_name(b.get('voice'))
            elif t == 'bg':
                item['name'] = _clean_name(b.get('name'), '空_昼')
                try:
                    item['ms'] = int(b.get('ms') or 300)
                except (TypeError, ValueError):
                    item['ms'] = 300
            elif t == 'bgm':
                item['name'] = _clean_name(b.get('name'), 'bgm24')
            elif t == 'show':
                item['name'] = _clean_name(b.get('name'), '由月')
                item['pos'] = b.get('pos') if b.get('pos') in ('left', 'center', 'right') else 'center'
                item['expr'] = _clean_name(b.get('expr'))
                item['dress'] = _clean_name(b.get('dress'))
            elif t == 'hide':
                item['name'] = _clean_name(b.get('name'), '由月')
            elif t == 'face':
                item['name'] = _clean_name(b.get('name'), '由月')
                item['expr'] = _clean_name(b.get('expr'))
                item['dress'] = _clean_name(b.get('dress'))
                try:
                    item['ms'] = max(0, int(b.get('ms') or 0))
                except (TypeError, ValueError):
                    item['ms'] = 0
            elif t == 'move':
                item['name'] = _clean_name(b.get('name'), '由月')
                item['pos'] = b.get('pos') if b.get('pos') in ('left', 'center', 'right') else 'center'
                try:
                    item['ms'] = max(0, int(b.get('ms') or 300))
                except (TypeError, ValueError):
                    item['ms'] = 300
            elif t == 'wait':
                try:
                    item['ms'] = max(0, int(b.get('ms') or 500))
                except (TypeError, ValueError):
                    item['ms'] = 500
            elif t == 'choice':
                opts = []
                for o in (b.get('options') or []):
                    if not isinstance(o, dict):
                        continue
                    opts.append({'id': _clean_name(o.get('id'), 'o%d' % (len(opts) + 1)),
                                 'text': _clean_name(o.get('text'), '选项 %d' % (len(opts) + 1)),
                                 'target': _clean_name(o.get('target'))})
                item['options'] = opts
            blocks.append(item)
        out['scenes'].append({'id': sid, 'name': _clean_name(sc.get('name'), '第 %d 幕' % (len(out['scenes']) + 1)),
                              'blocks': blocks, 'next': _clean_name(sc.get('next'))})
    if not out['scenes']:
        out['scenes'].append({'id': 's1', 'name': '第 1 幕', 'blocks': [], 'next': ''})
    ids = {s['id'] for s in out['scenes']}
    start = _clean_name(project.get('start'))
    out['start'] = start if start in ids else out['scenes'][0]['id']
    # fix dangling targets/nexts
    for sc in out['scenes']:
        if sc['next'] not in ('', '@return') and sc['next'] not in ids:
            sc['next'] = ''
        for b in sc['blocks']:
            if b['type'] == 'choice':
                for o in b['options']:
                    if o['target'] not in ids:
                        o['target'] = ''
    return out


def compute_nexts(project):
    """Resolve each scene's default successor id (or '@return')."""
    scenes = project['scenes']
    ids = [s['id'] for s in scenes]
    targeted = set()
    for sc in scenes:
        for b in sc['blocks']:
            if b['type'] == 'choice':
                targeted.add(sc['id'])
                for o in b['options']:
                    if o.get('target'):
                        targeted.add(o['target'])
    result = {}
    for i, sc in enumerate(scenes):
        nxt = sc.get('next') or ''
        if nxt == '@return':
            result[sc['id']] = '@return'
            continue
        if nxt in ids and nxt != sc['id']:
            result[sc['id']] = nxt
            continue
        # branch scene: skip past sibling branch scenes to the first merge (non-branch-target) scene
        j = i + 1
        if sc['id'] in targeted:
            while j < len(scenes) and scenes[j]['id'] in targeted:
                j += 1
        if j < len(scenes):
            result[sc['id']] = scenes[j]['id']
        else:
            result[sc['id']] = '@return'
    return result


def project_to_play(project, slug='studio'):
    """Generate YSC play DSL text from a normalized project."""
    project = normalize_project(project)
    scenes = project['scenes']
    ids = [s['id'] for s in scenes]
    label_of = {sid: '*ys_%s' % re.sub(r'[^0-9A-Za-z_]', '_', sid) for sid in ids}
    labels = set(label_of.values())
    nexts = compute_nexts(project)
    return_label = project.get('returnLabel') or DEFAULT_RETURN
    lines = ['# ysc-play 1', '# generated by YSC Studio (%s)' % project.get('name', ''), '']
    for sc in scenes:
        lines.append('scene %s' % label_of[sc['id']])
        if sc.get('name'):
            lines.append('title %s' % _esc(sc['name']))
        lines.append('lang %s' % (project.get('lang') or 'cn'))
        has_choice = False
        for b in sc['blocks']:
            t = b['type']
            if t == 'say':
                text = _esc(b.get('text'))
                sp = _clean_name(b.get('speaker'))
                if sp:
                    lines.append('【%s】%s' % (sp, text))
                else:
                    lines.append(text or '　')
                if b.get('voice'):
                    lines.append('@voice %s' % b['voice'])
            elif t == 'bg':
                if b.get('name'):
                    lines.append('@bg %s %d' % (b['name'], int(b.get('ms') or 300)))
            elif t == 'bgm':
                if b.get('name'):
                    lines.append('@bgm %s' % b['name'])
            elif t == 'show':
                if b.get('name'):
                    extra = []
                    if b.get('pos') and b.get('pos') != 'center':
                        extra.append('pos=%s' % b['pos'])
                    if b.get('expr'):
                        extra.append('face=%s' % b['expr'])
                    if b.get('dress'):
                        extra.append('dress=%s' % b['dress'])
                    suffix = (' ' + ' '.join(extra)) if extra else ''
                    lines.append('@show %s%s' % (b['name'], suffix))
            elif t == 'hide':
                if b.get('name'):
                    lines.append('@hide %s' % b['name'])
            elif t == 'face':
                if b.get('name'):
                    extra = []
                    if b.get('expr'):
                        extra.append('face=%s' % b['expr'])
                    if b.get('dress'):
                        extra.append('dress=%s' % b['dress'])
                    if b.get('ms'):
                        extra.append('ms=%d' % int(b['ms']))
                    suffix = (' ' + ' '.join(extra)) if extra else ''
                    lines.append('@face %s%s' % (b['name'], suffix))
            elif t == 'move':
                if b.get('name'):
                    extra = ['pos=%s' % (b.get('pos') or 'center')]
                    if b.get('ms'):
                        extra.append('ms=%d' % int(b['ms']))
                    lines.append('@move %s %s' % (b['name'], ' '.join(extra)))
            elif t == 'wait':
                lines.append('@wait %d' % int(b.get('ms') or 0))
            elif t == 'choice':
                has_choice = True
        # emit choice last (UI keeps it at the end; guard anyway)
        choices = [b for b in sc['blocks'] if b['type'] == 'choice']
        if choices:
            ch = choices[0]
            lines.append('@choice')
            for o in ch.get('options') or []:
                tgt = o.get('target')
                tgt_label = label_of.get(tgt) if tgt in label_of else None
                if not tgt_label:
                    nxt = nexts.get(sc['id'])
                    tgt_label = label_of.get(nxt) if nxt in label_of else return_label
                lines.append('- %s -> %s' % (_esc(o.get('text') or '选项'), tgt_label))
        if not choices:
            nxt = nexts.get(sc['id'])
            if nxt in label_of:
                lines.append('next %s' % label_of[nxt])
            else:
                lines.append('next %s' % return_label)
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def demo_project():
    """A small, complete story: opening + choice + two branches + merge."""
    return {
        'version': 1,
        'name': 'demo_分支演出',
        'baseScn': DEFAULT_BASE,
        'target': DEFAULT_TARGET,
        'attach': DEFAULT_ATTACH,
        'lang': 'cn',
        'returnLabel': DEFAULT_RETURN,
        'start': 's1',
        'scenes': [
            {'id': 's1', 'name': '开场', 'next': '', 'blocks': [
                {'id': 'b1', 'type': 'bg', 'name': '空_昼', 'ms': 300},
                {'id': 'b2', 'type': 'bgm', 'name': 'bgm24'},
                {'id': 'b3', 'type': 'show', 'name': '由月', 'pos': 'center', 'expr': '', 'dress': ''},
                {'id': 'b4', 'type': 'say', 'speaker': '由月', 'text': '你好呀！欢迎来到 YSC 创作工坊～', 'voice': ''},
                {'id': 'b5', 'type': 'say', 'speaker': '由月', 'text': '今天想去哪里逛逛？选一个看看吧！', 'voice': ''},
                {'id': 'b6', 'type': 'choice', 'options': [
                    {'id': 'o1', 'text': '去天台吹吹风', 'target': 's2'},
                    {'id': 'o2', 'text': '去图书馆待一会儿', 'target': 's3'},
                ]},
            ]},
            {'id': 's2', 'name': '天台分支', 'next': 's4', 'blocks': [
                {'id': 'b7', 'type': 'bg', 'name': '学院_前景a', 'ms': 250},
                {'id': 'b8', 'type': 'say', 'speaker': '由月', 'text': '天台的风好舒服～你选了左边！', 'voice': ''},
            ]},
            {'id': 's3', 'name': '图书馆分支', 'next': 's4', 'blocks': [
                {'id': 'b9', 'type': 'bg', 'name': '学院_教室a', 'ms': 250},
                {'id': 'b10', 'type': 'bgm', 'name': 'bgm12'},
                {'id': 'b11', 'type': 'show', 'name': '来海', 'pos': 'left', 'expr': '', 'dress': ''},
                {'id': 'b12', 'type': 'say', 'speaker': '来海', 'text': '嘘——这里是图书馆，要安静一点哦。你选了右边！', 'voice': ''},
                {'id': 'b13', 'type': 'say', 'speaker': '由月', 'text': '那我们接下来去哪呢？', 'voice': ''},
                {'id': 'b14', 'type': 'hide', 'name': '来海'},
            ]},
            {'id': 's4', 'name': '汇合', 'next': '@return', 'blocks': [
                {'id': 'b15', 'type': 'bg', 'name': '空_昼', 'ms': 300},
                {'id': 'b16', 'type': 'bgm', 'name': 'bgm24'},
                {'id': 'b17', 'type': 'show', 'name': '由月', 'pos': 'center', 'expr': '', 'dress': ''},
                {'id': 'b18', 'type': 'say', 'speaker': '由月', 'text': '两条路最后都会在这里汇合。', 'voice': ''},
                {'id': 'b19', 'type': 'say', 'speaker': '', 'text': '你的第一段二创剧情演完啦！现在可以回去改一句台词，再部署到游戏里看看。', 'voice': ''},
            ]},
        ],
    }


def _write_if_changed(path, text):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


TRASH_DIR = os.path.join(STUDIO_DIR, '_trash')
HISTORY_DIR = os.path.join(STUDIO_DIR, '_history')
_ASSETS_CACHE = {'key': None, 'data': None}


def _backup_project(slug, proj_path):
    """Keep the last few versions of an overwritten project (best effort)."""
    try:
        if not os.path.isfile(proj_path):
            return
        d = os.path.join(HISTORY_DIR, slug)
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, time.strftime('%Y%m%d_%H%M%S') + '.ysproj.json')
        shutil.copyfile(proj_path, dst)
        old = sorted(n for n in os.listdir(d) if n.endswith('.ysproj.json'))
        for n in old[:-8]:
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
    except Exception:
        pass


HL_COLOR_NAMES = ('粉', 'pink', '红', 'red', '金', 'gold', '蓝', 'blue', '绿', 'green', '紫', 'purple')
HL_MARK_RE = re.compile(r'\{([^{}:：]{1,12})[:：]([^{}]*)\}')


def validate_project(project, asset_names=None):
    """Static checks before preview/deploy: returns errors + warnings with jump targets."""
    p = normalize_project(project)
    scenes = p['scenes']
    ids = [s['id'] for s in scenes]
    idset = set(ids)
    issues = []

    def add(level, code, message, sc=None, b=None):
        issues.append({'level': level, 'code': code, 'message': message,
                       'sceneId': sc['id'] if sc else '',
                       'sceneName': sc.get('name', '') if sc else '',
                       'blockId': b['id'] if b else ''})

    nexts = compute_nexts(p)
    total_blocks = 0
    total_says = 0
    has_choice = False
    for sc in scenes:
        choices = [b for b in sc['blocks'] if b['type'] == 'choice']
        if len(choices) > 1:
            add('error', 'multi-choice', '同一幕里只能有一个选择支（现在有 %d 个）' % len(choices), sc, choices[1])
        blocks = sc['blocks']
        for i, b in enumerate(blocks):
            total_blocks += 1
            t = b['type']
            if t == 'say':
                total_says += 1
                if not (b.get('text') or '').strip():
                    add('warn', 'empty-say', '有一句台词/旁白的内容是空的', sc, b)
                for _hm in HL_MARK_RE.finditer(str(b.get('text') or '')):
                    _hk = _hm.group(1).strip()
                    if _hk not in HL_COLOR_NAMES and _hk.lower() not in HL_COLOR_NAMES:
                        add('warn', 'unknown-hl-color', '台词高亮颜色「%s」无法识别（可用：粉 / 红 / 金 / 蓝 / 绿 / 紫，或英文 pink/red/gold/blue/green/purple），会原样显示' % _hk, sc, b)
                    elif not _hm.group(2).strip():
                        add('warn', 'empty-hl-text', '台词高亮「%s」的关键词为空，会原样显示' % _hk, sc, b)
                if asset_names and b.get('voice') and asset_names.get('voices') and b['voice'] not in asset_names['voices']:
                    add('warn', 'unknown-voice', '语音库里没有找到：%s' % b['voice'], sc, b)
            elif t == 'bg':
                if asset_names and asset_names.get('bgs') and b.get('name') not in asset_names['bgs']:
                    add('warn', 'unknown-bg', '背景库里没有找到：%s' % b.get('name'), sc, b)
            elif t == 'bgm':
                if asset_names and asset_names.get('bgms') and b.get('name') not in asset_names['bgms']:
                    add('warn', 'unknown-bgm', '音乐库里没有找到：%s' % b.get('name'), sc, b)
            elif t in ('show', 'hide', 'face', 'move'):
                if asset_names and asset_names.get('chars') and b.get('name') not in asset_names['chars']:
                    add('warn', 'unknown-char', '立绘库里没有找到：%s' % b.get('name'), sc, b)
            elif t == 'wait':
                if int(b.get('ms') or 0) <= 0:
                    add('warn', 'zero-wait', '等待时间是 0 毫秒', sc, b)
            elif t == 'choice':
                has_choice = True
                if i != len(blocks) - 1:
                    add('warn', 'choice-not-last', '选择支后面还有积木；编译时选择支会自动挪到最后', sc, b)
                opts = b.get('options') or []
                if not opts:
                    add('error', 'empty-choice', '选择支里一个选项都没有', sc, b)
                seen_texts = set()
                for o in opts:
                    ot = (o.get('text') or '').strip()
                    if not ot:
                        add('error', 'empty-option', '有一个选项没有文字', sc, b)
                    elif ot in seen_texts:
                        add('warn', 'dup-option', '选项文字重复了：%s' % ot, sc, b)
                    seen_texts.add(ot)
                    tgt = o.get('target') or ''
                    if tgt and tgt not in idset:
                        add('error', 'bad-target', '选项「%s」指向了不存在的一幕' % (ot or '?'), sc, b)
                    elif not tgt and nexts.get(sc['id']) not in idset:
                        add('warn', 'option-to-return', '选项「%s」没有指定去向，会直接回到原剧情' % (ot or '?'), sc, b)
                    elif tgt == sc['id']:
                        add('warn', 'self-option', '选项「%s」又回到了本幕，可能无限循环' % (ot or '?'), sc, b)
        # explicit next checks
        raw_next = sc.get('next') or ''
        if raw_next and raw_next not in ('@return',) and raw_next not in idset:
            add('error', 'bad-next', '下一幕指向了不存在的场景：%s' % raw_next, sc)

    if total_blocks == 0:
        add('error', 'empty-story', '作品还是空的，先加一些积木吧')
    elif total_says == 0 and not has_choice:
        add('error', 'no-dialogue', '至少要有一句台词或旁白才能演出')
    if not (p.get('returnLabel') or '').startswith('*'):
        add('warn', 'bad-return', '默认返回标签看起来不太对：%s' % p.get('returnLabel'))

    # resolved default edges + reachability
    edges = {sid: [] for sid in ids}
    for sc in scenes:
        sid = sc['id']
        chs = [b for b in sc['blocks'] if b['type'] == 'choice' and b['options']]
        if chs:
            for o in chs[0]['options']:
                tgt = o.get('target') or ''
                if tgt in idset:
                    edges[sid].append(tgt)
                elif nexts.get(sid) in idset:
                    edges[sid].append(nexts[sid])
        elif nexts.get(sid) in idset:
            edges[sid].append(nexts[sid])
        # dedupe
        edges[sid] = sorted(set(edges[sid]))

    reach = set([p['start']])
    stack = [p['start']]
    while stack:
        cur = stack.pop()
        for nxt in edges.get(cur, []):
            if nxt not in reach:
                reach.add(nxt)
                stack.append(nxt)
    for sc in scenes:
        if sc['id'] not in reach:
            add('warn', 'unreachable', '这一幕从开场走不到（可以删掉，或把别的场景接到这里）', sc)

    # cycles among default transitions (no choice): DFS over scenes without choices
    state = {}

    def dfs(u, path):
        state[u] = 1
        for v in edges.get(u, []):
            if state.get(v, 0) == 1:
                cyc = path[path.index(v):] + [v] if v in path else [u, v]
                sc = next(x for x in scenes if x['id'] == u)
                add('error', 'loop', '剧情陷入死循环：' + ' → '.join(next((s['name'] for s in scenes if s['id'] == z), z) for z in cyc), sc)
            elif state.get(v, 0) == 0:
                dfs(v, path + [v])
        state[u] = 2

    # only pure-default cycles are certain bugs; skip scenes that contain choices (branch loops may be intentional)
    choice_scenes = set(sc['id'] for sc in scenes if any(b['type'] == 'choice' for b in sc['blocks']))
    for sc in scenes:
        if sc['id'] in choice_scenes:
            state[sc['id']] = 2
    for sc in scenes:
        if state.get(sc['id'], 0) == 0:
            dfs(sc['id'], [sc['id']])

    # endings: scenes that can reach @return through some path
    can_end = set(sc['id'] for sc in scenes if nexts.get(sc['id']) == '@return')
    changed = True
    while changed:
        changed = False
        for sc in scenes:
            if sc['id'] in can_end:
                continue
            if any(v in can_end for v in edges.get(sc['id'], [])):
                can_end.add(sc['id']); changed = True
    for sc in scenes:
        if sc['id'] in reach and sc['id'] not in can_end and sc['id'] not in choice_scenes:
            add('warn', 'no-ending', '这一幕顺着演下去回不到标题（没有出口）', sc)

    errors = sum(1 for x in issues if x['level'] == 'error')
    warnings = sum(1 for x in issues if x['level'] == 'warn')
    return {'ok': errors == 0, 'errors': errors, 'warnings': warnings, 'issues': issues,
            'stats': {'scenes': len(scenes), 'blocks': total_blocks, 'says': total_says}}


def save_project(project):
    p = normalize_project(project)
    slug = _slug(p['name'])
    os.makedirs(STUDIO_DIR, exist_ok=True)
    proj_path = os.path.join(STUDIO_DIR, slug + '.ysproj.json')
    _backup_project(slug, proj_path)
    with open(proj_path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    last_path = os.path.join(STUDIO_DIR, '_last.json')
    with open(last_path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'name': p['name'], 'path': proj_path, 'saved': time.strftime('%Y-%m-%d %H:%M:%S')},
                  f, ensure_ascii=False, indent=1)
    return p, proj_path, slug


def list_projects():
    os.makedirs(STUDIO_DIR, exist_ok=True)
    items = []
    for n in sorted(os.listdir(STUDIO_DIR)):
        if n.endswith('.ysproj.json'):
            p = os.path.join(STUDIO_DIR, n)
            try:
                with open(p, encoding='utf-8') as f:
                    d = json.load(f)
                items.append({'name': d.get('name') or n[:-12], 'file': n, 'path': p,
                              'updated': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(p))),
                              'scenes': len(d.get('scenes') or [])})
            except Exception:
                continue
    items.sort(key=lambda x: x['updated'], reverse=True)
    return items


def load_project(name):
    slug = _slug(name)
    p = os.path.join(STUDIO_DIR, slug + '.ysproj.json')
    if not os.path.isfile(p):
        # also allow exact filename
        p2 = os.path.join(STUDIO_DIR, os.path.basename(str(name)))
        if os.path.isfile(p2):
            p = p2
        else:
            raise ValueError('project not found: %s' % name)
    with open(p, encoding='utf-8') as f:
        data = json.load(f)
    return normalize_project(data), p


def delete_project(name):
    """Soft-delete a saved project: move it into out/studio/_trash."""
    raw = os.path.basename(str(name or '').strip())
    if not raw:
        raise ValueError('name required')
    cand = []
    if raw.endswith('.ysproj.json'):
        cand.append(os.path.join(STUDIO_DIR, raw))
    else:
        cand.append(os.path.join(STUDIO_DIR, _slug(raw) + '.ysproj.json'))
    src = next((x for x in cand if os.path.isfile(x)), None)
    if not src:
        raise ValueError('project not found: %s' % name)
    os.makedirs(TRASH_DIR, exist_ok=True)
    dst = os.path.join(TRASH_DIR, '%s_%s.ysproj.json' % (_slug(raw.replace('.ysproj.json', '')), time.strftime('%Y%m%d_%H%M%S')))
    shutil.move(src, dst)
    return {'ok': True, 'moved': dst, 'projects': list_projects()}


def compile_project(project, deploy=False):
    """Compile the project to scn (and optionally deploy to the game)."""
    p, proj_path, slug = save_project(project)
    validation = validate_project(p, _asset_name_sets())
    if not validation['ok']:
        log = '\n'.join('✗ ' + x['message'] for x in validation['issues'] if x['level'] == 'error')
        return {'ok': False, 'stage': 'validate', 'log': log, 'validation': validation,
                'projectPath': proj_path}
    os.makedirs(SERVE_DIR, exist_ok=True)
    play_text = project_to_play(p, slug=slug)
    play_path = os.path.join(STUDIO_DIR, slug + '.play')
    _write_if_changed(play_path, play_text)
    out_path = os.path.join(SERVE_DIR, 'studio_%s.scn' % slug)
    logs = []
    base = p.get('baseScn') if os.path.isfile(p.get('baseScn') or '') else DEFAULT_BASE
    if not os.path.isfile(base):
        return {'ok': False, 'log': 'template .scn not found: %s' % base, 'play': play_text,
                'playPath': play_path, 'projectPath': proj_path}
    code, text = _run(['play', play_path, '--scn', base, '--attach', p.get('attach') or DEFAULT_ATTACH,
                       '--lang', p.get('lang') or 'cn', '--out', out_path])
    logs.append('$ play\n' + text.strip())
    if code != 0:
        return {'ok': False, 'stage': 'play', 'log': '\n\n'.join(logs), 'play': play_text,
                'playPath': play_path, 'projectPath': proj_path}
    code, text = _run(['check', out_path])
    logs.append('$ check\n' + text.strip())
    if code != 0:
        return {'ok': False, 'stage': 'check', 'log': '\n\n'.join(logs), 'play': play_text,
                'playPath': play_path, 'projectPath': proj_path, 'out': out_path}
    result = {'ok': True, 'stage': 'compile', 'log': '\n\n'.join(logs), 'play': play_text,
              'playPath': play_path, 'projectPath': proj_path, 'out': out_path,
              'target': p.get('target') or DEFAULT_TARGET, 'scenes': len(p['scenes']),
              'validation': validation}
    if deploy:
        code, text = _run(['deploy', out_path, '--name', result['target']])
        logs.append('$ deploy\n' + text.strip())
        result['log'] = '\n\n'.join(logs)
        result['deployed'] = (code == 0)
        result['stage'] = 'deploy' if code == 0 else 'deploy-failed'
        result['ok'] = (code == 0)
    return result


def restore_game():
    code, text = _run(['deployed', '--restore'])
    return {'ok': code == 0, 'exit': code, 'log': text.strip()}


def compile_krkr(project, title=None):
    """Build a standalone KiriKiri (krkr) game from the studio project via ykc.py."""
    p, proj_path, slug = save_project(project)
    validation = validate_project(p, _asset_name_sets())
    if not validation['ok']:
        log = '\n'.join('✗ ' + x['message'] for x in validation['issues'] if x['level'] == 'error')
        return {'ok': False, 'stage': 'validate', 'log': log, 'validation': validation,
                'projectPath': proj_path}
    ykc_py = os.path.join(KRKR_ROOT, 'ykc.py') if KRKR_ROOT else ''
    if not ykc_py or not os.path.isfile(ykc_py):
        return {'ok': False, 'stage': 'krkr-missing',
                'log': '未找到伴生 KRKR Studio 目录，请设置环境变量 YSC_KRKR_ROOT（或将 krkr-studio 放在同级目录）',
                'projectPath': proj_path}
    play_text = project_to_play(p, slug=slug)
    play_path = os.path.join(STUDIO_DIR, slug + '.play')
    _write_if_changed(play_path, play_text)
    out_dir = os.path.join(KRKR_ROOT, 'out', 'studio_' + slug)
    game_title = str(title or p.get('name') or slug).strip() or slug
    logs = []

    def run_ykc(argv, timeout=600):
        cmd = [sys.executable, ykc_py] + [str(x) for x in argv]
        try:
            cp = subprocess.run(cmd, cwd=KRKR_ROOT, capture_output=True, text=True,
                                timeout=timeout, encoding='utf-8', errors='replace')
        except subprocess.TimeoutExpired:
            return 124, 'timeout after %ss' % timeout
        except Exception as exc:
            return 1, str(exc)
        return cp.returncode, ((cp.stdout or '') + (cp.stderr or '')).strip()

    code, text = run_ykc(['build', play_path, '-o', out_dir, '--title', game_title])
    logs.append('$ ykc build\n' + text)
    report = {}
    rep_path = os.path.join(out_dir, 'ykc_report.json')
    if os.path.isfile(rep_path):
        try:
            with open(rep_path, 'r', encoding='utf-8') as fh:
                report = json.load(fh) or {}
        except Exception:
            report = {}
    if code != 0:
        return {'ok': False, 'stage': 'krkr-build', 'log': '\n\n'.join(logs), 'out': out_dir,
                'playPath': play_path, 'projectPath': proj_path, 'title': game_title,
                'validation': validation}
    ccode, ctext = run_ykc(['check', out_dir], timeout=120)
    logs.append('$ ykc check\n' + ctext)
    exe = ''
    for cand in ('krkr.exe', 'tvwin64.exe', 'krkr32.exe'):
        if os.path.isfile(os.path.join(out_dir, cand)):
            exe = os.path.join(out_dir, cand)
            break
    ok = (ccode == 0)
    return {'ok': ok, 'stage': 'krkr' if ok else 'krkr-check', 'log': '\n\n'.join(logs),
            'out': out_dir, 'exe': exe, 'title': game_title,
            'stats': report.get('stats') or {}, 'warnings': report.get('warnings') or [],
            'scenes': len(p['scenes']), 'playPath': play_path, 'projectPath': proj_path,
            'validation': validation}


def export_to_krkr_project(project, filename=None):
    """Export a YSC Studio project into KRKR Editor's projects/*.kproj.json (lazy import to avoid circularity)."""
    p = normalize_project(project)
    if not KRKR_ROOT or not os.path.isfile(os.path.join(KRKR_ROOT, 'krkr_editor.py')):
        return {'ok': False, 'error': '未找到 KRKR Studio，请设置环境变量 YSC_KRKR_ROOT（或将 krkr-studio 放在同级目录）'}
    if KRKR_ROOT not in sys.path:
        sys.path.insert(0, KRKR_ROOT)
    import krkr_editor  # noqa: E402
    slug = _slug(p['name'])
    play_text = project_to_play(p, slug=slug)
    kproj, warns = krkr_editor.play_to_project(play_text, name=p['name'])
    target_name = str(filename or p['name'] or slug).strip()
    if target_name.lower().endswith('.kproj.json'):
        target_name = target_name[:-len('.kproj.json')]
    if target_name == '柚子风小剧场':
        target_name = target_name + '_studio'
    target_file = target_name + '.kproj.json'
    saved = krkr_editor.save_project(kproj, file=target_file)
    if not saved.get('ok'):
        return saved
    saved_file = saved.get('file') or target_file
    saved_path = saved.get('path') or os.path.join(krkr_editor.PROJECTS_DIR, saved_file)
    return {
        'ok': True,
        'file': saved_file,
        'path': saved_path,
        'name': kproj.get('name'),
        'scenes': len(kproj.get('scenes') or []),
        'warnings': warns,
        'krkrUrl': 'http://127.0.0.1:8900/',
    }


def export_script_csv(project):
    """Export studio project dialogue table as Excel-friendly UTF-8 BOM CSV."""
    p = normalize_project(project)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['场次ID', '场次名', '序号', '类型', '角色', '内容', '语音'])
    row_no = 0
    for sc in p.get('scenes') or []:
        sid = sc.get('id') or ''
        sname = sc.get('name') or sid
        for b in sc.get('blocks') or []:
            bt = b.get('type') or ''
            if bt == 'say':
                row_no += 1
                w.writerow([sid, sname, row_no, '台词' if b.get('speaker') else '旁白',
                            b.get('speaker') or '旁白', b.get('text') or '', b.get('voice') or ''])
            elif bt == 'choice':
                for opt in b.get('options') or []:
                    row_no += 1
                    w.writerow([sid, sname, row_no, '选择支', '选项',
                                (opt.get('text') or '') + ' -> ' + (opt.get('target') or ''), ''])
    slug = _slug(p.get('name') or 'studio')
    return {
        'ok': True,
        'filename': slug + '_台本.csv',
        'rows': row_no,
        'content': '\ufeff' + buf.getvalue(),
    }


def launch_krkr(out=None):
    """Launch a previously built standalone krkr game (out dir under KRKR_ROOT/out)."""
    if not KRKR_ROOT:
        return {'ok': False, 'error': '未配置 YSC_KRKR_ROOT，无法启动外部 krkr 产物'}
    root = os.path.abspath(os.path.join(KRKR_ROOT, 'out'))
    target = os.path.abspath(out or '')
    try:
        in_root = bool(target) and os.path.commonpath([root, target]) == root
    except ValueError:
        in_root = False
    if not in_root:
        return {'ok': False, 'error': 'refusing to launch outside %s: %s' % (root, out)}
    exe = ''
    for cand in ('krkr.exe', 'tvwin64.exe', 'krkr32.exe'):
        if os.path.isfile(os.path.join(target, cand)):
            exe = os.path.join(target, cand)
            break
    if not exe:
        return {'ok': False, 'error': 'krkr.exe not found in %s' % target}
    try:
        flags = 0
        if os.name == 'nt':
            flags = getattr(subprocess, 'DETACHED_PROCESS', 8) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x200)
        cp = subprocess.Popen([exe], cwd=target, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=flags)
    except Exception as exc:
        return {'ok': False, 'error': str(exc)}
    return {'ok': True, 'pid': cp.pid, 'exe': exe, 'out': target}


def launch_game():
    import os as _os
    if not GAME_DIR:
        return {'ok': False, 'error': '未配置游戏目录，请设置环境变量 YSC_GAME_DIR 或 ysc_config.local.json'}
    exe = os.path.join(GAME_DIR, GAME_EXE)
    if not os.path.isfile(exe):
        return {'ok': False, 'error': 'game exe not found: %s' % exe}
    try:
        _os.startfile(exe)
    except Exception as exc:
        return {'ok': False, 'error': str(exc)}
    return {'ok': True}


def deployed_state():
    unenc = os.path.join(GAME_DIR, 'unencrypted') if GAME_DIR else ''
    rows = []
    if unenc and os.path.isdir(unenc):
        for n in sorted(os.listdir(unenc)):
            if n.endswith('.orig'):
                target = os.path.join(unenc, n[:-5])
                rows.append({'name': n[:-5], 'modified': os.path.isfile(target)})
    return rows


def assets_for_editor():
    """Curated + real asset names usable in the template scn."""
    try:
        st = os.stat(DEFAULT_BASE)
        key = (DEFAULT_BASE, st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key is not None and _ASSETS_CACHE.get('key') == key and _ASSETS_CACHE.get('data'):
        return json.loads(json.dumps(_ASSETS_CACHE['data'], ensure_ascii=False))
    data = {'bgs': [], 'chars': [], 'bgms': [], 'voices': []}
    try:
        import ysc_serve
        import ysc_io
        _h, root = ysc_io.load(DEFAULT_BASE)
        raw = ysc_serve._asset_lists(root)
        raw_bgs = [x['name'] for x in raw.get('bgs', [])]
        # Filter out non-image stage overlays (e.g. 'wing') when local bgimage dirs exist
        if any(os.path.isdir(d) for d in BG_IMG_DIRS):
            real_bgs = [nm for nm in raw_bgs if stage_image_path('bg', nm)]
            if real_bgs:
                raw_bgs = real_bgs
        data = {
            'bgs': raw_bgs,
            'chars': [x['name'].replace('.stand', '') for x in raw.get('chars', [])],
            'bgms': [x['name'] for x in raw.get('bgms', [])],
            'voices': [x['name'] for x in raw.get('voices', [])],
        }
    except Exception:
        data = {'bgs': ['空_昼', '空_夜', '学院_教室a', '画面_黒'], 'chars': ['由月', '来海', '天音'],
                'bgms': ['bgm24', 'bgm12'], 'voices': []}
    # 立绘清单：8 名角色 × 10 套装（krkr manifest），供属性面板的服装/表情选择器与校验使用
    try:
        idx = tachie_index()
        if idx and idx.get('order'):
            data['chars'] = idx['order'] + [c for c in data.get('chars', []) if c not in idx['order'] and c != 'ch_effect']
            data['tachie'] = idx
    except Exception:
        pass
    # friendly display aliases (the real asset names stay in the data)
    data['aliases'] = [
        {'name': '李空', 'note': '男主（示例占位，可按需改名）'},
    ]
    if key is not None:
        _ASSETS_CACHE['key'] = key
        _ASSETS_CACHE['data'] = json.loads(json.dumps(data, ensure_ascii=False))
    return data


def _asset_name_sets():
    try:
        a = assets_for_editor()
        return {k: set(a.get(k) or []) for k in ('bgs', 'chars', 'bgms', 'voices')}
    except Exception:
        return None


TACHIE_DIR = ysc_config.get_tachie_dir()
BG_IMG_DIRS = ysc_config.get_bg_dirs()


_CHAR_ALIAS = {
    '乃爱': '乃愛',
    '风实花': '風実花',
    '辉耶': 'かぐ耶',
}


def _resolve_char_alias(nm):
    s = str(nm or '').strip()
    return _CHAR_ALIAS.get(s, s)


def stage_image_path(kind, name, expr='', dress=''):
    """Resolve a real background / tachie image for the studio stage preview."""
    nm = os.path.basename(str(name or '').strip())
    if not nm:
        return None
    if kind == 'bg':
        for d in BG_IMG_DIRS:
            for ext in ('.png', '.jpg', '.webp'):
                fn = nm if nm.lower().endswith(ext) else nm + ext
                p = os.path.join(d, os.path.basename(fn))
                if os.path.isfile(p):
                    return p
        return None
    if kind == 'char':
        nm_canon = _resolve_char_alias(nm)
        try:
            with open(os.path.join(TACHIE_DIR, 'manifest.json'), encoding='utf-8') as fh:
                entries = json.load(fh)
            if isinstance(entries, dict):
                entries = entries.get('entries') or entries.get('items') or []
        except Exception:
            return None
        cand = [e for e in entries if isinstance(e, dict) and e.get('char') in (nm, nm_canon)]
        if not cand:
            return None
        if dress:
            picked = [e for e in cand if e.get('dress') == dress]
            if picked:
                cand = picked
        want = str(expr or '01').strip()
        picked = [e for e in cand if str(e.get('face')) == want]
        if not picked:
            picked = [e for e in cand if str(e.get('face')) == '01'] or cand
        p = os.path.join(TACHIE_DIR, os.path.basename(str(picked[0].get('file') or '')))
        return p if os.path.isfile(p) else None
    return None


def tachie_index():
    """char -> dress -> [face codes] index built from the krkr tachie manifest."""
    mp = os.path.join(TACHIE_DIR, 'manifest.json')
    try:
        st = os.stat(mp)
    except OSError:
        return None
    key = (mp, st.st_mtime_ns, st.st_size)
    if _TACHIE_INDEX.get('key') == key and _TACHIE_INDEX.get('data'):
        return json.loads(json.dumps(_TACHIE_INDEX['data'], ensure_ascii=False))
    try:
        with open(mp, encoding='utf-8') as fh:
            entries = json.load(fh)
        if isinstance(entries, dict):
            entries = entries.get('entries') or entries.get('items') or []
    except Exception:
        return None
    order = []
    chars = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        c = str(e.get('char') or '').strip()
        d = str(e.get('dress') or '').strip() or '默认'
        f = str(e.get('face') or '').strip()
        if not c or not f:
            continue
        if c not in chars:
            chars[c] = {'dresses': {}, 'order': []}
            order.append(c)
        if d not in chars[c]['dresses']:
            chars[c]['dresses'][d] = []
            chars[c]['order'].append(d)
        if f not in chars[c]['dresses'][d]:
            chars[c]['dresses'][d].append(f)
    for c in chars:
        for d in chars[c]['dresses']:
            chars[c]['dresses'][d].sort(key=lambda x: ((0, int(re.match(r'\d+', x).group()), x.lstrip('0123456789').lower()) if re.match(r'^\d+', x) else (1, 0, x.lower())))
    data = {'order': order, 'chars': chars}
    _TACHIE_INDEX['key'] = key
    _TACHIE_INDEX['data'] = json.loads(json.dumps(data, ensure_ascii=False))
    return data


_TACHIE_INDEX = {'key': None, 'data': None}
THUMB_DIR = os.path.join(STUDIO_DIR, '_thumbs')
AUDIO_DIR = os.path.join(STUDIO_DIR, '_audio')
ASSETS_ROOT = ysc_config.get_assets_dir()
_FFMPEG = {'done': False, 'exe': None}


def _find_ffmpeg():
    if _FFMPEG['done']:
        return _FFMPEG['exe']
    exe = shutil.which('ffmpeg')
    if not exe and KRKR_ROOT:
        cand = os.path.join(KRKR_ROOT, 'cache', 'ffmpeg_path.txt')
        if os.path.isfile(cand):
            try:
                with open(cand, encoding='utf-8') as fh:
                    p = fh.read().strip()
                if p and os.path.isfile(p):
                    exe = p
            except OSError:
                pass
    if not exe:
        base = os.path.expandvars(r'%LOCALAPPDATA%\Microsoft\WinGet\Packages')
        if os.path.isdir(base):
            for root, dirs, files in os.walk(base):
                if 'ffmpeg.exe' in files:
                    exe = os.path.join(root, 'ffmpeg.exe')
                    break
    _FFMPEG['done'] = True
    _FFMPEG['exe'] = exe
    return exe


def thumb_path(kind, name, expr='', dress='', w=240):
    """Small cached thumbnail for asset pickers (jpeg for backgrounds, png for tachie)."""
    if kind == 'face':
        return face_crop_path(name, expr, dress, w)
    src = stage_image_path(kind, name, expr, dress)
    if not src:
        return None
    try:
        w = int(w)
    except (TypeError, ValueError):
        w = 240
    w = max(48, min(w, 640))
    ext = '.png' if kind == 'char' else '.jpg'
    key = hashlib.sha1(('%s|%d|%d|%d|%s' % (src, os.path.getmtime(src), os.path.getsize(src), w, kind)).encode('utf-8')).hexdigest()[:16] + ext
    dst = os.path.join(THUMB_DIR, key)
    if os.path.isfile(dst):
        return dst
    try:
        os.makedirs(THUMB_DIR, exist_ok=True)
        from PIL import Image
        with Image.open(src) as im:
            ratio = float(w) / float(im.width or 1)
            nh = max(1, int(round(im.height * ratio)))
            im2 = im.resize((w, nh), Image.LANCZOS)
        if kind == 'char':
            im2 = im2.convert('RGBA')
            im2.save(dst, 'PNG', optimize=True)
        else:
            im2.convert('RGB').save(dst, 'JPEG', quality=82)
        return dst
    except Exception:
        return None


def face_crop_path(name, expr='', dress='', w=96):
    """Frameless, original-color, aspect-ratio-locked head/bust thumbnail of a tachie expression."""
    src = stage_image_path('char', name, expr, dress)
    if not src:
        return None
    try:
        w = int(w)
    except (TypeError, ValueError):
        w = 96
    w = max(40, min(w, 280))
    try:
        key = hashlib.sha1(('%s|%d|%d|%d|face_v2' % (src, os.path.getmtime(src), os.path.getsize(src), w)).encode('utf-8')).hexdigest()[:16] + '.png'
        dst = os.path.join(THUMB_DIR, key)
        if os.path.isfile(dst):
            return dst
        os.makedirs(THUMB_DIR, exist_ok=True)
        from PIL import Image
        with Image.open(src) as im0:
            im = im0.convert('RGBA')
        wd, ht = im.size
        alpha = im.split()[3]
        bbox = alpha.point(lambda a: 255 if a > 20 else 0).getbbox() or (0, 0, wd, ht)
        x0, y0, x1, y1 = bbox
        bh = max(1, y1 - y0)
        band_h = max(8, int(bh * 0.22))
        bb = alpha.crop((x0, y0, x1, min(y1, y0 + band_h))).point(lambda a: 255 if a > 20 else 0).getbbox()
        cx = (x0 + (bb[0] + bb[2]) / 2.0) if bb else ((x0 + x1) / 2.0)
        crop_h = max(40, int(round(bh * 0.36)))
        crop_w = crop_h
        cy0 = max(0, y0 - int(round(bh * 0.012)))
        cy1 = min(ht, cy0 + crop_h)
        cx0 = max(0, int(round(cx - crop_w / 2.0)))
        cx1 = min(wd, cx0 + crop_w)
        if cx1 - cx0 < crop_w and cx1 == wd:
            cx0 = max(0, cx1 - crop_w)
        cropped = im.crop((cx0, cy0, cx1, cy1))
        cw, ch = max(1, cropped.width), max(1, cropped.height)
        scale = min(w / float(cw), w / float(ch))
        nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
        resized = cropped.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new('RGBA', (w, w), (0, 0, 0, 0))
        canvas.alpha_composite(resized, ((w - nw) // 2, w - nh))
        canvas.save(dst, 'PNG')
        return dst
    except Exception:
        return None


def audio_file_path(kind, name):
    """Resolve a previewable audio file (converted to ogg vorbis on demand)."""
    nm = os.path.basename(str(name or '').strip())
    if not nm:
        return None
    kind = (kind or '').strip().lower()
    cands = []
    if kind == 'bgm':
        base, ext = os.path.splitext(nm)
        d = os.path.join(ASSETS_ROOT, 'data', 'bgm')
        if ext:
            cands += [os.path.join(d, nm), os.path.join(d, base + '.opus'), os.path.join(d, base + '.ogg')]
        else:
            cands += [os.path.join(d, nm + e) for e in ('.opus', '.ogg', '.mp3', '.wav')]
    elif kind == 'voice':
        clean = nm.split('|', 1)[0].strip()
        base, ext = os.path.splitext(clean)
        for d in (os.path.join(ASSETS_ROOT, 'voice'), os.path.join(ASSETS_ROOT, 'data', 'sound')):
            cands += [os.path.join(d, clean), os.path.join(d, clean + '.ogg'), os.path.join(d, base + '.ogg'), os.path.join(d, base + '.opus')]
    elif kind == 'se':
        base, ext = os.path.splitext(nm)
        d = os.path.join(ASSETS_ROOT, 'data', 'sound')
        if ext:
            cands += [os.path.join(d, nm), os.path.join(d, base + '.ogg')]
        else:
            cands += [os.path.join(d, nm + e) for e in ('.ogg', '.opus', '.wav', '.mp3')]
    else:
        return None
    src = None
    for p in cands:
        if os.path.isfile(p):
            src = p
            break
    if not src:
        return None
    if src.lower().endswith('.ogg'):
        return src
    try:
        os.makedirs(AUDIO_DIR, exist_ok=True)
        key = hashlib.sha1(src.encode('utf-8')).hexdigest()[:16] + '.ogg'
    except Exception:
        return None
    dst = os.path.join(AUDIO_DIR, key)
    if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    ff = _find_ffmpeg()
    if not ff:
        return None
    cmd = [ff, '-y', '-loglevel', 'error', '-i', src, '-vn', '-c:a', 'libvorbis', '-q:a', '5', dst]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
    except Exception:
        return None
    return dst if r.returncode == 0 and os.path.isfile(dst) else None


def bootstrap():
    targets = []
    unenc = os.path.join(GAME_DIR, 'unencrypted') if GAME_DIR else ''
    if unenc and os.path.isdir(unenc):
        targets = sorted(n for n in os.listdir(unenc) if n.startswith('x_') and n.lower().endswith('.scn'))
    assets = assets_for_editor()
    return {
        'assets': assets,
        'tachie': assets.get('tachie') or {}, 
        'targets': targets or [DEFAULT_TARGET],
        'defaultTarget': DEFAULT_TARGET,
        'demo': demo_project(),
        'saved': list_projects(),
        'deployed': deployed_state(),
        'baseScn': DEFAULT_BASE,
        'attach': DEFAULT_ATTACH,
        'returnLabel': DEFAULT_RETURN,
    }


HTML = _read_html()
