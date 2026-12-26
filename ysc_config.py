# -*- coding: utf-8 -*-
"""ysc_config.py — Portable configuration & path discovery for YSC Studio.

Resolution priority (highest first):
  1. Environment variables:
       YSC_GAME_DIR    — User's legally-owned installed game directory (optional)
       YSC_GAME_EXE    — Executable filename inside game dir (default: tenshi_sz.exe)
       YSC_ASSETS_DIR  — Extracted assets root (optional, read-only)
       YSC_SCN_DIR     — Default .scn scenario directory for CLI/web (optional)
       YSC_BG_DIR      — Background image directory (optional)
       YSC_TACHIE_DIR  — Pre-rendered tachie manifest directory (optional)
       YSC_KRKR_ROOT   — Companion krkr-studio repository directory (optional)
  2. Optional local config file (gitignored): ysc_config.local.json (or ysc_config.json)
  3. Relative sibling auto-discovery (e.g., ../krkr-studio or ../krkr)
  4. Safe standalone defaults (empty external paths; all workspace outputs under ./out)
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_LOCAL_CONFIG_NAMES = ('ysc_config.local.json', 'ysc_config.json')


def load_local_config():
    for name in _LOCAL_CONFIG_NAMES:
        p = os.path.join(HERE, name)
        if os.path.isfile(p):
            try:
                with open(p, 'r', encoding='utf-8') as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return {}


_CFG = load_local_config()


def _resolve_dir(env_keys, cfg_key, candidates=()):
    for ek in env_keys:
        v = (os.environ.get(ek) or '').strip()
        if v:
            return v
    v = str(_CFG.get(cfg_key) or '').strip()
    if v:
        return os.path.abspath(os.path.join(HERE, v)) if not os.path.isabs(v) else v
    for c in candidates:
        if c and os.path.isdir(c):
            return c
    return ''


def get_game_dir():
    return _resolve_dir(('YSC_GAME_DIR',), 'game_dir')


def get_pack_game_dir():
    return _resolve_dir(('YSC_PACK_GAME_DIR', 'YSC_GAME_DIR'), 'pack_game_dir') or get_game_dir()


def get_game_exe():
    v = (os.environ.get('YSC_GAME_EXE') or '').strip() or str(_CFG.get('game_exe') or '').strip()
    return v or 'tenshi_sz.exe'


def get_assets_dir():
    return _resolve_dir(('YSC_ASSETS_DIR',), 'assets_dir')


def get_scn_dir():
    v = _resolve_dir(('YSC_SCN_DIR', 'YSC_DIR'), 'scn_dir')
    if v:
        return v
    assets = get_assets_dir()
    if assets:
        adult = os.path.join(assets, 'adult')
        if os.path.isdir(adult):
            return adult
    return os.path.join(HERE, 'out')


def get_krkr_root():
    parent = os.path.dirname(HERE)
    return _resolve_dir(
        ('YSC_KRKR_ROOT', 'KRKR_ROOT'),
        'krkr_root',
        candidates=(
            os.path.join(parent, 'krkr-studio'),
            os.path.join(parent, 'krkr'),
        ),
    )


def get_tachie_dir():
    krkr = get_krkr_root()
    cands = [os.path.join(HERE, 'assets', 'tachie')]
    if krkr:
        cands.append(os.path.join(krkr, 'assets', 'tachie'))
    return _resolve_dir(('YSC_TACHIE_DIR',), 'tachie_dir', candidates=cands)


def get_bg_dirs():
    out = []
    explicit = _resolve_dir(('YSC_BG_DIR',), 'bg_dir')
    if explicit:
        out.append(explicit)
    assets = get_assets_dir()
    if assets:
        out.append(os.path.join(assets, 'data', 'bgimage'))
    krkr = get_krkr_root()
    if krkr:
        out.append(os.path.join(krkr, 'out', 'showcase', 'data', 'bgimage'))
        out.append(os.path.join(krkr, 'assets', 'custom', 'bg'))
    return out
