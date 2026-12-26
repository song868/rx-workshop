# -*- coding: utf-8 -*-
"""YSC pack: move a rebuilt .scn into (and out of) the installed game.

Two install channels:

  archive  (default)  rebuild <game>/unencrypted.xp3 with the changed entries
                      replaced.  This is the channel the Chinese patch itself
                      uses (its loader hook reads unencrypted.xp3 first), so it
                      always takes effect.  The original archive is backed up
                      once as *.ysc-bak and restored by 'uninstall'.

  loose    (opt-in)   drop the changed .scn files into the game directory as
                      plain files (file:// is searched before archive://), no
                      300 MB rewrite.  Use 'uninstall' to delete them.
"""
import hashlib
import json
import os
import shutil
import subprocess
import time

import ysc_config
import ysc_xp3

DEFAULT_GAME = ysc_config.get_pack_game_dir()
DEFAULT_BASE = 'unencrypted.xp3'
MANIFEST = 'ysc_manifest.json'
BACKUP_SUFFIX = '.ysc-bak'
GAME_EXE = ysc_config.get_game_exe()


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def storage_of(entry):
    """'【共通】01.ks.scn' -> '【共通】01.ks' (the name nexts store)."""
    return entry[:-4] if entry.lower().endswith('.scn') else entry


def export_entry(archive_path, name, out_scn):
    x = ysc_xp3.Xp3(archive_path)
    if not x.has(name):
        raise SystemExit('entry not found: %s' % name)
    data = x.read(name)
    parent = os.path.dirname(os.path.abspath(out_scn))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(out_scn, 'wb') as f:
        f.write(data)
    return len(data)


def verify_repack(base_path, out_path, replacements, parse=None, log=print):
    """Prove a rebuilt archive is faithful: same entry list, untouched bytes
    identical, replaced bytes identical, and every replaced .scn parses."""
    base = ysc_xp3.Xp3(base_path)
    out = ysc_xp3.Xp3(out_path)
    if base.names() != out.names():
        only_b = [n for n in base.names() if n not in out.entries]
        only_o = [n for n in out.names() if n not in base.entries]
        raise SystemExit('entry list changed: missing=%r extra=%r' % (only_b[:5], only_o[:5]))
    bad = []
    checked = 0
    for name in base.names():
        a = base.read(name)
        b = out.read(name)
        if name in replacements:
            if b != replacements[name]:
                bad.append('%s: replaced bytes differ' % name)
        elif a != b:
            bad.append('%s: untouched entry changed (%d -> %d bytes)' % (name, len(a), len(b)))
        checked += 1
    if parse is not None:
        for name in replacements:
            if name.lower().endswith('.scn'):
                try:
                    parse(out.read(name))
                except Exception as exc:
                    bad.append('%s: does not parse (%s)' % (name, exc))
    log('verify: %d entries, %d replaced, %d problem(s)' % (checked, len(replacements), len(bad)))
    for b in bad:
        log('  ' + b)
    return bad


def pack(base_path, replacements, out_path, parse=None, log=print):
    """Rebuild the whole archive with replacements applied, then verify."""
    log('repack: %s -> %s  (%d entries replaced)' % (base_path, out_path, len(replacements)))
    t0 = time.time()
    n, pos = ysc_xp3.repack(base_path, replacements, out_path, compress=True,
                            log=lambda s: log(s))
    log('repack: %d entries, %.1f MB in %.1f s' % (n, os.path.getsize(out_path) / 1048576.0,
                                                   time.time() - t0))
    bad = verify_repack(base_path, out_path, replacements, parse=parse, log=log)
    return bad


# --------------------------------------------------------------------------- #
# install / uninstall
# --------------------------------------------------------------------------- #
def _manifest_path(game):
    return os.path.join(game, MANIFEST)


def load_manifest(game):
    p = _manifest_path(game)
    if not os.path.exists(p):
        return None
    with open(p, 'r', encoding='utf-8') as f:
        return json.load(f)


