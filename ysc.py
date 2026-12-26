# -*- coding: utf-8 -*-
"""YSC - Yuzu Soft SCN compiler (offline re-authoring tool).

Usage:
  ysc.py info   FILE.scn
  ysc.py dump   FILE.scn [OUT.ysl]
  ysc.py build  FILE.ysl [OUT.scn]
  ysc.py verify A.scn B.scn
  ysc.py rt     FILE.scn [--out OUT.scn]
  ysc.py texts  FILE.scn [--scene LABEL] [--limit N]

Design: the .scn (PSB v3) value tree is the intermediate representation.
Text form (PSBT 0.1) keeps float32/float64 apart, so a rebuild is
byte-semantics stable; a semantic diff gate catches any unintended change.
"""
import argparse
import csv
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ysc_config
import ysc_io
import ysc_lang
import ysc_sel
import ysc_stage
import ysc_text

HEADER_RE = re.compile(r'^#!psb\s+version=(\d+)\s+encrypted=(\d+)\s*$')


def _ensure_parent(path):
    """Create the output directory so --out work/x.tsv does not fail."""
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)


def read_psb_header(path):
    with open(path, 'rb') as f:
        head = f.read(44)
    sig, ver, enc, hl = struct.unpack_from('<IHHI', head, 0)
    if sig != 0x425350:
        raise SystemExit('not a PSB file: %s' % path)
    return ver, enc


def iter_scenes(root):
    for i, sc in enumerate(root.get('scenes') or []):
        if isinstance(sc, dict):
            yield i, sc


def opcode_hist(root):
    hist = {}
    for _, sc in iter_scenes(root):
        for item in sc.get('lines') or []:
            if isinstance(item, list) and item and isinstance(item[0], str):
                hist[item[0]] = hist.get(item[0], 0) + 1
    return hist


def text_of(entry, li=0):
    """Speaker + text of one PSB text entry (li = language variant index)."""
    try:
        speaker = entry[0]
    except Exception:
        speaker = None
    return speaker, ysc_lang.get_text(entry, li)


def cmd_info(a):
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    scenes = list(iter_scenes(root))
    total_lines = sum(len(sc.get('lines') or []) for _, sc in scenes)
    total_texts = sum(len(sc.get('texts') or []) for _, sc in scenes)
    hist = opcode_hist(root)
    print('file      : %s' % a.file)
    print('psb       : version=%d encrypted=%d' % (ver, enc))
    print('root keys : %s' % ', '.join(str(k) for k in root.keys()))
    print('scenes    : %d' % len(scenes))
    print('lines     : %d' % total_lines)
    print('texts     : %d' % total_texts)
    print('opcodes   : %d kinds' % len(hist))
    for k, v in sorted(hist.items(), key=lambda kv: -kv[1]):
        print('  %-16s %d' % (k, v))
    print('scene list:')
    for _, sc in scenes[:40]:
        print('  %-40s firstLine=%-6s lines=%-6d texts=%-5d nexts=%d' % (
            str(sc.get('label'))[:40], sc.get('firstLine'),
            len(sc.get('lines') or []), len(sc.get('texts') or []),
            len(sc.get('nexts') or [])))


def cmd_dump(a):
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    out = a.out
    if not out:
        out = os.path.splitext(a.file)[0] + '.ysl'
    head = ['#PSBT 1', '#!psb version=%d encrypted=%d' % (ver, enc),
            '# source: %s' % os.path.basename(a.file)]
    body = ysc_text.fmt(root)
    _ensure_parent(out)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(head) + '\n' + body + '\n')
    print('dump  %s -> %s  %.2f MB' % (os.path.basename(a.file), out,
                                       os.path.getsize(out) / 1048576.0))


def parse_text_file(path):
    ver, enc = 3, 0
    chunks = []
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            m = HEADER_RE.match(line.strip())
            if m:
                ver, enc = int(m.group(1)), int(m.group(2))
                continue
            chunks.append(line)
    return ysc_text.parse(''.join(chunks)), ver, enc


def cmd_build(a):
    root, ver, enc = parse_text_file(a.file)
    out = a.out
    if not out:
        out = os.path.splitext(a.file)[0] + '.scn'
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    print('build %s -> %s  %d bytes' % (os.path.basename(a.file), out, n))


def cmd_verify(a):
    _, x = ysc_io.load(a.a)
    _, y = ysc_io.load(a.b)
    d = ysc_io.diff(x, y, limit=a.limit)
    if not d:
        print('SEMANTIC EQUAL  (%d diffs)' % 0)
        return 0
    print('DIFFERS: %d shown' % len(d))
    for line in d:
        print('  ' + line)
    return 1


def cmd_rt(a):
    tmp_ysl = os.path.join(os.environ.get('TEMP', HERE), '_ysc_rt.ysl')
    _, x = ysc_io.load(a.file)
    class _A:
        pass
    o = _A()
    o.file = a.file
    o.out = tmp_ysl
    cmd_dump(o)
    root, ver, enc = parse_text_file(tmp_ysl)
    out = a.out or os.path.join(os.environ.get('TEMP', HERE), '_ysc_rt.scn')
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, y = ysc_io.load(out)
    d = ysc_io.diff(x, y, limit=20)
    print('round-trip: %s  in=%d B  out=%d B (%+.2f%%)  equal=%s' % (
        os.path.basename(a.file), os.path.getsize(a.file), n,
        100.0 * (n - os.path.getsize(a.file)) / os.path.getsize(a.file),
        'YES' if not d else 'NO'))
    for line in d:
        print('  ' + line)
    return 0 if not d else 1


def cmd_texts(a):
    _, root = ysc_io.load(a.file)
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, getattr(a, 'lang', None))
    print('languages: %s   showing: %s' % (' '.join(codes), codes[li]))
    shown = 0
    for _, sc in iter_scenes(root):
        label = str(sc.get('label'))
        if a.scene and a.scene != label:
            continue
        texts = sc.get('texts') or []
        lines = sc.get('lines') or []
        print('--- scene %s (texts=%d lines=%d)' % (label, len(texts), len(lines)))
        for pos, item in enumerate(lines):
            if not isinstance(item, int):
                continue
            if not (1 <= item <= len(texts)):
                continue
            sp, tx = text_of(texts[item - 1], li)
            mark = ' ' if ysc_lang.has_lang(texts[item - 1], li) else '~'
            print('  pos=%-5d idx=%-5d %-10s%s%s' % (pos, item, str(sp)[:10], mark, str(tx)[:70]))
            shown += 1
            if a.limit and shown >= a.limit:
                return 0
    return 0



def _brief_line(item):
    """One-line summary of a non-dialogue line for the readable script view."""
    if isinstance(item, str):
        return 'marker %s' % item
    if isinstance(item, list) and item:
        head = item[0]
        if isinstance(head, int):
            return 'display slot %d' % head
        if isinstance(head, str):
            rest = item[1:]
            try:
                s = json.dumps(rest, ensure_ascii=False)
            except (TypeError, ValueError):
                s = str(rest)
            return '%s %s' % (head, s[:90])
    return str(item)[:90]


def cmd_restore(a):
    """Put the .orig backup back over a deployed file, verifying both sides."""
    target = os.path.abspath(a.file)
    backup = target + '.orig'
    if not os.path.isfile(target):
        raise SystemExit('target not found: %s' % target)
    if not os.path.isfile(backup):
        raise SystemExit('no backup beside it: %s\nrun deploy first, or restore it by hand' % backup)
    tb = open(target, 'rb').read()
    bb = open(backup, 'rb').read()
    import ysc_patch
    print('target : %s  %d bytes  sha256 %s' % (target, len(tb), ysc_patch.digest(tb)[:16]))
    print('backup : %s  %d bytes  sha256 %s' % (backup, len(bb), ysc_patch.digest(bb)[:16]))
    if a.dry_run:
        print('dry-run: nothing written')
        return 0
    try:
        with open(target, 'wb') as f:
            f.write(bb)
    except OSError as exc:
        raise SystemExit('cannot write %s (%s)\nclose the game first: it keeps .scn files open'
                         % (target, exc))
    again = open(target, 'rb').read()
    if again != bb:
        raise SystemExit('restore failed: written bytes differ from backup')
    print('restored: %s  (%d bytes, sha256 %s)' % (target, len(bb), ysc_patch.digest(bb)[:16]))
    print('backup kept at: %s' % backup)
    return 0

def cmd_deployed(a):
    """List overlay files changed by deploy (they have a .orig beside them), or restore them."""
    import shutil
    game = getattr(a, 'game', None) or ysc_config.get_game_dir()
    if not game:
        raise SystemExit('no game directory configured; pass --game or set YSC_GAME_DIR')
    unenc = os.path.join(game, 'unencrypted')
    if not os.path.isdir(unenc):
        raise SystemExit('no unencrypted\\ under %s' % game)
    rows = []
    for name in sorted(os.listdir(unenc)):
        if not name.endswith('.orig'):
            continue
        target = os.path.join(unenc, name[:-5])
        bak = os.path.join(unenc, name)
        if not os.path.isfile(target):
            print('note  : %s has a backup but no live file' % name[:-5])
            continue
        rows.append((target, bak))
    if not rows:
        print('nothing to list: no *.orig in %s' % unenc)
        return 0
    print('%-46s %12s %12s  %s' % ('file', 'live', 'backup', 'state'))
    total = 0
    for target, bak in rows:
        live = os.path.getsize(target)
        base = os.path.getsize(bak)
        total += live
        same = open(target, 'rb').read() == open(bak, 'rb').read()
        print('%-46s %12d %12d  %s' % (os.path.basename(target), live, base,
                                        'same as backup' if same else 'modified'))
    print('')
    print('%d file(s) deployed under %s' % (len(rows), unenc))
    if not a.restore:
        print('restore them all with: python ysc.py deployed --restore')
        return 0
    failed = 0
    for target, bak in rows:
        try:
            shutil.copy2(bak, target)
        except OSError as exc:
            print('error : %s (%s)' % (target, exc))
            failed += 1
            continue
        again = open(target, 'rb').read()
        if again != open(bak, 'rb').read():
            print('error : %s reads back different after restore' % target)
            failed += 1
            continue
        os.remove(bak)
        print('restored: %s' % os.path.basename(target))
    print('result : %d restored, %d failed' % (len(rows) - failed, failed))
    return 1 if failed else 0

def cmd_doctor(a):
    """Check that this checkout + game install can run the whole workflow."""
    game = getattr(a, 'game', None) or ysc_config.get_game_dir()
    ok = warn = fail = 0
    rows = []

    def line(status, what, note=''):
        nonlocal ok, warn, fail
        if status == 'OK':
            ok += 1
        elif status == 'WARN':
            warn += 1
        else:
            fail += 1
        rows.append({'status': status, 'check': what, 'note': note})
        if not getattr(a, 'json', False):
            print('%-4s  %-34s %s' % (status, what, note))

    v = sys.version_info
    line('OK' if v >= (3, 8) else 'FAIL', 'python >= 3.8',
         '%d.%d.%d' % (v[0], v[1], v[2]))
    line('OK' if os.path.isdir(HERE) else 'FAIL', 'tool directory', HERE)
    try:
        probe = os.path.join(HERE, '.ysc_doctor.tmp')
        with open(probe, 'wb') as f:
            f.write(b'x')
        os.remove(probe)
        line('OK', 'tool directory writable')
    except OSError as exc:
        line('FAIL', 'tool directory writable', str(exc))
    out = os.path.join(HERE, 'out')
    line('OK' if os.path.isdir(out) else 'WARN', 'out\\ directory',
         out if os.path.isdir(out) else 'missing (will be created)')
    if not game:
        line('WARN', 'game install', 'not configured (optional; set YSC_GAME_DIR or pass --game)')
    else:
        line('OK' if os.path.isdir(game) else 'FAIL', 'game install', game)
        exe = os.path.join(game, ysc_config.get_game_exe())
        line('OK' if os.path.isfile(exe) else 'WARN', 'game exe', exe)
        unenc = os.path.join(game, 'unencrypted')
        if os.path.isdir(unenc):
            n = len([x for x in os.listdir(unenc) if x.lower().endswith('.scn')])
            line('OK' if n else 'WARN', 'unencrypted\\ overlay', '%d .scn file(s)' % n)
            entry = os.path.join(unenc, 'x_【共通】01.ks.scn')
            line('OK' if os.path.isfile(entry) else 'WARN', 'baseline entry 01.ks',
                 entry if os.path.isfile(entry) else 'not exported yet (run the game once)')
            origs = [x for x in os.listdir(unenc) if x.lower().endswith('.orig')]
            line('WARN' if origs else 'OK', 'unrestored deployments',
                 ('%d .orig left — run: python ysc.py deployed --restore' % len(origs))
                 if origs else 'none')
        else:
            line('WARN', 'unencrypted\\ overlay', 'missing — configure overlay export if targeting retail game')
        sd = os.path.join(game, 'savedata')
        line('OK' if os.path.isdir(sd) else 'WARN', 'savedata\\',
             sd if os.path.isdir(sd) else 'missing (start the game once)')
    line('OK' if os.path.isfile(os.path.join(HERE, 'README.md')) else 'WARN',
         'README.md', 'present' if os.path.isfile(os.path.join(HERE, 'README.md')) else 'missing')
    import ysc_io, ysc_patch, ysc_lang  # noqa: F401
    line('OK', 'import modules', 'ysc_io / ysc_patch / ysc_lang')
    if getattr(a, 'json', False):
        import json
        print(json.dumps({'ok': fail == 0, 'ok_count': ok, 'warn': warn,
                          'fail': fail, 'checks': rows},
                         ensure_ascii=False, indent=2))
        return 1 if fail else 0
    print('')
    print('result : %d ok, %d warn, %d fail' % (ok, warn, fail))
    if fail:
        print('fix the FAIL lines first; WARN lines are optional')
    return 1 if fail else 0

def cmd_hash(a):
    """Print sha256 of files, for the 'base <sha256>' anchor line."""
    import ysc_patch
    rc = 0
    for path in a.files:
        try:
            data = open(path, 'rb').read()
        except OSError as exc:
            print('error : %s (%s)' % (path, exc))
            rc = 1
            continue
        print('sha256 : %s  %d bytes  %s' % (ysc_patch.digest(data), len(data), path))
    return rc


