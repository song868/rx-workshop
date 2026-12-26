# -*- coding: utf-8 -*-
"""Compile a small screenplay file ('play') into a brand-new .scn scene.

Format (UTF-8, one directive or line of dialogue per row):

  # ysc-play 1
  scene *ysc_demo
  title 演示场景
  next *chapter1-1

  【李空】「这是新写的一场。」
  一句旁白。
  @wait 300
  @bg 空_昼 500
  @bgm bgm24
  @voice v001|0
  @show 由月 face=01
  @hide 由月
  @cmd ["wait", 120]
  【李空】「等一下。」
  @choice
  - 选项一 -> *ysc_a
  - 选项二 -> *ysc_b

A file may hold several `scene` blocks; they are compiled in file order, so
later scenes can be referenced from earlier ones (and vice versa).  `--attach`
rewires its source scene to the first block only, and `--replace` requires a
single block.

The compiler clones a template scene from the same file (display record, text
entry shape, style fields), then replaces lines/texts wholesale.  Stage
directives (@bg/@bgm/@voice/@show/@hide/@cmd) clone an existing envupdate /
playvoice / character command from the same file, so the emitted shapes stay
engine-native.  @show takes a stand file name and optional key=value face/dress
options; @hide removes the character again. It never
touches other scenes; route the new scene in afterwards with `retarget` or pass
`--attach FROM` to rewrite that scene's nexts in the same run.
"""
import copy
import json
import os
import re

import ysc_io
import ysc_lang
import ysc_sel

def _typed_json(v):
    """JSON-able value with float32/float64 marked as {'$f32': x} / {'$f64': x}."""
    if isinstance(v, ysc_io.F32):
        return {'$f32': float(v)}
    if isinstance(v, ysc_io.F64):
        return {'$f64': float(v)}
    if isinstance(v, dict):
        return {k: _typed_json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_typed_json(x) for x in v]
    return v


def _revive_json(v):
    """Inverse of _typed_json: {'$f32': x} -> F32(x)."""
    if isinstance(v, dict):
        if len(v) == 1:
            if '$f32' in v and isinstance(v['$f32'], (int, float)):
                return ysc_io.F32(float(v['$f32']))
            if '$f64' in v and isinstance(v['$f64'], (int, float)):
                return ysc_io.F64(float(v['$f64']))
        return {k: _revive_json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_revive_json(x) for x in v]
    return v

HEAD_RE = {
    'scene': 'label',
    'title': 'title',
    'next': 'next',
    'lang': 'lang',
}
DIALOG_RE = re.compile(r'^\u3010([^\u3011]*)\u3011(.*)$')
WAIT_RE = re.compile(r'^@wait\s+(\d+)\s*$')
BG_RE = re.compile(r'^@bg\s+(\S+)(?:\s+(\d+))?\s*$')
BGM_RE = re.compile(r'^@bgm\s+(\S+)(?:\s+(\d+))?\s*$')
VOICE_RE = re.compile(r'^@voice\s+(\S+)\s*$')
SHOW_RE = re.compile(r'^@show\s+(\S+)(.*)$')
HIDE_RE = re.compile(r'^@hide\s+(\S+)(.*)$')
MOVE_RE = re.compile(r'^@move\s+(\S+)(.*)$')
FACE_RE = re.compile(r'^@face\s+(\S+)(.*)$')
SE_RE = re.compile(r'^@se\s+(\S+)(?:\s+(\d+))?\s*$')
MSGWIN_RE = re.compile(r'^@msgwin\s+(off|on)\s*$')
CHAPTER_RE = re.compile(r'^@chapter\s+(.+?)\s*$')
CHART_RE = re.compile(r'^@chart\s+(enter|leave)(?:\s+(\S+))?\s*$')
NOEFFECT_RE = re.compile(r'^@noeffect\s+(on|off)\s*$')
CMD_RE = re.compile(r'^@cmd\s+(\[.*\])\s*$')
VAR_RE = re.compile(r'^@var\s+(\S+)\s+(set|add|sub)\s+(.+?)\s*$')
JUMPIF_RE = re.compile(r'^@jumpif\s+(\S+)\s*(>=|<=|==|!=|>|<)\s*(\S+)(?:\s*->\s*(\*\S+))?(?:\s+else\s+(\*\S+))?\s*$')
OPT_RE = re.compile(r'^-\s+(.+?)\s*->\s*(\*\S+)\s*(\{.*\})?\s*$')


def _kv_args(rest):
    """Split 'pos=左 ms=300' into {'pos': '左', 'ms': '300'}."""
    out = {}
    for tok in (rest or '').split():
        if '=' in tok:
            k, v = tok.split('=', 1)
            out[k] = v
    return out


