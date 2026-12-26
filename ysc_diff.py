# -*- coding: utf-8 -*-
"""差分预览：把两个 .scn 的台词并排写成一张 HTML。

只读：load 两份文件，按场景标签对齐 texts，逐句取同一种语言的文本做比较。
输出给二创作者看「这次到底改了什么」，不改任何 .scn。
"""
import html
import os

import ysc_io
import ysc_lang


def _texts(root, lang):
    try:
        li = ysc_lang.index_of(root, lang)
    except Exception:
        li = 0
    out = {}
    for _i, sc in enumerate(root.get('scenes') or []):
        lab = str(sc.get('label'))
        rows = []
        for entry in sc.get('texts') or []:
            t = ysc_lang.get_text(entry, li, fallback=False)
            sp = entry[0] if isinstance(entry, list) and entry else None
            rows.append({'sp': sp if isinstance(sp, str) else None,
                         't': t if isinstance(t, str) else None})
        out[lab] = rows
    return out, li


def _cmds(root):
    out = {}
    skip = {'startline', 'delayrun'}
    for sc in root.get('scenes') or []:
        sig = [ln[0] for ln in (sc.get('lines') or [])
               if isinstance(ln, list) and ln and isinstance(ln[0], str) and ln[0] not in skip]
        out[str(sc.get('label'))] = sig
    return out


def _choices(root, lang):
    codes = ysc_lang.codes(root)
    try:
        li = codes.index(lang) + 1
    except ValueError:
        li = 0
    out = {}
    for sc in root.get('scenes') or []:
        opts = []
        for sel in sc.get('selects') or []:
            if not isinstance(sel, dict):
                continue
            txt = str(sel.get('text') or '')
            langs = sel.get('language') or []
            if 0 <= li < len(langs) and isinstance(langs[li], dict):
                txt = str(langs[li].get('text') or txt)
            opts.append((txt, str(sel.get('target') or '')))
        out[str(sc.get('label'))] = opts
    return out