def cmd_coverage(a):
    """Report how many texts are present per language (read-only)."""
    if os.path.isdir(a.file):
        import glob
        files = sorted(glob.glob(os.path.join(a.file, '*.scn')))
        if not files:
            raise SystemExit('no .scn under %s' % a.file)
        wanted = [c.strip() for c in (a.langs or '').split(',') if c.strip()]
        agg = {}
        total = 0
        per_file = []
        for path in files:
            _, root = ysc_io.load(path)
            codes = ysc_lang.codes(root)
            use = wanted or codes
            for c in use:
                if c not in codes:
                    raise SystemExit('unknown language %r in %s (available: %s)'
                                     % (c, os.path.basename(path), ', '.join(codes)))
            idxs = [(c, codes.index(c)) for c in use]
            miss_here = {c: 0 for c, _ in idxs}
            for _, sc in iter_scenes(root):
                texts = sc.get('texts') or []
                total += len(texts)
                for c, li in idxs:
                    bad = sum(1 for e in texts if not ysc_lang.has_lang(e, li))
                    miss_here[c] += bad
                    agg.setdefault(c, [0, 0])
                    agg[c][0] += len(texts) - bad
                    agg[c][1] += bad
            per_file.append((os.path.basename(path), miss_here))
        print('files  : %d   texts: %d   langs: %s'
              % (len(files), total, ', '.join(c for c in agg)))
        for c in agg:
            cov, miss = agg[c]
            pct = (100.0 * cov / total) if total else 100.0
            print('  %-4s covered %6d   missing %6d   %5.1f%%' % (c, cov, miss, pct))
        gone = [(n, m) for n, m in per_file if any(m.values())]
        if gone:
            gone.sort(key=lambda x: -sum(x[1].values()))
            print('files with gaps:')
            shown = gone if a.all else gone[:10]
            for n, m in shown:
                bits = ['%s %d' % (c, v) for c, v in m.items() if v]
                print('  %-28s %s' % (n, '   '.join(bits)))
            if not a.all and len(gone) > len(shown):
                print('  ... %d more file(s), use --all' % (len(gone) - len(shown)))
        if a.out:
            _ensure_parent(a.out)
            with open(a.out, 'w', encoding='utf-8', newline='') as f:
                w = csv.writer(f, delimiter='\t')
                w.writerow(['file', 'scene', 'idx', 'missing_langs'])
                rows = 0
                for path in files:
                    _, root = ysc_io.load(path)
                    codes = ysc_lang.codes(root)
                    use = wanted or codes
                    name = os.path.basename(path)
                    for _, sc in iter_scenes(root):
                        texts = sc.get('texts') or []
                        for c in use:
                            li = codes.index(c)
                            for j, e in enumerate(texts):
                                if not ysc_lang.has_lang(e, li):
                                    w.writerow([name, sc.get('label'), j + 1, c])
                                    rows += 1
                print('out    : %s   %d rows' % (a.out, rows))
        return 0
    _, root = ysc_io.load(a.file)
    codes = ysc_lang.codes(root)
    wanted = [c.strip() for c in (a.langs or '').split(',') if c.strip()] or codes
    idxs = []
    for c in wanted:
        if c not in codes:
            raise SystemExit('unknown language %r (available: %s)' % (c, ', '.join(codes)))
        idxs.append((c, codes.index(c)))
    rows = []
    total = 0
    for _, sc in iter_scenes(root):
        label = str(sc.get('label'))
        texts = sc.get('texts') or []
        total += len(texts)
        miss = {}
        for code, li in idxs:
            bad = [j + 1 for j, entry in enumerate(texts) if not ysc_lang.has_lang(entry, li)]
            miss[code] = bad
        rows.append((label, len(texts), miss))

    print('file   : %s (%s)' % (os.path.basename(a.file), root.get('name') or '?'))
    print('scenes : %d   texts: %d   langs: %s' % (len(rows), total, ', '.join(c for c, _ in idxs)))
    for code, _ in idxs:
        missing = sum(len(m[code]) for _, _, m in rows)
        pct = (100.0 * (total - missing) / total) if total else 100.0
        print('  %-4s covered %6d   missing %6d   %5.1f%%' % (code, total - missing, missing, pct))

    holes = [(lab, n, {c: m[c] for c, _ in idxs if m[c]}) for lab, n, m in rows
             if any(m[c] for c, _ in idxs)]
    if holes:
        print('scenes with gaps:')
        shown = holes if a.all else holes[:10]
        for lab, n, m in shown:
            bits = ['%s %d/%d' % (c, len(v), n) for c, v in m.items()]
            print('  %-22s %s' % (lab, '   '.join(bits)))
        if not a.all and len(holes) > len(shown):
            print('  ... %d more scene(s), use --all' % (len(holes) - len(shown)))
    if a.detail:
        print('first missing lines:')
        left = int(a.detail)
        for lab, n, m in rows:
            for code, _ in idxs:
                for j in m[code]:
                    print('  %s #%d  %s' % (lab, j, code))
                    left -= 1
                    if left <= 0:
                        break
                if left <= 0:
                    break
            if left <= 0:
                break
    if a.out:
        _ensure_parent(a.out)
        with open(a.out, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t')
            w.writerow(['scene', 'idx', 'missing_langs'])
            for lab, n, m in rows:
                for code, _ in idxs:
                    for j in m[code]:
                        w.writerow([lab, j, code])
        print('out    : %s   %d rows' % (a.out, sum(len(m[c]) for _, _, m in rows for c, _ in idxs)))
    return 0

def cmd_book(a):
    """Render .scn files as a browsable HTML story book (read-only)."""
    import ysc_book
    out = a.out or os.path.join(HERE, 'out', 'book.html')
    path, data = ysc_book.render(a.path, out, lang=a.lang, alt=a.alt,
                                 title=a.title, all_scenes=a.all,
                                 max_lines=a.max_lines or 0)
    scenes = sum(len(f['scenes']) for f in data['files'])
    lines = sum(len(s['lines']) for f in data['files'] for s in f['scenes'])
    print('files : %d   scenes: %d   lines: %d   lang: %s%s' % (
        len(data['files']), scenes, lines, data['lang'],
        (' + ' + data['alts'][0]) if data['alts'] else ''))
    print('out   : %s   %d bytes' % (path, os.path.getsize(path)))
    return 0

def cmd_diffbook(a):
    """Render a side-by-side HTML diff of two .scn files (read-only)."""
    import ysc_diff
    out = a.out or os.path.join(HERE, 'out', 'diff.html')
    path, data = ysc_diff.render(a.base, a.edit, out, lang=a.lang,
                                 title=a.title, max_lines=a.max_lines or 0)
    print('scenes : %d   rows: %d   changed: %d   lang: %s' % (
        len(data['scenes']), data['rows'], data['changed'], data['lang']))
    if data.get('cmd_scenes'):
        print('cmds   : %d scene(s) changed their command sequence' % data['cmd_scenes'])
    if data.get('choice_scenes'):
        print('choices: %d scene(s) changed their options' % data['choice_scenes'])
    print('out    : %s   %d bytes' % (path, os.path.getsize(path)))
    return 0


def _render_script(path, scene=None, lang_name=None, commands=False, limit=0):
    _, root = ysc_io.load(path)
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, lang_name)
    out = []
    out.append('# %s   lang=%s   scenes=%d' % (
        os.path.basename(path), codes[li], len(root.get('scenes') or [])))
    n_scene = n_line = 0
    for _, sc in iter_scenes(root):
        label = str(sc.get('label'))
        if scene and scene != label:
            continue
        texts = sc.get('texts') or []
        lines = sc.get('lines') or []
        if scene is None and not texts:
            continue
        out.append('')
        out.append('## %s   texts=%d  lines=%d  firstLine=%s%s' % (
            label, len(texts), len(lines), sc.get('firstLine'),
            '  choice' if sc.get('selects') else ''))
        for pos, item in enumerate(lines):
            if isinstance(item, int):
                if not (1 <= item <= len(texts)):
                    out.append('  ?? line %d refs text #%d' % (pos, item))
                    continue
                sp, tx = text_of(texts[item - 1], li)
                sp = str(sp or '')
                tx = str(tx or '').replace('\r\n', '\n')
                mark = '' if ysc_lang.has_lang(texts[item - 1], li) else '  [~%s]' % codes[li]
                if sp:
                    out.append('【%s】%s%s' % (sp, tx, mark))
                else:
                    out.append(tx + mark)
                n_line += 1
            elif commands:
                out.append('  · ' + _brief_line(item))
        n_scene += 1
        if limit and n_scene >= limit:
            break
    return '\n'.join(out) + '\n', n_scene, n_line, codes[li]


def cmd_script(a):
    """Print a scene as a readable script: dialogue only, or with command markers."""
    if os.path.isdir(a.file):
        outdir = a.outdir or os.path.join(HERE, 'out', 'scripts')
        os.makedirs(outdir, exist_ok=True)
        total_s = total_l = 0
        n = 0
        for path in iter_scn_files(a.file):
            body, ns, nl, _code = _render_script(path, None, a.lang, a.commands, a.limit)
            outp = os.path.join(outdir, os.path.splitext(os.path.basename(path))[0] + '.md')
            _ensure_parent(outp)
            with open(outp, 'w', encoding='utf-8') as f:
                f.write(body)
            total_s += ns
            total_l += nl
            n += 1
        print('files  : %d   scenes: %d   lines: %d' % (n, total_s, total_l))
        print('outdir : %s' % outdir)
        return 0
    body, n_scene, n_line, code = _render_script(a.file, a.scene, a.lang, a.commands, a.limit)
    if a.out:
        _ensure_parent(a.out)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(body)
        print('scenes: %d   lines: %d   written: %s' % (n_scene, n_line, a.out))
    else:
        sys.stdout.write(body)
        print('----')
        print('scenes: %d   lines: %d   lang: %s' % (n_scene, n_line, code))
    return 0

def _walk_assets(obj, out):
    """Collect asset names from an arbitrary PSB value."""
    if isinstance(obj, dict):
        if obj.get('class') == 'stage' or obj.get('class') == 'character':
            rf = (obj.get('redraw') or {}).get('imageFile') if isinstance(obj.get('redraw'), dict) else None
            if isinstance(rf, dict) and rf.get('file'):
                kind = 'char' if obj.get('class') == 'character' else 'bg'
                out[kind].add(str(rf['file']))
        if obj.get('name') == 'bgm':
            rp = obj.get('replay')
            if isinstance(rp, dict) and rp.get('filename'):
                out['bgm'].add(str(rp['filename']))
        for v in obj.values():
            _walk_assets(v, out)
    elif isinstance(obj, list):
        if obj and obj[0] == 'playvoice':
            for i, x in enumerate(obj):
                if x == 'voice' and i + 1 < len(obj) and isinstance(obj[i + 1], str):
                    out['voice'].add(obj[i + 1].split('|')[0])
        for v in obj:
            _walk_assets(v, out)
    elif isinstance(obj, str):
        head = obj.split('|')[0]
        if head.lower().endswith(('.ogg', '.opus', '.wav')):
            out['voice'].add(head)


def _asset_index(kind, name, root):
    """Return the candidate paths for an asset under an extracted root."""
    exts = {'bg': ['.png', '.jpg', '.pna', '.amv'],
            'bgm': ['.opus', '.ogg', '.wav', '.mp3'],
            'char': ['.stand', '.png'],
            'voice': ['.ogg', '.opus']}[kind]
    if kind == 'bg':
        dirs = ['data/bgimage', 'image', 'evimage']
    elif kind == 'bgm':
        dirs = ['data/bgm', 'sound']
    elif kind == 'char':
        dirs = ['fgimage', 'data/fgimage']
    else:
        dirs = ['voice']
    cands = []
    for d in dirs:
        base = os.path.join(root, d.replace('/', os.sep))
        cands.append(os.path.join(base, name))
        for ext in exts:
            cands.append(os.path.join(base, name + ext))
    return cands


def _asset_present(names, kind, name):
    exts = {'bg': ['.png', '.jpg', '.pna', '.amv'],
            'bgm': ['.opus', '.ogg', '.wav', '.mp3'],
            'char': ['.stand', '.png'],
            'voice': ['.ogg', '.opus']}[kind]
    if name in names:
        return True
    return any(name + ext in names for ext in exts)


def _asset_names(root):
    names = set()
    for _dirpath, _dirs, files in os.walk(root):
        for f in files:
            names.add(f)
    return names