def parse(text, warn=print, first_lineno=1):
    """Return {'label','title','next','lang','items'} where items are
    ('text', speaker, text) / ('wait', ms) / ('choice', opts)."""
    data = {'label': None, 'title': None, 'next': None, 'nexts': [], 'lang': None,
            'items': [], 'errors': []}
    seen_choice = False
    for no, raw in enumerate(text.splitlines(), first_lineno):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        m = OPT_RE.match(line)
        if m:
            if not seen_choice:
                data['errors'].append('line %d: option outside an @choice block' % no)
                continue
            mods = {}
            if m.group(3):
                try:
                    mods = json.loads(m.group(3))
                except ValueError as e:
                    data['errors'].append('line %d: option modifiers are not valid JSON (%s)' % (no, e))
                    continue
                if not isinstance(mods, dict):
                    data['errors'].append('line %d: option modifiers must be a JSON object' % no)
                    continue
                bad = [k for k in mods if k not in ('eval', 'icon', 'vars')]
                if bad:
                    data['errors'].append('line %d: unknown option modifier(s): %s' % (no, ', '.join(bad)))
                    continue
            opt_vars = []
            raw_vars = mods.get('vars')
            if raw_vars is not None:
                if not isinstance(raw_vars, list):
                    data['errors'].append('line %d: option modifier "vars" must be a list of [name, op, value]' % no)
                    continue
                bad_var = None
                for ent in raw_vars:
                    if isinstance(ent, dict):
                        vname, vop, vval = ent.get('name'), ent.get('op', 'add'), ent.get('value', '')
                    elif isinstance(ent, (list, tuple)) and len(ent) >= 2:
                        vname, vop = ent[0], ent[1]
                        vval = ent[2] if len(ent) > 2 else ''
                    else:
                        bad_var = 'each option var must be [name, op, value]'
                        break
                    vname = str(vname or '').strip()
                    vop = str(vop or '').strip().lower()
                    if not vname:
                        bad_var = 'empty variable name'
                        break
                    if vop not in ('set', 'add', 'sub'):
                        bad_var = 'op must be set/add/sub (got %r)' % vop
                        break
                    if isinstance(vval, bool):
                        vval = 'true' if vval else 'false'
                    elif vval is None:
                        vval = ''
                    else:
                        vval = str(vval)
                    opt_vars.append({'name': vname, 'op': vop, 'value': vval})
                if bad_var:
                    data['errors'].append('line %d: bad option modifier "vars": %s' % (no, bad_var))
                    continue
            data['items'][-1][1].append({
                'text': _unescape_text(m.group(1)),
                'target': m.group(2),
                'eval': mods.get('eval'),
                'icon': mods.get('icon'),
                'vars': opt_vars,
            })
            continue
        if line.startswith('@choice'):
            if seen_choice:
                data['errors'].append('line %d: only one @choice per scene' % no)
            data['items'].append(('choice', []))
            seen_choice = True
            continue
        m = WAIT_RE.match(line)
        if m:
            data['items'].append(('wait', int(m.group(1))))
            continue
        m = BG_RE.match(line)
        if m:
            data['items'].append(('bg', m.group(1), int(m.group(2) or 500)))
            continue
        m = BGM_RE.match(line)
        if m:
            data['items'].append(('bgm', m.group(1), int(m.group(2) or 0)))
            continue
        m = VOICE_RE.match(line)
        if m:
            data['items'].append(('voice', m.group(1)))
            continue
        m = MOVE_RE.match(line)
        if m:
            args = _kv_args(m.group(2))
            data['items'].append(('move', m.group(1), args))
            continue
        m = FACE_RE.match(line)
        if m:
            args = _kv_args(m.group(2))
            data['items'].append(('face', m.group(1), args))
            continue
        m = SE_RE.match(line)
        if m:
            data['items'].append(('se', m.group(1), int(m.group(2) or 0)))
            continue
        m = MSGWIN_RE.match(line)
        if m:
            data['items'].append(('msgwin', m.group(1)))
            continue
        m = CHAPTER_RE.match(line)
        if m:
            data['items'].append(('chapter', m.group(1)))
            continue
        m = CHART_RE.match(line)
        if m:
            data['items'].append(('chart', m.group(1), m.group(2)))
            continue
        m = NOEFFECT_RE.match(line)
        if m:
            data['items'].append(('noeffect', m.group(1)))
            continue
        m = SHOW_RE.match(line)
        if m:
            name, rest = m.group(1), m.group(2).split()
            file, opts = None, {}
            for tok in rest:
                if '=' in tok:
                    k, v = tok.split('=', 1)
                    opts[k] = v
                elif file is None:
                    file = tok
            data['items'].append(('show', name, file, opts))
            continue
        m = HIDE_RE.match(line)
        if m:
            h_opts = {}
            for tok in m.group(2).split():
                if '=' in tok:
                    k, v = tok.split('=', 1)
                    h_opts[k] = v
            data['items'].append(('hide', m.group(1), h_opts))
            continue
        m = VAR_RE.match(line)
        if m:
            data['items'].append(('var', m.group(1), m.group(2), m.group(3)))
            continue
        m = JUMPIF_RE.match(line)
        if m:
            data['items'].append(('jumpif', m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)))
            continue
        if line.startswith('@var'):
            data['errors'].append('line %d: bad @var syntax (want: @var NAME set|add|sub VALUE)' % no)
            continue
        if line.startswith('@jumpif'):
            data['errors'].append('line %d: bad @jumpif syntax (want: @jumpif VAR OP VALUE -> *TARGET [else *TARGET2])' % no)
            continue
        m = CMD_RE.match(line)
        if m:
            try:
                payload = json.loads(m.group(1))
            except ValueError as e:
                data['errors'].append('line %d: @cmd is not valid JSON (%s)' % (no, e))
                continue
            if not isinstance(payload, list) or not payload or not isinstance(payload[0], str):
                data['errors'].append('line %d: @cmd needs a JSON array starting with an opcode' % no)
                continue
            data['items'].append(('cmd', _revive_json(payload)))
            continue
        head, sep, rest = line.partition(' ')
        if head == 'next' and not seen_choice:
            rest = rest.strip()
            mods = {}
            mm = re.match(r'^(\S+)\s*(\{.*\})?\s*$', rest)
            if not mm:
                data['errors'].append('line %d: next needs a target' % no)
                continue
            target = mm.group(1)
            if mm.group(2):
                try:
                    mods = json.loads(mm.group(2))
                except ValueError as e:
                    data['errors'].append('line %d: next modifiers are not valid JSON (%s)' % (no, e))
                    continue
                if not isinstance(mods, dict):
                    data['errors'].append('line %d: next modifiers must be a JSON object' % no)
                    continue
            data['nexts'].append({'target': target, **mods})
            data['next'] = data['next'] or target
            continue
        if head in HEAD_RE and not seen_choice:
            key = HEAD_RE[head]
            if data[key] is not None:
                data['errors'].append('line %d: duplicate %s' % (no, head))
            data[key] = rest.strip()
            continue
        m = DIALOG_RE.match(line)
        if m:
            data['items'].append(('text', m.group(1).strip(), _unescape_text(m.group(2).strip())))
        else:
            data['items'].append(('text', '', _unescape_text(line.strip())))
    if not data['label']:
        data['errors'].append('missing the `scene *label` header')
    elif not data['label'].startswith('*'):
        data['errors'].append('scene label must start with *')
    texts = [i for i in data['items'] if i[0] == 'text']
    choices = [i for i in data['items'] if i[0] == 'choice']
    has_var = any(i[0] in ('var', 'jumpif') for i in data['items'])
    if not texts and not choices and not data['next'] and not has_var:
        data['errors'].append('no dialogue lines and no `next` target')
    if seen_choice and not (data['items'] and data['items'][-1][0] == 'choice'):
        warn('warn   : @choice is not the last block; lines after a choice never play')
    for item in data['items']:
        if item[0] == 'choice' and not item[1]:
            data['errors'].append('@choice has no options')
    return data


def _text_entry(tpl, speaker, text, langs):
    """Clone the template's text entry, set every language to text."""
    entry = copy.deepcopy(tpl)
    if speaker:
        entry[0] = speaker
    have = len(ysc_lang.variants(entry) or [])
    if have < len(langs):
        entry = ysc_lang.grow(entry, len(langs))
    for li in range(len(langs)):
        entry = ysc_lang.set_text(entry, li, text)
    return entry


def _option_langs(codes, text):
    """Per-language option labels, mirroring the retail shape."""
    row = {'searchtext': text, 'speechtext': text, 'text': text,
           'textlength': len(text)}
    return [None] + [dict(row) for _ in codes[1:]]

def _env_shapes(root):
    """Find one sample envupdate line for background, BGM and one playvoice line."""
    bg = bgm = voice = None
    for sc in root.get('scenes') or []:
        for ln in sc.get('lines') or []:
            if isinstance(ln, list) and ln and ln[0] == 'playvoice' and voice is None:
                voice = copy.deepcopy(ln)
            if not (isinstance(ln, list) and ln and ln[0] == 'envupdate'):
                continue
            upd = ln[2] if len(ln) > 2 and isinstance(ln[2], list) else []
            for ent in upd:
                if (bg is None and isinstance(ent, dict) and ent.get('class') == 'stage'
                        and isinstance(ent.get('redraw'), dict)
                        and isinstance(ent['redraw'].get('imageFile'), dict)):
                    bg = copy.deepcopy(ln)
                if (bgm is None and isinstance(ent, dict) and ent.get('name') == 'bgm'
                        and isinstance(ent.get('replay'), dict)):
                    bgm = copy.deepcopy(ln)
            if bg is not None and bgm is not None and voice is not None:
                return bg, bgm, voice
    return bg, bgm, voice


