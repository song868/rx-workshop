# -*- coding: utf-8 -*-
r"""Render .scn files as a browsable HTML story book (read-only).

   python ysc.py book out\t01_cn.scn --out out\book01.html --lang cn --alt jp
"""
import glob
import html
import json
import os

import ysc_io
import ysc_lang


def _paths(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, '*.scn'))))
        else:
            out.append(p)
    return out


def _lang_text(entry, li, fallback=True):
    try:
        return str(ysc_lang.get_text(entry, li, fallback=fallback) or '')
    except Exception:
        return ''


def _option_texts(scene, codes, lang):
    """Render scene['selects'] as (text, target) in the requested language."""
    out = []
    try:
        li = codes.index(lang) + 1
    except ValueError:
        li = 0
    for sel in scene.get('selects') or []:
        if not isinstance(sel, dict):
            continue
        txt = str(sel.get('text') or '')
        langs = sel.get('language') or []
        if 0 <= li < len(langs) and isinstance(langs[li], dict):
            txt = str(langs[li].get('text') or txt)
        stor = str(sel.get('storage') or '')
        tgt = str(sel.get('target') or '')
        out.append({'t': txt, 'target': tgt, 'storage': stor})
    return out

def collect(paths, lang='cn', alt=None, all_scenes=False, max_lines=0):
    """Read .scn files into a JSON-able book structure."""
    files = []
    for path in _paths(paths):
        _psb, root = ysc_io.load(path)
        codes = ysc_lang.codes(root)
        li = ysc_lang.index_of(root, lang)
        main = codes[li]
        alts = []
        if alt and alt != main:
            alts.append(alt)
        name = str(root.get('name') or os.path.basename(path))
        scenes = []
        for sc in (root.get('scenes') or []):
            if not isinstance(sc, dict):
                continue
            texts = sc.get('texts') or []
            choices = _option_texts(sc, codes, main)
            if not texts and not choices and not all_scenes:
                continue
            lines = []
            for item in (sc.get('lines') or []):
                if not isinstance(item, int) or not (1 <= item <= len(texts)):
                    continue
                entry = texts[item - 1]
                sp = str((entry[0] if isinstance(entry, (list, tuple)) and entry else '') or '')
                t = {main: _lang_text(entry, li)}
                for a in alts:
                    if a in codes:
                        t[a] = _lang_text(entry, codes.index(a), fallback=False)
                lines.append({'sp': sp, 't': t})
                if max_lines and len(lines) >= max_lines:
                    break
            scenes.append({'label': str(sc.get('label')), 'first': sc.get('firstLine'),
                           'ntexts': len(texts), 'choices': choices, 'lines': lines})
        files.append({'name': name, 'path': path, 'codes': codes, 'scenes': scenes})
    return {'files': files, 'lang': lang, 'alts': alts}


def _esc(s):
    return html.escape(str(s), quote=True)