def cmd_assets(a):
    """List (and optionally verify) the assets a script refers to."""
    out = {'bg': set(), 'bgm': set(), 'char': set(), 'voice': set()}
    files = list(iter_scn_files(a.path))
    if not files:
        raise SystemExit('no .scn found: %s' % a.path)
    for path in files:
        _p, root = ysc_io.load(path)
        for sc in (root.get('scenes') or []):
            if a.scene and sc.get('label') != a.scene:
                continue
            _walk_assets(sc.get('lines') or [], out)
    if a.json:
        import json as _json
        payload = {'files': len(files),
                   'assets': {k: sorted(v) for k, v in out.items()}}
        if a.check:
            names = _asset_names(a.check)
            payload['missing'] = {k: sorted(n for n in v if not _asset_present(names, k, n))
                                  for k, v in out.items()}
            payload['missing_count'] = sum(len(v) for v in payload['missing'].values())
        print(_json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if a.check and payload.get('missing_count') else 0
    print('files    : %d' % len(files))
    for kind in ('bg', 'bgm', 'char', 'voice'):
        print('%-8s : %d unique' % (kind, len(out[kind])))
    if a.list:
        for kind in ('bg', 'bgm', 'char', 'voice'):
            for name in sorted(out[kind]):
                print('%-5s %s' % (kind, name))
    if a.check:
        names = _asset_names(a.check)
        missing = []
        for kind in ('bg', 'bgm', 'char', 'voice'):
            for name in sorted(out[kind]):
                if not _asset_present(names, kind, name):
                    missing.append((kind, name))
        for kind, name in missing:
            print('MISSING %-5s %s' % (kind, name))
        print('check    : %s   missing: %d' % (a.check, len(missing)))
        return 1 if missing else 0
    return 0

def cmd_stagecat(a):
    """Build a catalog of engine-native stage command samples."""
    import ysc_stagecat
    catalog = ysc_stagecat.collect(a.path)
    print(ysc_stagecat.summary(catalog))
    kinds = [a.kind] if getattr(a, 'kind', None) else sorted(catalog['counts'])
    for cat in kinds:
        first = (catalog['samples'].get(cat) or [{}])[0]
        print('  %-12s %6d   %s' % (cat, catalog['counts'][cat],
                                    (first.get('scene') or '?') + '  ' +
                                    os.path.basename(first.get('file') or '')))
    out = a.out or os.path.join(HERE, 'out', 'stage_samples.json')
    ysc_stagecat.write(catalog, out)
    print('out    : %s   %d bytes' % (out, os.path.getsize(out)))
    return 0
def cmd_find(a):
    """Search dialogue text across one .scn file or a whole directory."""
    pat = a.text
    rx = re.compile(pat) if a.regex else None
    total = shown = files = 0
    lang_name = 'jp'
    for path in iter_scn_files(a.path):
        try:
            _, root = ysc_io.load(path)
        except (SystemExit, OSError) as e:
            print('skip %s (%s)' % (os.path.basename(path), e))
            continue
        files += 1
        codes = ysc_lang.codes(root)
        li = ysc_lang.index_of(root, getattr(a, 'lang', None))
        lang_name = codes[li]
        name = os.path.basename(path)
        for _, sc in iter_scenes(root):
            label = str(sc.get('label'))
            texts = sc.get('texts') or []
            lines = sc.get('lines') or []
            dial = []
            for pos, item in enumerate(lines):
                if not isinstance(item, int) or not (1 <= item <= len(texts)):
                    continue
                sp, tx = text_of(texts[item - 1], li)
                dial.append((pos, item, str(sp or ''), str(tx or '')))
            ctx = getattr(a, 'context', 0) or 0
            for j, (pos, item, sp, tx) in enumerate(dial):
                if a.speaker and a.speaker not in sp:
                    continue
                hit = (rx.search(tx) is not None) if rx is not None else (pat in tx)
                if not hit:
                    continue
                total += 1
                if shown >= a.limit:
                    continue
                if ctx:
                    print('-- %s  %s  hit at pos=%d --' % (name[:30], label[:16], pos))
                    for k in range(max(0, j - ctx), min(len(dial), j + ctx + 1)):
                        p2, i2, s2, t2 = dial[k]
                        mark = '>' if k == j else ' '
                        print('%s pos=%-5d idx=%-4d %-10s %s'
                              % (mark, p2, i2, s2[:10], t2[:70]))
                else:
                    print('%-30s %-16s pos=%-5d idx=%-4d %-10s %s'
                          % (name[:30], label[:16], pos, item, sp[:10], tx[:70]))
                shown += 1
    print('----')
    print('files: %d   hit: %d   showing: %d   lang: %s'
          % (files, total, shown, lang_name))
    return 0


def cmd_diff(a):
    """Semantic diff between two .scn files (same value-tree comparison the gates use)."""
    _, ra = ysc_io.load(a.left)
    _, rb = ysc_io.load(a.right)
    d = ysc_io.diff(ra, rb, limit=a.limit)
    for line in d:
        print(line)
    if not d:
        print('no semantic difference')
    print('----')
    print('diff: %d   left: %s   right: %s' % (len(d), os.path.basename(a.left), os.path.basename(a.right)))
    return 0


def find_scene(root, label):
    for i, sc in iter_scenes(root):
        if str(sc.get('label')) == label:
            return i, sc
    return None, None


def cmd_flow(a):
    """Read-only view of the scene graph: what each scene flows into."""
    _, root = ysc_io.load(a.file)
    self_name = str(root.get('name') or '')
    scenes = list(iter_scenes(root))
    labels = {str(sc.get('label')) for _, sc in scenes}
    shown = edges = cond = dangling = 0
    for _, sc in scenes:
        label = str(sc.get('label'))
        if a.scene and a.scene != label:
            continue
        shown += 1
        nx = [n for n in (sc.get('nexts') or []) if isinstance(n, dict)]
        print('%-16s lines=%-5d texts=%-4d nexts=%d' % (
            label, len(sc.get('lines') or []), len(sc.get('texts') or []), len(nx)))
        for j, n in enumerate(nx):
            edges += 1
            storage = str(n.get('storage') or '')
            target = str(n.get('target') or '')
            ev = n.get('eval')
            local = (not storage) or storage == self_name
            mark = ''
            if ev:
                cond += 1
            if local and target.startswith('*') and target not in labels:
                dangling += 1
                mark = '  <-- dangling'
            where = '' if local else '[%s] ' % storage
            tail = ('  if ' + str(ev)) if ev else ''
            print('  #%-2d -> %s%s%s%s' % (j, where, target, tail, mark))
    print('----')
    print('scenes: %d shown / %d   edges: %d (conditional %d)   dangling: %d'
          % (shown, len(scenes), edges, cond, dangling))
    return 1 if dangling else 0


def cmd_flowdiff(a):
    """Compare two .scn files structurally (scenes / edges / texts / choices)."""
    import ysc_graph
    d = ysc_graph.diff_collect(a.a, a.b)
    diffs = (d['added'] or d['removed'] or d['edge_add'] or d['edge_del']
             or d['changed'] or d['choice_changed'])
    if a.json:
        payload = {
            'added': [{'label': n['label'], 'texts': n['texts'], 'lines': n['lines']}
                      for _, n in d['added']],
            'removed': [{'label': n['label'], 'texts': n['texts'], 'lines': n['lines']}
                        for _, n in d['removed']],
            'edges_added': [list(e) for e in d['edge_add']],
            'edges_removed': [list(e) for e in d['edge_del']],
            'texts_changed': [{'scene': v, 'texts': [ta, tb], 'lines': [la, lb]}
                              for v, ta, tb, la, lb in d['changed']],
            'choices_changed': [{'scene': v, 'old': oa, 'new': ob}
                                for v, oa, ob in d['choice_changed']],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        ysc_graph.render_diff(d, os.path.basename(a.a), os.path.basename(a.b))
    if a.check:
        return 1 if diffs else 0
    return 0

def cmd_graph(a):
    """Draw the scene graph (HTML with inline SVG / Mermaid / Graphviz DOT)."""
    import ysc_graph
    out = a.out
    if out is None:
        outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'out')
        if not os.path.isdir(outdir):
            os.makedirs(outdir)
        out = os.path.join(outdir, 'graph.html')
    ysc_graph.render(a.path, out=out, mermaid_path=a.mermaid, dot_path=a.dot,
                     title=a.title, max_nodes=a.max_nodes,
                     external=not a.no_external,
                     focus=a.focus, depth=a.depth,
                     only_text=a.only_text)
    return 0


def cmd_retarget(a):
    """Redirect a scene transition (edit nexts[j].target / .storage)."""
    ver, enc = read_psb_header(a.file)
    base_root = ysc_io.load(a.file)[1]
    labels = {str(sc.get('label')) for _, sc in iter_scenes(base_root)}
    self_name = str(base_root.get('name') or '')
    obj, root = ysc_io.load(a.file)
    _, scene = find_scene(root, a.scene)
    if scene is None:
        print('no such scene: %s' % a.scene)
        return 2
    if not a.to.startswith('*'):
        raise SystemExit('target must look like *label')
    nx = scene.get('nexts') or []
    hits = [j for j, n in enumerate(nx)
            if isinstance(n, dict) and (a.old is None or str(n.get('target')) == a.old)]
    if not hits:
        print('no nexts entry in %s matches %s' % (a.scene, a.old or '(any)'))
        return 2
    for j in hits:
        nx[j]['target'] = a.to
        if a.storage:
            nx[j]['storage'] = a.storage
    out = a.out or (os.path.splitext(a.file)[0] + '.flow.scn')
    n_bytes = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    d = ysc_io.diff(base_root, back, limit=40)
    allowed = re.compile(r'^\$\.scenes\[\d+\]\.nexts\[\d+\]\.(target|storage): ')
    stray = [x for x in d if not allowed.match(x)]
    print('scene  : %s   entries rewritten: %d' % (a.scene, len(hits)))
    print('target : %s%s' % (a.to, ('   storage=' + a.storage) if a.storage else ''))
    print('out    : %s  %d bytes' % (out, n_bytes))
    print('gate   : %d change(s), %d stray' % (len(d), len(stray)))
    for line in d:
        print('  ' + line)
    if stray:
        print('GATE FAILED: unrelated values changed')
        return 1
    for j in hits:
        st = str(nx[j].get('storage') or '')
        if ((not st) or st == self_name) and a.to not in labels:
            print('warn   : %s is not a label in this file -- expect a dangling jump' % a.to)
    print('verify : reload reads back, %d bytes' % os.path.getsize(out))
    return 0


def iter_scn_files(path):
    if os.path.isdir(path):
        for base, _, files in os.walk(path):
            for f in sorted(files):
                if f.lower().endswith('.scn'):
                    yield os.path.join(base, f)
    else:
        yield path


def cmd_missing(a):
    """Translation coverage: which texts have no <lang> variant yet."""
    lang = getattr(a, 'lang', None) or 'cn'
    files = list(iter_scn_files(a.path))
    if not files:
        raise SystemExit('no .scn files under %s' % a.path)
    tot_all = tot_ok = 0
    listed = 0
    rows = []
    for path in files:
        try:
            _, root = ysc_io.load(path)
        except Exception as exc:
            print('skip %s: %s' % (os.path.basename(path), exc))
            continue
        codes = ysc_lang.codes(root)
        name = os.path.basename(path)
        if lang not in codes:
            print('%-48s no %s (has: %s)' % (name, lang, ' '.join(codes)))
            continue
        li = ysc_lang.index_of(root, lang)
        total = ok = 0
        for _, sc in iter_scenes(root):
            label = str(sc.get('label'))
            if a.scene and a.scene != label:
                continue
            for i, entry in enumerate(sc.get('texts') or []):
                total += 1
                if ysc_lang.has_lang(entry, li):
                    ok += 1
                elif a.limit and listed < a.limit:
                    listed += 1
                    jp = text_of(entry, 0)[1]
                    print('  missing %s idx=%d  jp=%s' % (label, i + 1, str(jp)[:60]))
        tot_all += total
        tot_ok += ok
        pct = (100.0 * ok / total) if total else 0.0
        rows.append((name, total, ok, total - ok, pct))
        print('%-48s texts=%-6d %s=%-6d missing=%-6d %5.1f%%' % (name, total, lang, ok, total - ok, pct))
    pct = (100.0 * tot_ok / tot_all) if tot_all else 0.0
    print('----')
    print('total: %d texts, %d %s, %d missing (%.1f%%)' % (tot_all, tot_ok, lang, tot_all - tot_ok, pct))
    if a.out:
        _ensure_parent(a.out)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write('file,texts,translated,missing,percent\n')
            for row in rows:
                f.write('%s,%d,%d,%d,%.1f\n' % row)
        print('report: %s' % a.out)
    return 0


# --------------------------------------------------------------------------- #
# library level audit
def cmd_audit(a):
    """Walk a directory of .scn files and report structure / coverage / branch problems."""
    files = list(iter_scn_files(a.path))
    if not files:
        raise SystemExit('no .scn files under %s' % a.path)
    lang = getattr(a, 'lang', None)
    tot = {'files': 0, 'bytes': 0, 'scenes': 0, 'texts': 0, 'env': 0, 'choices': 0,
           'dangling': 0, 'selbad': 0, 'selnote': 0, 'empty': 0, 'cov': 0, 'covok': 0,
           'skip': 0}
    problems = 0
    rows = []
    for path in files:
        name = os.path.basename(path)
        size = os.path.getsize(path)
        try:
            _, root = ysc_io.load(path)
        except Exception as exc:
            print('%-30s SKIP %s' % (name, exc))
            tot['skip'] += 1
            continue
        scenes = [sc for _, sc in iter_scenes(root)]
        labels = set(str(sc.get('label')) for sc in scenes)
        selfname = str(root.get('name') or name)
        texts = env = choices = cov = covok = 0
        dangling = []
        selbad = []
        selnote = []
        empty = 0
        for sc in scenes:
            label = str(sc.get('label'))
            lines = sc.get('lines') or []
            if not lines:
                empty += 1
            env += sum(1 for x in lines if ysc_stage.is_envupdate(x))
            ts = sc.get('texts') or []
            texts += len(ts)
            for nxt in (sc.get('nexts') or []):
                st = str(nxt.get('storage') or '')
                tgt = str(nxt.get('target') or '')
                if st in ('', 'None', selfname) and tgt and tgt not in labels:
                    dangling.append('%s->%s' % (label, tgt))
            if sc.get('selects'):
                choices += 1
                for msg in ysc_sel.validate(sc, selnote):
                    selbad.append('%s: %s' % (label, msg))
            if lang and lang in ysc_lang.codes(root):
                li = ysc_lang.index_of(root, lang)
                for entry in ts:
                    cov += 1
                    if ysc_lang.has_lang(entry, li):
                        covok += 1
        bad = len(dangling) + len(selbad)
        problems += bad
        pct = (100.0 * covok / cov) if cov else 0.0
        print('%-30s %7d B  scenes=%-3d texts=%-5d env=%-5d choices=%-3d %s dangling=%-3d sel_bad=%-3d' % (
            name, size, len(scenes), texts, env, choices,
            ('%s=%5.1f%%' % (lang, pct)) if lang else '',
            len(dangling), len(selbad)))
        for msg in dangling[:a.limit]:
            print('    dangling %s' % msg)
        for msg in selbad[:a.limit]:
            print('    selects  %s' % msg)
        for msg in selnote[:a.limit]:
            print('    note     %s' % msg)
        tot['files'] += 1
        tot['bytes'] += size
        tot['scenes'] += len(scenes)
        tot['texts'] += texts
        tot['env'] += env
        tot['choices'] += choices
        tot['dangling'] += len(dangling)
        tot['selbad'] += len(selbad)
        tot['selnote'] += len(selnote)
        tot['empty'] += empty
        tot['cov'] += cov
        tot['covok'] += covok
        rows.append((name, size, len(scenes), texts, env, choices, len(dangling), len(selbad), pct))
    pct = (100.0 * tot['covok'] / tot['cov']) if tot['cov'] else 0.0
    print('----')
    print('files   : %d scanned, %d skipped, %.1f MB' % (tot['files'], tot['skip'], tot['bytes'] / 1048576.0))
    print('scenes  : %d (%d empty)' % (tot['scenes'], tot['empty']))
    print('texts   : %d   envupdate lines: %d   choice scenes: %d' % (tot['texts'], tot['env'], tot['choices']))
    if lang:
        print('coverage: %s %d/%d (%.1f%%)' % (lang, tot['covok'], tot['cov'], pct))
    print('problems: %d dangling next(s), %d selects violation(s)'
          % (tot['dangling'], tot['selbad']))
    if tot['selnote']:
        print('notes   : %d legacy select scene(s) skipped prefix checks' % tot['selnote'])
    if a.out:
        _ensure_parent(a.out)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write('file,bytes,scenes,texts,envupdate,choice_scenes,dangling,selects_bad,coverage_pct\n')
            for row in rows:
                f.write('%s,%d,%d,%d,%d,%d,%d,%d,%.1f\n' % row)
        print('report  : %s' % a.out)
    return 0 if problems == 0 else 1



def cmd_check(a):
    """Strict per-file validation: structure, text refs, spCount, selects, llmap."""
    if os.path.isdir(a.file):
        import glob as _glob
        import json as _json
        import subprocess as _sp
        files = sorted(_glob.glob(os.path.join(a.file, '*.scn')))
        if not files:
            raise SystemExit('no .scn under %s' % a.file)
        results = []
        for path in files:
            cp = _sp.run([sys.executable, os.path.abspath(__file__), 'check', path,
                          '--json', '--limit', str(a.limit)],
                         capture_output=True, text=True, encoding='utf-8', errors='replace')
            try:
                results.append(_json.loads(cp.stdout))
            except ValueError:
                results.append({'file': path, 'ok': False,
                                'problems': [{'scene': '', 'message': 'check crashed: '
                                              + (cp.stderr or '').strip()[-200:]}],
                                'infos': []})
        bad = [r for r in results if not r['ok']]
        if a.json:
            print(_json.dumps({'files': len(files), 'failed': len(bad), 'results': results},
                              ensure_ascii=False, indent=2))
            return 1 if bad else 0
        for r in bad:
            print('%-20s %d problem(s)' % (os.path.basename(r['file']), len(r['problems'])))
            for p in r['problems'][:a.limit]:
                print('    %-16s %s' % (p['scene'], p['message']))
        print('----')
        if bad:
            print('files  : %d   problems in %d file(s)' % (len(files), len(bad)))
            return 1
        print('files  : %d   all clean' % len(files))
        return 0
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    name = str(root.get('name') or os.path.basename(a.file))
    languages = [str(x) for x in (root.get('languages') or [])]
    scenes = list(iter_scenes(root))
    labels = [str(sc.get('label')) for _, sc in scenes]
    problems = []          # (scene, message)
    infos = []

    # file level
    if len(set(labels)) != len(labels):
        seen = set()
        for lab in labels:
            if lab in seen:
                problems.append(('', 'duplicate scene label %s' % lab))
            seen.add(lab)
    for i, lab in enumerate(labels):
        if not lab or lab in ('None', ''):
            problems.append(('scene#%d' % i, 'scene has no label'))
    nl = len(languages) + 1 if languages else 1
    llmaps = root.get('llmap') or []
    if languages and len(llmaps) != len(languages):
        problems.append(('', 'llmap has %d language maps, languages lists %d'
                         % (len(llmaps), len(languages))))

    tot_texts = tot_env = tot_choices = 0
    prev_first = None
    for i, sc in scenes:
        lab = str(sc.get('label'))
        lines = sc.get('lines') or []
        texts = sc.get('texts') or []
        tot_texts += len(texts)
        if not isinstance(lines, list):
            problems.append((lab, 'lines is not a list'))
            continue
        # text variants
        for k, entry in enumerate(texts):
            vs = ysc_lang.variants(entry)
            if vs is None:
                problems.append((lab, 'text #%d has no language variants' % (k + 1)))
            elif len(vs) != nl:
                if a.strict:
                    problems.append((lab, 'text #%d has %d variant(s), expected %d'
                                     % (k + 1, len(vs), nl)))
                else:
                    infos.append((lab, 'text #%d has %d variant(s), expected %d'
                                  % (k + 1, len(vs), nl)))
            else:
                have = sum(1 for v in vs if len(v) > 1 and isinstance(v[1], str) and v[1])
                if have == 0:
                    problems.append((lab, 'text #%d is empty in every language' % (k + 1)))
        # lines: text refs, spCount, firstLine
        sp = 0
        first_global = None
        for li, item in enumerate(lines):
            if ysc_stage.is_envupdate(item):
                tot_env += 1
                continue
            if isinstance(item, int):
                if not (1 <= item <= len(texts)):
                    problems.append((lab, 'line %d refs text #%d (only %d texts)'
                                     % (li, item, len(texts))))
                continue
            if ysc_stage.is_text_line(item):
                # item[0] is a file-wide display slot id: not an index into `texts`
                # and not bounded by spCount; only bare int lines reference texts.
                sp += 1
                if not isinstance(item[0], int) or item[0] < 1:
                    problems.append((lab, 'line %d has a bad display slot %r'
                                     % (li, item[0])))
        if isinstance(sc.get('spCount'), int) and sc['spCount'] != sp:
            problems.append((lab, 'spCount %d != %d displayed text line(s)'
                             % (sc['spCount'], sp)))
        # firstLine: file-wide script line number, non-decreasing across scenes
        fl = sc.get('firstLine')
        if isinstance(fl, int):
            if prev_first is not None and fl < prev_first:
                problems.append((lab, 'firstLine %d goes backwards (previous scene at %d)'
                                 % (fl, prev_first)))
            prev_first = fl
        # selectInfo
        si = sc.get('selectInfo')
        if isinstance(si, dict) and '_line' in si:
            # _line is a file-wide script line number, not an index into this scene
            ln = si['_line']
            if not isinstance(ln, int) or ln < 0:
                problems.append((lab, "selectInfo._line %r looks invalid" % (ln,)))
            elif isinstance(fl, int) and ln != fl:
                infos.append((lab, 'selectInfo._line %d != firstLine %d (save/backlog position)'
                              % (ln, fl)))
        # nexts
        for nxt in (sc.get('nexts') or []):
            st = str(nxt.get('storage') or '')
            tgt = str(nxt.get('target') or '')
            external = st not in ('', 'None', name)
            if external:
                continue
            if not tgt:
                # type 1 with no target is the engine's "normal end" marker
                if int(nxt.get('type') or 0) != 1:
                    problems.append((lab, 'next has no target (broken link)'))
                continue
            if tgt not in labels:
                problems.append((lab, 'next -> %s (no such scene)' % tgt))
        # selects
        if sc.get('selects'):
            tot_choices += 1
            notes = []
            for msg in ysc_sel.validate(sc, notes):
                problems.append((lab, 'selects: %s' % msg))
            for n in notes:
                infos.append((lab, '%s' % n))
            for opt in sc['selects']:
                tgt = str(opt.get('target') or '')
                st = str(opt.get('storage') or '')
                if st in ('', 'None', name) and tgt not in labels:
                    problems.append((lab, 'option %r -> %s (no such scene)'
                                     % (str(opt.get('text'))[:16], tgt)))
    # llmap sanity
    for j, m in enumerate(llmaps):
        if not isinstance(m, dict):
            problems.append(('', 'llmap[%d] is not a dict' % j))
            continue
        for lab, seq in m.items():
            if lab == 'name':
                continue
            sc = None
            for _, s in scenes:
                if str(s.get('label')) == str(lab):
                    sc = s
                    break
            if sc is None:
                infos.append(('', 'llmap[%d] names a scene not in this file: %s' % (j, lab)))
                continue
            want = len(sc.get('texts') or [])
            if not isinstance(seq, list):
                problems.append(('', 'llmap[%d][%s] is not a list' % (j, lab)))
            elif want and len(seq) != want:
                infos.append(('', 'llmap[%d][%s] has %d entries, scene has %d text(s)'
                              '  (text added/removed without rewriting llmap)' % (j, lab, len(seq), want)))

    if a.json:
        import json
        print(json.dumps({
            'file': a.file,
            'name': name,
            'version': ver,
            'encrypted': enc,
            'languages': ['jp'] + languages,
            'llmap': len(llmaps),
            'scenes': len(scenes),
            'texts': tot_texts,
            'envupdate': tot_env,
            'choice_scenes': tot_choices,
            'ok': not problems,
            'problems': [{'scene': s, 'message': m} for s, m in problems],
            'infos': [{'scene': s, 'message': m} for s, m in infos],
        }, ensure_ascii=False, indent=2))
        return 0 if not problems else 1
    print('file      : %s' % a.file)
    print('psb       : version=%d encrypted=%d  name=%s' % (ver, enc, name))
    print('languages : %s   llmap: %d map(s)' % (
        ('jp' + ('' if not languages else ', ' + ', '.join(languages))),
        len(llmaps)))
    print('scenes    : %d  texts: %d  envupdate: %d  choice scenes: %d'
          % (len(scenes), tot_texts, tot_env, tot_choices))
    for sc_lab, msg in infos[:a.limit]:
        print('  info    %-16s %s' % (sc_lab, msg))
    for sc_lab, msg in problems[:a.limit]:
        print('  PROBLEM %-16s %s' % (sc_lab, msg))
    if problems:
        print('----')
        print('%d problem(s); the file will load, but the engine may stop or misplay there'
              % len(problems))
        return 1
    print('----')
    print('OK: no structural problem found')
    return 0




def cmd_roundtrip(a):
    """Verify unplay -> play round-trip fidelity on a file or a directory."""
    import glob
    import ysc_play
    if os.path.isdir(a.path):
        files = sorted(glob.glob(os.path.join(a.path, '*.scn')))
    else:
        files = [a.path]
    if not files:
        raise SystemExit('no .scn under %s' % a.path)
    checked = bad = 0
    reports = []
    for path in files:
        if checked >= a.limit:
            break
        _, root = ysc_io.load(path)
        for sc in root.get('scenes') or []:
            if checked >= a.limit:
                break
            has_next = any(n.get('target') for n in (sc.get('nexts') or []))
            if not (sc.get('texts') or []) and not (sc.get('selects') or []) and not has_next:
                continue
            checked += 1
            problems, _stats = ysc_play.roundtrip_problems(root, sc, lang=a.lang)
            if problems:
                bad += 1
                reports.append('%s %s: %s' % (os.path.basename(path), sc.get('label'),
                                               '; '.join(problems[:2])))
    for line in reports[:a.show]:
        print('  ' + line)
    print('files  : %d   scenes: %d   mismatches: %d' % (len(files), checked, bad))
    return 1 if bad else 0

def _plain_of(raw):
    s = raw
    if s.startswith('%n;'):
        s = s[3:]
    return s


def cmd_settext(a):
    ver, enc = read_psb_header(a.file)
    obj, root = ysc_io.load(a.file)
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, getattr(a, 'lang', None))
    target = None
    for _, sc in iter_scenes(root):
        if str(sc.get('label')) == a.scene:
            target = sc
            break
    if target is None:
        print('no such scene: %s' % a.scene)
        return 2
    texts = target.get('texts') or []
    if not (1 <= a.idx <= len(texts)):
        print('text index out of range 1..%d' % len(texts))
        return 2
    entry = texts[a.idx - 1]
    vs = ysc_lang.variants(entry)
    if vs is None:
        print('text #%d has no language variants' % a.idx)
        return 3
    if not (0 <= li < len(vs)):
        print('language %s missing on text #%d (entry has %d variant(s))' % (codes[li], a.idx, len(vs)))
        return 3
    old = ysc_lang.get_text(entry, li, fallback=False)
    base = ysc_io.load(a.file)[1]
    texts[a.idx - 1] = ysc_lang.set_text(entry, li, a.text)
    out = a.out or (os.path.splitext(a.file)[0] + '.edit.scn')
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    d = ysc_io.diff(base, back, limit=20)
    allowed = re.compile(r'^\$\.scenes\[\d+\]\.texts\[\d+\]\[1\]\[%d\]\[\d+\]: ' % li)
    stray = [x for x in d if not allowed.match(x)]
    leaks = ysc_lang.guard(base, back, li)
    print('scene   : %s  text #%d' % (a.scene, a.idx))
    print('language: %s (variant %d of %s)' % (codes[li], li, ' / '.join(codes)))
    print('before  : %s' % str(old)[:100])
    print('after   : %s' % str(a.text)[:100])
    print('out     : %s  %d bytes' % (out, n))
    print('gate    : %d change(s) vs base, %d stray' % (len(d), len(stray)))
    for line in d:
        print('  ' + line)
    ok = not stray and not leaks
    if leaks:
        print('ISOLATION FAILED (other languages changed):')
        for line in leaks:
            print('  ' + line)
    else:
        print('isolation: OK (%s untouched)' % ', '.join(c for i, c in enumerate(codes) if i != li))
    return 0 if ok else 1