def _patch_bg(line, file, ms):
    for ent in line[2]:
        if isinstance(ent, dict) and ent.get('class') == 'stage' and isinstance(ent.get('redraw'), dict):
            ent['redraw']['imageFile']['file'] = file
            if isinstance(ent.get('trans'), dict) and ms:
                ent['trans']['time'] = int(ms)
            return line
    raise SystemExit('internal: background template has no stage object')


def _patch_bgm(line, file):
    for ent in line[2]:
        if isinstance(ent, dict) and ent.get('name') == 'bgm' and isinstance(ent.get('replay'), dict):
            ent['replay']['filename'] = file
            ent['replay']['state'] = 1
            return line
    raise SystemExit('internal: bgm template has no bgm object')


def _voice_line(tpl, spec, speaker=''):
    tail = ['loop', 0]
    if speaker:
        tail += ['name', speaker]
    tail += ['type', 1, 'voice', spec]
    return [tpl[0]] + tail

def _char_shapes(root):
    """One character 'show' object and one 'hide' object to clone."""
    show = hide = None
    for sc in root.get('scenes') or []:
        for ln in sc.get('lines') or []:
            if not (isinstance(ln, list) and ln and ln[0] == 'envupdate'):
                continue
            for ent in (ln[2] if len(ln) > 2 and isinstance(ln[2], list) else []):
                if not (isinstance(ent, dict) and ent.get('class') == 'character'):
                    continue
                if ent.get('showmode') == 1 and isinstance(ent.get('redraw'), dict) and show is None:
                    show = copy.deepcopy(ent)
                if ent.get('showmode') == 2 and hide is None:
                    hide = copy.deepcopy(ent)
            if show is not None and hide is not None:
                return show, hide
    return show, hide


def _asset_sets(root):
    """Collect stage/character image names and BGM names used anywhere in this file."""
    bgs, bgms, chars = set(), set(), set()
    for scene in root.get('scenes') or []:
        for item in scene.get('lines') or []:
            if not (isinstance(item, list) and item and item[0] == 'envupdate'):
                continue
            upd = item[2] if len(item) > 2 else None
            for ent in upd if isinstance(upd, list) else []:
                if not isinstance(ent, dict):
                    continue
                red = ent.get('redraw')
                if isinstance(red, dict):
                    img = red.get('imageFile')
                    if isinstance(img, dict) and img.get('file'):
                        if ent.get('class') == 'stage':
                            bgs.add(img['file'])
                        elif ent.get('class') == 'character':
                            chars.add(img['file'])
                rep = ent.get('replay')
                if ent.get('name') == 'bgm' and isinstance(rep, dict) and rep.get('filename'):
                    bgms.add(rep['filename'])
    return bgs, bgms, chars

_POS_ALIASES = {'left': '左', 'center': '中', 'centre': '中', 'right': '右',
                '左': '左', '中': '中', '右': '右', 'mid': '中'}
_POS_XPOS = {'左': -600, '中': 0, '右': 600}


def _norm_pos(pos):
    if not pos:
        return None
    return _POS_ALIASES.get(str(pos).strip().lower(), str(pos).strip())


def _set_ent_pos(ent, pos):
    """Rewrite posName plus the xpos action token for a character entity."""
    pos = _norm_pos(pos)
    if not pos:
        return
    red = ent.get('redraw')
    if isinstance(red, dict):
        red['posName'] = pos
    if pos in _POS_XPOS:
        acts = ent.get('action')
        if not isinstance(acts, list):
            acts = []
            ent['action'] = acts
        acts[:] = [a for a in acts if not (isinstance(a, list) and a and a[0] == 'xpos')]
        acts.append(['xpos', _POS_XPOS[pos]])


def _show_line(sample, name, file, opts, pos=None):
    if sample is None:
        raise SystemExit('@show needs a character appearance somewhere in this file to copy the shape from')
    ent = copy.deepcopy(sample)
    ent['name'] = name
    red = ent.setdefault('redraw', {})
    red['disp'] = 2
    red['posName'] = '出'
    img = red.setdefault('imageFile', {})
    img['file'] = file or (name + '.stand')
    options = dict(img.get('options') or {})
    options.update(opts or {})
    img['options'] = options
    ent['showmode'] = 1
    ent['class'] = 'character'
    ent.setdefault('link', '')
    ent.setdefault('type', None)
    _set_ent_pos(ent, pos)
    update = [['new', name, 'character'], ent]
    rev = [['new', name, 'msgwin'], {'class': 'msgwin', 'name': name, 'showmode': 2}]
    return ['envupdate', 'update', update, 'revupdate', rev]


def _hide_line(raw, name):
    if raw is None:
        raise SystemExit('@hide needs a character hide somewhere in this file to copy the shape from')
    ent = copy.deepcopy(raw)
    ent['name'] = name
    ent['showmode'] = 2
    ent['class'] = 'character'
    for key in ('redraw', 'link', 'type'):
        ent.pop(key, None)
    return ['envupdate', 'update', [ent], 'revupdate', []]

def _ent_of(line, want=None):
    upd = line[2] if len(line) > 2 and isinstance(line[2], list) else []
    dicts = [e for e in upd if isinstance(e, dict)]
    if want == 'face':
        for ent in dicts:
            img = (ent.get('redraw') or {}).get('imageFile')
            if ent.get('class') == 'msgwin' and isinstance(img, dict):
                return ent
    if want == 'character':
        for ent in dicts:
            if ent.get('class') == 'character':
                return ent
    if want == 'stage':
        for ent in dicts:
            if ent.get('class') == 'stage':
                return ent
    if want in ('se', 'se_stop', 'lse2'):
        for ent in dicts:
            if ent.get('name') in ('se', 'lse2'):
                return ent
    return dicts[0] if dicts else None


def _find_line(root, catalog, cat):
    """One raw command line of a category: local file first, then catalog."""
    import ysc_stagecat
    for sc in root.get('scenes') or []:
        for ln in sc.get('lines') or []:
            if not (isinstance(ln, list) and ln and isinstance(ln[0], str)):
                continue
            ent = ysc_stagecat._single_env(ln)
            if ent is not None:
                found = ysc_stagecat._env_cat(ent)
            else:
                found = ysc_stagecat._OP_CATS.get(ln[0])
            if found == cat:
                return copy.deepcopy(ln)
    if catalog:
        line = ysc_stagecat.sample(catalog, cat)
        if line is not None:
            return line
    return None


def _need_line(root, catalog, cat, what):
    line = _find_line(root, catalog, cat)
    if line is None:
        raise SystemExit('%s needs a %r command somewhere in this file or a --catalog sample' % (what, cat))
    return line


def _char_opts_of(line):
    """redraw.imageFile.options of the character entity inside an envupdate line."""
    if not (isinstance(line, list) and len(line) > 2 and isinstance(line[2], list)):
        return {}
    for ent in line[2]:
        if isinstance(ent, dict) and ent.get('class') == 'character':
            img = (ent.get('redraw') or {}).get('imageFile')
            if isinstance(img, dict):
                return dict(img.get('options') or {})
    return {}