CSS = """

:root{--bg:#0f1420;--panel:#151d2e;--line:#243149;--fg:#dbe4f3;--dim:#8fa0bb;--accent:#5aa9ff;--warm:#ffb454}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.7 "Segoe UI","Microsoft YaHei",sans-serif}
header{position:sticky;top:0;z-index:5;background:rgba(15,20,32,.96);border-bottom:1px solid var(--line);
  padding:10px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:15px;margin:0;font-weight:600}
.stats{color:var(--dim);font-size:12px}
input#q{flex:1;min-width:200px;background:#0b111c;border:1px solid var(--line);color:var(--fg);
  border-radius:6px;padding:6px 10px;outline:none}
input#q:focus{border-color:var(--accent)}
button{background:#1b2740;color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
button.on{background:#24406b;border-color:var(--accent);color:#fff}
main{display:flex;align-items:flex-start;gap:0}
nav{position:sticky;top:52px;width:260px;flex:none;height:calc(100vh - 52px);overflow:auto;
  border-right:1px solid var(--line);padding:8px}
nav a{display:block;padding:5px 8px;color:var(--dim);text-decoration:none;border-radius:5px;
  font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
nav a:hover{background:#1a2438;color:var(--fg)}
nav .file{color:var(--warm);font-size:11px;letter-spacing:.04em;margin:10px 6px 2px;text-transform:none}
section{flex:1;min-width:0;padding:16px 24px 60px}
h2{font-size:14px;color:var(--accent);border-bottom:1px dashed var(--line);padding-bottom:6px;margin:26px 0 10px}
h2 .meta{color:var(--dim);font-weight:400;font-size:11.5px;margin-left:8px}
.line{padding:2px 0 2px 4px;border-left:2px solid transparent}
.line:hover{border-left-color:#2f4a75;background:#131b2b}
.sp{color:var(--warm)}
.t2{color:var(--dim);font-size:12.5px}
body.hide-alt .t2{display:none}
.choices{margin:10px 0 4px;padding:8px 10px;border:1px solid #3a4a68;border-radius:8px;background:#131c2c}
.choices .ch{padding:3px 0;color:#cfe0f8;text-decoration:none;display:block}
.choices a.ch:hover b{text-decoration:underline}
.choices .ch b{color:#ffcf73;font-weight:600}
.choices .ch .to{color:var(--dim);font-size:12px;margin-left:8px}
.hidden{display:none!important}
.hit{background:#3a2f12}
footer{color:var(--dim);font-size:11px;padding:10px 24px}
"""

