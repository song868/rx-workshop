# -*- coding: utf-8 -*-
"""YSC game commands: browse the archive, apply patches, pack & install.

Kept apart from ysc.py so the editor-facing CLI stays small.  Register with
ysc_cmds.register(subparsers) from ysc.py.
"""
import os
import struct
import time

import ysc_io
import ysc_pack
import ysc_patch
import ysc_xp3

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, 'out')


def psb_header(raw):
    sig, ver, enc, hl = struct.unpack_from('<IHHI', raw, 0)
    if sig != 0x425350:
        raise SystemExit('not a PSB payload')
    return ver, enc


def parse_scn_bytes(raw):
    return ysc_io.load_bytes(raw)[1]


def archive_path(a):
    game = a.game or ysc_pack.DEFAULT_GAME
    base = a.base or ysc_pack.DEFAULT_BASE
    if not os.path.isabs(base):
        base = os.path.join(game, base)
    return game, base


def _out_path(name, tag='build'):
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    stem = name if name else 'ysc'
    return os.path.join(OUT_DIR, '%s-%s-%s.xp3' % (stem, tag, stamp))


# --------------------------------------------------------------------------- #
def cmd_entries(a):
    x = ysc_xp3.Xp3(a.archive)
    shown = 0
    for name in x.names():
        if a.filter and a.filter.lower() not in name.lower():
            continue
        if a.scripts and not name.lower().endswith('.scn'):
            continue
        print('%10d  %s' % (x.raw_sizes[name], name))
        shown += 1
    print('total %d / shown %d' % (len(x.names()), shown))
    return 0


def cmd_export(a):
    _, base = archive_path(a)
    n = ysc_pack.export_entry(base, a.name, a.out)
    print('exported %s -> %s  %d bytes' % (a.name, a.out, n))
    if a.ysl:
        class _A:
            pass
        o = _A()
        o.file = a.out
        o.out = a.ysl
        import ysc
        ysc.cmd_dump(o)
    return 0


def cmd_pack(a):
    _, base = archive_path(a)
    replacements = {}
    for spec in a.set or []:
        if '=' not in spec:
            raise SystemExit('--set expects ENTRY=FILE, got %r' % spec)
        entry, path = spec.split('=', 1)
        with open(path, 'rb') as f:
            replacements[entry] = f.read()
        print('load %-32s %d bytes  from %s' % (entry, len(replacements[entry]), path))
    out = a.out or _out_path('pack')
    bad = ysc_pack.pack(base, replacements, out, parse=parse_scn_bytes)
    print('out: %s' % out)
    return 0 if not bad else 1


def cmd_apply(a):
    game, base = archive_path(a)
    with open(a.patch, 'r', encoding='utf-8') as f:
        blocks = ysc_patch.parse(f.read())
    if not blocks:
        raise SystemExit('empty patch: %s' % a.patch)

    x = ysc_xp3.Xp3(base)
    replacements = {}
    reports = []
    failed = False
    for blk in blocks:
        entry = blk['entry'] or a.entry
        if not entry:
            raise SystemExit('patch block has no "entry" line and --entry was not given')
        if entry not in x.entries and entry + '.scn' in x.entries:
            entry = entry + '.scn'
        if entry not in x.entries:
            raise SystemExit('entry not found in %s: %s' % (base, entry))
        raw = x.read(entry)
        want = blk.get('base')
        if want:
            got = ysc_patch.digest(raw)
            if got != want:
                raise SystemExit('base anchor mismatch for %s:\n  patch expects %s\n  archive has    %s' % (
                    entry, want, got))
            print('base anchor: %s OK (%s)' % (entry, want[:16]))
        ver, enc = psb_header(raw)
        base_root = parse_scn_bytes(raw)
        work, done = ysc_patch.compile_on_root(base_root, blk['ops'])
        diff, unexpected = ysc_patch.gate(base_root, work)
        new_raw = ysc_io.dumps(work, version=ver, encrypted=enc)
        back = parse_scn_bytes(new_raw)
        fidelity = ysc_io.diff(work, back, limit=50)
        touched = []
        for op in blk['ops']:
            if op[1] and op[1] not in touched:
                touched.append(op[1])
        leaks = []
        for i, sc in enumerate(base_root.get('scenes') or []):
            if str(sc.get('label')) in touched:
                continue
            if not ysc_io.semantic_equal(sc, back['scenes'][i]):
                leaks.append('scene %d %s changed although no op targets it' % (i, sc.get('label')))
        ntexts_b = sum(len(sc.get('texts') or []) for sc in base_root.get('scenes') or [])
        ntexts_a = sum(len(sc.get('texts') or []) for sc in back.get('scenes') or [])
        reports.append((entry, blk['ops'], done, len(raw), len(new_raw), ntexts_b, ntexts_a,
                        fidelity, unexpected, leaks))
        if unexpected or fidelity or leaks:
            failed = True
        replacements[entry] = new_raw

    for entry, ops, done, nb, na, tb, ta, fidelity, unexpected, leaks in reports:
        print('=== %s' % entry)
        for line in done:
            print('  ' + line)
        print('  texts %d -> %d   bytes %d -> %d (%+.2f%%)' % (
            tb, ta, nb, na, 100.0 * (na - nb) / max(nb, 1)))
        if fidelity:
            print('  FIDELITY FAILED: %d diff(s)' % len(fidelity))
            for line in fidelity[:10]:
                print('    ' + line)
            failed = True
        else:
            print('  fidelity : OK')
        if unexpected:
            print('  GATE FAILED: %d unexpected change(s)' % len(unexpected))
            for line in unexpected[:10]:
                print('    ' + line)
            failed = True
        else:
            print('  gate     : OK (only whitelisted fields changed)')
        if leaks:
            print('  ISOLATION FAILED')
            for line in leaks[:10]:
                print('    ' + line)
            failed = True
        else:
            print('  isolation: OK')
    if failed:
        print('ABORTED: gates failed, nothing written')
        return 1

    if a.loose:
        files = dict((e, replacements[e]) for e in replacements)
        ysc_pack.install_loose(game, files, entries=list(replacements))
        print('installed (loose): %d file(s) in %s' % (len(files), game))
        return 0

    out = a.out or _out_path(os.path.splitext(os.path.basename(a.patch))[0])
    bad = ysc_pack.pack(base, replacements, out, parse=parse_scn_bytes)
    if bad:
        print('PACK VERIFY FAILED')
        return 1
    if a.install:
        ysc_pack.install_archive(game, out, base_name=os.path.basename(base),
                                 entries=list(replacements))
    else:
        print('built only: %s' % out)
        print('install with: ysc.py install "%s" --game "%s"' % (out, game))
    return 0


