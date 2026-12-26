# -*- coding: utf-8 -*-
"""Catalog of engine-native stage command samples (read-only).

`ysc.py stagecat DIR` scans .scn files and records one representative
envupdate / playvoice / control line per category.  `ysc_play` can borrow a
sample when the base file itself has no example of that command.
"""
import glob
import json
import os

import ysc_io

def _typed(v):
    if isinstance(v, ysc_io.F32):
        return {'$f32': float(v)}
    if isinstance(v, ysc_io.F64):
        return {'$f64': float(v)}
    if isinstance(v, dict):
        return {k: _typed(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_typed(x) for x in v]
    return v

def _revive(v):
    if isinstance(v, dict):
        if len(v) == 1 and '$f32' in v:
            return ysc_io.F32(float(v['$f32']))
        if len(v) == 1 and '$f64' in v:
            return ysc_io.F64(float(v['$f64']))
        return {k: _revive(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_revive(x) for x in v]
    return v

def _single_env(line):
    if not (isinstance(line, list) and len(line) > 2 and line[0] == 'envupdate'):
        return None
    upd = line[2]
    if not isinstance(upd, list):
        return None
    dicts = [e for e in upd if isinstance(e, dict)]
    if len(dicts) != 1:
        return None
    # Paired lines look like [['new', name, 'character'], {..}]; keep the dict.
    if any(not isinstance(e, (dict, list)) for e in upd):
        return None
    return dicts[0]

def _env_cat(ent):
    cls = ent.get('class')
    name = ent.get('name')
    mode = ent.get('showmode')
    red = ent.get('redraw') if isinstance(ent.get('redraw'), dict) else {}
    img = red.get('imageFile') if isinstance(red.get('imageFile'), dict) else {}
    rep = ent.get('replay') if isinstance(ent.get('replay'), dict) else {}
    if cls == 'stage' and img.get('file'):
        return 'bg'
    if cls == 'character':
        acts = ent.get('action') or []
        if any(isinstance(a, dict) and a.get('handler') for a in acts):
            return 'char_move'
        if mode == 1 and img.get('file'):
            return 'char_show'
        if mode == 2:
            return 'char_hide'
        if isinstance(red.get('clip'), dict):
            return 'clip'
        return None
    if cls == 'msgwin':
        if mode == 1 and img.get('file'):
            return 'face'
        if mode == 2:
            return 'face_hide'
        return None
    if cls == 'event' and mode == 3 and img.get('file'):
        return 'event'
    if name == 'bgm':
        if rep.get('filename'):
            return 'bgm'
        if ent.get('stop') is not None:
            return 'bgm_stop'
    if name in ('se', 'lse2'):
        if rep.get('filename'):
            return name
        if ent.get('stop') is not None:
            return name + '_stop'
    return None

_OP_CATS = {
    'playvoice': 'voice',
    'stopvoice': 'voice_stop',
    'msgoff': 'msgwin_off',
    'msgon': 'msgwin_on',
    'chapter': 'chapter',
    'scnchart': 'chart',
    'er': 'er',
    'noeffect': 'noeffect',
}

def collect(paths, limit_per_cat=1):
    files = []
    for p in paths:
        if os.path.isdir(p):
            files.extend(sorted(glob.glob(os.path.join(p, '*.scn'))))
        else:
            files.append(p)
    samples, counts, scanned = {}, {}, 0
    for path in files:
        try:
            _psb, root = ysc_io.load(path)
        except Exception:
            continue
        scanned += 1
        for sc in root.get('scenes') or []:
            label = sc.get('label')
            for ln in sc.get('lines') or []:
                cat = None
                ent = _single_env(ln)
                if ent is not None:
                    cat = _env_cat(ent)
                elif isinstance(ln, list) and ln and isinstance(ln[0], str) and ln[0] in _OP_CATS:
                    cat = _OP_CATS[ln[0]]
                if not cat:
                    continue
                counts[cat] = counts.get(cat, 0) + 1
                if len(samples.get(cat) or []) < limit_per_cat:
                    samples.setdefault(cat, []).append({
                        'file': os.path.abspath(path),
                        'scene': label,
                        'line': _typed(ln),
                    })
    return {'files': scanned, 'counts': counts, 'samples': samples}

def write(catalog, out):
    parent = os.path.dirname(os.path.abspath(out))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(catalog, f, ensure_ascii=False, indent=1)
    return out

def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)

def sample(catalog, cat, index=0):
    """Return one revived raw line for a category, or None."""
    bucket = (catalog or {}).get('samples', {}).get(cat) or []
    if len(bucket) <= index:
        return None
    return _revive(bucket[index]['line'])

def summary(catalog):
    counts = catalog.get('counts') or {}
    parts = ['%s %d' % (k, counts[k]) for k in sorted(counts)]
    return 'files: %d   categories: %d   %s' % (
        catalog.get('files', 0), len(counts), ', '.join(parts))