HTML = """<!doctype html>
<html lang=\"zh\"><head><meta charset=\"utf-8\">
<title>__TITLE__</title><style>__CSS__</style></head>
<body class=\"\">
<header>
  <h1>__TITLE__</h1>
  <span class=\"stats\">__STATS__</span>
  <input id=\"q\" placeholder=\"搜索台词（空格分词，全部命中才显示）\">
  <button id=\"lang\" class=\"on\">对照 __ALT__</button>
  <button id=\"reset\">清除</button>
</header>
<main><nav id=\"nav\"></nav><div id=\"book\"></div></main>
<footer>YSC story book · 只读渲染，不修改任何 .scn</footer>
<script>
const DATA = __DATA__;
(function(){
  const book = document.getElementById('book');
  const nav = document.getElementById('nav');
  const langBtn = document.getElementById('lang');
  const state = {alt:false, q:[]};
  let total = 0;
  const ids = {};
  DATA.files.forEach(function(f, fi){
    f.scenes.forEach(function(s, si){
      const id = 's' + fi + '_' + si;
      ids[f.name + '|' + s.label] = id;
      if (!ids[s.label]) ids[s.label] = id;
    });
  });
  DATA.files.forEach(function(f, fi){
    const fh = document.createElement('div');
    fh.className = 'file';
    fh.textContent = f.name;
    nav.appendChild(fh);
    f.scenes.forEach(function(s, si){
      const a = document.createElement('a');
      a.href = '#s' + fi + '_' + si;
      a.textContent = s.label + (s.lines.length ? '  (' + s.lines.length + ')' : '  (选择支)');
      nav.appendChild(a);
        const sec = document.createElement('section');
      sec.id = 's' + fi + '_' + si;
      const h = document.createElement('h2');
      h.innerHTML = s.label + '<span class=\"meta\">' + s.lines.length + ' lines · firstLine ' + s.first
        + ((s.choices && s.choices.length) ? ' · ' + s.choices.length + ' choices' : '') + '</span>';
      sec.appendChild(h);
      s.lines.forEach(function(ln, li){
        const d = document.createElement('div');
        d.className = 'line';
        const main = ln.t[DATA.lang] || '';
        const alt = ln.t[DATA.alts[0]] || '';
        d.dataset.q = (ln.sp + ' ' + main + ' ' + alt).toLowerCase();
        d.innerHTML = (ln.sp ? '<span class=\"sp\">【' + esc(ln.sp) + '】</span>' : '') + esc(main)
          + (alt ? '<div class=\"t2\">' + esc(alt) + '</div>' : '');
        sec.appendChild(d);
        total++;
      });
      if (s.choices && s.choices.length) {
        const box = document.createElement('div');
        box.className = 'choices';
        box.innerHTML = '<div class="meta" style="color:#8fa0bb;font-size:12px;margin-bottom:4px">选项</div>'
          + s.choices.map(function(c){
              const id = ids[(c.storage || '') + '|' + c.target] || ids[c.target];
              const tag = id ? 'a' : 'div';
              const href = id ? ' href="#' + id + '"' : '';
              return '<' + tag + ' class="ch"' + href + ' data-q="' + esc((c.t + ' ' + c.target).toLowerCase()) + '">▸ <b>' + esc(c.t) + '</b><span class="to">→ '
                + esc(c.target) + (c.storage ? '  @ ' + esc(c.storage) : '') + '</span></' + tag + '>';
            }).join('');
        sec.appendChild(box);
      }
      book.appendChild(sec);
    });
  });
  function esc(s){ return String(s).replace(/[&<>]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;'}[c]; }); }
  function apply(){
    const qs = state.q;
    let shown = 0;
    document.querySelectorAll('.line').forEach(function(d){
      const ok = qs.every(function(q){ return d.dataset.q.indexOf(q) >= 0; });
      d.classList.toggle('hidden', !ok);
      if (ok) shown++;
    });
    document.querySelectorAll('.ch').forEach(function(d){
      const hay = (d.dataset.q || d.textContent || '').toLowerCase();
      const ok = qs.every(function(q){ return hay.indexOf(q) >= 0; });
      d.classList.toggle('hidden', qs.length > 0 && !ok);
    });
    document.querySelectorAll('section').forEach(function(sec){
      const any = Array.prototype.some.call(sec.querySelectorAll('.line, .ch'), function(d){
        return !d.classList.contains('hidden');
      });
      sec.classList.toggle('hidden', qs.length > 0 && !any);
    });
    document.getElementById('stats2') && (document.getElementById('stats2').textContent = shown);
  }
  document.getElementById('q').addEventListener('input', function(e){
    state.q = e.target.value.toLowerCase().split(/\\s+/).filter(Boolean);
    apply();
  });
  langBtn.addEventListener('click', function(){
    const hidden = document.body.classList.toggle('hide-alt');
    langBtn.classList.toggle('on', !hidden);
    langBtn.textContent = hidden ? '只看 ' + DATA.lang : '对照 ' + (DATA.alts[0] || '-');
  });
  document.getElementById('reset').addEventListener('click', function(){
    document.getElementById('q').value = ''; state.q = []; apply();
  });
})();
</script></body></html>
"""


def render_html(data, title=None):
    files = data['files']
    scenes = sum(len(f['scenes']) for f in files)
    lines = sum(len(s['lines']) for f in files for s in f['scenes'])
    title = title or ('剧本 · %s' % files[0]['name'] if len(files) == 1 else '剧本 · %d 个文件' % len(files))
    stats = '%d files · %d scenes · %d lines · lang=%s' % (len(files), scenes, lines, data['lang'])
    alt = data['alts'][0] if data['alts'] else ''
    js = json.dumps(data, ensure_ascii=False)
    page = (HTML.replace('__CSS__', CSS)
                .replace('__TITLE__', _esc(title))
                .replace('__STATS__', _esc(stats))
                .replace('__ALT__', _esc(alt or '-')))
    page = page.replace('__DATA__', js, 1)
    return page


def render(paths, out, lang='cn', alt=None, title=None, all_scenes=False, max_lines=0):
    data = collect(paths, lang=lang, alt=alt, all_scenes=all_scenes, max_lines=max_lines)
    page = render_html(data, title)
    d = os.path.dirname(os.path.abspath(out))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(page)
    return out, data