def _char_line_for(root, name):
    """First envupdate in this file that shows %s (keeps its outfit/pose defaults)."""
    for sc in root.get('scenes') or []:
        for ln in sc.get('lines') or []:
            if not (isinstance(ln, list) and ln and ln[0] == 'envupdate'):
                continue
            upd = ln[2] if len(ln) > 2 and isinstance(ln[2], list) else []
            for ent in upd:
                if (isinstance(ent, dict) and ent.get('class') == 'character'
                        and ent.get('showmode') == 1 and ent.get('name') == name
                        and isinstance(ent.get('redraw'), dict)
                        and isinstance(ent['redraw'].get('imageFile'), dict)):
                    return ln
    return None


def _face_line(root, catalog, name, args, base_opts=None, pos=None):
    line = _need_line(root, catalog, 'char_show', '@face')
    ent = _ent_of(line, 'character')
    if ent is None:
        raise SystemExit('@face: the sample has no character entity')
    ent['name'] = name
    ent['class'] = 'character'
    ent['showmode'] = 1
    red = ent.setdefault('redraw', {})
    img = red.setdefault('imageFile', {})
    img['file'] = args.get('file') or (name + '.stand')
    opts = dict(base_opts if base_opts is not None else (img.get('options') or {}))
    for k in ('face', 'dress', 'pose'):
        if args.get(k):
            opts[k] = args[k]
    img['options'] = opts
    if args.get('ms') and isinstance(ent.get('trans'), dict):
        ent['trans']['time'] = int(args['ms'])
    _set_ent_pos(ent, pos or args.get('pos'))
    return ['envupdate', 'update', [['new', name, 'character'], ent], 'revupdate', []]


def _move_line(root, catalog, name, args, base_opts=None):
    """Reposition a character by cloning an appearance line.

    retail data expresses positions as redraw.posName plus xpos/ypos action
    tokens; there is no separate 'move' command, so this rewrites those fields
    on a clone of the show shape (trans controls the fade time).
    """
    line = _need_line(root, catalog, 'char_show', '@move')
    ent = _ent_of(line, 'character')
    if ent is None:
        raise SystemExit('@move: the sample has no character entity')
    ent['name'] = name
    ent['showmode'] = 1
    red = ent.setdefault('redraw', {})
    img = red.setdefault('imageFile', {})
    img['file'] = args.get('file') or (name + '.stand')
    opts = dict(base_opts if base_opts is not None else (img.get('options') or {}))
    for k in ('face', 'dress', 'pose'):
        if args.get(k):
            opts[k] = args[k]
    img['options'] = opts
    if args.get('pos'):
        _set_ent_pos(ent, args['pos'])
    acts = ent.get('action')
    if not isinstance(acts, list):
        acts = []
        ent['action'] = acts
    for key in ('xpos', 'ypos'):
        if args.get(key):
            acts.append([key, int(args[key])])
    if args.get('ms') and isinstance(ent.get('trans'), dict):
        ent['trans']['time'] = int(args['ms'])
    ent['name'] = name
    ent['class'] = 'character'
    ent['showmode'] = 1
    return ['envupdate', 'update', [['new', name, 'character'], ent], 'revupdate', []]


def _se_line(root, catalog, spec, ms):
    if spec == 'stop':
        line = _need_line(root, catalog, 'se_stop', '@se stop')
        ent = _ent_of(line, 'se')
        ent['stop'] = ms or 200
        return ['envupdate', 'update', [ent], 'revupdate', []]
    line = _need_line(root, catalog, 'se', '@se')
    ent = _ent_of(line, 'se')
    ent.setdefault('replay', {})['filename'] = spec
    if ms:
        ent['replay']['time'] = int(ms)
    return ['envupdate', 'update', [ent], 'revupdate', []]


def _bgm_stop_line(ms):
    return ['envupdate', 'update', [{'name': 'bgm', 'stop': ms or 1000}], 'revupdate', []]


def _voice_stop_line(root, catalog, speaker):
    line = _need_line(root, catalog, 'voice_stop', '@voice stop')
    for i, tok in enumerate(line):
        if tok == 'name' and i + 1 < len(line):
            if speaker:
                line[i + 1] = speaker
            else:
                del line[i:i + 2]
            break
    return line


def _op_line(root, catalog, cat, what, patch):
    line = _need_line(root, catalog, cat, what)
    patch(line)
    return line

def parse_many(text):
    """Parse a play file that may contain several `scene` blocks.

    Returns a list of scene dicts (one per block, in file order).  A file with
    no `scene` header is still parsed as one block so the single-scene error
    messages are unchanged.
    """
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if l.strip().startswith('scene ')]
    if not starts:
        return [parse(text)]
    blocks = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(lines)
        blocks.append(parse('\n'.join(lines[s:e]), first_lineno=s + 1))
    return blocks