import ysc_config

HIKARI_GAME = ysc_config.get_game_dir()


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _seed_overlay(game, unenc, name, seed=None, log=print):
    """Create the loose overlay file the game already knows about.

    The overlay only redirects names the game reads, so the loose file must exist
    before deploy can replace it.  Two sources: --seed PATH, else the original
    entry inside the game's unencrypted.xp3.
    """
    import shutil
    dst = os.path.join(unenc, name)
    if seed:
        shutil.copy2(seed, dst)
        log('seed   : %s (from --seed %s)' % (dst, seed))
        return dst
    # 1) out\seed\<entry>：从任何一次解包留档的副本（推荐，跨安装可用）
    cached = os.path.join(OUT_DIR, 'seed', name)
    if os.path.exists(cached):
        shutil.copy2(cached, dst)
        log('seed   : %s (from cache %s)' % (dst, cached))
        return dst
    # 2) 明文覆盖包 unencrypted.xp3（当安装目录存在明文覆盖包时可直接提取基准条目）
    base = os.path.join(game, ysc_pack.DEFAULT_BASE)
    if os.path.exists(base):
        try:
            x = ysc_xp3.Xp3(base)
            for cand in (name, name + '.scn'):
                if cand in x:
                    raw = x.read(cand)
                    with open(dst, 'wb') as f:
                        f.write(raw)
                    log('seed   : %s (%d bytes from %s)' % (dst, len(raw), base))
                    return dst
            log('seed   : %s not in %s' % (name, base))
        except Exception as exc:
            log('seed   : cannot read %s (%s)' % (base, exc))
    else:
        log('seed   : no unencrypted.xp3 here (official CN packages are encrypted)')
    log('seed   : put an extracted copy at %s, or pass --seed ORIGINAL.scn' % cached)
    return None


def _deploy_one(src, name, game, unenc, seed, dry_run, quiet=False):
    import shutil
    dst = os.path.join(unenc, name)
    if not quiet:
        print('source : %s' % src)
        print('target : %s' % dst)
    if not os.path.exists(dst) and not dry_run:
        if not _seed_overlay(game, unenc, name, seed):
            raise SystemExit('target missing and not in any .xp3: pass --seed ORIGINAL.scn '
                             '(the overlay only redirects names the game already reads)')
        dst = os.path.join(unenc, name)
    elif not os.path.exists(dst):
        if quiet:
            print('%-5s %s  (target missing, needs --seed)' % ('skip', name))
            return 1, dst, None
        raise SystemExit('target missing (dry run): would need --seed ORIGINAL.scn')
    if dry_run:
        if quiet:
            print('%-5s %s  (dry run)' % ('ok', name))
        else:
            print('dry run: nothing written')
        return 0, dst, None
    bak = dst + '.orig'
    try:
        if not os.path.exists(bak):
            shutil.copy2(dst, bak)
            if not quiet:
                print('backup : %s' % bak)
        elif not quiet:
            print('backup : %s (kept)' % bak)
        shutil.copy2(src, dst)
    except OSError as exc:
        raise SystemExit('cannot write %s (%s)\nclose the game first: it keeps .scn files open'
                         % (dst, exc))
    src_tree = ysc_io.load(src)[1]
    dst_tree = ysc_io.load(dst)[1]
    same = ysc_io.semantic_equal(src_tree, dst_tree)
    if quiet:
        print('%-5s %s  %d bytes' % ('ok' if same else 'FAIL', name, os.path.getsize(dst)))
    else:
        print('written: %d bytes  sha256 %s' % (os.path.getsize(dst), _sha256(dst)[:16]))
        print('verify : %s' % ('OK (deployed copy reads back identical)' if same else 'FAILED'))
    if same and not quiet:
        print('launch : restart the game (tenshi_sz.exe); restore with: copy "%s" "%s"' % (bak, dst))
    return (0 if same else 1), dst, bak


