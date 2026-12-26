# -*- coding: utf-8 -*-
"""YSC branch authoring: choice options (selects) and brand-new scenes.

Structure probed on the retail data (118 .scn / 1261 scenes / 91 choice scenes):

  scene     = {firstLine, label, lines, nexts, spCount, title, version,
               texts?, preevals?, postevals?, selectInfo?, selects?, jumplabels?}
  line      = int (bare text index) | str (marker) | [textIndex, envDict, ..., <global line no>]
  spCount   == number of text-showing lines (list lines) -- 1261/1261 scenes
  firstLine == global line number of the scene's first line

  selects[i] = {storage, target, text, tag, selidx, render, exp[, eval][, icon]}
      tag    = '<prefix>:<k>'                      e.g. 's005*part_005_sel1:1'
      exp    = 'SetBranchFlags("<prefix>",<k>)'
      selidx = k-1
      eval   = optional visibility condition        e.g. 'CheckBranchFlags(".checkMOUTH")'
  selectInfo = {'_line': <global line number where the choice pops up>}

A choice scene is a 1-line scene with nexts = None, no texts, and _line == firstLine;
the engine pops the choice as soon as that line has run, so jumping into it shows
the options immediately (used by the in-game A/B).

Everything that clones a scene must deepcopy: the PSB tree dedupes equal subtrees,
so an alias would edit the template scene too.
"""
import copy
import re

import ysc_lang

OPT_KEYS = ('storage', 'target', 'text', 'tag', 'selidx', 'render', 'exp')


# --------------------------------------------------------------------------- #
def select_scenes(root):
    for i, sc in enumerate(root.get('scenes') or []):
        if isinstance(sc, dict) and sc.get('selects'):
            yield i, sc


def find_scene(root, label):
    for _, sc in enumerate(root.get('scenes') or []):
        if isinstance(sc, dict) and str(sc.get('label')) == label:
            return sc
    return None


def options(scene):
    return [o for o in (scene.get('selects') or []) if isinstance(o, dict)]


def ref_prefix(scene):
    """'s005*part_005_sel1' -- the flag name shared by tag and exp."""
    for o in options(scene):
        tag = str(o.get('tag') or '')
        if ':' in tag:
            return tag.rsplit(':', 1)[0]
    for o in options(scene):
        m = re.search(r'SetBranchFlags\("([^"]+)"', str(o.get('exp') or ''))
        if m:
            return m.group(1)
    raise SystemExit('cannot derive a flag prefix: scene %s has no tag/exp to copy'
                     % scene.get('label'))


def ref_index(o):
    tag = str(o.get('tag') or '')
    if ':' in tag:
        try:
            return int(tag.rsplit(':', 1)[1])
        except ValueError:
            pass
    return int(o.get('selidx') or 0) + 1


def new_option(prefix, k, text, target, storage, eval_=None, exp=None, icon=None):
    o = {
        'exp': exp or 'SetBranchFlags("%s",%d)' % (prefix, k),
        'render': 1,
        'selidx': k - 1,
        'storage': storage,
        'tag': '%s:%d' % (prefix, k),
        'target': target,
        'text': text,
    }
    if eval_:
        o['eval'] = eval_
    if icon:
        o['icon'] = icon
    return o


def add_option(scene, text, target, storage=None, eval_=None, exp=None, icon=None,
               prefix=None):
    if not isinstance(scene.get('selects'), list):
        scene['selects'] = []
    existing = options(scene)
    if existing:
        prefix = prefix or ref_prefix(scene)
        k = max([ref_index(o) for o in existing] or [0]) + 1
    else:
        if not prefix:
            raise SystemExit('--tag-prefix is required when the scene has no options to copy')
        k = 1
    o = new_option(prefix, k, text, target, storage, eval_, exp, icon)
    scene['selects'].append(o)
    if 'selectInfo' not in scene:
        scene['selectInfo'] = {'_line': scene.get('firstLine') or 0}
    return o


def drop_option(scene, index):
    opts = options(scene)
    if not (0 <= index < len(opts)):
        return None
    gone = scene['selects'].pop(index)
    for j, o in enumerate(options(scene)):
        o['selidx'] = j
    return gone


def set_option_text(scene, index, text):
    opts = options(scene)
    if not (0 <= index < len(opts)):
        return None
    old = opts[index].get('text')
    scene['selects'][index]['text'] = text
    return old