def build(root, data, template_label, title=None, attach=None, storage=None,
          replace=None, known_extra=None, warn=None, catalog=None):
    """Create the scene dicts (not appended yet).

    The retail engine pops a choice as soon as its *choice scene* starts, so
    dialogue and choices live in two scenes: <label> plays the lines and
    jumps to <label>_sel, which only carries the select table.
    """
    label = replace or data['label']
    will_text = any(it[0] == 'text' for it in data['items'])
    will_choice = any(it[0] == 'choice' for it in data['items'])
    choice_only = will_choice and not will_text
    pass_only = not will_text and not will_choice
    need = [label] + ([label + '_sel'] if will_choice and not choice_only else [])
    if replace:
        old = ysc_sel.find_scene(root, replace)
        if old is None:
            raise SystemExit('no scene to replace: %s' % replace)
        for lab in need:
            # the companion <label>_sel is rewritten together with the scene
            if lab != label and any(str(sc.get('label')) == lab for sc in (root.get('scenes') or [])):
                continue
    else:
        for lab in need:
            if any(str(sc.get('label')) == lab for sc in (root.get('scenes') or [])):
                raise SystemExit('scene %s already exists' % lab)
    tpl = ysc_sel.find_scene(root, template_label)
    if tpl is None:
        raise SystemExit('no such template scene: %s' % template_label)
    tpl_texts = tpl.get('texts') or []
    if not tpl_texts and (choice_only or pass_only):
        cands = [s for s in (root.get('scenes') or []) if s.get('texts')]
        if not cands:
            raise SystemExit('no scene with texts to copy an entry shape from')
        tpl = cands[0]
        tpl_texts = tpl.get('texts') or []
    if not tpl_texts:
        raise SystemExit('template %s has no texts to copy an entry shape from' % template_label)
    codes = ysc_lang.codes(root)
    if data.get('lang'):
        li = ysc_lang.index_of(root, data['lang'])
        if codes[li] != data['lang']:
            raise SystemExit('unknown lang %r (available: %s)' % (data['lang'], ', '.join(codes)))
    sc = copy.deepcopy(tpl)
    for key in ('selects', 'selectInfo', 'jumplabels', 'preevals', 'postevals'):
        sc.pop(key, None)
    sc['label'] = label
    sc['title'] = (title or data.get('title') or tpl.get('title'))
    base = ysc_sel.max_line_no(root) + 1
    lines = []
    # Keep the template's opening display record (shows the message window).
    for item in tpl.get('lines') or []:
        if isinstance(item, list) and item and isinstance(item[0], int):
            lines.append(copy.deepcopy(item))
            break
        if isinstance(item, int):
            break
    texts = []
    opts = None
    char_opts = {}
    char_pos = {}
    bg_tpl, bgm_tpl, voice_tpl = _env_shapes(root)
    show_ent, hide_ent = _char_shapes(root)
    known_bgs, known_bgms, known_chars = _asset_sets(root)
    for item in data['items']:
        if item[0] == 'text':
            texts.append(_text_entry(tpl_texts[0], item[1], item[2], codes))
            lines.append(len(texts))
        elif item[0] == 'wait':
            lines.append(['wait', int(item[1])])
        elif item[0] == 'bg':
            if bg_tpl is None:
                raise SystemExit('@bg needs a background change somewhere in this file to copy the command shape from')
            if warn and item[1] not in known_bgs:
                warn('warn   : @bg %r does not appear in this .scn (typo, or defined in another file)' % item[1])
            lines.append(_patch_bg(copy.deepcopy(bg_tpl), item[1], item[2]))
        elif item[0] == 'bgm':
            if item[1] == 'stop':
                lines.append(_bgm_stop_line(item[2]))
                continue
            if bgm_tpl is None:
                raise SystemExit('@bgm needs a BGM change somewhere in this file to copy the command shape from')
            if warn and item[1] not in known_bgms:
                warn('warn   : @bgm %r does not appear in this .scn (typo, or defined in another file)' % item[1])
            ent_line = _patch_bgm(copy.deepcopy(bgm_tpl), item[1])
            ent = _ent_of(ent_line)
            if item[2] and isinstance(ent.get('trans'), dict):
                ent['trans']['time'] = str(item[2])
            lines.append(['envupdate', 'update', [ent], 'revupdate', []] if ent else ent_line)
        elif item[0] == 'se':
            lines.append(_se_line(root, catalog, item[1], item[2]))
        elif item[0] == 'face':
            lines.append(_face_line(root, catalog, item[1], item[2],
                                    base_opts=char_opts.get(item[1]),
                                    pos=char_pos.get(item[1])))
        elif item[0] == 'move':
            lines.append(_move_line(root, catalog, item[1], item[2],
                                    base_opts=char_opts.get(item[1])))
            if item[2].get('pos'):
                char_pos[item[1]] = _norm_pos(item[2]['pos'])
        elif item[0] == 'msgwin':
            if item[1] == 'off':
                lines.append(_need_line(root, catalog, 'msgwin_off', '@msgwin'))
            else:
                # retail msgon samples carry a timeout argument; plain [] is the
                # safe 'show it again' form.
                lines.append(['msgon'])
        elif item[0] == 'chapter':
            lines.append(_op_line(root, catalog, 'chapter', '@chapter',
                                  lambda l, v=item[1]: l.__setitem__(1, v)))
        elif item[0] == 'chart':
            def _patch_chart(l, mode=item[1], target=item[2]):
                l[1] = mode
                if len(l) > 2:
                    l[2] = target or 'true'
            lines.append(_op_line(root, catalog, 'chart', '@chart', _patch_chart))
        elif item[0] == 'noeffect':
            lines.append(_op_line(root, catalog, 'noeffect', '@noeffect',
                                  lambda l, v=item[1]: l.__setitem__(2, v == 'on')))
        elif item[0] == 'show':
            want = item[2] or (item[1] + '.stand')
            if warn and known_chars and want not in known_chars:
                warn('warn   : @show %r image %r does not appear in this .scn (typo?)' % (item[1], want))
            s_opts = dict(item[3] or {})
            s_pos = s_opts.pop('pos', None)
            s_ms = s_opts.pop('ms', None)
            lines.append(_show_line(show_ent, item[1], item[2], s_opts, pos=s_pos))
            if s_ms and isinstance(lines[-1][2][0][1].get('trans'), dict):
                lines[-1][2][0][1]['trans']['time'] = int(s_ms)
            char_opts[item[1]] = _char_opts_of(lines[-1])
            char_pos[item[1]] = _norm_pos(s_pos) if s_pos else None
        elif item[0] == 'hide':
            lines.append(_hide_line(hide_ent, item[1]))
        elif item[0] == 'voice':
            if item[1] == 'stop':
                lines.append(_voice_stop_line(root, catalog, texts[-1][0] if texts else ''))
                continue
            if voice_tpl is None:
                raise SystemExit('@voice needs a playvoice line somewhere in this file to copy the command shape from')
            if not lines or not isinstance(lines[-1], int):
                raise SystemExit('@voice must follow a dialogue line (it attaches to the previous text)')
            lines.append(_voice_line(voice_tpl, item[1], texts[-1][0] if texts else ''))
        elif item[0] == 'cmd':
            lines.append(copy.deepcopy(item[1]))
        elif item[0] in ('var', 'jumpif'):
            raise SystemExit('@%s is only supported by the KiriKiri target (ykc.py); the PSB compiler has no variable/conditional support yet' % item[0])
        else:
            opts = item[1]
    # Number only display records (whose first element is a slot id); commands
    # such as ['wait', 300] must keep their arguments.
    for i, item in enumerate(lines):
        if isinstance(item, list) and item and isinstance(item[0], int) and isinstance(item[-1], int):
            item[-1] = base + i
    sc['lines'] = lines
    sc['firstLine'] = base
    sc['texts'] = texts
    sc['spCount'] = ysc_sel.sp_count(lines)
    specs = data.get('nexts') or []
    sel_label = label + '_sel'
    def _mk(spec):
        out = {'storage': storage or root.get('name'), 'target': spec['target'],
               'type': spec.get('type', 0)}
        for k in ('eval',):
            if spec.get(k):
                out[k] = spec[k]
        return out
    def _selects_for(scene_label):
        prefix = ysc_sel.scene_tag(root, scene_label) + scene_label.lstrip('*')
        made = []
        for k, spec in enumerate(opts or [], 1):
            opt = ysc_sel.new_option(
                prefix, k, spec['text'], spec['target'], storage or root.get('name'),
                eval_=spec.get('eval'), icon=spec.get('icon'))
            opt['language'] = _option_langs(codes, spec['text'])
            made.append(opt)
        return made

    if attach:
        src = ysc_sel.find_scene(root, attach)
        if src is None:
            raise SystemExit('no scene to attach to: %s' % attach)
        src['nexts'] = [{'storage': storage or root.get('name'), 'target': label, 'type': 0}]

    if opts and not texts:
        # A retail choice scene (unplay'd) has no dialogue: keep one scene.
        sc.pop('texts', None)
        if specs:
            sc['nexts'] = [_mk(s) for s in specs]
        else:
            sc.pop('nexts', None)
        sc['selectInfo'] = {'_line': base}
        sc['selects'] = _selects_for(label)
        return [sc]
    if pass_only:
        # A pure jump scene (retail *dummy1/2): no texts, just next.
        sc.pop('texts', None)
        if specs:
            sc['nexts'] = [_mk(s) for s in specs]
        else:
            sc.pop('nexts', None)
        return [sc]
    if opts:
        sc['nexts'] = [{'storage': storage or root.get('name'), 'target': sel_label, 'type': 0}]
        if specs:
            msg = ('warn   : scene ends with a choice, so its %d next target(s) are ignored'
                   % len(specs))
            (warn or print)(msg)
    else:
        sc['nexts'] = [_mk(s) for s in specs]
    extra = set(known_extra or ())

    def _exists(target):
        return target in extra or ysc_sel.find_scene(root, target) is not None

    for spec in specs:
        if not _exists(spec['target']):
            raise SystemExit('next target not found: %s' % spec['target'])
    for opt in (opts or []):
        if not _exists(opt['target']):
            raise SystemExit('option %r points at a missing scene: %s'
                             % (opt['text'], opt['target']))

    out = [sc]
    if opts:
        sel = copy.deepcopy(tpl)
        for key in ('texts', 'selects', 'selectInfo', 'jumplabels', 'preevals',
                    'postevals', 'nexts'):
            sel.pop(key, None)
        sel['label'] = sel_label
        sel['title'] = sc['title']
        sbase = ysc_sel.max_line_no(root) + len(lines) + 1
        slines = []
        for item in tpl.get('lines') or []:
            if isinstance(item, list) and item and isinstance(item[0], int):
                rec = copy.deepcopy(item)
                if isinstance(rec[-1], int):
                    rec[-1] = sbase
                slines.append(rec)
                break
            if isinstance(item, int):
                break
        sel['lines'] = slines
        sel['firstLine'] = sbase
        sel['spCount'] = ysc_sel.sp_count(slines)
        sel['selectInfo'] = {'_line': sbase}
        sel['selects'] = _selects_for(sel_label)
        out.append(sel)
    return out