def install_archive(game, new_path, base_name=DEFAULT_BASE, entries=None, log=print):
    base_path = os.path.join(game, base_name)
    if not os.path.exists(base_path):
        raise SystemExit('game archive not found: %s' % base_path)
    bak = base_path + BACKUP_SUFFIX
    new_sha = sha256(new_path)
    if not os.path.exists(bak):
        shutil.copy2(base_path, bak)
        log('backup: %s (%.1f MB)' % (bak, os.path.getsize(bak) / 1048576.0))
    else:
        old = load_manifest(game) or {}
        if old.get('backup_sha256') and old['backup_sha256'] != sha256(bak):
            log('warning: existing backup differs from recorded sha256 (not overwritten)')
    tmp = base_path + '.ysc-tmp'
    shutil.copy2(new_path, tmp)
    if sha256(tmp) != new_sha:
        os.remove(tmp)
        raise SystemExit('copy verification failed')
    os.replace(tmp, base_path)
    if sha256(base_path) != new_sha:
        raise SystemExit('installed archive sha mismatch')
    man = {
        'version': 1,
        'channel': 'archive',
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'base': base_name,
        'backup': os.path.basename(bak),
        'installed_sha256': new_sha,
        'installed_bytes': os.path.getsize(base_path),
        'backup_sha256': sha256(bak),
        'entries': list(entries or []),
        'loose': [],
    }
    with open(_manifest_path(game), 'w', encoding='utf-8') as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    log('installed: %s  (%.1f MB)  entries=%d' % (base_path,
                                                   os.path.getsize(base_path) / 1048576.0,
                                                   len(man['entries'])))
    return man


def install_loose(game, files, entries=None, log=print):
    man = load_manifest(game) or {
        'version': 1, 'channel': 'loose', 'time': '',
        'base': DEFAULT_BASE, 'backup': DEFAULT_BASE + BACKUP_SUFFIX,
        'entries': [], 'loose': [],
    }
    written = []
    for name, data in files.items():
        p = os.path.join(game, name)
        parent = os.path.dirname(os.path.abspath(p))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent)
        tmp = p + '.ysc-tmp'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
        if os.path.getsize(p) != len(data):
            raise SystemExit('loose write verification failed: %s' % p)
        written.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        log('loose: %s  (%d bytes)' % (p, len(data)))
    man['channel'] = 'loose'
    man['time'] = time.strftime('%Y-%m-%d %H:%M:%S')
    man['entries'] = sorted(set(man.get('entries') or []) | set(entries or []))
    man['loose'] = [w for w in man.get('loose') or [] if w['path'] not in files] + written
    with open(_manifest_path(game), 'w', encoding='utf-8') as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    return man


def uninstall(game, log=print):
    man = load_manifest(game)
    if not man:
        log('nothing to uninstall (no %s)' % MANIFEST)
        return False
    removed = 0
    for item in man.get('loose') or []:
        p = os.path.join(game, item['path'])
        if os.path.exists(p):
            os.remove(p)
            removed += 1
            log('removed loose: %s' % p)
    if man.get('channel') == 'archive':
        base_path = os.path.join(game, man.get('base') or DEFAULT_BASE)
        bak = os.path.join(game, man.get('backup') or (os.path.basename(base_path) + BACKUP_SUFFIX))
        if not os.path.exists(bak):
            raise SystemExit('backup missing, cannot restore: %s' % bak)
        tmp = base_path + '.ysc-tmp'
        shutil.copy2(bak, tmp)
        os.replace(tmp, base_path)
        log('restored: %s  (%.1f MB)' % (base_path, os.path.getsize(base_path) / 1048576.0))
    os.remove(_manifest_path(game))
    log('uninstall done (loose removed: %d)' % removed)
    return True


def status(game, base_name=DEFAULT_BASE, log=print):
    base_path = os.path.join(game, base_name)
    man = load_manifest(game)
    log('game   : %s' % game)
    if os.path.exists(base_path):
        log('archive: %s  %.1f MB  sha256=%s' % (base_path, os.path.getsize(base_path) / 1048576.0,
                                                 sha256(base_path)[:16]))
    bak = base_path + BACKUP_SUFFIX
    if os.path.exists(bak):
        log('backup : %s  %.1f MB  sha256=%s' % (bak, os.path.getsize(bak) / 1048576.0,
                                                 sha256(bak)[:16]))
    if not man:
        log('manifest: none (clean state)')
        return man
    log('manifest: channel=%s  installed=%s  entries=%d  loose=%d' % (
        man.get('channel'), man.get('time'), len(man.get('entries') or []), len(man.get('loose') or [])))
    for e in man.get('entries') or []:
        log('  entry: %s' % e)
    for w in man.get('loose') or []:
        p = os.path.join(game, w['path'])
        log('  loose: %s  %s' % (w['path'], 'ok' if os.path.exists(p) else 'MISSING'))
    cur = sha256(base_path) if os.path.exists(base_path) else ''
    if man.get('channel') == 'archive' and cur and man.get('installed_sha256'):
        log('archive matches install: %s' % ('YES' if cur == man['installed_sha256'] else 'NO'))
    return man


def launch(game, exe=GAME_EXE, wait=0, log=print):
    path = os.path.join(game, exe)
    if not os.path.exists(path):
        raise SystemExit('exe not found: %s' % path)
    p = subprocess.Popen([path], cwd=game)
    log('launched %s pid=%d' % (path, p.pid))
    if wait:
        try:
            p.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            pass
    return p