def cmd_replace(a):
    """Replace text occurrences across a file (or one scene), language aware."""
    ver, enc = read_psb_header(a.file)
    base = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, getattr(a, 'lang', None))
    hits = []
    scenes = set()
    for _, sc in iter_scenes(root):
        lab = str(sc.get('label'))
        if a.scene and a.scene != lab:
            continue
        texts = sc.get('texts') or []
        for i, entry in enumerate(texts):
            vs = ysc_lang.variants(entry)
            if vs is None or not (0 <= li < len(vs)):
                continue
            old = ysc_lang.get_text(entry, li, fallback=False)
            if not isinstance(old, str) or not old:
                continue
            if a.exact:
                if old != a.old:
                    continue
                new = a.new
            else:
                if a.old not in old:
                    continue
                new = old.replace(a.old, a.new)
            if new == old:
                continue
            texts[i] = ysc_lang.set_text(entry, li, new)
            hits.append((lab, i + 1, old, new))
            scenes.add(lab)
    print('replace : %r -> %r  (%s)' % (a.old, a.new, 'whole line' if a.exact else 'substring'))
    print('scope   : %s' % (a.scene or 'every scene'))
    print('language: %s (variant %d of %s)' % (codes[li], li, ' / '.join(codes)))
    for lab, idx, old, new in hits[:a.limit]:
        print('  %-16s #%-4d %s' % (lab, idx, str(old)[:60]))
        print('  %-16s       -> %s' % ('', str(new)[:60]))
    if len(hits) > a.limit:
        print('  ... %d more' % (len(hits) - a.limit))
    print('matched : %d text(s) in %d scene(s)' % (len(hits), len(scenes)))
    if not hits:
        return 3
    if a.dry_run:
        print('dry run : no file written')
        return 0
    out = a.out or (os.path.splitext(a.file)[0] + '.edit.scn')
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    d = ysc_io.diff(base, back, limit=10 ** 9)
    allowed = re.compile(r'^\$\.scenes\[\d+\]\.texts\[\d+\]\[1\]\[%d\]\[\d+\]: ' % li)
    stray = [x for x in d if not allowed.match(x)]
    leaks = ysc_lang.guard(base, back, li)
    print('out     : %s  %d bytes' % (out, n))
    print('gate    : %d change(s) vs base, %d stray' % (len(d), len(stray)))
    for line in stray[:a.limit]:
        print('  STRAY ' + line)
    ok = not stray and not leaks
    if leaks:
        print('ISOLATION FAILED (other languages changed):')
        for line in leaks[:a.limit]:
            print('  ' + line)
    else:
        print('isolation: OK (%s untouched)' % ', '.join(c for i, c in enumerate(codes) if i != li))
    return 0 if ok else 1

def _kv_of(cmd):
    """Turn ['playvoice','tag',v,'key',v,...] into a dict of the key/value tail."""
    out = {}
    tail = list(cmd[1:])
    for i in range(0, len(tail) - 1, 2):
        k = tail[i]
        if isinstance(k, str):
            out[k] = tail[i + 1]
    return out


def cmd_voice(a):
    """List playvoice commands with their file, speaker and the line above them."""
    root = ysc_io.load(a.file)[1]
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, getattr(a, 'lang', None))
    total = 0
    shown = 0
    files = set()
    orphan = 0
    for _, sc in iter_scenes(root):
        lab = str(sc.get('label'))
        if a.scene and a.scene != lab:
            continue
        texts = sc.get('texts') or []
        lines = sc.get('lines') or []
        last_idx = 0
        for pos, ln in enumerate(lines):
            if isinstance(ln, int):
                if 1 <= ln <= len(texts):
                    last_idx = ln
                continue
            if not (isinstance(ln, (list, tuple)) and ln and ln[0] == 'playvoice'):
                continue
            info = _kv_of(ln)
            voice = info.get('voice') or ''
            name = info.get('name') or ''
            kind = info.get('type')
            stem = str(voice).split('|')[0]
            files.add(stem)
            total += 1
            text = ''
            if last_idx and last_idx <= len(texts):
                text = str(ysc_lang.get_text(texts[last_idx - 1], li))
            if not text:
                orphan += 1
            if shown < a.limit:
                print('%-16s line#%-4d %-34s %-14s %s'
                      % (lab, pos + 1, stem, ('type ' + str(kind)) if kind is not None else '',
                         text[:44] or '(no text above)'))
                if name:
                    print('%-16s         speaker: %s' % ('', name))
                shown += 1
    print('----')
    print('file     : %s' % a.file)
    print('language : %s' % codes[li])
    print('playvoice: %d command(s), %d distinct voice file(s), %d without text above'
          % (total, len(files), orphan))
    if shown < total:
        print('shown    : %d (use --limit to see more)' % shown)
    return 0


def cmd_voiceref(a):
    """Point playvoice lines at another audio name (custom voice replacement)."""
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    _, base = ysc_io.load(a.file)
    only = None
    if a.scene:
        found = None
        for i, sc in iter_scenes(root):
            if str(sc.get('label')) == a.scene:
                found = i
                only = sc
                break
        if only is None:
            print('no such scene: %s' % a.scene)
            return 2
    changed = 0
    seen = 0
    spans = []
    for si, sc in iter_scenes(root):
        lab = str(sc.get('label'))
        if a.scene and lab != a.scene:
            continue
        lines = sc.get('lines') or []
        for pos, ln in enumerate(lines):
            if not (isinstance(ln, list) and ln and ln[0] == 'playvoice'):
                continue
            seen += 1
            if a.line is not None and not a.line_all_scenes and only is not None and pos != a.line:
                continue
            idx = None
            for k in range(len(ln) - 1):
                if ln[k] == 'voice':
                    idx = k + 1
                    break
            if idx is None or not isinstance(ln[idx], str):
                continue
            voice = ln[idx]
            stem, sep, bus = voice.partition('|')
            if a.old and a.old not in stem:
                continue
            new = a.new if '|' in a.new else a.new + (sep + bus if sep else '')
            if new == voice:
                continue
            ln[idx] = new
            lines[pos] = ln
            changed += 1
            spans.append((si, pos, idx))
            if not a.dry_run:
                print('%-16s line#%-4d %s -> %s' % (lab, pos + 1, voice, new))
    print('----')
    print('source : %s' % a.file)
    print('scanned: %d playvoice command(s), %d changed%s'
          % (seen, changed, '  (dry run)' if a.dry_run else ''))
    if not changed:
        print('nothing changed: no playvoice matched')
        return 2 if not a.dry_run else 0
    if a.dry_run:
        return 0
    allowed = []
    for si, pos, idx in spans:
        allowed.append(r'^\$\.scenes\[%d\]\.lines\[%d\]\[%d\]' % (si, pos, idx))
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.voice.scn')
    return rc


def cmd_addvoice(a):
    """Attach a playvoice command to one text line of a scene (new dialogue needs new audio)."""
    import copy
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    _, base = ysc_io.load(a.file)
    scene = None
    for _, sc in iter_scenes(root):
        if str(sc.get('label')) == a.scene:
            scene = sc
            break
    if scene is None:
        print('no such scene: %s' % a.scene)
        return 2
    lines = scene.setdefault('lines', [])
    texts = scene.get('texts') or []
    if not (1 <= a.idx <= len(texts)):
        print('text index out of range 1..%d' % len(texts))
        return 2
    anchor = None
    for pos, ln in enumerate(lines):
        if isinstance(ln, int) and ln == a.idx:
            anchor = pos
            break
    if anchor is None:
        print('no bare int showing text #%d in %s (addline it first, or pass --line)' % (a.idx, a.scene))
        return 2
    tmpl = None
    for _, sc in iter_scenes(root):
        for ln in sc.get('lines') or []:
            if isinstance(ln, list) and ln and ln[0] == 'playvoice':
                tmpl = ln
                break
        if tmpl is not None:
            break
    if tmpl is None:
        print('no playvoice command anywhere in %s to copy the shape from' % a.file)
        return 2
    cmd = copy.deepcopy(tmpl)
    cmd[1:-1] = []
    tail = ['loop', 0]
    if a.speaker:
        tail += ['name', a.speaker]
    tail += ['type', a.type if a.type is not None else 1]
    voice = a.voice if '|' in a.voice else a.voice + '|' + a.bus
    tail += ['voice', voice]
    cmd = [tmpl[0]] + tail
    pos = anchor + 1
    for k, ln in enumerate(lines):
        if isinstance(ln, int) and ln == a.idx:
            pos = k + 1
    lines.insert(pos, cmd)
    print('scene  : %s' % a.scene)
    print('voice  : %s  attached to text #%d' % (voice, a.idx))
    print('insert : line %d (right after the bare int that shows the text)' % pos)
    allowed = [r'^\$\.scenes\[\d+\]\.lines\[\d+\]', r'^\$\.scenes\[\d+\]\.lines: len ']
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.voice.scn')
    return rc


def _lang_targets(root, spec):
    """'all' -> None (every language), 'none' -> [], else a comma list of codes."""
    if spec in (None, '', 'all', '*'):
        return None
    if spec in ('none', '-'):
        return []
    out = []
    for token in str(spec).replace(';', ',').split(','):
        token = token.strip()
        if token:
            out.append(ysc_lang.index_of(root, token))
    return out


def _llmap_after_edit(root, label, kind, idx=0):
    """Keep root['llmap'] stream positions aligned with a text edit.

    llmap values are global text-stream offsets: every text occupies three
    units and later scenes continue after earlier ones. Deleting text #idx
    removes its entry and pulls every later position back by 3; appending a
    text adds an entry 3 past the scene's last one and pushes later scenes
    forward by 3. Returns the number of positions touched (0 when the file has
    no llmap entry for the scene, e.g. scenes made by newscene).
    """
    maps = root.get('llmap') or []
    scenes = root.get('scenes') or []
    labels = [str(s.get('label')) for s in scenes]
    try:
        at = labels.index(label)
    except ValueError:
        return 0
    moved = 0
    for m in maps:
        if not isinstance(m, dict):
            continue
        if kind == 'delete':
            for k, lab in enumerate(labels):
                seq = m.get(lab)
                if not isinstance(seq, list):
                    continue
                if k == at:
                    if 0 <= idx - 1 < len(seq):
                        del seq[idx - 1]
                    for j in range(max(0, idx - 1), len(seq)):
                        seq[j] -= 3
                        moved += 1
                elif k > at:
                    for j in range(len(seq)):
                        seq[j] -= 3
                        moved += 1
        else:
            seq = m.get(label)
            if isinstance(seq, list) and seq:
                seq.append(seq[-1] + 3)
                moved += 1
            for k, lab in enumerate(labels):
                if k <= at:
                    continue
                other = m.get(lab)
                if isinstance(other, list):
                    for j in range(len(other)):
                        other[j] += 3
                        moved += 1
    return moved


def cmd_addline(a):
    import copy
    ver, enc = read_psb_header(a.file)
    obj, root = ysc_io.load(a.file)
    codes = ysc_lang.codes(root)
    li = ysc_lang.index_of(root, getattr(a, 'lang', None))
    target = None
    for _, sc in iter_scenes(root):
        if str(sc.get('label')) == a.scene:
            target = sc
            break
    if target is None:
        print('no such scene: %s' % a.scene)
        return 2
    texts = target.setdefault('texts', [])
    lines = target.setdefault('lines', [])
    if not (1 <= a.idx <= len(texts)):
        print('text index out of range 1..%d' % len(texts))
        return 2
    tmpl = copy.deepcopy(texts[a.idx - 1])
    tmpl[0] = a.speaker if a.speaker is not None else tmpl[0]
    tmpl = ysc_lang.set_text(tmpl, li, a.text)
    targets = _lang_targets(root, getattr(a, 'fill', 'all'))
    if targets is None:
        targets = list(range(len(codes)))
    tmpl = ysc_lang.fill_languages(tmpl, a.text, targets, total=len(codes))
    filled = [codes[t] for t in targets if 0 <= t < len(codes)]
    stale = [codes[i] for i in range(len(codes))
             if i not in targets and ysc_lang.has_lang(tmpl, i)
             and ysc_lang.get_text(tmpl, i, fallback=False) != a.text]
    texts.append(tmpl)
    new_idx = len(texts)
    lm_moved = _llmap_after_edit(root, a.scene, 'append')
    pos = None
    for i, item in enumerate(lines):
        # Only bare ints are text refs; the int-first lists are display records
        # whose first element is a slot id (not an index into `texts`).
        if isinstance(item, int) and item == a.idx:
            pos = i
            break
    tail = None
    if pos is None:
        # Scenes built by "newscene" only carry the opening display record and no
        # bare int at all. A bare int on its own does show a text (probed in game:
        # [record, bare 2] plays text #1 then text #2), so append one after the
        # last display record instead of refusing.
        for i, item in enumerate(lines):
            if isinstance(item, int) or (isinstance(item, list) and item and isinstance(item[0], int)):
                tail = i
        if tail is None:
            print('text #%d has no display site in scene %s' % (a.idx, a.scene))
            print('  (scene has neither bare ints nor display records)')
            return 2
        lines.insert(tail + 1, new_idx)
    else:
        lines.insert(pos + 1, new_idx)
    out = a.out or (os.path.splitext(a.file)[0] + '.add.scn')
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    d = ysc_io.diff(root, back, limit=10)
    print('scene  : %s' % a.scene)
    print('langs  : %s written (--fill %s)' % (', '.join(filled) or 'none',
                                               getattr(a, 'fill', 'all')))
    if lm_moved:
        print('llmap  : %d stream position(s) shifted (+3)' % lm_moved)
    if stale:
        print('warn   : %s still hold the template text (use --fill all)'
              % ', '.join(stale))
    if tail is None:
        print('insert : texts #%d (from template #%d) after bare int at pos %d' % (new_idx, a.idx, pos))
    else:
        print('insert : texts #%d (from template #%d) after the last display record at pos %d' % (
            new_idx, a.idx, tail))
        print('         (scene had no bare int: the appended bare int is what shows the text)')
    print('out    : %s  %d bytes' % (out, n))
    print('gate   : %d diff(s) after re-read' % len(d))
    for line in d:
        print('  ' + line)
    return 0 if not d else 1




def cmd_delline(a):
    """Remove a bare-int reference so a text line stops playing.

    The texts entry stays behind as dead data (like the YSP `delete` op) so that
    no other index shifts; call `check` afterwards to confirm the file still
    validates.
    """
    ver, enc = read_psb_header(a.file)
    base = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    if find_scene(root, a.scene)[1] is None:
        print('no such scene: %s' % a.scene)
        return 2
    _, sc = find_scene(root, a.scene)
    texts = sc.get('texts') or []
    lines = sc.get('lines') or []
    if not (1 <= a.idx <= len(texts)):
        print('text index out of range 1..%d' % len(texts))
        return 2
    hits = [j for j, it in enumerate(lines) if isinstance(it, int) and it == a.idx]
    if not hits:
        print('text #%d has no bare int reference in %s' % (a.idx, a.scene))
        print('  (display records [slot, env] are not text refs; loop may play it)')
        return 2
    if len(hits) > 1 and not a.all:
        print('text #%d is referenced %d times (lines %s)' % (
            a.idx, len(hits), ', '.join(str(h + 1) for h in hits[:8])))
        print('  pass --all to drop every reference')
        return 2
    drop = hits if a.all else hits[:1]
    for j in reversed(drop):
        del lines[j]
    print('scene  : %s' % a.scene)
    print('drop   : texts #%d  (%d ref(s), %d line(s) left)' % (a.idx, len(drop), len(lines)))
    print('kept   : texts entry left in place (no index shift)')
    if a.dry_run:
        print('dry run: no file written')
        return 0
    out, rc = _finish_edit(a, base, root, ver, enc,
                           [r'^\$\.scenes\[\d+\]\.lines'], '.del.scn')
    print('next   : python ysc.py check %s' % out)
    return rc