def _escape_text(s):
    return (s.replace('\\', '\\\\').replace('\r', '\\r')
            .replace('\n', '\\n').replace('\t', '\\t'))


def _unescape_text(s):
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == '\\' and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == 'n':
                out.append('\n'); i += 2; continue
            if nxt == 't':
                out.append('\t'); i += 2; continue
            if nxt in ('\\', '"', "'"):
                out.append(nxt); i += 2; continue
            if nxt == 'r':
                out.append('\r'); i += 2; continue
        out.append(ch); i += 1
    return ''.join(out)

def _title_text(title, li):
    if not title:
        return None
    if isinstance(title, str):
        return title
    if isinstance(title, list):
        for cand in (title[li] if li < len(title) else None, title[0] if title else None):
            if isinstance(cand, str) and cand:
                return cand
        return None
    if isinstance(title, dict):
        for key in ('text', 'title', 'name'):
            if isinstance(title.get(key), str) and title[key]:
                return title[key]
    return None

def dump_scene(root, scene, lang='cn', as_label=None, include_cmd=True, keep_all=False,
               split_env=False):
    """Render one existing scene back into '# ysc-play 1' text."""
    li = ysc_lang.index_of(root, lang)
    label = as_label or scene.get('label')
    out = ['# ysc-play 1', 'scene ' + label]
    title = _title_text(scene.get('title'), li)
    if title:
        out.append('title ' + title)
    out.append('lang ' + lang)
    texts = scene.get('texts') or []
    stats = {'text': 0, 'cmd': 0, 'skipped': 0}
    skip = {'startline', 'delayrun', 'msgoff', 'msgon', 'quickmenu'}
    for item in scene.get('lines') or []:
        if isinstance(item, int):
            if 1 <= item <= len(texts):
                entry = texts[item - 1]
                sp = entry[0] if isinstance(entry, list) and entry else None
                tx = _escape_text(ysc_lang.get_text(entry, li))
                out.append((u'\u3010%s\u3011%s' % (sp, tx)) if sp else tx)
                stats['text'] += 1
            continue
        if not (isinstance(item, list) and item and isinstance(item[0], str)):
            continue
        op = item[0]
        if op in skip:
            if keep_all and include_cmd:
                out.append('@cmd ' + json.dumps(_typed_json(item), ensure_ascii=False))
                stats['cmd'] += 1
            else:
                stats['skipped'] += 1
            continue
        if op == 'wait' and len(item) > 1 and isinstance(item[1], int):
            out.append('@wait %d' % item[1])
            continue
        if op == 'envupdate':
            handled = _emit_envupdate(item, out, split_env=split_env)
            if handled:
                continue
        if include_cmd:
            out.append('@cmd ' + json.dumps(_typed_json(item), ensure_ascii=False))
            stats['cmd'] += 1
    nx = scene.get('nexts') or []
    for nxt in nx:
        target = nxt.get('target')
        if not target:
            out.append('# warning: one next entry has no target (normal-end marker), skipped')
            continue
        mods = {}
        if nxt.get('eval'):
            mods['eval'] = nxt['eval']
        if nxt.get('type'):
            mods['type'] = nxt['type']
        tail = (' ' + json.dumps(mods, ensure_ascii=False)) if mods else ''
        if nxt.get('storage') and root.get('name') and \
                not str(nxt['storage']).rstrip('.ks').endswith(str(root.get('name')).rstrip('.ks')):
            out.append('# warning: next %s lives in %s, play can only target this file'
                       % (target, nxt['storage']))
        out.append('next %s%s' % (target, tail))
    sel = scene.get('selects') or []
    if sel:
        out.append('@choice')
        for opt in sel:
            text = _option_text(opt, li)
            storage = opt.get('storage')
            target = opt.get('target')
            if storage and root.get('name') and not str(storage).rstrip('.ks').endswith(str(root.get('name')).rstrip('.ks')):
                out.append('# warning: option %r lives in %s, play can only target this file' % (text, storage))
            tail = ''
            mods = {}
            if opt.get('eval'):
                mods['eval'] = opt['eval']
            if opt.get('icon'):
                mods['icon'] = opt['icon']
            if mods:
                tail = ' ' + json.dumps(mods, ensure_ascii=False)
            out.append('- %s -> %s%s' % (_escape_text(text), target, tail))
    return '\n'.join(out) + '\n', stats


def _option_text(opt, li):
    langs = opt.get('language') or []
    if li < len(langs) and isinstance(langs[li], dict) and langs[li].get('text'):
        return langs[li]['text']
    return opt.get('text') or '?'


def _show_pos(ent):
    """Derive a coarse left/center/right stage position for a character show.

    Retail PSB character shows carry their resting stage x in `action` as a
    numeric ['xpos', value] token (the *last* numeric one is where the sprite
    settles; earlier ones are entry transforms).  posName is often just '出'.
    """
    xs = []
    acts = ent.get('action')
    if isinstance(acts, list):
        for a in acts:
            if (isinstance(a, list) and len(a) >= 2 and a[0] == 'xpos'
                    and isinstance(a[1], (int, float)) and not isinstance(a[1], bool)):
                xs.append(float(a[1]))
    if xs:
        x = xs[-1]
        if x <= -300:
            return 'left'
        if x >= 300:
            return 'right'
        return 'center'
    red = ent.get('redraw') if isinstance(ent.get('redraw'), dict) else {}
    pn = red.get('posName')
    if pn in ('左', 'left'):
        return 'left'
    if pn in ('右', 'right'):
        return 'right'
    if pn in ('中', 'center'):
        return 'center'
    return None