def cmd_deploy(a):
    """Deploy compiled .scn file(s) into the official CN overlay (unencrypted\\<name>).

    A directory argument deploys every *.scn inside it, keeping file names.
    """
    game = a.game or HIKARI_GAME
    unenc = os.path.join(game, 'unencrypted')
    if not os.path.isdir(unenc):
        raise SystemExit('no unencrypted\\ under %s -- run the version.dll export first' % game)
    if os.path.isdir(a.file):
        import glob
        files = sorted(glob.glob(os.path.join(a.file, '*.scn')))
        if not files:
            raise SystemExit('no *.scn in %s' % a.file)
        print('dir    : %s   %d file(s)' % (a.file, len(files)))
        bad = 0
        for src in files:
            try:
                rc, _dst, _bak = _deploy_one(src, a.name or os.path.basename(src), game, unenc,
                                             a.seed, a.dry_run, quiet=True)
            except SystemExit as exc:
                print('%-5s %s  (%s)' % ('FAIL', os.path.basename(src), exc))
                rc = 1
            bad += 1 if rc else 0
        print('files  : %d deployed%s' % (len(files) - bad,
                                         ('  (%d failed)' % bad) if bad else ''))
        if not a.dry_run:
            print('launch : restart the game (tenshi_sz.exe); restore all with: python ysc.py deployed --restore')
        return 1 if bad else 0
    rc, _dst, bak = _deploy_one(a.file, a.name or os.path.basename(a.file),
                                game, unenc, a.seed, a.dry_run)
    return rc

def cmd_install(a):
    game, _ = archive_path(a)
    ysc_pack.install_archive(game, a.file, base_name=a.base or ysc_pack.DEFAULT_BASE,
                             entries=a.entry or [])
    return 0


def cmd_uninstall(a):
    game, _ = archive_path(a)
    ysc_pack.uninstall(game)
    return 0


def cmd_status(a):
    game, base = archive_path(a)
    ysc_pack.status(game, base_name=os.path.basename(base))
    return 0


def cmd_launch(a):
    game, _ = archive_path(a)
    ysc_pack.launch(game, exe=a.exe, wait=a.wait)
    return 0


def register(sub):
    p = sub.add_parser('entries')
    p.add_argument('archive')
    p.add_argument('--filter')
    p.add_argument('--scripts', action='store_true')
    p.set_defaults(func=cmd_entries)

    p = sub.add_parser('extract', help='pull one archive entry out as a .scn')
    p.add_argument('name')
    p.add_argument('--out', required=True)
    p.add_argument('--ysl')
    p.add_argument('--game')
    p.add_argument('--base')
    p.set_defaults(func=cmd_export)

    p = sub.add_parser('pack')
    p.add_argument('--game')
    p.add_argument('--base')
    p.add_argument('--set', action='append')
    p.add_argument('--out')
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser('apply')
    p.add_argument('patch')
    p.add_argument('--game')
    p.add_argument('--base')
    p.add_argument('--entry')
    p.add_argument('--out')
    p.add_argument('--install', action='store_true')
    p.add_argument('--loose', action='store_true')
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser('deploy')
    p.add_argument('file')
    p.add_argument('--game', help='HikariField install dir (default: %s)' % HIKARI_GAME)
    p.add_argument('--name', help='overlay entry name (default: basename of FILE)')
    p.add_argument('--seed', help='original .scn to create a missing overlay entry from '
                                  '(default: read it out of unencrypted.xp3)')
    p.add_argument('--dry-run', action='store_true')
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser('install')
    p.add_argument('file')
    p.add_argument('--game')
    p.add_argument('--base')
    p.add_argument('--entry', action='append')
    p.set_defaults(func=cmd_install)

    p = sub.add_parser('uninstall')
    p.add_argument('--game')
    p.add_argument('--base')
    p.set_defaults(func=cmd_uninstall)

    p = sub.add_parser('status')
    p.add_argument('--game')
    p.add_argument('--base')
    p.set_defaults(func=cmd_status)

    p = sub.add_parser('launch')
    p.add_argument('--game')
    p.add_argument('--base')
    p.add_argument('--exe', default=ysc_pack.GAME_EXE)
    p.add_argument('--wait', type=int, default=0)
    p.set_defaults(func=cmd_launch)