def collect(base_path, edit_path, lang='cn', max_lines=0):
    _p, base = ysc_io.load(base_path)
    _p, edit = ysc_io.load(edit_path)
    bmap, bli = _texts(base, lang)
    emap, eli = _texts(edit, lang)
    bcmd, ecmd = _cmds(base), _cmds(edit)
    bopt, eopt = _choices(base, lang), _choices(edit, lang)
    codes = ysc_lang.codes(edit)
    scenes = []
    n_rows = n_changed = 0
    for _i, sc in enumerate(edit.get('scenes') or []):
        lab = str(sc.get('label'))
        old = bmap.get(lab) or []
        new = emap.get(lab) or []
        rows = []
        for j in range(max(len(old), len(new))):
            if max_lines and len(rows) >= max_lines:
                break
            o = old[j] if j < len(old) else None
            n = new[j] if j < len(new) else None
            ot = (o or {}).get('t')
            nt = (n or {}).get('t')
            osp = (o or {}).get('sp')
            nsp = (n or {}).get('sp')
            changed = (ot != nt) or (osp != nsp)
            if changed:
                n_changed += 1
            rows.append({'idx': j + 1, 'old': ot, 'new': nt,
                         'old_sp': osp, 'new_sp': nsp, 'changed': changed,
                         'missing_old': o is None, 'missing_new': n is None})
        n_rows += len(rows)
        cb, ce = bcmd.get(lab, []), ecmd.get(lab, [])
        ob, oe = bopt.get(lab, []), eopt.get(lab, [])
        oadd = [o for o in oe if o not in ob]
        odel = [o for o in ob if o not in oe]
        scenes.append({'label': lab, 'rows': rows,
                       'changed': sum(1 for r in rows if r['changed']),
                       'only_base': lab not in emap,
                       'new_scene': lab not in bmap,
                       'cmd_base': len(cb), 'cmd_edit': len(ce),
                       'cmd_changed': cb != ce,
                       'opt_added': oadd, 'opt_removed': odel,
                       'opt_changed': bool(oadd or odel)})
    for lab in bmap:
        if lab not in emap:
            n_rows += len(bmap[lab])
            n_changed += len(bmap[lab])
            scenes.append({'label': lab, 'rows': [],
                           'changed': len(bmap[lab]), 'only_base': True,
                           'new_scene': False,
                           'removed': len(bmap[lab])})
    cmd_scenes = sum(1 for sc in scenes if sc.get('cmd_changed'))
    choice_scenes = sum(1 for sc in scenes if sc.get('opt_changed'))
    return {'scenes': scenes, 'lang': codes[eli] if 0 <= eli < len(codes) else lang,
            'cmd_scenes': cmd_scenes, 'choice_scenes': choice_scenes,
            'base': os.path.basename(base_path), 'edit': os.path.basename(edit_path),
            'rows': n_rows, 'changed': n_changed}


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#14161c;color:#dfe4ee;font:14px/1.55 'Segoe UI','Microsoft YaHei',sans-serif}
header{position:sticky;top:0;z-index:5;background:#1b1f28;border-bottom:1px solid #2c3442;padding:10px 16px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
h1{font-size:15px;margin:0;font-weight:600}
.stat{color:#8d9bb3;font-size:12.5px}
.stat b{color:#e8edf7}
input#q{background:#10131a;border:1px solid #2c3442;color:#dfe4ee;border-radius:6px;padding:5px 10px;min-width:240px}
button{background:#232a36;border:1px solid #344052;color:#cfd7e6;border-radius:6px;padding:5px 12px;cursor:pointer}
button.on{background:#2c6cf6;border-color:#2c6cf6;color:#fff}
main{padding:14px 16px 60px}
section{margin-bottom:26px;border:1px solid #232a36;border-radius:8px;overflow:hidden}
h2{font-size:14px;margin:0;padding:8px 12px;background:#1b1f28;border-bottom:1px solid #232a36;color:#b9c6dc}
h2 .n{color:#7f8ea8;font-weight:400;margin-left:8px}
.row{display:grid;grid-template-columns:56px 1fr 1fr;border-top:1px solid #1e242f}
.row:first-of-type{border-top:0}
.idx{color:#5f6b80;text-align:right;padding:6px 10px;font-variant-numeric:tabular-nums}
.cell{padding:6px 12px;border-left:1px solid #1e242f;white-space:pre-wrap;word-break:break-word}
.old{color:#a9b4c6}
.new{color:#e8edf7}
.row.changed{background:#1e2534}
.row.changed .new{color:#8fd3a6}
.sp{display:block;font-size:12px;color:#7f8ea8;margin-bottom:2px}
.tag{font-size:11px;padding:1px 6px;border-radius:10px;margin-left:8px}
.tag.new{background:#1f4d33;color:#8fd3a6}
.tag.gone{background:#4d2323;color:#f0a0a0}
.tag.cmd{background:#4d3f1f;color:#f0c674}
.tag.choice{background:#243a52;color:#8fc7f0}
.optline{padding:6px 12px;background:#161c26;border-top:1px solid #1e242f;font-size:12.5px}
.optline .opt{font-family:'Consolas',monospace}
.opt.add{color:#8fd3a6}
.opt.del{color:#f0a0a0}
body.only-changed .row:not(.changed){display:none}
body.only-changed section[data-changed='0']{display:none}
.empty{color:#5f6b80;font-style:italic}
"""

HTML = """<!doctype html>
<html lang=\"zh\"><head><meta charset=\"utf-8\">
<title>__TITLE__</title><style>__CSS__</style></head>
<body class=\"only-changed\">
<header><h1>__TITLE__</h1>
<span class=\"stat\">__BASE__ → __EDIT__</span>
<span class=\"stat\">__SCENES__ 场景 · __ROWS__ 句 · 改动 <b>__CHANGED__</b>__CMDSTAT____CHOICESTAT__</span>
<input id=\"q\" placeholder=\"搜索台词（空格分词，全命中才显示）\">
<button id=\"only\" class=\"on\">只看改动</button>
<button id=\"reset\">清除</button></header>
<main>__BODY__</main>
<script>
const ONLY = document.getElementById('only');
const Q = document.getElementById('q');
function apply(){
  const words = Q.value.trim().toLowerCase().split(/\\s+/).filter(Boolean);
  document.querySelectorAll('.row').forEach(function(r){
    const hay = (r.dataset.q || '');
    const hit = words.every(function(w){ return hay.indexOf(w) >= 0; });
    r.style.display = hit ? '' : 'none';
  });
}
ONLY.addEventListener('click', function(){
  const on = document.body.classList.toggle('only-changed');
  ONLY.classList.toggle('on', on);
  ONLY.textContent = on ? '只看改动' : '显示全部';
});
Q.addEventListener('input', apply);
document.getElementById('reset').addEventListener('click', function(){ Q.value=''; apply(); });
</script></body></html>"""


def _row_html(r):
    if not r['changed']:
        osp, nsp = r['old_sp'], r['new_sp']
        sp = nsp or osp
        t = r['new'] if r['new'] is not None else r['old']
        body = (('<span class="sp">%s</span>' % html.escape(sp)) if sp else '') + html.escape(t or '')
        q = ((sp or '') + ' ' + (t or '')).lower()
        return '<div class="row" data-q="%s"><div class="idx">%d</div><div class="cell old">%s</div><div class="cell new">%s</div></div>' % (
            html.escape(q, quote=True), r['idx'], body, body)
    oldsp = r['old_sp']
    newsp = r['new_sp']
    oldb = (('<span class="sp">%s</span>' % html.escape(oldsp)) if oldsp else '') + html.escape(r['old'] or '')
    newb = (('<span class="sp">%s</span>' % html.escape(newsp)) if newsp else '') + html.escape(r['new'] or '')
    if r['missing_new']:
        oldb = '<span class="empty">（新增/原先没有）</span>' + oldb
    if r['missing_old']:
        newb = newb + ' <span class="empty">（原文件没有这一句）</span>'
    q = ((str(r['old'] or '') + ' ' + str(r['new'] or '') + ' ' + str(oldsp or '') + ' ' + str(newsp or ''))).lower()
    return '<div class="row changed" data-q="%s"><div class="idx">%d</div><div class="cell old">%s</div><div class="cell new">%s</div></div>' % (
        html.escape(q, quote=True), r['idx'], oldb, newb)


def render_html(data, title):
    parts = []
    for sc in data['scenes']:
        tag = ''
        if sc.get('new_scene'):
            tag = '<span class="tag new">新场景</span>'
        elif sc.get('only_base'):
            tag = '<span class="tag gone">已删除（%d 句）</span>' % sc.get('removed', 0)
        if sc.get('cmd_changed'):
            tag += '<span class="tag cmd">指令 %d → %d</span>' % (sc.get('cmd_base', 0), sc.get('cmd_edit', 0))
        if sc.get('opt_changed'):
            tag += '<span class="tag choice">选项 +%d/-%d</span>' % (len(sc.get('opt_added') or []), len(sc.get('opt_removed') or []))
        head = '<h2>%s%s<span class="n">改动 %d / %d 句</span></h2>' % (
            html.escape(sc['label']), tag, sc['changed'], len(sc['rows']))
        optrows = ''
        if sc.get('opt_changed'):
            items = []
            for t, tgt in sc.get('opt_added') or []:
                items.append('<div class="opt add">+ %s → %s</div>' % (html.escape(t), html.escape(tgt)))
            for t, tgt in sc.get('opt_removed') or []:
                items.append('<div class="opt del">− %s → %s</div>' % (html.escape(t), html.escape(tgt)))
            optrows = '<div class="optline">%s</div>' % ''.join(items)
        rows = ''.join(_row_html(r) for r in sc['rows'])
        weight = sc['changed'] + (1 if sc.get('opt_changed') else 0)
        parts.append('<section data-changed="%d">%s%s%s</section>' % (weight, head, optrows, rows))
    body = '\n'.join(parts) if parts else '<p class="empty">两份文件没有可对比的场景。</p>'
    page = HTML.replace('__TITLE__', html.escape(title))
    page = page.replace('__CSS__', CSS)
    page = page.replace('__BASE__', html.escape(data['base']))
    page = page.replace('__EDIT__', html.escape(data['edit']))
    page = page.replace('__SCENES__', str(len(data['scenes'])))
    page = page.replace('__ROWS__', str(data['rows']))
    page = page.replace('__CHANGED__', str(data['changed']))
    page = page.replace('__CMDSTAT__', (' · 指令改动 <b>%d</b> 场景' % data.get('cmd_scenes', 0)) if data.get('cmd_scenes') else '')
    page = page.replace('__CHOICESTAT__', (' · 选项改动 <b>%d</b> 场景' % data.get('choice_scenes', 0)) if data.get('choice_scenes') else '')
    page = page.replace('__BODY__', body)
    return page


def render(base_path, edit_path, out, lang='cn', title=None, max_lines=0):
    data = collect(base_path, edit_path, lang=lang, max_lines=max_lines)
    title = title or ('差分 · %s' % data['edit'])
    page = render_html(data, title)
    d = os.path.dirname(os.path.abspath(out))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(page)
    return out, data