def _envupdate_parts(line):
    """Return (update, revupdate) lists from a raw envupdate command array."""
    upd, rev = [], []
    i = 1
    while i < len(line):
        if line[i] == 'update' and i + 1 < len(line) and isinstance(line[i + 1], list):
            upd = line[i + 1]; i += 2; continue
        if line[i] == 'revupdate' and i + 1 < len(line) and isinstance(line[i + 1], list):
            rev = line[i + 1]; i += 2; continue
        i += 1
    return upd, rev


def _resolve_env_class(ent, rev):
    """PSB updates often omit 'class'; recover it from revupdate by name."""
    cls = ent.get('class')
    if cls:
        return cls
    name = ent.get('name')
    classes = {r.get('class') for r in rev if isinstance(r, dict)
               and r.get('name') == name and r.get('class')}
    if len(classes) == 1:
        return next(iter(classes))
    return None


def _emit_envupdate(line, out, split_env=False):
    update, rev = _envupdate_parts(line)
    if len(update) != 1 and not split_env:
        # multi-entity envupdate: keep the whole command as @cmd, otherwise the
        # split would reorder it against neighbouring commands and drop entities.
        return False
    acted = False
    ms = None
    for x in line[1:]:
        if isinstance(x, dict) and isinstance(x.get('time'), (int, float)):
            ms = int(x['time'])
    residual = []
    for ent in update:
        if not isinstance(ent, dict):
            continue
        cls = _resolve_env_class(ent, rev)
        name = ent.get('name')
        red = ent.get('redraw') if isinstance(ent.get('redraw'), dict) else {}
        img = red.get('imageFile') if isinstance(red.get('imageFile'), dict) else {}
        mode = ent.get('showmode')
        handled = False
        if cls == 'stage' and img.get('file'):
            out.append('@bg %s%s' % (img['file'], (' %d' % ms) if ms else ''))
            handled = True
        elif name == 'bgm' and isinstance(ent.get('replay'), dict) and ent['replay'].get('filename'):
            out.append('@bgm %s' % ent['replay']['filename'])
            handled = True
        elif cls == 'character' and mode == 1 and img.get('file'):
            opts = img.get('options') or {}
            extra = ''.join(' %s=%s' % (k, v) for k, v in opts.items())
            pos = _show_pos(ent)
            if pos and 'pos' not in opts:
                extra += ' pos=' + pos
            trans = ent.get('trans') if isinstance(ent.get('trans'), dict) else {}
            tms = trans.get('time')
            if isinstance(tms, (int, float)) and tms > 0:
                extra += ' ms=%d' % int(tms)
            out.append('@show %s %s%s' % (name, img['file'], extra))
            handled = True
        elif cls == 'character' and mode == 2:
            out.append('@hide %s' % name)
            handled = True
        if handled:
            acted = True
        elif split_env and cls != 'msgwin':
            # Keep everything the splitter cannot express as a residual envupdate
            # (@cmd), otherwise mixed envupdates would silently drop face/audio
            # updates that share the batch with a background/show.
            residual.append(ent)
    if split_env and acted and residual:
        payload = ['envupdate', 'update', residual]
        if rev:
            payload += ['revupdate', rev]
        if ms is not None:
            payload += ['trans', {'method': 'crossfade', 'time': ms}]
        out.append('@cmd ' + json.dumps(payload, ensure_ascii=False))
    return acted


def _preserve_langs(root, old_scene, new_scene, lang):
    """Keep other language tracks from the original scene when rewriting in place."""
    codes = ysc_lang.codes(root)
    try:
        keep = ysc_lang.index_of(root, lang)
    except Exception:
        return 0
    old_texts = old_scene.get('texts') or []
    new_texts = new_scene.get('texts') or []
    n = 0
    for i, entry in enumerate(new_texts):
        if i >= len(old_texts):
            break
        src = old_texts[i]
        vs = ysc_lang.variants(entry)
        if not vs:
            continue
        for li in range(len(codes)):
            if li == keep or li >= len(vs) or not ysc_lang.has_lang(src, li):
                continue
            entry = ysc_lang.set_text(entry, li,
                                      ysc_lang.get_text(src, li, fallback=False) or '')
            n += 1
        new_texts[i] = entry
    return n


def _preserve_option_langs(root, old_scene, new_scene, lang):
    """Keep other languages' option labels when rewriting a choice scene.

    Options are matched by target, not by index, so reordering or retyping the
    visible label does not pull another branch's translations over.
    """
    codes = ysc_lang.codes(root)
    try:
        keep = ysc_lang.index_of(root, lang)
    except Exception:
        return 0
    by_target = {}
    old_opts = [o for o in (old_scene.get('selects') or []) if isinstance(o, dict)]
    for opt in old_opts:
        if opt.get('target'):
            by_target.setdefault(str(opt['target']), opt)
    used = set()
    n = 0
    for pos, opt in enumerate(o for o in (new_scene.get('selects') or []) if isinstance(o, dict)):
        src = by_target.get(str(opt.get('target')))
        if src is None and pos < len(old_opts):
            # Targets may legitimately change (a branch retargeted); fall back to
            # the option's position so its translations are not lost.
            cand = old_opts[pos]
            if id(cand) not in used:
                src = cand
        if src is None or id(src) in used:
            continue
        used.add(id(src))
        old_langs = src.get('language') or []
        new_langs = opt.get('language') or []
        if not isinstance(old_langs, list) or not isinstance(new_langs, list):
            continue
        for li in range(min(len(codes), len(old_langs), len(new_langs))):
            if li == keep:
                continue
            row = old_langs[li]
            if isinstance(row, dict) and row.get('text'):
                new_langs[li] = copy.deepcopy(row)
                n += 1
        opt['language'] = new_langs
    return n


def _voice_names(scs):
    """Collect the file part of every playvoice spec in these scenes."""
    names = []
    for sc in scs:
        for ln in sc.get('lines') or []:
            if isinstance(ln, list) and ln and ln[0] == 'playvoice':
                for x in ln:
                    if isinstance(x, str) and '.' in x and x not in names:
                        names.append(x.split('|')[0])
    return names


