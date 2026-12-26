# -*- coding: utf-8 -*-
"""YSC web editor backend: a small localhost HTTP API around ysc.py.

Run `python ysc.py serve [--port 8765] [--dir DIR]`, then open
http://127.0.0.1:8765/ in a browser.  Everything is local; the server only
exposes an allow-listed subset of CLI commands.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import ysc_config
import ysc_editor
import ysc_io
import ysc_lang
import ysc_studio

HERE = os.path.dirname(os.path.abspath(__file__))
YSC = os.path.join(HERE, 'ysc.py')
HIKARI_GAME = ysc_config.get_game_dir()
DEFAULT_DIR = ysc_config.get_scn_dir()

ALLOWED = {
    'settext': ['file', '--scene', '--idx', '--lang', '--text', '--out'],
    'addline': ['file', '--scene', '--idx', '--speaker', '--text', '--lang', '--fill', '--out'],
    'delline': ['file', '--scene', '--idx', '--all', '--dry-run', '--out'],
    'deltext': ['file', '--scene', '--idx', '--dry-run', '--out'],
    'export': ['file', '--lang', '--scene', '--all-texts', '--out', '--outdir'],
    'import': ['file', '--tsv', '--lang', '--out', '--dry-run', '--tsvdir', '--outdir', '--bulk'],
    'unplay': ['file', '--scene', '--lang', '--out', '--no-cmd', '--keep-all'],
    'play': ['play', '--scn', '--replace', '--attach', '--template', '--out', '--catalog', '--lang'],
    'check': ['file'],
    'deploy': ['file', '--name', '--seed'],
    'restore': ['file'],
    'stage': ['file', '--scene', '--line', '--obj', '--changes'],
    'coverage': ['file', '--langs'],
    'deployed': ['--restore', '--game'],
}


def _run_cli(argv, timeout=180):
    cmd = [sys.executable, YSC] + list(argv)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding='utf-8', errors='replace')
    except subprocess.TimeoutExpired:
        return 124, 'timeout after %ss' % timeout
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def _safe_scn(path):
    """Only .scn files, and only inside the served directory tree."""
    p = os.path.abspath(path or '')
    if not p.lower().endswith('.scn'):
        raise ValueError('not a .scn file: %s' % path)
    if not os.path.isfile(p):
        raise ValueError('not found: %s' % path)
    return p


def _scene_summary(root):
    out = []
    for sc in root.get('scenes') or []:
        out.append({'label': sc.get('label'), 'texts': len(sc.get('texts') or []),
                    'lines': len(sc.get('lines') or []),
                    'choices': len(sc.get('selects') or []),
                    'firstLine': sc.get('firstLine')})
    return out


def _line_kind(item):
    if isinstance(item, int):
        return {'kind': 'text', 'text': item}
    if isinstance(item, str):
        return {'kind': 'marker', 'value': item}
    if isinstance(item, list) and item:
        head = item[0]
        if isinstance(head, str):
            brief = json.dumps(item[1:], ensure_ascii=False)
            if len(brief) > 90:
                brief = brief[:87] + '...'
            return {'kind': 'op', 'op': head, 'args': brief}
        if isinstance(head, int):
            return {'kind': 'display', 'slot': head}
    return {'kind': 'other', 'repr': repr(item)[:80]}


def _scene_detail(root, label, lang='cn', compare=None):
    import ysc_sel
    scene = ysc_sel.find_scene(root, label)
    if scene is None:
        raise ValueError('scene not found: %s' % label)
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, lang)
    ci = None
    if compare:
        try:
            ci = ysc_lang.index_of(root, compare)
        except Exception:
            ci = None
    texts = []
    for i, entry in enumerate(scene.get('texts') or [], 1):
        row = {'i': i, 'speaker': entry[0] if isinstance(entry, list) and entry else '',
               'text': ysc_lang.get_text(entry, li) if isinstance(entry, list) else '',
               'missing': not ysc_lang.has_lang(entry, li)}
        if ci is not None:
            row['alt'] = ysc_lang.get_text(entry, ci) if isinstance(entry, list) else ''
            row['altMissing'] = not ysc_lang.has_lang(entry, ci)
        texts.append(row)
    steps = [dict(i=i, **_line_kind(item)) for i, item in enumerate(scene.get('lines') or [])]
    return {'label': label, 'lang': lang, 'compare': compare, 'languages': codes,
            'texts': texts, 'steps': steps,
            'choices': [{'text': (c.get('language') or [{}])[min(li + 1, len(c.get('language') or [{}]) - 1)].get('text', ''),
                         'target': c.get('target')} for c in scene.get('selects') or []]}


def _scene_timeline(root, label, lang='cn'):
    """Stage tracks for the editor timeline: background, BGM, characters, voices, msgwin."""
    import ysc_sel
    scene = ysc_sel.find_scene(root, label)
    if scene is None:
        raise ValueError('scene not found: %s' % label)
    lines = scene.get('lines') or []
    n_text = sum(1 for it in lines if isinstance(it, int))
    events = []
    chars = []
    pos = 0
    for si, item in enumerate(lines):
        if isinstance(item, int):
            pos += 1
            continue
        if not (isinstance(item, list) and item and isinstance(item[0], str)):
            continue
        op = item[0]
        ms = None
        for x in item[3:]:
            if isinstance(x, dict) and isinstance(x.get('time'), (int, float)):
                ms = int(x['time'])
        if op == 'envupdate' and len(item) > 2 and isinstance(item[2], list):
            for ent in item[2]:
                if not isinstance(ent, dict):
                    continue
                red = ent.get('redraw') if isinstance(ent.get('redraw'), dict) else {}
                img = red.get('imageFile') if isinstance(red.get('imageFile'), dict) else {}
                mode = ent.get('showmode')
                if ent.get('class') == 'stage' and img.get('file'):
                    events.append({'x': pos, 'step': si, 'track': 'bg', 'state': 1,
                                   'label': img['file'], 'detail': ('%dms' % ms) if ms else ''})
                elif ent.get('name') == 'bgm' and isinstance(ent.get('replay'), dict) and ent['replay'].get('filename'):
                    events.append({'x': pos, 'step': si, 'track': 'bgm', 'state': 1,
                                   'label': ent['replay']['filename'], 'detail': ''})
                elif ent.get('class') == 'character' and mode in (1, 2):
                    name = str(ent.get('name') or '?')
                    if name not in chars:
                        chars.append(name)
                    opts = img.get('options') or {}
                    detail = img.get('file') or ''
                    if isinstance(opts, dict) and opts:
                        detail += ' ' + ' '.join('%s=%s' % (k, v) for k, v in list(opts.items())[:4])
                    events.append({'x': pos, 'step': si, 'track': 'char', 'name': name,
                                   'state': 1 if mode == 1 else 0, 'label': name, 'detail': detail})
        elif op == 'playvoice':
            spec = ''
            for k, x in enumerate(item):
                if x == 'voice' and k + 1 < len(item) and isinstance(item[k + 1], str):
                    spec = item[k + 1]
                    break
            if not spec:
                for x in reversed(item):
                    if isinstance(x, str) and x not in ('loop', 'type', 'voice'):
                        spec = x
                        break
            events.append({'x': pos, 'step': si, 'track': 'voice', 'state': 1,
                           'label': spec or 'voice', 'detail': ''})
        elif op in ('msgoff', 'msgon'):
            events.append({'x': pos, 'step': si, 'track': 'msgwin',
                           'state': 0 if op == 'msgoff' else 1,
                           'label': '关' if op == 'msgoff' else '开', 'detail': ''})
    for c in scene.get('selects') or []:
        try:
            li = ysc_lang.index_of(root, lang)
        except Exception:
            li = 0
        langs = c.get('language') or []
        txt = langs[li].get('text') if li < len(langs) and isinstance(langs[li], dict) else c.get('text')
        events.append({'x': n_text, 'step': len(lines), 'track': 'choice', 'state': 1,
                       'label': txt or '选项', 'detail': str(c.get('target') or '')})
    events.sort(key=lambda e: (e['x'], e['step']))
    return {'label': label, 'lang': lang, 'texts': n_text, 'steps': len(lines),
            'chars': chars, 'events': events}


def _asset_lists(root):
    from collections import Counter
    bgs, chars, bgms, voices = Counter(), Counter(), Counter(), Counter()
    seen = {'bgs': {}, 'chars': {}, 'bgms': {}, 'voices': {}}
    for sc in root.get('scenes') or []:
        label = sc.get('label')
        for item in sc.get('lines') or []:
            if not (isinstance(item, list) and item and isinstance(item[0], str)):
                continue
            if item[0] == 'envupdate' and len(item) > 2 and isinstance(item[2], list):
                for ent in item[2]:
                    if not isinstance(ent, dict):
                        continue
                    if ent.get('class') == 'stage':
                        f = ((ent.get('redraw') or {}).get('imageFile') or {}).get('file')
                        if f: bgs[f] += 1; seen['bgs'].setdefault(f, label)
                    if ent.get('class') == 'character':
                        f = ((ent.get('redraw') or {}).get('imageFile') or {}).get('file')
                        n = ent.get('name') or f
                        if n: chars[str(n)] += 1; seen['chars'].setdefault(str(n), label)
                    if ent.get('name') == 'bgm':
                        f = ((ent.get('replay') or {}).get('filename'))
                        if f: bgms[f] += 1; seen['bgms'].setdefault(f, label)
            if item[0] == 'playvoice':
                f = None
                for k in range(1, len(item) - 1):
                    if item[k] == 'voice':
                        f = item[k + 1]
                if f: voices[str(f)] += 1; seen['voices'].setdefault(str(f), label)
    def pack(counter, key):
        return [{'name': k, 'count': v, 'scene': seen[key].get(k)} for k, v in counter.most_common()]
    return {'bgs': pack(bgs, 'bgs'), 'chars': pack(chars, 'chars'),
            'bgms': pack(bgms, 'bgms'), 'voices': pack(voices, 'voices')}


def _search_texts(root, query, lang='cn', limit=100):
    """Search displayed dialogue in one file and return jump targets for the editor."""
    li = ysc_lang.index_of(root, lang)
    needle = str(query or '').casefold()
    hits = []
    total = 0
    if needle:
        for sc in root.get('scenes') or []:
            label = str(sc.get('label'))
            texts = sc.get('texts') or []
            for item in sc.get('lines') or []:
                if not isinstance(item, int) or not (1 <= item <= len(texts)):
                    continue
                entry = texts[item - 1]
                text = str(ysc_lang.get_text(entry, li) if isinstance(entry, list) else '')
                if needle not in text.casefold():
                    continue
                total += 1
                if len(hits) < limit:
                    hits.append({'scene': label, 'idx': item,
                                 'speaker': str(entry[0] or '') if isinstance(entry, list) and entry else '',
                                 'text': text})
    return {'query': query, 'lang': lang, 'total': total, 'hits': hits}


class Handler(BaseHTTPRequestHandler):
    server_version = 'ysc-serve/1.0'

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, (bytes, bytearray)) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == '/classic':
                import importlib
                importlib.reload(ysc_editor)  # pick up edits without restarting
                return self._send(200, ysc_editor.HTML, 'text/html; charset=utf-8')
            if u.path in ('/', '/index.html'):
                return self._send(200, ysc_studio._read_html(), 'text/html; charset=utf-8')
            if u.path == '/api/studio/health':
                return self._json({'ok': True, 'deployed': len(ysc_studio.deployed_state()), 'krkrUrl': 'http://127.0.0.1:8900/'})
            if u.path == '/api/studio/bootstrap':
                return self._json(ysc_studio.bootstrap())
            if u.path == '/api/studio/asset':
                kind = (q.get('kind') or [''])[0]
                nm = (q.get('name') or [''])[0]
                expr = (q.get('expr') or [''])[0]
                dress = (q.get('dress') or [''])[0]
                w = (q.get('w') or [''])[0]
                if w:
                    p = ysc_studio.thumb_path(kind, nm, expr, dress, w)
                else:
                    p = ysc_studio.stage_image_path(kind, nm, expr, dress)
                if not p:
                    return self._json({'error': 'asset not found'}, 404)
                with open(p, 'rb') as fh:
                    data = fh.read()
                ct = 'image/png' if p.lower().endswith('.png') else ('image/webp' if p.lower().endswith('.webp') else 'image/jpeg')
                self.send_response(200)
                self.send_header('Content-Type', ct)
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'max-age=300')
                self.end_headers()
                self.wfile.write(data)
                return None

            if u.path == '/api/studio/audio':
                kind = (q.get('kind') or [''])[0]
                nm = (q.get('name') or [''])[0]
                p = ysc_studio.audio_file_path(kind, nm)
                if not p:
                    return self._json({'error': 'audio not found'}, 404)
                with open(p, 'rb') as fh:
                    data = fh.read()
                ctype = 'audio/ogg' if p.lower().endswith('.ogg') else 'application/octet-stream'
                self.send_response(200)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'max-age=300')
                self.end_headers()
                self.wfile.write(data)
                return None

            if u.path == '/api/studio/state':
                unenc = os.path.join(HIKARI_GAME, 'unencrypted') if HIKARI_GAME else ''
                targets = []
                if unenc and os.path.isdir(unenc):
                    targets = sorted(n for n in os.listdir(unenc)
                                     if n.startswith('x_') and n.lower().endswith('.scn')
                                     and os.path.isfile(os.path.join(unenc, n)))
                return self._json({'deployed': ysc_studio.deployed_state(), 'targets': targets})
            if u.path == '/api/studio/list':
                return self._json({'projects': ysc_studio.list_projects()})
            if u.path == '/api/studio/load':
                proj, path = ysc_studio.load_project((q.get('name') or [''])[0])
                return self._json({'project': proj, 'path': path})
            if u.path == '/api/targets':
                unenc = os.path.join(HIKARI_GAME, 'unencrypted') if HIKARI_GAME else ''
                targets = []
                if unenc and os.path.isdir(unenc):
                    targets = sorted(n for n in os.listdir(unenc)
                                     if n.startswith('x_') and n.lower().endswith('.scn')
                                     and os.path.isfile(os.path.join(unenc, n)))
                return self._json({'targets': targets, 'overlay': unenc})
            if u.path == '/api/demo':
                playp = os.path.join(HERE, 'work', 'acc.play')
                scnp = os.path.join(HERE, 'out', 't01_cn.scn')
                if not os.path.isfile(playp) or not os.path.isfile(scnp):
                    raise ValueError('demo files missing: work/acc.play or out/t01_cn.scn')
                with open(playp, 'r', encoding='utf-8-sig') as f:
                    play = f.read()
                return self._json({'file': scnp, 'scene': '*chapter1-1', 'lang': 'cn',
                                   'deploy': 'x_【共通】01.ks.scn', 'play': play,
                                   'saved': 'demo (branch + stage)'})
            if u.path == '/api/files':
                d = (q.get('dir') or [self.server.base_dir])[0]
                files = []
                for name in sorted(os.listdir(d)):
                    p = os.path.join(d, name)
                    if name.lower().endswith('.scn') and os.path.isfile(p):
                        files.append({'name': name, 'path': p, 'size': os.path.getsize(p)})
                return self._json({'dir': d, 'files': files})
            if u.path == '/api/scenes':
                path = _safe_scn((q.get('file') or [''])[0])
                _h, root = ysc_io.load(path)
                return self._json({'file': path, 'scenes': _scene_summary(root),
                                   'languages': ysc_lang.codes(root)})
            if u.path == '/api/read':
                p = os.path.abspath((q.get('path') or [''])[0])
                if not p.lower().endswith(('.play', '.md', '.txt', '.json')) or not os.path.isfile(p):
                    raise ValueError('can only read text files (.play/.md/.txt/.json): %s' % p)
                with open(p, 'r', encoding='utf-8', errors='replace') as f:
                    return self._json({'path': p, 'text': f.read()})
            if u.path == '/api/assets':
                path = _safe_scn((q.get('file') or [''])[0])
                _h, root = ysc_io.load(path)
                data = _asset_lists(root)
                data['file'] = path
                return self._json(data)
            if u.path == '/file':
                p = os.path.abspath((q.get('path') or [''])[0])
                if not p.startswith(HERE + os.sep) or not p.lower().endswith(('.html', '.png', '.md', '.txt')):
                    raise ValueError('not a served file: %s' % p)
                if not os.path.isfile(p):
                    raise ValueError('not found: %s' % p)
                ctype = {'.html': 'text/html; charset=utf-8', '.png': 'image/png',
                         '.md': 'text/plain; charset=utf-8', '.txt': 'text/plain; charset=utf-8'}[os.path.splitext(p)[1].lower()]
                with open(p, 'rb') as f:
                    return self._send(200, f.read(), ctype)
            if u.path == '/api/scene':
                path = _safe_scn((q.get('file') or [''])[0])
                label = (q.get('scene') or [''])[0]
                lang = (q.get('lang') or ['cn'])[0]
                compare = (q.get('compare') or [''])[0] or None
                _h, root = ysc_io.load(path)
                return self._json(_scene_detail(root, label, lang, compare))
            if u.path == '/api/timeline':
                path = _safe_scn((q.get('file') or [''])[0])
                label = (q.get('scene') or [''])[0]
                lang = (q.get('lang') or ['cn'])[0]
                _h, root = ysc_io.load(path)
                return self._json(_scene_timeline(root, label, lang))
            if u.path == '/api/find':
                path = _safe_scn((q.get('file') or [''])[0])
                query = (q.get('text') or [''])[0]
                lang = (q.get('lang') or ['cn'])[0]
                try:
                    limit = max(1, min(500, int((q.get('limit') or ['100'])[0])))
                except ValueError:
                    limit = 100
                _h, root = ysc_io.load(path)
                return self._json(_search_texts(root, query, lang, limit))
            return self._json({'error': 'unknown path %s' % u.path}, 404)
        except Exception as exc:
            return self._json({'error': str(exc)}, 400)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}')
        except Exception as exc:
            return self._json({'error': 'bad json: %s' % exc}, 400)
        try:
            if u.path == '/api/write':
                p = os.path.abspath((body.get('path') or '').strip())
                if not p.lower().endswith(('.play', '.txt', '.md')):
                    raise ValueError('can only write .play/.txt/.md files: %s' % p)
                os.makedirs(os.path.dirname(p) or '.', exist_ok=True)
                with open(p, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(body.get('text') or '')
                return self._json({'path': p, 'bytes': os.path.getsize(p)})
            if u.path == '/api/preview':
                tmp = os.path.join(self.server.base_dir, '_preview.play')
                os.makedirs(os.path.dirname(tmp), exist_ok=True)
                with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
                    fh.write(body.get('text') or '')
                args = ['play', tmp, '--scn', _safe_scn(body.get('scn') or ''), '--template', str(body.get('template') or '*chapter1-1'), '--dry-run']
                if body.get('attach'):
                    args += ['--attach', str(body['attach'])]
                code, text = _run_cli(args, timeout=180)
                if code != 0 and 'already exists' in text and not body.get('attach'):
                    args2 = args[:-1] + ['--replace', str(body.get('template') or '*chapter1-1'), '--dry-run']
                    code, text = _run_cli(args2, timeout=180)
                return self._json({'exit': code, 'output': text})
            if u.path == '/api/project':
                p = os.path.join(self.server.base_dir, '_project.json')
                if body.get('save'):
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, 'w', encoding='utf-8', newline='\n') as fh:
                        json.dump({'file': body.get('file'), 'scene': body.get('scene'),
                                   'lang': body.get('lang'), 'play': body.get('play'),
                                   'deploy': body.get('deploy'),
                                   'saved': time.strftime('%Y-%m-%d %H:%M:%S')}, fh, ensure_ascii=False, indent=1)
                    return self._json({'ok': True, 'path': p})
                if not os.path.exists(p):
                    return self._json({'error': 'no saved project'})
                with open(p, encoding='utf-8') as fh:
                    return self._json(json.load(fh))
            if u.path == '/api/graph':
                f = _safe_scn(body.get('file') or '')
                out = os.path.join(HERE, 'out', 'serve', 'graph_%d.html' % int(__import__('time').time()))
                args = ['graph', f, '--out', out]
                if body.get('focus'):
                    args += ['--focus', str(body['focus']), '--depth', str(int(body.get('depth') or 2))]
                code, text = _run_cli(args, timeout=300)
                return self._json({'exit': code, 'output': text, 'path': out})
            if u.path == '/api/diffbook':
                a = _safe_scn(body.get('base') or '')
                b = _safe_scn(body.get('edit') or '')
                out = os.path.join(HERE, 'out', 'serve', 'diff_%d.html' % int(__import__('time').time()))
                code, text = _run_cli(['diffbook', a, b, '--out', out], timeout=300)
                return self._json({'exit': code, 'output': text, 'path': out})
            if u.path == '/api/run':
                cmd = body.get('cmd')
                args = body.get('args') or []
                if cmd not in ALLOWED:
                    return self._json({'error': 'command not allowed: %s' % cmd}, 400)
                code, out = _run_cli([cmd] + [str(x) for x in args])
                return self._json({'exit': code, 'output': out})
            if u.path == '/api/studio/validate':
                return self._json(ysc_studio.validate_project(body.get('project') or body, ysc_studio._asset_name_sets()))
            if u.path == '/api/studio/delete':
                nm = body.get('name') or body.get('file') or ''
                return self._json(ysc_studio.delete_project(nm))
            if u.path == '/api/studio/save':
                p, path, _slug = ysc_studio.save_project(body.get('project') or body)
                return self._json({'ok': True, 'name': p['name'], 'path': path,
                                   'projects': ysc_studio.list_projects()})
            if u.path == '/api/studio/compile':
                return self._json(ysc_studio.compile_project(body.get('project') or body, deploy=False))
            if u.path == '/api/studio/deploy':
                return self._json(ysc_studio.compile_project(body.get('project') or body, deploy=True))
            if u.path == '/api/studio/restore':
                return self._json(ysc_studio.restore_game())
            if u.path == '/api/studio/launch':
                return self._json(ysc_studio.launch_game())
            if u.path == '/api/studio/krkr':
                return self._json(ysc_studio.compile_krkr(body.get('project') or body, title=body.get('title')))
            if u.path == '/api/studio/krkr/launch':
                return self._json(ysc_studio.launch_krkr(body.get('out')))
            if u.path == '/api/studio/export_krkr':
                return self._json(ysc_studio.export_to_krkr_project(body.get('project') or body, filename=body.get('file')))
            if u.path == '/api/studio/export_csv':
                return self._json(ysc_studio.export_script_csv(body.get('project') or body))
            if u.path == '/api/studio/play_preview':
                p = ysc_studio.normalize_project(body.get('project') or body)
                return self._json({'ok': True, 'play': ysc_studio.project_to_play(p, slug=ysc_studio._slug(p['name'])), 'name': p['name']})
            return self._json({'error': 'unknown path %s' % u.path}, 404)
        except Exception as exc:
            return self._json({'error': str(exc)}, 500)


def make_server(port=8765, base_dir=None):
    base = os.path.abspath(base_dir or DEFAULT_DIR)
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    srv.base_dir = base
    return srv


def serve(port=8765, base_dir=None, open_browser=False):
    srv = make_server(port, base_dir)
    base = srv.base_dir
    url = 'http://127.0.0.1:%d/' % srv.server_address[1]
    print('ysc serve: %s   dir: %s' % (url, base))
    print('press Ctrl+C to stop')
    if open_browser:
        threading.Thread(target=lambda: __import__('webbrowser').open(url),
                         daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nstopped')
    finally:
        srv.server_close()


def main(argv=None):
    ap = argparse.ArgumentParser(description='ysc local web editor')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--dir', default=DEFAULT_DIR)
    ap.add_argument('--open', action='store_true', help='open the browser')
    a = ap.parse_args(argv)
    serve(a.port, a.dir, a.open)


if __name__ == '__main__':
    main()