def cmd_deltext(a):
    """Remove one texts entry and every bare-int reference to it.

    Unlike `delline` (which keeps the entry as dead data to avoid index shifts)
    this is a real deletion: later bare ints are decremented so playback keeps
    every other line. Display records [slot, env] are not text refs and are left
    alone; run `check` afterwards to confirm the file still validates.
    """
    ver, enc = read_psb_header(a.file)
    base = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    _, sc = find_scene(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return 2
    texts = sc.get('texts') or []
    lines = sc.get('lines') or []
    if not (1 <= a.idx <= len(texts)):
        print('text index out of range 1..%d' % len(texts))
        return 2
    refs = sum(1 for it in lines if isinstance(it, int) and it == a.idx)
    new_lines = []
    shifted = 0
    for it in lines:
        if isinstance(it, int):
            if it == a.idx:
                continue
            if it > a.idx:
                it -= 1
                shifted += 1
        new_lines.append(it)
    del texts[a.idx - 1]
    sc['lines'] = new_lines
    lm_moved = _llmap_after_edit(root, a.scene, 'delete', a.idx)
    print('scene  : %s' % a.scene)
    print('remove : texts #%d  (%d ref(s) dropped, %d later ref(s) shifted)' % (
        a.idx, refs, shifted))
    print('count  : texts %d -> %d, lines %d -> %d' % (
        len(texts) + 1, len(texts), len(lines), len(new_lines)))
    if lm_moved:
        print('llmap  : %d stream position(s) shifted (-3)' % lm_moved)
    if a.dry_run:
        print('dry run: no file written')
        return 0
    out, rc = _finish_edit(a, base, root, ver, enc,
                           [r'^\$\.scenes\[\d+\]\.texts',
                            r'^\$\.scenes\[\d+\]\.lines',
                            r'^\$\.llmap'], '.deltext.scn')
    print('next   : python ysc.py check %s' % out)
    return rc


def cmd_filllang(a):
    """Copy one language into the others (whole file or one scene)."""
    ver, enc = read_psb_header(a.file)
    base = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    codes = ysc_lang.codes(root)
    src = ysc_lang.index_of(root, a.src)
    targets = _lang_targets(root, a.to)
    if targets is None:
        targets = list(range(len(codes)))
    targets = [t for t in targets if t != src and 0 <= t < len(codes)]
    if not targets:
        print('nothing to do: --to %r after removing --from %s' % (a.to, codes[src]))
        return 2
    changed = scanned = skipped = stale = 0
    hit_scenes = 0
    for sc in root.get('scenes') or []:
        if not isinstance(sc, dict):
            continue
        if a.scene and str(sc.get('label')) != a.scene:
            continue
        if not sc.get('texts'):
            continue
        hit_scenes += 1
        for j, entry in enumerate(sc.get('texts') or []):
            text = ysc_lang.get_text(entry, src, fallback=False)
            if not isinstance(text, str) or not text.strip():
                continue
            scanned += 1
            touched = False
            for t in targets:
                if a.only_missing and ysc_lang.has_lang(entry, t):
                    skipped += 1
                    if ysc_lang.get_text(entry, t, fallback=False) != text:
                        stale += 1
                    continue
                if ysc_lang.get_text(entry, t, fallback=False) == text:
                    continue
                entry = ysc_lang.fill_languages(entry, text, [t], total=len(codes))
                touched = True
                changed += 1
            if touched:
                sc['texts'][j] = entry
    print('scene  : %s' % (a.scene or '(whole file)  %d scene(s)' % hit_scenes))
    print('copy   : %s -> %s' % (codes[src], ', '.join(codes[t] for t in targets)))
    print('texts  : %d with %s source, %d write(s), %d skipped (already had text)'
          % (scanned, codes[src], changed, skipped))
    if stale:
        print('stale  : %d skipped variant(s) still differ from %s'
              ' (drop --only-missing to overwrite them)' % (stale, codes[src]))
    if a.dry_run:
        print('dry-run: nothing written')
        return 0
    if changed > 50 and not a.scene and not a.bulk:
        print('refuse : %d write(s) across the whole file would overwrite existing'
              ' translations' % changed)
        print('         re-run with --bulk to confirm, or scope it with --scene L')
        return 2
    if not changed:
        print('out    : unchanged (nothing to write)')
        return 0
    allowed = [r'^\$\.scenes\[\d+\]\.texts\[\d+\]']
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.filllang.scn')
    print('verify : reload reads back, languages %s'
          % ' / '.join(ysc_lang.codes(ysc_io.load(out)[1])))
    return rc

# --------------------------------------------------------------------------- #
# spreadsheet round-trip: export one language to TSV, translate outside, import
_TSV_MAGIC = '# ysc-tsv 1'
_TSV_COLS = ['scene', 'pos', 'idx', 'speaker', 'text']
_TSV_UNESC = {'n': '\n', 'r': '\r', 't': '\t', '\\': '\\'}


def _tsv_escape(value):
    s = '' if value is None else str(value)
    return (s.replace('\\', '\\\\').replace('\t', '\\t')
            .replace('\r', '\\r').replace('\n', '\\n'))


def _tsv_unescape(value):
    s = '' if value is None else str(value)
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s):
            out.append(_TSV_UNESC.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _display_lines(sc):
    """[(pos, idx)] display records of one scene, in play order."""
    rows = []
    texts = sc.get('texts') or []
    for pos, item in enumerate(sc.get('lines') or []):
        if isinstance(item, int) and 1 <= item <= len(texts):
            rows.append((pos, item))
    return rows


def _dump_lang_to_tsv(scn_path, out, scene=None, lang_name=None, all_texts=False):
    _, root = ysc_io.load(scn_path)
    codes = ysc_lang.codes(root)
    name = lang_name or ('cn' if 'cn' in codes else None)
    li = ysc_lang.index_of(root, name)
    rows = []
    hit_scenes = 0
    for _, sc in iter_scenes(root):
        label = str(sc.get('label'))
        if scene and scene != label:
            continue
        hit_scenes += 1
        texts = sc.get('texts') or []
        pairs = sorted(_display_lines(sc))
        if all_texts:
            seen = {idx for _, idx in pairs}
            pairs.extend(((-1, j) for j in range(1, len(texts) + 1) if j not in seen))
        for pos, idx in pairs:
            entry = texts[idx - 1]
            speaker, text = text_of(entry, li)
            rows.append((label, pos, idx, speaker, text))
    _ensure_parent(out)
    with open(out, 'w', encoding='utf-8-sig', newline='') as f:
        f.write('%s\tfile=%s\tlang=%s\trows=%d\tscenes=%d\n'
                % (_TSV_MAGIC, os.path.basename(scn_path), codes[li], len(rows), hit_scenes))
        f.write('\t'.join(_TSV_COLS) + '\n')
        for label, pos, idx, speaker, text in rows:
            f.write('\t'.join([_tsv_escape(label), str(pos), str(idx),
                               _tsv_escape(speaker), _tsv_escape(text)]) + '\n')
    return codes[li], hit_scenes, len(rows)


def cmd_export(a):
    """Dump one language to TSV (Excel / text editor friendly) for translation."""
    if a.outdir:
        import glob
        files = sorted(glob.glob(os.path.join(a.file, '*.scn')))
        if not files:
            raise SystemExit('no .scn under %s' % a.file)
        os.makedirs(a.outdir, exist_ok=True)
        total_rows = 0
        for path in files:
            out = os.path.join(a.outdir, os.path.splitext(os.path.basename(path))[0] + '.tsv')
            _code, _scenes, nrows = _dump_lang_to_tsv(path, out, a.scene, a.lang, a.all_texts)
            total_rows += nrows
        print('files  : %d   rows: %d   lang: %s' % (len(files), total_rows, a.lang or 'cn'))
        print('outdir : %s' % a.outdir)
        return 0
    out = a.out or (os.path.splitext(a.file)[0] + '.%s.tsv' % (a.lang or 'cn'))
    code, scenes, nrows = _dump_lang_to_tsv(a.file, out, a.scene, a.lang, a.all_texts)
    print('file   : %s' % out)
    print('lang   : %s   scenes: %d   rows: %d' % (code, scenes, nrows))
    print('note   : edit the text column, keep scene/idx, then:')
    print("         python ysc.py import %s --tsv %s --out OUT.scn"
          % (os.path.basename(a.file), os.path.basename(out)))
    return 0


def _read_tsv(path):
    with open(path, 'rb') as f:
        raw = f.read()
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        text = raw.decode('utf-16')
    else:
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                text = raw.decode('gb18030')
            except UnicodeDecodeError:
                raise SystemExit('cannot read %s: not UTF-8, UTF-16 or GB18030' % path)
            print('note   : %s is not UTF-8; decoded as GB18030 (Excel 默认 CSV)'
                  % os.path.basename(path))
    meta = {}
    header = None
    ncols = 0
    rows = []
    for lineno, line in enumerate(text.replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
        if not line.strip():
            continue
        if line.startswith('#'):
            if line.startswith(_TSV_MAGIC):
                for part in line.split('\t')[1:]:
                    if '=' in part:
                        k, v = part.split('=', 1)
                        meta[k.strip()] = v.strip()
            continue
        cells = line.split('\t')
        if header is None:
            low = [c.strip().lower() for c in cells]
            if 'scene' in low and 'idx' in low and 'text' in low:
                header = {name: low.index(name) for name in low}
                ncols = len(cells)
                continue
            raise SystemExit('bad TSV: no header row (expected scene/pos/idx/speaker/text)')
        if len(cells) > ncols:
            raise SystemExit(
                '%s:%d has %d tab-separated fields, header has %d.\n'
                'An embedded tab (or an unescaped newline split a cell). '
                'Write tab/newline inside a cell as \\t / \\n, or remove the extra tab.'
                % (os.path.basename(path), lineno, len(cells), ncols))
        rows.append(cells)
    if header is None:
        raise SystemExit('bad TSV: no header row')
    return meta, header, rows


def _cell(cells, header, name):
    i = header.get(name)
    if i is None or i >= len(cells):
        return ''
    return _tsv_unescape(cells[i])


def _clip(s, n=48):
    s = str(s).replace('\n', '\\n').replace('\t', '\\t')
    return s if len(s) <= n else s[:n - 1] + '…'

def _import_dir(a):
    import subprocess
    files = iter_scn_files(a.file)
    if not files:
        raise SystemExit('no .scn under %s' % a.file)
    if not a.dry_run and not a.outdir:
        raise SystemExit('pass --outdir DIR (or --dry-run to only count)')
    total_w = total_s = total_f = 0
    done = 0
    for path in files:
        stem = os.path.splitext(os.path.basename(path))[0]
        tsv = os.path.join(a.tsvdir, stem + '.tsv')
        if not os.path.exists(tsv):
            print('%-34s skip (no %s)' % (stem, stem + '.tsv'))
            total_f += 1
            continue
        cmd = [sys.executable, os.path.abspath(__file__), 'import', path, '--tsv', tsv]
        for flag, attr in (('--bulk', 'bulk'), ('--strict', 'strict'),
                           ('--allow-empty', 'allow_empty'),
                           ('--allow-speaker', 'allow_speaker')):
            if getattr(a, attr, False):
                cmd.append(flag)
        if a.lang:
            cmd += ['--lang', a.lang]
        out_path = None
        if a.dry_run:
            cmd.append('--dry-run')
        else:
            out_path = os.path.join(a.outdir, os.path.basename(path))
            os.makedirs(a.outdir, exist_ok=True)
            cmd += ['--out', out_path]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                              errors='replace')
        text = (proc.stdout or '') + (proc.stderr or '')
        if proc.returncode != 0:
            print('%-34s FAILED' % stem)
            print('  ' + '\n  '.join(text.strip().splitlines()[-3:]))
            total_f += 1
            continue
        if out_path and not os.path.exists(out_path):
            import shutil
            shutil.copyfile(path, out_path)
        mw = re.search(r'writes:\s*(\d+)', text)
        ms = re.search(r'same:\s*(\d+)', text)
        w = int(mw.group(1)) if mw else 0
        s = int(ms.group(1)) if ms else 0
        total_w += w
        total_s += s
        done += 1
        print('%-34s writes %-5d same %-5d%s' % (stem, w, s,
              '' if out_path is None else '  -> ' + os.path.basename(out_path)))
    print('files  : %d   writes: %d   same: %d   failed: %d' % (done, total_w, total_s, total_f))
    if a.outdir and not a.dry_run:
        print('outdir : %s' % a.outdir)
    return 1 if total_f else 0


def cmd_import(a):
    """Apply edited TSV rows back into a .scn (keyed by scene label + text idx)."""
    if getattr(a, 'tsvdir', None):
        return _import_dir(a)
    if not a.tsv:
        raise SystemExit('pass --tsv FILE (or --tsvdir DIR to apply a whole folder)')
    ver, enc = read_psb_header(a.file)
    base = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    codes = ysc_lang.codes(root)
    meta, header, rows = _read_tsv(a.tsv)
    li = ysc_lang.index_of(root, a.lang or meta.get('lang'))
    if meta.get('lang') and a.lang and meta['lang'] != codes[li]:
        print('warn   : TSV says lang=%s but --lang %s was requested'
              % (meta['lang'], codes[li]))
    scenes = {str(sc.get('label')): sc for _, sc in iter_scenes(root)}
    writes = same = empty = spk = dup = spk_warn = applied = 0
    errors = []
    seen = {}
    change_log = []
    for line_no, cells in enumerate(rows, 3):
        label = _cell(cells, header, 'scene')
        idx_s = _cell(cells, header, 'idx').strip()
        text = _cell(cells, header, 'text')
        if not label or not idx_s:
            errors.append('line %d: missing scene/idx' % line_no)
            continue
        if label not in scenes:
            errors.append('line %d: unknown scene %r' % (line_no, label))
            continue
        try:
            idx = int(idx_s)
        except ValueError:
            errors.append('line %d: bad idx %r' % (line_no, idx_s))
            continue
        sc = scenes[label]
        texts = sc.get('texts') or []
        if not (1 <= idx <= len(texts)):
            errors.append('line %d: idx %d out of range (scene has %d texts)'
                          % (line_no, idx, len(texts)))
            continue
        if (label, idx) in seen:
            dup += 1
        seen[(label, idx)] = line_no
        entry = texts[idx - 1]
        touched = False
        if not text and not a.allow_empty:
            empty += 1
            continue
        old = ysc_lang.get_text(entry, li, fallback=False)
        if old == text:
            same += 1
        else:
            change_log.append((label, idx, old or '', text))
            entry = ysc_lang.grow(entry, li + 1) if li >= len(ysc_lang.variants(entry) or []) else entry
            entry = ysc_lang.set_text(entry, li, text)
            writes += 1
            touched = True
        want_spk = _cell(cells, header, 'speaker')
        if want_spk and want_spk != str(entry[0] or ''):
            if a.allow_speaker:
                entry = ysc_lang.set_speaker(entry, want_spk)
                spk += 1
                touched = True
            else:
                spk_warn += 1
        if touched:
            texts[idx - 1] = entry
            applied += 1
    print('tsv    : %s  (%d data row(s))' % (a.tsv, len(rows)))
    print('lang   : %s   writes: %d   same: %d   dup rows: %d'
          % (codes[li], writes, same, dup))
    if spk:
        print('speaker: %d changed (--allow-speaker)' % spk)
    if spk_warn:
        print('speaker: %d row(s) name a different speaker; text applied, speaker kept'
              ' (pass --allow-speaker to rewrite it)' % spk_warn)
    limit = getattr(a, 'show', 8)
    if change_log and limit:
        print('changes: %d row(s) differ from the sheet' % len(change_log))
        for label, idx, old, new in change_log[:limit]:
            print("  %s #%d  '%s' -> '%s'" % (label, idx, _clip(old), _clip(new)))
        if len(change_log) > limit:
            print('  ... %d more (--show 0 hides this list)' % (len(change_log) - limit))
    if empty:
        print('empty  : %d blank text(s) skipped (pass --allow-empty to clear a line)' % empty)
    if errors:
        print('errors : %d' % len(errors))
        for line in errors[:15]:
            print('  ' + line)
        if len(errors) > 15:
            print('  ... %d more' % (len(errors) - 15))
    if a.dry_run:
        print('dry-run: nothing written')
        return 1 if errors else 0
    if errors and a.strict:
        print('refuse : %d bad row(s); fix the TSV or drop --strict' % len(errors))
        return 2
    if writes > 50 and not a.bulk:
        print('refuse : %d write(s) at once looks like a mis-parsed sheet' % writes)
        print('         check with --dry-run, then re-run with --bulk to confirm')
        return 2
    if not applied:
        print('out    : unchanged (nothing to write)')
        return 1 if errors else 0
    allowed = [r'^\$\.scenes\[\d+\]\.texts\[\d+\]']
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.import.scn')
    print('verify : reload reads back, %d row(s) applied' % applied)
    return rc

# --------------------------------------------------------------------------- #
# choice branches (selects) and brand-new scenes
def _finish_edit(a, base_root, root, ver, enc, allowed, suffix):
    out = a.out or (os.path.splitext(a.file)[0] + suffix)
    n = ysc_io.write(out, root, version=ver, encrypted=enc)
    _, back = ysc_io.load(out)
    d = ysc_io.diff(base_root, back, limit=40)
    pats = [re.compile(p) for p in allowed]
    stray = [x for x in d if not any(p.match(x) for p in pats)]
    print('out    : %s  %d bytes' % (out, n))
    print('gate   : %d change(s) vs base, %d stray' % (len(d), len(stray)))
    for line in d[:20]:
        print('  ' + line)
    if stray:
        print('GATE FAILED: unrelated values changed')
        return out, 1
    return out, 0


# --------------------------------------------------------------------------- #
# staging / env commands: inspect and rewrite one line's payload
def _scene_by_label(root, label):
    for i, sc in iter_scenes(root):
        if str(sc.get('label')) == label:
            return i, sc
    return None, None


def _strings(o, out):
    if isinstance(o, str):
        out.append(o)
    elif isinstance(o, list):
        for x in o:
            _strings(x, out)
    elif isinstance(o, dict):
        for v in o.values():
            _strings(v, out)


def _replace_strings(o, old, new):
    """Replace string values equal to old, in place. Returns (obj, count)."""
    if isinstance(o, str):
        return (new if o == old else o), (1 if o == old else 0)
    if isinstance(o, list):
        n = 0
        for i, x in enumerate(o):
            o[i], c = _replace_strings(x, old, new)
            n += c
        return o, n
    if isinstance(o, dict):
        n = 0
        for k in list(o.keys()):
            o[k], c = _replace_strings(o[k], old, new)
            n += c
        return o, n
    return o, 0


def cmd_env(a):
    """Read-only: show what each line of a scene switches on."""
    _, root = ysc_io.load(a.file)
    idx, sc = _scene_by_label(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return 2
    lines = sc.get('lines') or []
    shown = 0
    for i, ln in enumerate(lines):
        if a.line is not None and i != a.line:
            continue
        if not isinstance(ln, list) or not ln:
            continue
        op = ln[0] if isinstance(ln[0], str) else 'text'
        if a.op and op != a.op:
            continue
        vals = []
        _strings(ln, vals)
        if a.find and not any(a.find in v for v in vals):
            continue
        print('#%-5d %-11s %s' % (i, op, json.dumps(vals, ensure_ascii=False)[:a.width]))
        shown += 1
        if a.limit and shown >= a.limit:
            break
    print('----')
    print('scene %s: %d line(s), %d shown' % (a.scene, len(lines), shown))
    return 0


def cmd_lineset(a):
    """Replace a payload string inside one line (background, bgm, chapter title ...)."""
    import copy
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    _, base = ysc_io.load(a.file)
    idx, sc = _scene_by_label(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return 2
    lines = sc.get('lines') or []
    if not (0 <= a.line < len(lines)):
        print('line index out of range 0..%d' % (len(lines) - 1))
        return 2
    target = lines[a.line]
    if not isinstance(target, list) or not target:
        print('line %d is not a command line' % a.line)
        return 2
    if isinstance(target[0], int) and not a.force:
        print('line %d is a text line (its dict is an env snapshot); pass --force if you mean it' % a.line)
        return 2
    op = target[0] if isinstance(target[0], str) else 'text'
    before = []
    _strings(target, before)
    target, n = _replace_strings(target, a.find, a.value)
    lines[a.line] = target
    if not n:
        print('nothing replaced: %r not in line %d' % (a.find, a.line))
        return 2
    print('scene  : %s  line %d  (%s)' % (a.scene, a.line, op))
    print('replace: %r -> %r  x%d' % (a.find, a.value, n))
    print('after  : %s' % json.dumps(_strings_out(lines[a.line]), ensure_ascii=False)[:a.width])
    allowed = [r'^\$\.scenes\[\d+\]\.lines\[\d+\]']
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.lineset.scn')
    return rc


def _strings_out(o):
    vals = []
    _strings(o, vals)
    return vals


# --------------------------------------------------------------------------- #
# structured staging (character face/pose/position, background, bgm ...)
def _stage_scene(a):
    _, root = ysc_io.load(a.file)
    idx, sc = _scene_by_label(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return None, None, None
    return root, sc, idx


# --------------------------------------------------------------------------- #
# scene slicing: cut a line range out of a scene into a standalone scene
def cmd_slice(a):
    """Copy lines [--from .. --to] of a scene into a new scene appended to the file."""
    import copy
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    _, base = ysc_io.load(a.file)
    idx, sc = _scene_by_label(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return 2
    lines = sc.get('lines') or []
    start, end = a.start, a.end
    if start < 0 or end >= len(lines) or start > end:
        print('bad range %d..%d for %d line(s)' % (start, end, len(lines)))
        return 2
    new = copy.deepcopy(sc)
    sub = copy.deepcopy(lines[start:end + 1])
    prelude = []
    if a.prelude == 'auto':
        for ln in lines[:start]:
            if ysc_stage.is_envupdate(ln):
                prelude.append(copy.deepcopy(ln))
    new['lines'] = prelude + sub
    new['label'] = a.label
    if a.title:
        new['title'] = [a.title] * max(1, len(sc.get('title') or [None]))
    else:
        new['title'] = None
    fl = None
    for x in sub:
        if isinstance(x, list) and isinstance(x[0], int) and isinstance(x[-1], int):
            fl = x[-1]
            break
    if fl is not None:
        new['firstLine'] = fl
    new['spCount'] = sum(1 for x in new['lines'] if isinstance(x, list) and isinstance(x[0], int))
    if new.get('selectInfo'):
        new['selectInfo'] = None
        print('note   : template had selectInfo; cleared (the choice lines were cut away)')
    if new.get('selects'):
        new['selects'] = None
        print('note   : template had selects; cleared')
    self_name = str(root.get('name') or '')
    nxt = a.nexts
    if nxt:
        new['nexts'] = [{"storage": self_name, "target": nxt, "type": 0}]
    root['scenes'].append(new)
    print('scene  : %s  lines %d..%d of %d  (prelude %d envupdate line(s))' % (
        a.scene, start, end, len(lines), len(prelude)))
    print('new    : %s  scene#%d  firstLine=%s  spCount=%d  nexts=%s' % (
        a.label, len(root['scenes']) - 1, new.get('firstLine'), new['spCount'],
        nxt or 'kept (%s)' % (new.get('nexts') or None)))
    ni = len(root['scenes']) - 1
    allowed = [r'^\$\.scenes\[%d\]' % ni, r'^\$\.scenes: len']
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.slice.scn')
    return rc


def cmd_stage(a):
    """Read-only: what is on stage at one line, or which lines change what."""
    if a.file == 'samples':
        import argparse
        return cmd_stagecat(argparse.Namespace(
            path=(a.rest or [ysc_config.get_scn_dir()]),
            out=getattr(a, 'out', None), kind=getattr(a, 'kind', None)))
    if a.file == 'diff':
        if len(a.rest) != 2:
            print('usage: stage diff FILE:SCENE[:LINE] FILE:SCENE[:LINE]')
            return 2
        import argparse
        return cmd_stagediff(argparse.Namespace(spec=a.rest[0], diff=a.rest[1]))
    if not a.scene:
        print('usage: stage FILE --scene LABEL [--line N] [--obj NAME] [--changes]')
        print('       stage samples [--kind bg|char|bgm|msgwin|effect]')
        print('       stage diff FILE:SCENE[:LINE] FILE:SCENE[:LINE]')
        return 2
    root, sc, sidx = _stage_scene(a)
    if sc is None:
        return 2
    lines = sc.get('lines') or []
    if a.changes:
        shown = 0
        for li, ln in enumerate(lines):
            if not ysc_stage.is_envupdate(ln):
                continue
            objs = []
            for kind, d in ysc_stage.state_dicts(ln):
                name = str(d.get('name') or '')
                if a.obj and name != a.obj:
                    continue
                keys = [k for k in d.keys() if k not in ('name', 'class', 'action')]
                acts = []
                for x in (d.get('action') or []):
                    if isinstance(x, list) and len(x) >= 2:
                        acts.append(str(x[0]))
                bits = []
                if acts:
                    bits.append('act:' + ','.join(sorted(set(acts))))
                if keys:
                    bits.append('set:' + ','.join(keys))
                objs.append('%s(%s)[%s]' % (name, d.get('class'), kind) + ' ' + ' '.join(bits))
            if not objs:
                continue
            print('#%-5d %s' % (li, '; '.join(objs)))
            shown += 1
            if a.limit and shown >= a.limit:
                break
        print('----')
        print('scene %s: %d envupdate line(s) shown' % (a.scene, shown))
        return 0
    upto = len(lines) - 1 if a.line is None else a.line
    if not (0 <= upto < len(lines)):
        print('line index out of range 0..%d' % (len(lines) - 1))
        return 2
    state = ysc_stage.replay(sc, upto)
    names = [n for n in state if not a.obj or n == a.obj]
    print('scene %s   line %d of %d' % (a.scene, upto, len(lines)))
    for n in sorted(names, key=lambda x: (state[x]['class'] or '', x)):
        print('  ' + ysc_stage.describe(state[n]))
    print('----')
    print('objects on stage: %d' % len(names))
    return 0


def cmd_stageset(a):
    """Set one field of one object at one envupdate line, optionally mirroring it
    into the later per-text env snapshots."""
    ver, enc = read_psb_header(a.file)
    _, root = ysc_io.load(a.file)
    _, base = ysc_io.load(a.file)
    idx, sc = _scene_by_label(root, a.scene)
    if sc is None:
        print('no such scene: %s' % a.scene)
        return 2
    lines = sc.get('lines') or []
    if not (0 <= a.line < len(lines)):
        print('line index out of range 0..%d' % (len(lines) - 1))
        return 2
    target = lines[a.line]
    if not ysc_stage.is_envupdate(target):
        print('line %d is not an envupdate (op=%r); use `stage --changes` to find one' % (
            a.line, target[0] if isinstance(target, list) and target else None))
        return 2
    section = None if (a.section or 'update') == 'any' else (a.section or 'update')
    dicts = ysc_stage.find_state(target, name=a.obj, cls=a.cls, section=section)
    if not dicts and section:
        dicts = ysc_stage.find_state(target, name=a.obj, cls=a.cls)
    if not dicts:
        have = [str(d.get('name')) for _, d in ysc_stage.state_dicts(target)]
        print('object %r not set on line %d   (objects here: %s)' % (a.obj, a.line, ', '.join(have) or 'none'))
        return 2
    many = len(dicts) > 1
    if many and section is not None:
        print('%d state entries for %r on line %d; refine with --class: %s, or pass --section any' % (
            len(dicts), a.obj, a.line, ', '.join(str(d.get('class')) for d in dicts)))
        return 2
    pairs = []
    for raw in (a.set or []):
        if '=' not in raw:
            print('--set needs path=value, got %r' % raw)
            return 2
        path, val = raw.split('=', 1)
        pairs.append((path.strip(), ysc_stage.parse_value(val)))
    adds = []
    for raw in (a.add or []):
        if '=' not in raw:
            print('--add needs name=value, got %r' % raw)
            return 2
        name, val = raw.split('=', 1)
        adds.append((name.strip(), ysc_stage.parse_value(val)))
    if not pairs and not adds and not a.drop:
        print('nothing to change (pass --set path=value, --add name=value or --del name)')
        return 2
    print('scene  : %s  line %d  object %s' % (a.scene, a.line, a.obj))
    if many:
        print('         %d matching entries (--section any)' % len(dicts))
    synced = []
    for ti, st in enumerate(dicts):
        cls = a.cls or str(st.get('class') or '')
        if many:
            print('  -- entry %d/%d   class=%s' % (ti + 1, len(dicts), cls or '-'))
        for path, val0 in pairs:
            attr = None
            real = path
            if '.' not in path and '[' not in path:
                attr = path
                real = ysc_stage.find_attr(st, path) or path
            try:
                old = ysc_stage.get_path(st, real)
            except SystemExit:
                old = '<missing>'
            if old == '<missing>':
                print('unknown attribute %r on this object; available: %s' % (
                    path, ', '.join(ysc_stage.attr_names(st)) or 'none'))
                return 2
            val = ysc_stage.coerce(val0, old)
            ysc_stage.set_path(st, real, val)
            print('  %-34s %r -> %r%s' % (
                path, old, val, '' if real == path else '   (%s)' % real))
            if a.sync:
                hit = ysc_stage.sync_snapshots(sc, a.line, a.obj, cls, real, val, attr=attr)
                synced.extend(hit)
                print('  %-34s mirrored into %d later snapshot(s)%s' % (
                    '', len(hit), '' if hit else '  (none: no text line carries this object yet)'))
        for name, val in adds:
            try:
                real = ysc_stage.add_attr(st, name, val)
            except SystemExit as ex:
                print(str(ex))
                return 2
            print('  %-34s + %r   (%s)' % (name, val, real))
            if a.sync:
                hit = ysc_stage.sync_snapshots(sc, a.line, a.obj, cls, real, val,
                                               attr=name, mode='add')
                synced.extend(hit)
                print('  %-34s mirrored into %d later snapshot(s)' % ('', len(hit)))
        for name in (a.drop or []):
            try:
                real = ysc_stage.del_attr(st, name)
            except SystemExit as ex:
                print(str(ex))
                return 2
            print('  %-34s - deleted   (%s)' % (name, real))
            if a.sync:
                hit = ysc_stage.sync_snapshots(sc, a.line, a.obj, cls, real, None,
                                               attr=name, mode='del')
                synced.extend(hit)
                print('  %-34s removed from %d later snapshot(s)' % ('', len(hit)))
    if a.sync and not synced:
        print('warning: --sync changed nothing; the engine reads the per-line snapshot,'
              ' so the next text line may still show the old value')
    allowed = [r'^\$\.scenes\[%d\]\.lines\[%d\]' % (idx, j) for j in sorted(set([a.line] + synced))]
    out, rc = _finish_edit(a, base, root, ver, enc, allowed, '.stageset.scn')
    return rc


def cmd_sel(a):
    """Read-only view of every choice scene in a file."""
    _, root = ysc_io.load(a.file)
    self_name = str(root.get('name') or '')
    shown = total = 0
    for i, sc in ysc_sel.select_scenes(root):
        total += 1
        label = str(sc.get('label'))
        if a.scene and a.scene != label:
            continue
        shown += 1
        info = sc.get('selectInfo') or {}
        print('%-18s scene#%-4d choice-at-line=%-6s nexts=%s' % (
            label, i, info.get('_line'),
            'none' if sc.get('nexts') is None else len(sc.get('nexts') or [])))
        for j, o in enumerate(ysc_sel.options(sc)):
            st = str(o.get('storage') or '')
            where = '' if st == self_name else '[%s] ' % st
            ev = ('   show if %s' % o.get('eval')) if o.get('eval') else ''
            ic = ('   icon=%s' % o.get('icon')) if o.get('icon') else ''
            print('  [%d] %-24s -> %s%s   %s%s%s' % (
                j, str(o.get('text')), where, o.get('target'), o.get('tag'), ev, ic))
    print('----')
    print('choice scenes: %d shown / %d in file   (scenes total %d)' % (
        shown, total, len(root.get('scenes') or [])))
    return 0


def cmd_seladd(a):
    """Append one option to a choice scene."""
    ver, enc = read_psb_header(a.file)
    base_root = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    scene = ysc_sel.find_scene(root, a.scene)
    if scene is None:
        print('no such scene: %s' % a.scene)
        return 2
    if scene.get('selects') is None:
        print('scene %s has no selects; create one with newscene --choice' % a.scene)
        return 2
    if not a.to.startswith('*'):
        raise SystemExit('target must look like *label')
    storage = a.storage or root.get('name')
    o = ysc_sel.add_option(scene, a.text, a.to, storage, a.eval,
                           prefix=getattr(a, 'tag_prefix', None))
    print('scene  : %s' % a.scene)
    print('option : selidx=%d tag=%s' % (o['selidx'], o['tag']))
    print('        : SetBranchFlags / exp = %s' % o['exp'])
    print('text   : %s' % a.text)
    print('target : %s%s' % (a.to, '' if storage == root.get('name') else '  storage=' + storage))
    problems = ysc_sel.validate(scene)
    for p in problems:
        print('warn   : %s' % p)
    out, rc = _finish_edit(a, base_root, root, ver, enc,
                           [r'^\$\.scenes\[\d+\]\.selects'], '.sel.scn')
    print('verify : reload ok, %d option(s)' % len(ysc_sel.options(ysc_sel.find_scene(ysc_io.load(out)[1], a.scene))))
    return rc


def cmd_seldel(a):
    """Remove one option (selidx of the rest is renumbered)."""
    ver, enc = read_psb_header(a.file)
    base_root = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    scene = ysc_sel.find_scene(root, a.scene)
    if scene is None:
        print('no such scene: %s' % a.scene)
        return 2
    gone = ysc_sel.drop_option(scene, a.idx)
    if gone is None:
        print('option index out of range: %d' % a.idx)
        return 2
    print('scene  : %s  dropped option %d (%s -> %s)' % (
        a.scene, a.idx, gone.get('text'), gone.get('target')))
    print('left   : %d option(s)' % len(ysc_sel.options(scene)))
    for p in ysc_sel.validate(scene):
        print('warn   : %s' % p)
    out, rc = _finish_edit(a, base_root, root, ver, enc,
                           [r'^\$\.scenes\[\d+\]\.selects'], '.sel.scn')
    return rc


def cmd_seltext(a):
    """Change one option's label, leaving targets and flags alone."""
    ver, enc = read_psb_header(a.file)
    base_root = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    scene = ysc_sel.find_scene(root, a.scene)
    if scene is None:
        print('no such scene: %s' % a.scene)
        return 2
    old = ysc_sel.set_option_text(scene, a.idx, a.text)
    if old is None:
        print('option index out of range: %d' % a.idx)
        return 2
    print('scene  : %s  option %d' % (a.scene, a.idx))
    print('before : %s' % old)
    print('after  : %s' % a.text)
    out, rc = _finish_edit(a, base_root, root, ver, enc,
                           [r'^\$\.scenes\[\d+\]\.selects'], '.sel.scn')
    return rc


def _parse_opt(spec):
    """'text|*target' or 'text|*target@storage' -> dict."""
    if '|' not in spec:
        raise SystemExit("--opt needs 'text|*target' (got %r)" % spec)
    text, rest = spec.rsplit('|', 1)
    storage = None
    if '@' in rest:
        rest, storage = rest.rsplit('@', 1)
    rest = rest.strip()
    if not rest.startswith('*'):
        raise SystemExit('--opt target must look like *label (got %r)' % rest)
    return {'text': text.strip(), 'target': rest, 'storage': storage}


def cmd_unplay(a):
    """Render an existing scene back into a '# ysc-play 1' screenplay file."""
    import ysc_play
    if a.all and os.path.isdir(a.file):
        import glob
        files = sorted(glob.glob(os.path.join(a.file, '*.scn')))
        if not files:
            raise SystemExit('no .scn under %s' % a.file)
        base = a.out or os.path.join(HERE, 'out', 'plays')
        total = 0
        for path in files:
            _, root = ysc_io.load(path)
            sub = os.path.join(base, os.path.splitext(os.path.basename(path))[0])
            os.makedirs(sub, exist_ok=True)
            for sc in root.get('scenes') or []:
                if not isinstance(sc, dict) or not sc.get('label'):
                    continue
                text, _st = ysc_play.dump_scene(root, sc, lang=a.lang,
                                                include_cmd=not a.no_cmd,
                                                keep_all=getattr(a, 'keep_all', False),
                                                split_env=getattr(a, 'split_env', False))
                name = str(sc['label']).lstrip('*') or 'scene'
                with open(os.path.join(sub, name + '.play'), 'w',
                          encoding='utf-8', newline='\n') as f:
                    f.write(text)
                total += 1
        print('files  : %d' % len(files))
        print('scenes : %d' % total)
        print('out    : %s' % base)
        return 0
    _, root = ysc_io.load(a.file)
    if a.all:
        if a.scene:
            raise SystemExit('--all and --scene are mutually exclusive')
        base = a.out or os.path.join(HERE, 'out', 'plays',
                                     os.path.splitext(os.path.basename(a.file))[0])
        os.makedirs(base, exist_ok=True)
        n = 0
        for sc in root.get('scenes') or []:
            if not isinstance(sc, dict) or not sc.get('label'):
                continue
            text, _stats = ysc_play.dump_scene(root, sc, lang=a.lang,
                                              include_cmd=not a.no_cmd,
                                              keep_all=getattr(a, 'keep_all', False),
                                              split_env=getattr(a, 'split_env', False))
            name = str(sc['label']).lstrip('*') or 'scene'
            path = os.path.join(base, name + '.play')
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
            n += 1
        print('scenes : %d' % n)
        print('out    : %s' % base)
        return 0
    if not a.scene:
        raise SystemExit('pass --scene LABEL, or --all to dump every scene')
    sc = ysc_sel.find_scene(root, a.scene)
    if sc is None:
        raise SystemExit('no such scene: %s' % a.scene)
    text, stats = ysc_play.dump_scene(root, sc, lang=a.lang, as_label=a.as_label,
                                      include_cmd=not a.no_cmd,
                                      keep_all=getattr(a, 'keep_all', False),
                                      split_env=getattr(a, 'split_env', False))
    out = a.out or os.path.join(HERE, 'out', str(sc.get('label')).lstrip('*') + '.play')
    if a.dry_run:
        print(text)
        return 0
    d = os.path.dirname(out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print('scene  : %s' % sc.get('label'))
    print('lines  : %d text, %d @cmd, %d skipped' % (stats['text'], stats['cmd'], stats['skipped']))
    if sc.get('selects'):
        print('choice : %d option(s)' % len(sc['selects']))
    print('out    : %s  %d bytes' % (out, len(text.encode('utf-8'))))
    return 0

def _parse_spec(spec):
    """'file.scn:label:line' -> (file, label, line or None). Windows drive colon is kept."""
    body, line = spec, None
    head, sep, tail = body.rpartition(':')
    if sep and tail.isdigit():
        body, line = head, int(tail)
    path, sep, label = body.rpartition(':')
    if not sep or not label.startswith('*'):
        raise SystemExit('use FILE:SCENE[:LINE], e.g. out\\t01_cn.scn:*chapter1-1:40')
    return path, label, line


def _stage_state(path, label, at):
    import ysc_io, ysc_sel, ysc_stage
    _p, root = ysc_io.load(path)
    scene = ysc_sel.find_scene(root, label)
    if scene is None:
        raise SystemExit('scene not found: %s in %s' % (label, path))
    total = len(scene.get('lines') or [])
    upto = total - 1 if at is None else min(max(at, 0), total - 1)
    state = ysc_stage.replay(scene, upto=upto)
    return scene, state, upto, total


def _stage_print(scene, state, upto, total):
    import ysc_stage
    print('scene  : %s   line %d/%d' % (scene.get('label'), upto + 1, total))
    if not state:
        print('state  : (empty)')
        return
    for name in sorted(state, key=lambda n: (str(state[n].get('class')), n)):
        ent = state[name]
        print('  ' + ysc_stage.describe(ent))


def cmd_stagediff(a):
    """Compare stage states at two FILE:SCENE[:LINE] specs."""
    import ysc_stage
    p1, l1, n1 = _parse_spec(a.spec)
    p2, l2, n2 = _parse_spec(a.diff)
    _s1, st1, u1, _t1 = _stage_state(p1, l1, n1)
    _s2, st2, u2, _t2 = _stage_state(p2, l2, n2)
    print('A: %s %s line %d' % (os.path.basename(p1), l1, u1 + 1))
    print('B: %s %s line %d' % (os.path.basename(p2), l2, u2 + 1))
    names = sorted(set(st1) | set(st2))
    changed = 0
    for name in names:
        d1 = ysc_stage.describe(st1[name]) if name in st1 else None
        d2 = ysc_stage.describe(st2[name]) if name in st2 else None
        if d1 == d2:
            continue
        changed += 1
        mark = '~' if d1 and d2 else ('+' if d2 else '-')
        print('%s %s' % (mark, d2 if d2 else d1))
        if d1 and d2:
            print('  A: %s' % d1)
    print('changed: %d of %d object(s)' % (changed, len(names)))
    return 0

def cmd_serve(a):
    """Run the local web editor (ysc_serve + ysc_editor)."""
    import ysc_serve
    ysc_serve.serve(a.port, a.dir, a.open)
    return 0


def cmd_play(a):
    """Compile a small screenplay file into a new scene (see ysc_play)."""
    import ysc_play
    ver, enc = read_psb_header(a.scn)
    template = a.template
    if not template:
        _, root = ysc_io.load(a.scn)
        cand = [sc for sc in (root.get('scenes') or [])
                if isinstance(sc, dict) and sc.get('texts')]
        if not cand:
            raise SystemExit('no scene with texts to use as a template; pass --template')
        template = str(max(cand, key=lambda sc: len(sc.get('texts') or [])).get('label'))
    voice_dir = a.voice_dir
    if voice_dir and not os.path.isdir(voice_dir):
        raise SystemExit('--voice-dir is not a directory: %s' % voice_dir)
    catalog = None
    cat_path = a.catalog or os.path.join(HERE, 'out', 'stage_samples.json')
    if os.path.isfile(cat_path):
        import ysc_stagecat
        catalog = ysc_stagecat.load(cat_path)
    return ysc_play.compile_file(a.scn, a.play, template, ver, enc,
                                 title=a.title, attach=a.attach, out=a.out,
                                 dry_run=a.dry_run, replace=a.replace,
                                 voice_dir=voice_dir, catalog=catalog, lang=a.lang)

def cmd_newscene(a):
    """Append a new scene: a one-text scene, or a choice scene (--choice)."""
    ver, enc = read_psb_header(a.file)
    base_root = ysc_io.load(a.file)[1]
    root = ysc_io.load(a.file)[1]
    label = a.label
    if not label.startswith('*'):
        raise SystemExit('--label must look like *label')
    if any(str(sc.get('label')) == label for sc in (root.get('scenes') or [])):
        print('scene %s already exists' % label)
        return 2
    scenes = root.get('scenes') or []
    if a.template:
        template = ysc_sel.find_scene(root, a.template)
        if template is None:
            print('no such template scene: %s' % a.template)
            return 2
    elif a.choice:
        template = next((sc for sc in scenes if isinstance(sc, dict) and sc.get('selects')), None)
        if template is None:
            template = next((sc for sc in scenes if isinstance(sc, dict) and sc.get('lines')), None)
    else:
        template = next((sc for sc in scenes if isinstance(sc, dict) and sc.get('texts')), None)
    if template is None:
        print('no usable template scene in this file')
        return 2
    storage = a.storage or root.get('name')
    if a.choice:
        opts = [_parse_opt(s) for s in (a.opt or [])]
        if not opts:
            raise SystemExit('--choice needs at least one --opt')
        scene = ysc_sel.choice_scene(root, label, template, opts, a.title)
    else:
        if not a.text:
            raise SystemExit('a play scene needs --text')
        scene = ysc_sel.play_scene(root, label, template, a.text, a.next,
                                   storage, a.title, a.speaker)
    idx = ysc_sel.append_scene(root, scene)
    print('scene  : %s  (appended at index %d)' % (label, idx))
    print('kind   : %s' % ('choice' if a.choice else 'play'))
    print('template: %s' % template.get('label'))
    print('firstLine: %s   lines=%d  spCount=%d' % (
        scene.get('firstLine'), len(scene.get('lines') or []), scene.get('spCount')))
    if a.choice:
        print('selects: %d option(s), choice at line %s' % (
            len(scene.get('selects') or []), (scene.get('selectInfo') or {}).get('_line')))
        for o in scene.get('selects') or []:
            print('  %-24s -> %s   %s' % (o.get('text'), o.get('target'), o.get('tag')))
        for p in ysc_sel.validate(scene):
            print('warn   : %s' % p)
    else:
        print('nexts  : %s' % (scene.get('nexts') or []))
    labels = {str(sc.get('label')) for sc in scenes if isinstance(sc, dict)}
    tgt = (scene.get('nexts') or [{}])[0].get('target') if not a.choice else None
    if tgt and storage == root.get('name') and tgt not in labels:
        print('warn   : next target %s is not a label in this file' % tgt)
    allowed = [r'^\$\.scenes\[%d\]' % idx, r'^\$\.scenes: len']
    out, rc = _finish_edit(a, base_root, root, ver, enc, allowed, '.new.scn')
    print('verify : reload reads back, %d scene(s) now' % len(ysc_io.load(out)[1].get('scenes') or []))
    return rc


ASSET_EXT = {
    'voice': ('.ogg', '.opus', '.wav'),
    'image': ('.tlg', '.png', '.pimg', '.webp', '.jpg'),
    'se': ('.ogg', '.opus', '.wav'),
}


def _walk_strings(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and k in ('file', 'filename', 'voice', 'bgm', 'se'):
                out.append((k, v))
            else:
                _walk_strings(v, out)
    elif isinstance(node, list):
        for x in node:
            _walk_strings(x, out)


def _index_all(root):
    """Map every extracted asset to lowercase full name and bare stem."""
    full, stems = set(), set()
    try:
        dirs = [e for e in os.scandir(root) if e.is_dir()]
    except OSError:
        dirs = []
    for d in dirs:
        try:
            for entry in os.scandir(d.path):
                n = entry.name.lower()
                full.add(n)
                stems.add(os.path.splitext(n)[0])
        except OSError:
            continue
    return full, stems


def _has(full, stems, name):
    n = name.lower()
    if n in full or n in stems:
        return True
    # voice ids may carry a filter suffix: "rir_006_0001|DSP_ドア越し"
    if '|' in n:
        base = n.split('|', 1)[0]
        if base in full or base in stems:
            return True
    # filenames may be given with or without an extension
    if '.' in n and n.rsplit('.', 1)[0] in stems:
        return True
    return False


def _labels_of_ks(path):
    """从明文 KAG 脚本里抓 '*label' 行（UTF-16LE/UTF-8 都能读）。"""
    try:
        raw = open(path, 'rb').read()
    except OSError:
        return None
    for enc in ('utf-16-le', 'utf-8-sig', 'utf-8', 'cp932'):
        try:
            txt = raw.decode(enc)
        except Exception:
            continue
        if txt.count('\x00') > len(txt) / 4:
            continue
        return {'*' + m.group(1) for m in re.finditer(r'(?m)^\*([^\s\[\]\\|]+)', txt)}
    return set()


def cmd_refs(a):
    _, root = ysc_io.load(a.file)
    self_name = root.get('name')
    labels = {str(sc.get('label')) for sc in (root.get('scenes') or []) if isinstance(sc, dict)}
    voice_dir = os.path.join(a.root, '.ogg')
    full, stems = _index_all(a.root)
    voice_n = 0
    try:
        voice_n = sum(1 for e in os.scandir(voice_dir))
    except OSError:
        pass

    kinds = {}
    missing = {}
    for i, sc in enumerate(root.get('scenes') or []):
        if not isinstance(sc, dict):
            continue
        hits = []
        _walk_strings(sc, hits)
        for key, name in hits:
            kinds[key] = kinds.get(key, 0) + 1
            if not _has(full, stems, name):
                missing.setdefault(key, []).append((str(sc.get('label')), name))

    jumps_bad = []
    jumps_ext = 0
    _cache = {}

    def labels_of(storage):
        base = str(storage).lower()
        if base.endswith('.scn'):
            base = base[:-4]
        for cand in (base, base + '.ks'):
            fp = os.path.join(a.root, '.scn', cand + '.scn')
            if os.path.exists(fp):
                if fp not in _cache:
                    try:
                        _cache[fp] = {str(sc.get('label')) for sc in
                                      (ysc_io.load(fp)[1].get('scenes') or [])
                                      if isinstance(sc, dict)}
                    except Exception:
                        _cache[fp] = None
                return _cache[fp]
        # 明文 KAG 脚本（如 start.ks）也承载场景标签
        for cand in (base, base + '.ks'):
            fp = os.path.join(a.root, '.ks', cand)
            if os.path.exists(fp):
                if fp not in _cache:
                    _cache[fp] = _labels_of_ks(fp)
                return _cache[fp]
        return None

    def check(target, storage):
        nonlocal jumps_ext
        if not (isinstance(target, str) and target.startswith('*')):
            return
        if target in labels:
            return
        same = (not storage) or (not self_name) or \
            str(storage).lower() == str(self_name).lower()
        if not same:
            ext = labels_of(storage)
            if ext is None:
                jumps_ext += 1
                return
            if target in ext:
                return
        jumps_bad.append((str(storage) if storage else '-', target))

    for sc in root.get('scenes') or []:
        if not isinstance(sc, dict):
            continue
        for nxt in sc.get('nexts') or []:
            if isinstance(nxt, dict):
                check(nxt.get('target'), nxt.get('storage'))
        for sel in sc.get('selects') or []:
            if isinstance(sel, dict):
                check(sel.get('target'), sel.get('storage'))

    print('file      : %s  (name=%s)' % (a.file, self_name))
    print('scenes    : %d   labels=%d' % (len(root.get('scenes') or []), len(labels)))
    print('refs      : %s' % ', '.join('%s=%d' % kv for kv in sorted(kinds.items())))
    print('assets    : unique names=%d stems=%d voices=%d' % (len(full), len(stems), voice_n))
    total = sum(len(v) for v in missing.values())
    print('missing   : %d occurrence(s)' % total)
    media_missing = 0
    for k, items in sorted(missing.items()):
        uniq = sorted({name for _, name in items})
        print('  [%s] %d occ / %d distinct' % (k, len(items), len(uniq)))
        if k in ('voice', 'filename'):
            media_missing += len(items)
        for name in uniq[:a.limit]:
            where = next(scene for scene, n in items if n == name)
            print('    %-24s %s' % (name[:24], where[:20]))
    print('bad jumps : %d   (external/unverified: %d)' % (len(jumps_bad), jumps_ext))
    for scene, target in jumps_bad[:a.limit]:
        print('  %-20s -> %s' % (scene[:20], target))
    if jumps_bad:
        print('verdict   : FAIL (dangling scene targets)')
        return 1
    if media_missing:
        print('verdict   : FAIL (missing voice/bgm media)')
        return 1
    if total:
        print('verdict   : WARN (only background/stage names absent from the extracted set;')
        print('            they normally live in a bg xp3 that was not unpacked)')
        return 0
    print('verdict   : OK (all references resolvable)')
    return 0


def cmd_patch(a):
    import ysc_patch
    with open(a.patch, 'r', encoding='utf-8') as f:
        blocks = ysc_patch.parse(f.read())
    if not blocks:
        raise SystemExit('empty patch: %s' % a.patch)
    if len(blocks) > 1:
        print('note: %d entry blocks in patch; only the first is applied to this single file' % len(blocks))
    ops = blocks[0]['ops']
    want = blocks[0].get('base')
    if want:
        got = ysc_patch.digest(open(a.base, 'rb').read())
        if got != want:
            raise SystemExit('base anchor mismatch:\n  patch expects %s\n  file is        %s\n'
                             'this patch was built for another version of %s' % (want, got, a.base))
        print('base anchor: OK (%s)' % want[:16])
    ver, enc = read_psb_header(a.base)
    _, base = ysc_io.load(a.base)
    codes = ysc_lang.codes(base)
    edited = set()
    for lg in sorted(x for x in (blocks[0].get('langs') or set()) if x):
        edited.add(ysc_lang.index_of(base, lg))
    if not edited:
        edited = {0}
    work, done = ysc_patch.compile_on_root(base, ops)
    out = a.out or (os.path.splitext(a.base)[0] + '.patched.scn')
    n, back, fidelity = ysc_patch.verify_written(work, out, ver, enc)
    diff, unexpected = ysc_patch.gate(base, work,
                                       allow_line_edits=any(op[0] == 'cmd' for op in ops))
    touched = sorted({op[1] for op in ops if op[1]})
    lang_leaks = ysc_lang.guard(base, work, edited)
    leaks = []
    for i, sc in enumerate(base.get('scenes') or []):
        if str(sc.get('label')) in touched:
            continue
        if not ysc_io.semantic_equal(sc, back['scenes'][i]):
            leaks.append('scene %d %s changed although no op targets it' % (i, sc.get('label')))
    print('patched ops:')
    for line in done:
        print('  ' + line)
    print('touched scenes: %s' % ', '.join(touched))
    print('languages     : %s (editing: %s)' % (' / '.join(codes), ', '.join(codes[i] for i in sorted(edited))))
    print('out   : %s  %d bytes' % (out, n))
    ok = True
    if fidelity:
        ok = False
        print('FIDELITY FAILED: %d diff(s) between written tree and re-read file' % len(fidelity))
        for line in fidelity[:20]:
            print('  ' + line)
    else:
        print('fidelity : OK (written tree reads back identical)')
    if unexpected:
        ok = False
        print('GATE FAILED: %d unexpected change(s)' % len(unexpected))
        for line in unexpected[:20]:
            print('  ' + line)
    else:
        print('gate     : OK (%d whitelisted change(s))' % len(diff))
    if lang_leaks:
        ok = False
        print('LANGUAGE ISOLATION FAILED: %d untouched language variant(s) changed' % len(lang_leaks))
        for line in lang_leaks[:20]:
            print('  ' + line)
    else:
        print('lang gate: OK (%s untouched)' % ', '.join(c for i, c in enumerate(codes) if i not in edited))
    if leaks:
        ok = False
        print('ISOLATION FAILED:')
        for line in leaks[:20]:
            print('  ' + line)
    else:
        print('isolation: OK (all untouched scenes identical)')
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ysc')
    sub = ap.add_subparsers(dest='cmd')
    import ysc_cmds
    ysc_cmds.register(sub)

    p = sub.add_parser('info')
    p.add_argument('file')
    p.set_defaults(func=cmd_info)

    p = sub.add_parser('dump')
    p.add_argument('file')
    p.add_argument('out', nargs='?')
    p.set_defaults(func=cmd_dump)

    p = sub.add_parser('build')
    p.add_argument('file')
    p.add_argument('out', nargs='?')
    p.set_defaults(func=cmd_build)

    p = sub.add_parser('verify')
    p.add_argument('a')
    p.add_argument('b')
    p.add_argument('--limit', type=int, default=20)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser('rt')
    p.add_argument('file')
    p.add_argument('--out')
    p.set_defaults(func=cmd_rt)

    p = sub.add_parser('texts')
    p.add_argument('file')
    p.add_argument('--scene')
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--limit', type=int, default=20)
    p.set_defaults(func=cmd_texts)

    p = sub.add_parser('restore')
    p.add_argument('file', help='the deployed file (its .orig backup is restored)')
    p.add_argument('--dry-run', action='store_true')
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser('deployed')
    p.add_argument('--game', help='game install dir (default: the HikariField CN install)')
    p.add_argument('--restore', action='store_true', help='put every backup back and remove the .orig')
    p.set_defaults(func=cmd_deployed)

    p = sub.add_parser('doctor')
    p.add_argument('--game', help='game install dir (default: the HikariField CN install)')
    p.add_argument('--json', action='store_true', help='machine-readable result')
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser('hash')
    p.add_argument('files', nargs='+')
    p.set_defaults(func=cmd_hash)

    p = sub.add_parser('coverage')
    p.add_argument('file')
    p.add_argument('--langs', help='comma list, default every language in the file (e.g. cn,tw)')
    p.add_argument('--all', action='store_true', help='list every scene with gaps, not just the first 10')
    p.add_argument('--detail', type=int, default=0, help='print the first N missing (scene #idx lang)')
    p.add_argument('--out', help='write the missing list as TSV')
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser('book')
    p.add_argument('path', nargs='+', help='.scn file(s), or a directory')
    p.add_argument('--out', help='HTML output (default: out/book.html)')
    p.add_argument('--lang', default='cn', help='main language (default cn, falls back to jp)')
    p.add_argument('--alt', help='second language shown under each line, e.g. jp')
    p.add_argument('--title')
    p.add_argument('--all', action='store_true', help='also include scenes without texts')
    p.add_argument('--max-lines', type=int, default=0, help='cap dialogue lines per scene (0 = all)')
    p.set_defaults(func=cmd_book)

    p = sub.add_parser('diffbook')
    p.add_argument('base', help='original .scn')
    p.add_argument('edit', help='edited .scn')
    p.add_argument('--lang', default='cn')
    p.add_argument('--out', help='HTML output (default: out/diff.html)')
    p.add_argument('--title')
    p.add_argument('--max-lines', type=int, default=0)
    p.set_defaults(func=cmd_diffbook)

    p = sub.add_parser('script')
    p.add_argument('file')
    p.add_argument('--scene', help='only this scene label')
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--limit', type=int, help='stop after N scenes')
    p.add_argument('--commands', action='store_true',
                   help='also show the non-dialogue lines (commands/markers)')
    p.add_argument('--out', help='write markdown to this file instead of stdout')
    p.add_argument('--outdir', help='when FILE is a directory: write one .md per .scn here')
    p.set_defaults(func=cmd_script)

    p = sub.add_parser('diff')
    p.add_argument('left')
    p.add_argument('right')
    p.add_argument('--limit', type=int, default=40)
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser('assets')
    p.add_argument('path', help='.scn file or directory')
    p.add_argument('--scene', help='only this scene label')
    p.add_argument('--list', action='store_true', help='print every asset name')
    p.add_argument('--json', action='store_true', help='print JSON')
    p.add_argument('--check', metavar='ROOT', help='verify names exist under an extracted game root')
    p.set_defaults(func=cmd_assets)
    p = sub.add_parser('stagecat')
    p.add_argument('path', nargs='+', help='.scn file(s) or directory')
    p.add_argument('--kind', help='only this kind: bg|char|bgm|msgwin|effect')
    p.add_argument('--out', help='catalog JSON (default: out/stage_samples.json)')
    p.set_defaults(func=cmd_stagecat)

    p = sub.add_parser('find')
    p.add_argument('path', help='one .scn file, or a directory searched recursively')
    p.add_argument('--text', required=True, help='substring to look for')
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--speaker', help='only lines whose speaker contains this')
    p.add_argument('--regex', action='store_true', help='treat --text as a regex')
    p.add_argument('--context', type=int, default=0, help='print N neighbouring lines around each hit')
    p.add_argument('--limit', type=int, default=30)
    p.set_defaults(func=cmd_find)

    p = sub.add_parser('settext')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True)
    p.add_argument('--text', required=True)
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--out')
    p.set_defaults(func=cmd_settext)

    p = sub.add_parser('addline')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True)
    p.add_argument('--speaker')
    p.add_argument('--text', required=True)
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--fill', default='all',
                   help="languages that also get --text: all (default), none, or en,tw")
    p.add_argument('--out')
    p.set_defaults(func=cmd_addline)

    p = sub.add_parser('delline')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True, help='1-based texts index')
    p.add_argument('--all', action='store_true', help='drop every reference to it')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--out')
    p.set_defaults(func=cmd_delline)

    p = sub.add_parser('deltext')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True, help='1-based texts index')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--out')
    p.set_defaults(func=cmd_deltext)

    p = sub.add_parser('filllang')
    p.add_argument('file')
    p.add_argument('--scene', help='only this scene label (default: whole file)')
    p.add_argument('--from', dest='src', default='cn', help='source language (default: cn)')
    p.add_argument('--to', default='all', help='targets: all (default), or en,tw')
    p.add_argument('--only-missing', action='store_true',
                   help='skip variants that already carry text')
    p.add_argument('--bulk', action='store_true',
                   help='allow a whole-file run to overwrite more than 50 variants')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--out')
    p.set_defaults(func=cmd_filllang)

    p = sub.add_parser('export')
    p.add_argument('file')
    p.add_argument('--out', help='TSV path (default: FILE.<lang>.tsv)')
    p.add_argument('--outdir', help='when FILE is a directory: write one TSV per .scn here')
    p.add_argument('--lang', help='language to export (default: the file default, jp)')
    p.add_argument('--scene', help='only this scene label')
    p.add_argument('--all-texts', action='store_true',
                   help='also dump text entries no line references (pos -1)')
    p.set_defaults(func=cmd_export)

    p = sub.add_parser('import')
    p.add_argument('file')
    p.add_argument('--tsv', help='one edited sheet (see export)')
    p.add_argument('--tsvdir', help='when FILE is a directory: apply <stem>.tsv for every .scn here')
    p.add_argument('--outdir', help='with --tsvdir: write patched .scn copies here')
    p.add_argument('--show', type=int, default=8, help='print at most N changed rows (0 = hide)')

    p.add_argument('--lang', help='language the text column holds')
    p.add_argument('--out')
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--bulk', action='store_true',
                   help='allow more than 50 writes in one run')
    p.add_argument('--strict', action='store_true',
                   help='abort when the sheet has bad rows instead of patching the good ones')
    p.add_argument('--allow-empty', action='store_true',
                   help='an empty text cell clears that line (default: skip)')
    p.add_argument('--allow-speaker', action='store_true',
                   help='also rewrite the speaker column')
    p.set_defaults(func=cmd_import)

    p = sub.add_parser('flow')
    p.add_argument('file')
    p.add_argument('--scene', help='only this scene label')
    p.set_defaults(func=cmd_flow)

    p = sub.add_parser('flowdiff')
    p.add_argument('a', help='old .scn')
    p.add_argument('b', help='new .scn')
    p.add_argument('--json', action='store_true', help='machine-readable report')
    p.add_argument('--check', action='store_true', help='exit 1 when any structural difference exists')
    p.set_defaults(func=cmd_flowdiff)

    p = sub.add_parser('graph')
    p.add_argument('path', nargs='+', help='.scn file(s), or a directory meaning all of them')
    p.add_argument('--out', help='HTML output (default: out/graph.html)')
    p.add_argument('--mermaid', help='also write a mermaid flowchart .mmd')
    p.add_argument('--dot', help='also write a Graphviz .dot')
    p.add_argument('--title')
    p.add_argument('--max-nodes', type=int, default=400)
    p.add_argument('--no-external', action='store_true',
                   help='omit jump targets that live outside the given files')
    p.add_argument('--focus', help="only show the neighbourhood of this scene (label or 'file:label')")
    p.add_argument('--only-text', action='store_true',
                   help='hide pure pass-through scenes (no texts, no choices) and contract their edges')
    p.add_argument('--depth', type=int, default=2, help='hops around --focus (default 2)')
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser('retarget')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--to', required=True, help='new label, e.g. *part_501')
    p.add_argument('--old', help='only rewrite entries that currently point here')
    p.add_argument('--storage', help='also set the storage file name')
    p.add_argument('--out')
    p.set_defaults(func=cmd_retarget)

    p = sub.add_parser('missing')
    p.add_argument('path', help='a .scn file or a directory to walk')
    p.add_argument('--lang', help='report coverage for this language (default: cn)')
    p.add_argument('--scene')
    p.add_argument('--limit', type=int, help='also list at most N untranslated lines')
    p.add_argument('--out', help='write a per-file CSV report')
    p.set_defaults(func=cmd_missing)

    p = sub.add_parser('refs')
    p.add_argument('file')
    p.add_argument('--root', default=ysc_config.get_assets_dir() or '.')
    p.add_argument('--limit', type=int, default=10)
    p.set_defaults(func=cmd_refs)

    p = sub.add_parser('audit')
    p.add_argument('path', help='directory of .scn files (or one file)')
    p.add_argument('--lang', help='also report coverage for this language, e.g. cn')
    p.add_argument('--limit', type=int, default=5, help='problems printed per file')
    p.add_argument('--out', help='write a CSV summary')
    p.set_defaults(func=cmd_audit)
    p = sub.add_parser('check')
    p.add_argument('file')
    p.add_argument('--limit', type=int, default=20, help='problems printed')
    p.add_argument('--strict', action='store_true', help='treat missing language variants as errors')
    p.add_argument('--json', action='store_true', help='machine-readable result (problems/infos/ok)')
    p.set_defaults(func=cmd_check)

    p = sub.add_parser('roundtrip')
    p.add_argument('path', help='a .scn or a directory of them')
    p.add_argument('--lang', default='cn', help='language compared (default cn)')
    p.add_argument('--limit', type=int, default=100000, help='max scenes to check')
    p.add_argument('--show', type=int, default=20, help='mismatches printed')
    p.set_defaults(func=cmd_roundtrip)
    p = sub.add_parser('env')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--line', type=int, help='only this line index')
    p.add_argument('--op', help='only this opcode, e.g. envupdate / chapter / wait')
    p.add_argument('--find', help='only lines whose payload contains this string')
    p.add_argument('--limit', type=int, default=40)
    p.add_argument('--width', type=int, default=220)
    p.set_defaults(func=cmd_env)

    p = sub.add_parser('lineset')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--line', type=int, required=True, help='line index inside the scene')
    p.add_argument('--find', required=True, help='string value to replace')
    p.add_argument('--value', required=True, help='replacement string')
    p.add_argument('--force', action='store_true', help='allow text lines (env snapshot)')
    p.add_argument('--out')
    p.add_argument('--width', type=int, default=220)
    p.set_defaults(func=cmd_lineset)

    p = sub.add_parser('slice')
    p.add_argument('file')
    p.add_argument('--scene', required=True, help='source scene label')
    p.add_argument('--from', dest='start', type=int, required=True, help='first line index (inclusive)')
    p.add_argument('--to', dest='end', type=int, required=True, help='last line index (inclusive)')
    p.add_argument('--label', required=True, help="new scene label, e.g. '*ysc_demo'")
    p.add_argument('--title', help='chapter title text (default: none)')
    p.add_argument('--nexts', help='where the new scene goes next, e.g. *dummy2')
    p.add_argument('--prelude', choices=('none', 'auto'), default='none',
                   help="auto = replay the scene's earlier envupdate lines so background/bgm exist")
    p.add_argument('--out')
    p.set_defaults(func=cmd_slice)
    p = sub.add_parser('stage')
    p.add_argument('file')
    p.add_argument('rest', nargs='*', help=argparse.SUPPRESS)
    p.add_argument('--scene', help='scene label (not needed for `stage samples` / `stage diff`)')
    p.add_argument('--line', '--at', dest='line', type=int,
                   help='state as of this line index (default: end of scene)')
    p.add_argument('--obj', help='only this object (character name / bgm / stage)')
    p.add_argument('--changes', action='store_true', help='list envupdate lines instead of the final state')
    p.add_argument('--kind', help='stage samples: bg|char|bgm|msgwin|effect')
    p.add_argument('--out', help='stage samples: catalog JSON (default out/stage_samples.json)')
    p.add_argument('--limit', type=int, default=60)
    p.set_defaults(func=cmd_stage)

    p = sub.add_parser('stageset')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--line', type=int, required=True, help='line index of the envupdate to edit')
    p.add_argument('--obj', required=True, help='object name (character / bgm / stage ...)')
    p.add_argument('--class', dest='cls', help='object class, when the name is ambiguous')
    p.add_argument('--section', choices=['update', 'revupdate', 'any'], default='update',
                   help='which payload to edit (default update; revupdate is the revert state)')
    p.add_argument('--set', action='append', metavar='PATH=VALUE', help='e.g. redraw.imageFile.options.face=07')
    p.add_argument('--add', action='append', metavar='NAME=VALUE', help='append a new action entry, e.g. zpos=120')
    p.add_argument('--del', dest='drop', action='append', metavar='NAME', help='delete a top-level key or action entry')
    p.add_argument('--sync', action='store_true', help='mirror the value into later per-text env snapshots')
    p.add_argument('--out')
    p.set_defaults(func=cmd_stageset)
    p = sub.add_parser('sel')
    p.add_argument('file')
    p.add_argument('--scene', help='only this scene label')
    p.set_defaults(func=cmd_sel)

    p = sub.add_parser('seladd')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--text', required=True, help='option label shown to the player')
    p.add_argument('--to', required=True, help='target label, e.g. *part_005_01D')
    p.add_argument('--storage', help='target file (default: this file)')
    p.add_argument('--eval', help='visibility condition, e.g. CheckBranchFlags(".checkMOUTH")')
    p.add_argument('--tag-prefix', dest='tag_prefix', help='flag prefix, only needed for an empty scene')
    p.add_argument('--out')
    p.set_defaults(func=cmd_seladd)

    p = sub.add_parser('seldel')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True, help='0-based option index (see sel)')
    p.add_argument('--out')
    p.set_defaults(func=cmd_seldel)

    p = sub.add_parser('seltext')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True)
    p.add_argument('--text', required=True)
    p.add_argument('--out')
    p.set_defaults(func=cmd_seltext)

    p = sub.add_parser('unplay')
    p.add_argument('file')
    p.add_argument('--scene', help='scene label, e.g. *chapter1-1')
    p.add_argument('--all', action='store_true', help='dump every scene into a directory of .play files')
    p.add_argument('--lang', default='cn')
    p.add_argument('--as-label', help='write a different scene label (to compile as a new scene)')
    p.add_argument('--no-cmd', action='store_true', help='drop unsupported commands instead of @cmd lines')
    p.add_argument('--keep-all', action='store_true',
                   help='also keep startline/delayrun/msgoff/msgon/quickmenu as @cmd lines')
    p.add_argument('--split-env', action='store_true',
                   help='split multi-entity envupdate into @bg/@bgm/@show/@hide directives (for krkr playback)')
    p.add_argument('--out', help='output .play (default: out/<scene>.play)')
    p.add_argument('--dry-run', action='store_true', help='print to stdout instead of writing')
    p.set_defaults(func=cmd_unplay)

    p = sub.add_parser('serve')
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--dir', help='directory listed by default (default: YSC_SCN_DIR or ./out)')
    p.add_argument('--open', action='store_true', help='open the browser')
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser('stagediff')
    p.add_argument('spec', help='left state, FILE:SCENE[:LINE]')
    p.add_argument('diff', help='right state, FILE:SCENE[:LINE]')
    p.set_defaults(func=cmd_stagediff)

    p = sub.add_parser('play')
    p.add_argument('play', help='screenplay file (UTF-8)')
    p.add_argument('--scn', required=True, help='base .scn')
    p.add_argument('--template', help='scene to clone the text entry shape from')
    p.add_argument('--title', help='scene title')
    p.add_argument('--attach', help='also rewrite this scene\'s nexts to jump into the new scene')
    p.add_argument('--replace', help='rewrite this existing scene in place instead of appending')
    p.add_argument('--lang', help='write this language track (overrides the play `lang` header; default cn for --replace)')
    p.add_argument('--voice-dir', help='warn when @voice files are not in this directory')
    p.add_argument('--catalog', help='stage sample catalog (default: out/stage_samples.json if present)')
    p.add_argument('--out')
    p.add_argument('--dry-run', action='store_true')
    p.set_defaults(func=cmd_play)

    p = sub.add_parser('newscene')
    p.add_argument('file')
    p.add_argument('--label', required=True, help='new scene label, e.g. *ysc_demo')
    p.add_argument('--text', help='the one line this play scene shows')
    p.add_argument('--speaker', help='speaker name for the new line')
    p.add_argument('--next', help='next scene label, e.g. *dummy2')
    p.add_argument('--storage', help='file the next target lives in (default: this file)')
    p.add_argument('--title', help='chapter title shown in the UI')
    p.add_argument('--from', dest='template', help='template scene label to clone')
    p.add_argument('--choice', action='store_true', help='build a choice scene instead of a play scene')
    p.add_argument('--opt', action='append', help="choice option, 'text|*target' (@storage optional)")
    p.add_argument('--out')
    p.set_defaults(func=cmd_newscene)

    p = sub.add_parser('replace')
    p.add_argument('file')
    p.add_argument('--old', required=True, help='text to look for')
    p.add_argument('--new', required=True, help='replacement text')
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--scene', help='limit to one scene label')
    p.add_argument('--exact', action='store_true', help='whole line must match exactly')
    p.add_argument('--dry-run', dest='dry_run', action='store_true')
    p.add_argument('--limit', type=int, default=20)
    p.add_argument('--out')
    p.set_defaults(func=cmd_replace)

    p = sub.add_parser('voice')
    p.add_argument('file')
    p.add_argument('--scene', help='limit to one scene label')
    p.add_argument('--lang', help='jp (default), en, cn, tw ...')
    p.add_argument('--limit', type=int, default=20)
    p.set_defaults(func=cmd_voice)

    p = sub.add_parser('voiceref')
    p.add_argument('file')
    p.add_argument('--scene', help='limit to one scene label')
    p.add_argument('--line', type=int, help='0-based line index inside --scene')
    p.add_argument('--line-all-scenes', dest='line_all_scenes', action='store_true',
                   help='apply --line to every scene (index is per scene)')
    p.add_argument('--old', help='only names containing this string')
    p.add_argument('--new', required=True, help="new voice name, e.g. my_voice_001.ogg")
    p.add_argument('--dry-run', dest='dry_run', action='store_true')
    p.add_argument('--out')
    p.set_defaults(func=cmd_voiceref)

    p = sub.add_parser('addvoice')
    p.add_argument('file')
    p.add_argument('--scene', required=True)
    p.add_argument('--idx', type=int, required=True, help='text index (1-based) the voice belongs to')
    p.add_argument('--voice', required=True, help='audio name, e.g. ann_001_0005.ogg or voice/x.ogg|DSP_x')
    p.add_argument('--bus', default='DSP_テレビ', help='audio bus suffix (default DSP_テレビ)')
    p.add_argument('--speaker', help='speaker name stored in the command')
    p.add_argument('--type', type=int, help='voice type number (default 1)')
    p.add_argument('--out')
    p.set_defaults(func=cmd_addvoice)

    p = sub.add_parser('patch')
    p.add_argument('base')
    p.add_argument('patch')
    p.add_argument('--out')
    p.set_defaults(func=cmd_patch)

    a = ap.parse_args(argv)
    if not getattr(a, 'func', None):
        ap.print_help()
        return 2
    return a.func(a) or 0


if __name__ == '__main__':
    sys.exit(main())