def compile_file(scn_path, play_path, template_label, ver, enc, title=None,
                 attach=None, out=None, dry_run=False, replace=None,
                 voice_dir=None, catalog=None, lang=None):
    text = open(play_path, encoding='utf-8-sig').read()
    blocks = parse_many(text)
    bad = 0
    for b in blocks:
        for e in b['errors']:
            print('error  : %s: %s' % (b.get('label') or '?', e))
            bad += 1
    if bad:
        raise SystemExit('refuse : %d bad line(s) in %s' % (bad, play_path))
    if lang:
        for b in blocks:
            old = b.get('lang')
            if old and old != lang:
                print('lang   : --lang %s overrides the play header %s' % (lang, old))
            b['lang'] = lang
    labels = [b.get('label') for b in blocks]
    for n, lab in enumerate(labels):
        if not lab:
            raise SystemExit('block %d has no scene label' % (n + 1))
    dup = sorted({l for l in labels if labels.count(l) > 1})
    if dup:
        raise SystemExit('duplicate scene label(s) in play file: %s' % ', '.join(dup))
    if replace and len(blocks) != 1:
        raise SystemExit('--replace needs a single scene, but %s has %d'
                         % (play_path, len(blocks)))
    if replace and attach:
        raise SystemExit('--attach and --replace are mutually exclusive')
    known = set(labels) | {l + '_sel' for l in labels}
    obj, root = ysc_io.load(scn_path)
    appended = []
    for n, data in enumerate(blocks):
        use_attach = attach if (n == 0 and not replace) else None
        scs = build(root, data, template_label, title, use_attach,
                    replace=(replace if n == 0 else None), known_extra=known, warn=print,
                    catalog=catalog)
        if voice_dir:
            for name in _voice_names(scs):
                if not os.path.exists(os.path.join(voice_dir, name)):
                    print("warn   : @voice file '%s' is not in %s" % (name, voice_dir))
        if n == 0 and replace:
            at = [i for i, s in enumerate(root['scenes'])
                  if str(s.get('label')) == replace][0]
            old_scene = root['scenes'][at]
            old_first = old_scene.get('firstLine')
            target_lang = data.get('lang') or 'cn'
            sel_label = replace + '_sel'
            old_sel = None
            old_sel_at = None
            for i, s in enumerate(root['scenes']):
                if str(s.get('label')) == sel_label:
                    old_sel = s
                    old_sel_at = i
                    break
            root['scenes'][at] = scs[0]
            if isinstance(old_first, int):
                # firstLine is an opaque source-line number; keeping the old value
                # preserves the file's monotonic order and old save positions.
                scs[0]['firstLine'] = old_first
                print('firstLine: kept %d (replacement builds at %d)'
                      % (old_first, scs[0].get('firstLine')))
            for k in ('preevals', 'postevals', 'jumplabels'):
                if k in old_scene and k not in scs[0]:
                    scs[0][k] = copy.deepcopy(old_scene[k])
            kept = _preserve_langs(root, old_scene, scs[0], target_lang)
            if kept:
                print('langs  : kept %d variant(s) of other languages from the original scene'
                      % kept)
            old_n = len(old_scene.get('texts') or [])
            new_n = len(scs[0].get('texts') or [])
            if new_n > old_n:
                print('langs  : %d new text line(s) carry the same text in every language'
                      % (new_n - old_n))
            new_sel = scs[1] if len(scs) > 1 else None
            if new_sel is not None and old_sel is not None:
                old_sel_first = old_sel.get('firstLine')
                if isinstance(old_sel_first, int):
                    new_sel['firstLine'] = old_sel_first
                    si = new_sel.get('selectInfo')
                    if isinstance(si, dict):
                        si['_line'] = old_sel_first
                    print('firstLine: kept %d for the choice scene' % old_sel_first)
                opt_kept = _preserve_option_langs(root, old_sel, new_sel, target_lang)
                if opt_kept:
                    print('options: kept %d other-language label(s) by target' % opt_kept)
                root['scenes'][old_sel_at] = new_sel
                scs = []
                print('replace: %s  (scene + choice scene kept)' % replace)
            elif new_sel is not None:
                scs = [new_sel]
                print('replace: %s  (scene kept; new choice scene appended)' % replace)
            else:
                if old_sel is not None:
                    print('warn   : %s still exists but the rewritten scene no longer branches'
                          % sel_label)
                scs = []
                print('replace: %s  (scene kept at index %d)' % (replace, at))
        for sc in scs:
            idx = ysc_sel.append_scene(root, sc)
            appended.append(sc)
            print('scene  : %s  (appended at index %d)' % (sc['label'], idx))
            print('kind   : %s' % ('choice' if sc.get('selects') else 'play'))
            print('texts  : %d   lines: %d   spCount: %d   firstLine: %d'
                  % (len(sc.get('texts') or []), len(sc.get('lines') or []),
                     sc.get('spCount'), sc.get('firstLine')))
    if len(blocks) > 1:
        print('blocks : %d scene block(s) compiled from this play file' % len(blocks))
    if attach:
        print('attach : %s now jumps to %s' % (attach, labels[0]))
    if dry_run:
        print('dry-run: nothing written')
        return 0
    out = out or (os.path.splitext(scn_path)[0] + '.play.scn')
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    print('out    : %s  %d bytes' % (out, n))
    d = ysc_io.diff(root, back, limit=20)
    print('verify : reload reads back, %d diff(s) (should be 0)' % len(d))
    for line in d[:10]:
        print('  ' + line)
    return 0 if not d else 1


def roundtrip_problems(root, scene, lang='cn', keep_all=False):
    """Check dump_scene -> parse -> build preserves one scene's semantics.

    Returns (problems, stats).  Used by `ysc.py roundtrip` and the audit tool.
    """
    label = str(scene.get('label'))
    lang_i = ysc_lang.index_of(root, lang)
    skip = {'startline', 'delayrun', 'msgoff', 'msgon', 'quickmenu'}

    def ops(sc):
        out = []
        for it in sc.get('lines') or []:
            if isinstance(it, list) and it and isinstance(it[0], str) and it[0] not in skip:
                out.append(it[0])
        return out

    def nexts(sc):
        return [(n.get('target'), n.get('eval'), n.get('type', 0))
                for n in (sc.get('nexts') or [])]

    def choices(sc):
        return [(str(o.get('target')), o.get('eval'), o.get('icon'))
                for o in (sc.get('selects') or [])]

    text, stats = dump_scene(root, scene, lang=lang, include_cmd=True, keep_all=keep_all)
    data = parse(text, warn=lambda *a: None)
    if data['errors']:
        return ['parse: ' + '; '.join(data['errors'][:3])], stats
    try:
        built = build(root, data, label, title=None, replace=label,
                      known_extra={label}, warn=lambda *a: None)
    except SystemExit as exc:
        return ['build refused: %s' % exc], stats
    except Exception as exc:
        return ['%s: %s' % (type(exc).__name__, exc)], stats
    new = built[0]
    problems = []
    old_texts = scene.get('texts') or []
    new_texts = new.get('texts') or []
    if len(old_texts) != len(new_texts):
        problems.append('texts %d -> %d' % (len(old_texts), len(new_texts)))
    else:
        for k in range(len(old_texts)):
            want = ysc_lang.get_text(old_texts[k], lang_i, fallback=False)
            got = ysc_lang.get_text(new_texts[k], lang_i, fallback=False)
            if (want or '') != (got or ''):
                problems.append('text #%d differs' % (k + 1))
                break
    if nexts(scene) != nexts(new):
        problems.append('nexts %r -> %r' % (nexts(scene), nexts(new)))
    if choices(scene) != choices(new):
        problems.append('choices differ')
    if ops(scene) != ops(new):
        problems.append('command sequence %r -> %r'
                        % (ops(scene)[:12], ops(new)[:12]))
    return problems, stats