def validate(scene, notes=None):
    """Structural checks that keep the engine from guessing.

    Scenes written in the old hand-made style (tag '025_01A', exp
    'f.sel25_flag = 0 , f.ena ++') have no shared flag prefix; their prefix
    checks are skipped and reported through `notes` instead of failing.
    """
    problems = []
    opts = options(scene)
    if not opts:
        return problems
    try:
        prefix = ref_prefix(scene)
    except SystemExit:
        prefix = None
        if notes is not None:
            notes.append('scene %s uses a legacy flag style (tag %r / exp %r): '
                         'prefix checks skipped'
                         % (scene.get('label'), opts[0].get('tag'), opts[0].get('exp')))
    seen = set()
    for j, o in enumerate(opts):
        if o.get('selidx') != j:
            problems.append('selects[%d].selidx is %r, expected %d'
                            % (j, o.get('selidx'), j))
        tag = str(o.get('tag') or '')
        if tag in seen:
            problems.append('duplicate tag %s' % tag)
        seen.add(tag)
        if prefix:
            if not tag.startswith(prefix + ':'):
                problems.append('selects[%d].tag %r does not follow %r'
                                % (j, tag, prefix + ':k'))
            if 'SetBranchFlags("%s"' % prefix not in str(o.get('exp') or ''):
                problems.append('selects[%d].exp %r does not set the scene flag'
                                % (j, o.get('exp')))
        for k in ('storage', 'target', 'text'):
            if not o.get(k):
                problems.append('selects[%d].%s is empty' % (j, k))
        if str(o.get('target') or '') and not str(o.get('target')).startswith('*'):
            problems.append('selects[%d].target %r is not a *label'
                            % (j, o.get('target')))
    info = scene.get('selectInfo')
    if not isinstance(info, dict) or '_line' not in info:
        problems.append('selectInfo._line is missing')
    elif not isinstance(info['_line'], int):
        problems.append('selectInfo._line is not an int')
    return problems


# --------------------------------------------------------------------------- #
def _is_text_line(item):
    return isinstance(item, list) and bool(item) and isinstance(item[0], int)


def sp_count(lines):
    return sum(1 for item in lines or [] if _is_text_line(item))


def max_line_no(root):
    top = 0
    for sc in root.get('scenes') or []:
        if not isinstance(sc, dict):
            continue
        fl = sc.get('firstLine')
        if isinstance(fl, int) and fl > top:
            top = fl
        for item in sc.get('lines') or []:
            if isinstance(item, list) and item and isinstance(item[-1], int):
                if item[-1] > top:
                    top = item[-1]
    return top


def _renumber(lines, base):
    out = copy.deepcopy(lines)
    for i, item in enumerate(out):
        if isinstance(item, list) and item and isinstance(item[-1], int):
            item[-1] = base + i
    return out


def _set_all_languages(entry, text):
    vs = ysc_lang.variants(entry)
    if not vs:
        raise SystemExit('template text entry has no language variants')
    for li in range(len(vs)):
        entry = ysc_lang.set_text(entry, li, text)
    return entry


def play_scene(root, label, template, text, target=None, storage=None,
               title=None, speaker=None):
    """A one-text scene cloned from a template scene in the same file."""
    if not isinstance(template, dict):
        raise SystemExit('template scene not found')
    tpl_texts = template.get('texts') or []
    if not tpl_texts:
        raise SystemExit('template %s has no texts to copy a text entry from'
                         % template.get('label'))
    sc = copy.deepcopy(template)
    lines = sc.get('lines') or []
    cut = None
    for i, item in enumerate(lines):
        if _is_text_line(item) or isinstance(item, int):
            cut = i + 1
            break
    picked = copy.deepcopy(lines[:cut] if cut else lines[:1])
    entry = _set_all_languages(copy.deepcopy(tpl_texts[0]), text)
    if speaker is not None:
        entry[0] = speaker
    base = max_line_no(root) + 1
    for key in ('selects', 'selectInfo', 'jumplabels', 'preevals', 'postevals'):
        sc.pop(key, None)
    sc['label'] = label
    sc['title'] = template.get('title') if title is None else title
    sc['lines'] = _renumber(picked, base)
    sc['texts'] = [entry]
    sc['firstLine'] = base
    sc['spCount'] = sp_count(sc['lines'])
    if target:
        sc['nexts'] = [{'storage': storage or root.get('name'), 'target': target, 'type': 0}]
    else:
        sc['nexts'] = []
    return sc


def choice_scene(root, label, template, opts, title=None):
    """A one-line scene whose only job is to pop the choice (nexts = None).

    opts: list of dicts with text / target / optional storage, eval, icon.
    """
    if not isinstance(template, dict):
        raise SystemExit('template scene not found')
    sc = copy.deepcopy(template)
    lines = sc.get('lines') or []
    picked = copy.deepcopy(lines[:1]) if lines else []
    base = max_line_no(root) + 1
    for key in ('texts', 'selects', 'selectInfo', 'jumplabels', 'preevals', 'postevals'):
        sc.pop(key, None)
    sc['label'] = label
    sc['title'] = template.get('title') if title is None else title
    sc['lines'] = _renumber(picked, base)
    sc['firstLine'] = base
    sc['spCount'] = sp_count(sc['lines'])
    sc['nexts'] = None
    sc['selectInfo'] = {'_line': base}
    sc['selects'] = []
    prefix = scene_tag(root, label) + str(label).lstrip('*')
    for i, o in enumerate(opts, 1):
        sc['selects'].append(new_option(
            prefix, i, o['text'], o['target'], o.get('storage') or root.get('name'),
            o.get('eval'), o.get('exp'), o.get('icon')))
    return sc


def scene_tag(root, label):
    """'s005*' style prefix used by the retail tags; the value is cosmetic."""
    core = str(label).lstrip('*').split('_')[0]
    return core + '*'


def append_scene(root, scene):
    if not isinstance(root.get('scenes'), list):
        root['scenes'] = []
    root['scenes'].append(scene)
    return len(root['scenes']) - 1
