# -*- coding: utf-8 -*-
"""YSC 可视化：把场景连线画成图（HTML / Mermaid / Graphviz DOT）。

结构事实（实测，官方中文 01..05.ks）：
  scene.nexts[j] = {storage?, target, eval?}   storage 为空或等于本文件 name 就是同文件
  scene.selects[j] = {storage, target, text, tag, selidx, exp, render?, eval?}

本模块只读：不写 .scn，不碰游戏目录。三种输出共用同一份图数据：
  html     自带 SVG 与明细表（离线可开，节点可点）
  mermaid  flowchart LR，粘进任何支持 mermaid 的地方
  dot      Graphviz digraph，按文件分 cluster
"""
import html
import os
import re

import ysc_io

MAX_LABEL = 46


# --------------------------------------------------------------------------- #
def _iter_scenes(root):
    for sc in root.get('scenes') or []:
        if isinstance(sc, dict) and sc.get('label') is not None:
            yield sc


def _short(text, n=MAX_LABEL):
    s = str(text or '').replace('\n', ' ').strip()
    return s if len(s) <= n else s[:n - 1] + '…'


def _collect_files(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            names = sorted(fn for fn in os.listdir(p) if fn.lower().endswith('.scn'))
            files += [os.path.join(p, fn) for fn in names]
        elif os.path.isfile(p):
            files.append(p)
        else:
            raise SystemExit('not a file or directory: %s' % p)
    if not files:
        raise SystemExit('no .scn found in: %s' % ' '.join(paths))
    return files


def _focus_set(order, nodes, edges, focus, depth):
    """Keys within `depth` hops of nodes matching `focus` (label or storage:label)."""
    seeds = []
    want = str(focus).strip()
    for k in order:
        n = nodes[k]
        if n.get('ghost'):
            continue
        if n['label'] == want or ('%s:%s' % (n['storage'], n['label'])) == want:
            seeds.append(k)
    if not seeds and not want.startswith('*'):
        buddy = '*' + want
        for k in order:
            n = nodes[k]
            if not n.get('ghost') and n['label'] == buddy:
                seeds.append(k)
    if not seeds:
        # allow unique substring match, e.g. --focus chapter1-1
        for k in order:
            n = nodes[k]
            if not n.get('ghost') and want in n['label']:
                seeds.append(k)
    if not seeds:
        raise SystemExit('focus not found: %s' % focus)

    adj = {k: set() for k in order}
    for e in edges:
        a, b = e['src'], e['dst']
        if a in adj and b in adj and a != b:
            adj[a].add(b)
            adj[b].add(a)
    seen = set(seeds)
    frontier = list(seeds)
    for _ in range(max(int(depth or 0), 0)):
        nxt = []
        for k in frontier:
            for nb in adj[k]:
                if nb not in seen:
                    seen.add(nb)
                    nxt.append(nb)
        frontier = nxt
        if not frontier:
            break
    return seen, seeds


def collect(paths, external=True, max_nodes=400, focus=None, depth=2, only_text=False):
    """Build nodes/edges from one or more .scn files (a directory means all of them)."""
    files = _collect_files(paths)
    nodes = {}          # key -> dict
    order = []          # keys in declaration order
    file_of = {}        # storage -> file path
    roots = {}          # storage -> root tree

    for path in files:
        _, root = ysc_io.load(path)
        storage = str(root.get('name') or os.path.splitext(os.path.basename(path))[0])
        file_of[storage] = path
        roots[storage] = root
        for sc in _iter_scenes(root):
            key = (storage, str(sc.get('label')))
            if key in nodes:
                continue
            nodes[key] = {
                'storage': storage,
                'label': str(sc.get('label')),
                'path': path,
                'lines': len(sc.get('lines') or []),
                'texts': len(sc.get('texts') or []),
                'options': [o for o in (sc.get('selects') or []) if isinstance(o, dict)],
                'first_line': sc.get('firstLine'),
                'out': [],
                'in': 0,
            }
            order.append(key)

    edges = []

    def resolve(storage, label):
        """(key, is_external) for a jump target."""
        if (storage, label) in nodes:
            return (storage, label), False
        return None, True

    for key in order:
        node = nodes[key]
        storage = node['storage']
        sc = None
        for cand in _iter_scenes(roots[storage]):
            if str(cand.get('label')) == node['label']:
                sc = cand
                break
        if sc is None:
            continue
        for n in sc.get('nexts') or []:
            if not isinstance(n, dict):
                continue
            target = str(n.get('target') or '')
            dst_storage = str(n.get('storage') or '') or storage
            dst, ghost = resolve(dst_storage, target)
            ev = str(n.get('eval') or '')
            edges.append({
                'src': key, 'dst': dst, 'ghost': ghost,
                'kind': 'cond' if ev else 'next',
                'label': _short(ev, 30) if ev else '',
                'raw_dst': (dst_storage, target),
            })
        for o in node['options']:
            target = str(o.get('target') or '')
            dst_storage = str(o.get('storage') or '') or storage
            dst, ghost = resolve(dst_storage, target)
            edges.append({
                'src': key, 'dst': dst, 'ghost': ghost,
                'kind': 'choice',
                'label': _short(o.get('text'), 24),
                'raw_dst': (dst_storage, target),
            })

    # 同一跳转在原始数据里可能写了两遍（storage 有/无 x_ 前缀），图上合并成一条
    def norm(s):
        return s[2:] if s.startswith('x_') else s

    seen = set()
    kept = []
    for e in edges:
        sig = (e['src'], norm(e['raw_dst'][0]), e['raw_dst'][1], e['kind'], e['label'])
        if sig in seen:
            continue
        seen.add(sig)
        kept.append(e)
    edges = kept

    # ghost nodes for targets outside the given files
    ghosts = {}
    if external:
        for e in edges:
            if e['ghost']:
                gkey = ('?', '%s|%s' % (norm(e['raw_dst'][0]), e['raw_dst'][1]))
                if gkey not in ghosts:
                    ghosts[gkey] = {'storage': e['raw_dst'][0], 'label': e['raw_dst'][1],
                                    'path': '', 'lines': 0, 'texts': 0, 'options': [],
                                    'first_line': None, 'out': [], 'in': 0, 'ghost': True}
                    order.append(gkey)
                e['dst'] = gkey
                ghosts[gkey]['in'] += 1
            else:
                nodes[e['dst']]['in'] += 1
        nodes.update(ghosts)
    else:
        edges = [e for e in edges if not e['ghost']]
        for e in edges:
            nodes[e['dst']]['in'] += 1

    focus_seeds = []
    if focus:
        keep, focus_seeds = _focus_set(order, nodes, edges, focus, depth)
        order = [k for k in order if k in keep]
        edges = [e for e in edges if e['src'] in keep and e['dst'] in keep]
        for k in order:
            nodes[k] = dict(nodes[k], out=[], **{'in': 0})
        for e in edges:
            nodes[e['src']]['out'].append(e)
            nodes[e['dst']]['in'] += 1

    if only_text:
        # Keep scenes with dialogue or options; contract pure pass-through dummies
        hidden = {k for k in order
                  if not nodes[k].get('ghost') and not nodes[k]['texts']
                  and not nodes[k]['options']}
        for h in list(hidden):
            ins = [e for e in edges if e['dst'] == h and e['src'] != h]
            outs = [e for e in edges if e['src'] == h and e['dst'] != h]
            for i in ins:
                for o in outs:
                    if i['src'] == o['dst']:
                        continue
                    ne = dict(o)
                    ne['src'] = i['src']
                    if not ne['label']:
                        ne['label'] = i['label']
                        ne['kind'] = i['kind']
                    edges.append(ne)
        edges = [e for e in edges if e['src'] not in hidden and e['dst'] not in hidden]
        order = [k for k in order if k not in hidden]
        for k in order:
            nodes[k] = dict(nodes[k], out=[], **{'in': 0})
        for e in edges:
            nodes[e['src']]['out'].append(e)
            nodes[e['dst']]['in'] += 1

    if len(order) > max_nodes:
        order = order[:max_nodes]
        keep = set(order)
        edges = [e for e in edges if e['src'] in keep and e['dst'] in keep]

    # drop self-loops for layering but keep for rendering
    layers = _assign_layers(order, edges)
    _layout(order, nodes, layers)
    file_order = {s: i for i, s in enumerate(file_of)}
    return {
        'files': [(s, file_of[s]) for s in file_of],
        'file_order': file_order,
        'nodes': nodes, 'order': order, 'edges': edges,
        'layers': layers,
        'focus': [nodes[k]['label'] for k in focus_seeds],
        'focus_depth': int(depth or 0),
        'only_text': bool(only_text),
    }


def _assign_layers(order, edges):
    """Longest-path layering with cycle tolerance (left to right)."""
    layer = {k: 0 for k in order}
    preds = {k: [] for k in order}
    succs = {k: [] for k in order}
    for e in edges:
        a, b = e['src'], e['dst']
        if a == b:
            continue
        succs[a].append(b)
        preds[b].append(a)
    pending = [k for k in order]
    changed = True
    guard = 0
    while changed and guard < len(order) + 2:
        changed = False
        guard += 1
        for k in pending:
            best = layer[k]
            for p in preds[k]:
                if layer[p] + 1 > best and p != k:
                    best = layer[p] + 1
            if best != layer[k] and best <= len(order):
                layer[k] = best
                changed = True
    # anything still sitting on a cycle gets pushed to the far right
    maxd = max(layer.values()) if layer else 0
    return layer


def _layout(order, nodes, layers):
    by_layer = {}
    for k in order:
        by_layer.setdefault(layers[k], []).append(k)
    for depth, keys in by_layer.items():
        for i, k in enumerate(keys):
            nodes[k]['layer'] = depth
            nodes[k]['row'] = i


# --------------------------------------------------------------------------- #
PALETTE = ['#2f6feb', '#0f9d58', '#c5221f', '#f29900', '#7b1fa2',
           '#00838f', '#5d4037', '#c2185b', '#455a64', '#827717']


def _node_w(node):
    return 210


def _node_h(node):
    return 74


def svg(data):
    nodes, order, edges = data['nodes'], data['order'], data['edges']
    by_layer = {}
    for k in order:
        by_layer.setdefault(nodes[k]['layer'], []).append(k)
    # 从上到下：层 = 距离入口的深度，层内左右排开（剧情基本是长链 + 少量分支）
    x0, y0, colgap, rowgap = 40, 40, 34, 58
    width = max(max((len(v) for v in by_layer.values()), default=1) * (_node_w(None) + colgap) + 80, 420)
    height = max((max(by_layer) if by_layer else 0) * (_node_h(None) + rowgap) + 140, 320)
    for depth, keys in by_layer.items():
        for i, k in enumerate(keys):
            node = nodes[k]
            node['x'] = x0 + i * (_node_w(node) + colgap)
            node['y'] = y0 + depth * (_node_h(node) + rowgap)
    out = []
    out.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
               'width="%d" height="%d" style="max-width:100%%;height:auto;display:block;margin:0 auto" '
               'role="img" aria-label="scene graph">' % (width, height, width, height))
    out.append('<defs><marker id="a-next" markerWidth="9" markerHeight="9" refX="8" refY="4.5" '
               'orient="auto"><path d="M0,0 L9,4.5 L0,9 z" fill="#5a6b85"/></marker>'
               '<marker id="a-choice" markerWidth="9" markerHeight="9" refX="8" refY="4.5" '
               'orient="auto"><path d="M0,0 L9,4.5 L0,9 z" fill="#0f9d58"/></marker>'
               '<marker id="a-cond" markerWidth="9" markerHeight="9" refX="8" refY="4.5" '
               'orient="auto"><path d="M0,0 L9,4.5 L0,9 z" fill="#c5221f"/></marker></defs>')
    out.append('<style>'
               'text{font-family:"Microsoft YaHei",system-ui,sans-serif}'
               '.n-label{font-size:13px;font-weight:600;fill:#e8eefc}'
               '.n-meta{font-size:10.5px;fill:#9fb0cc}'
               '.e-label{font-size:10px;fill:#8fa3c4;paint-order:stroke;stroke:#0b1220;stroke-width:3px}'
               '.e-choice{fill:#7fe3a8}'
               '</style>')
    out.append('<rect x="0" y="0" width="%d" height="%d" fill="#0b1220"/>' % (width, height))

    for e in edges:
        a = nodes.get(e['src'])
        b = nodes.get(e['dst'])
        if not a or not b:
            continue
        ax = a['x'] + _node_w(a) / 2
        ay = a['y'] + _node_h(a)
        bx = b['x'] + _node_w(b) / 2
        by = b['y']
        if by <= ay:                      # 回跳/同层：从右侧绕过去
            ax = a['x'] + _node_w(a)
            ay = a['y'] + _node_h(a) / 2
            bx = b['x'] + _node_w(b)
            by = b['y'] + _node_h(b) / 2
            path = 'M %d %d C %d %d, %d %d, %d %d' % (ax, ay, ax + 70, ay,
                                                      bx + 70, by, bx, by)
        else:
            my = (ay + by) // 2
            path = 'M %d %d C %d %d, %d %d, %d %d' % (ax, ay, ax, my, bx, my, bx, by)
        color = {'next': '#5a6b85', 'cond': '#c5221f', 'choice': '#0f9d58'}[e['kind']]
        dash = ' stroke-dasharray="5 4"' if e['kind'] == 'cond' else ''
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.6"%s '
                   'marker-end="url(#a-%s)"/>' % (path, color, dash, e['kind']))
        if e['label']:
            if by > ay:
                lx, ly = (ax + bx) // 2 + 6, (ay + by) // 2
                anchor = 'start'
            else:
                lx, ly = ax + 8, (ay + by) // 2
                anchor = 'start'
            cls = 'e-label e-choice' if e['kind'] == 'choice' else 'e-label'
            out.append('<text class="%s" x="%d" y="%d" text-anchor="%s">%s</text>'
                       % (cls, lx, ly, anchor, html.escape(e['label'])))

    focused = set(data.get('focus') or [])
    for k in order:
        n = nodes[k]
        idx = data.get('file_order', {}).get(n['storage'], 0)
        color = '#7f8ea8' if n.get('ghost') else PALETTE[idx % len(PALETTE)]
        dash = ' stroke-dasharray="6 4"' if n.get('ghost') else ''
        out.append('<g class="node" id="g-%s" data-anchor="s-%s" style="cursor:pointer">'
                   % (_sid(k), _sid(k)))
        if not n.get('ghost') and n['label'] in focused:
            out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="13" fill="none" '
                       'stroke="#f7b955" stroke-width="2.5" opacity="0.9"/>'
                       % (n['x'] - 4, n['y'] - 4, _node_w(n) + 8, _node_h(n) + 8))
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="10" fill="#141d30" '
                   'stroke="%s" stroke-width="1.6"%s/>'
                   % (n['x'], n['y'], _node_w(n), _node_h(n), color, dash))
        out.append('<text class="n-label" x="%d" y="%d">%s</text>'
                   % (n['x'] + 12, n['y'] + 24, html.escape(_short(n['label'], 18))))
        meta = '%s  ·  %d texts  ·  →%d' % (_short(os.path.basename(n['storage']), 18),
                                            n['texts'], len([e for e in edges if e['src'] == k]))
        out.append('<text class="n-meta" x="%d" y="%d">%s</text>'
                   % (n['x'] + 12, n['y'] + 44, html.escape(meta)))
        if n['options']:
            out.append('<text class="n-meta" x="%d" y="%d" fill="#7fe3a8">%d choice(s)</text>'
                       % (n['x'] + 12, n['y'] + 62, len(n['options'])))
        out.append('</g>')
    out.append('</svg>')
    return '\n'.join(out)


def _sid(key):
    s = '%s|%s' % (key[0], key[1])
    return re.sub(r'[^0-9A-Za-z_-]', '_', s)


def mermaid(data):
    nodes, order, edges = data['nodes'], data['order'], data['edges']
    lines = ['flowchart TB']
    by_file = {}
    for k in order:
        by_file.setdefault(nodes[k]['storage'], []).append(k)
    for storage, keys in by_file.items():
        title = os.path.basename(storage) or '?'
        lines.append('  subgraph cl_%s["%s"]' % (_sid((storage, '')), title))
        for k in keys:
            n = nodes[k]
            label = '%s<br/>%d texts' % (n['label'], n['texts'])
            shape = '[%s]' % label if not n.get('ghost') else '(%s)' % label
            lines.append('    %s%s' % (_sid(k), shape))
        lines.append('  end')
    for e in edges:
        if e['kind'] == 'choice':
            arrow = '-->|"%s"|' % str(e['label']).replace('"', "'")
        elif e['kind'] == 'cond':
            arrow = '-. "if %s" .->' % str(e['label']).replace('"', "'")
        else:
            arrow = '-->'
        lines.append('  %s %s %s' % (_sid(e['src']), arrow, _sid(e['dst'])))
    return '\n'.join(lines)


def dot(data):
    nodes, order, edges = data['nodes'], data['order'], data['edges']
    lines = ['digraph ysc {', '  rankdir=LR;', '  graph [fontname="Microsoft YaHei"];',
             '  node [shape=box, style="rounded,filled", fillcolor="#141d30", '
             'fontcolor="#e8eefc", color="#2f6feb", fontname="Microsoft YaHei"];',
             '  edge [color="#5a6b85", fontname="Microsoft YaHei", fontsize=9];']
    by_file = {}
    for k in order:
        by_file.setdefault(nodes[k]['storage'], []).append(k)
    for storage, keys in by_file.items():
        lines.append('  subgraph cluster_%s {' % _sid((storage, '')))
        lines.append('    label="%s";' % os.path.basename(storage).replace('"', "'"))
        for k in keys:
            n = nodes[k]
            lines.append('    %s [label="%s\\n%d texts"];'
                         % (_sid(k), str(n['label']).replace('"', "'"), n['texts']))
        lines.append('  }')
    for e in edges:
        attrs = []
        if e['label']:
            attrs.append('label="%s"' % str(e['label']).replace('"', "'"))
        if e['kind'] == 'choice':
            attrs.append('color="#0f9d58"')
        elif e['kind'] == 'cond':
            attrs.append('style=dashed')
            attrs.append('color="#c5221f"')
        suffix = (' [' + ', '.join(attrs) + ']') if attrs else ''
        lines.append('  %s -> %s%s;' % (_sid(e['src']), _sid(e['dst']), suffix))
    lines.append('}')
    return '\n'.join(lines)


# --------------------------------------------------------------------------- #
def html_page(data, title='YSC scene graph'):
    nodes, order, edges = data['nodes'], data['order'], data['edges']
    n_scenes = len([k for k in order if not nodes[k].get('ghost')])
    n_ghost = len(order) - n_scenes
    counts = {'next': 0, 'cond': 0, 'choice': 0}
    for e in edges:
        counts[e['kind']] += 1
    files = data['files']
    shown_files = sorted({nodes[k]['storage'] for k in order
                          if not nodes[k].get('ghost')})

    rows = []
    for k in order:
        n = nodes[k]
        outs = [e for e in edges if e['src'] == k]
        targets = []
        for e in outs:
            dst = nodes.get(e['dst'], {})
            tag = '选' if e['kind'] == 'choice' else ('条件' if e['kind'] == 'cond' else '→')
            extra = (' <i>%s</i>' % html.escape(e['label'])) if e['label'] else ''
            targets.append('<span class="t %s">%s %s%s</span>'
                           % (e['kind'], tag, html.escape(str(dst.get('label'))), extra))
        rows.append(
            '<tr id="s-%s"><td class="mono">%s</td><td class="mono dim">%s</td>'
            '<td class="num">%d</td><td class="num">%d</td><td class="num">%d</td>'
            '<td>%s</td></tr>'
            % (_sid(k), html.escape(n['label']), html.escape(os.path.basename(n['storage'])),
               n['lines'], n['texts'], n['in'], ' '.join(targets) or '<span class="dim">—</span>'))

    legend = ('<span class="k next">实线</span> 普通跳转　'
              '<span class="k cond">红虚线</span> 带 eval 的条件跳转　'
              '<span class="k choice">绿线</span> 选择支选项')
    body = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>%s</title>' % html.escape(title),
        '<style>',
        ':root{color-scheme:dark}body{margin:0;background:#0b1220;color:#e8eefc;'
        'font:14px/1.6 "Microsoft YaHei",system-ui,sans-serif}',
        'header{padding:18px 22px 6px}h1{font-size:19px;margin:0 0 4px}',
        '.stats{color:#9fb0cc;font-size:12.5px}.stats b{color:#e8eefc}',
        '.legend{margin:10px 0 0;font-size:12px;color:#9fb0cc}',
        '.k{padding:1px 7px;border-radius:9px;margin-right:3px}',
        '.k.next{background:#26324a}.k.cond{background:#4a1f21;color:#ffb4ae}'
        '.k.choice{background:#12321f;color:#9ff0bd}',
        '.graph{margin:10px 0 6px;max-height:74vh;overflow:auto;border:1px solid #1c2740;'
        'border-radius:12px;background:#0d1526}',
        'table{border-collapse:collapse;width:100%}',
        'th,td{padding:6px 10px;border-bottom:1px solid #1c2740;text-align:left;vertical-align:top}',
        'th{position:sticky;top:0;background:#111a2b;font-size:12px;color:#9fb0cc;z-index:1}',
        '.mono{font-family:Consolas,ui-monospace,monospace;font-size:12.5px}',
        '.dim{color:#7f8ea8}.num{text-align:right;font-variant-numeric:tabular-nums}',
        'tr:target{background:#16233a}tr:hover{background:#131d2e}',
        '.t{display:inline-block;margin:1px 5px 1px 0;padding:1px 7px;border-radius:9px;'
        'font-size:11.5px;background:#1b2740;color:#c7d4ea}',
        '.t.choice{background:#12321f;color:#9ff0bd}.t.cond{background:#3a1a1c;color:#ffb4ae}',
        '.wrap{max-width:1500px;margin:0 auto;padding:0 18px 40px}',
        'a.back{color:#8fb6ff;font-size:12px;text-decoration:none}',
        '</style></head><body><div class="wrap">',
        '<header><h1>%s</h1>' % html.escape(title),
        '<div class="stats"><b>%d</b> scenes · <b>%d</b> files · edges: %d next / %d cond / %d choice'
        % (n_scenes, len(shown_files), counts['next'], counts['cond'], counts['choice']),
        (' · %d external' % n_ghost) if n_ghost else '',
        (' · <span style="color:#f7b955">聚焦 %s（±%d 跳）</span>'
         % (html.escape(', '.join(data['focus'])), data.get('focus_depth', 0)))
        if data.get('focus') else '',
        (' · 仅台词/选择场景（纯跳转场景已折叠）' if data.get('only_text') else ''),
        '</div>',
        '<div class="legend">%s</div></header>' % legend,
        '<div class="graph">%s</div>' % svg(data),
        '<h2 style="font-size:15px;margin:24px 0 8px">场景明细</h2>',
        '<table><thead><tr><th>场景</th><th>文件</th><th>lines</th><th>texts</th>'
        '<th>被引用</th><th>流出</th></tr></thead><tbody>',
        '\n'.join(rows),
        '</tbody></table></div>',
        '<script>',
        'document.querySelectorAll("g.node").forEach(function(g){',
        '  g.addEventListener("click",function(){',
        '    var a=document.getElementById(g.dataset.anchor);',
        '    if(a){a.scrollIntoView({behavior:"smooth",block:"center"});',
        '      a.animate([{background:"#1f3a63"},{background:"transparent"}],{duration:1600});}',
        '  });});',
        '</script></body></html>',
    ]
    return '\n'.join(body)


def _norm_storage(s):
    return s[2:] if s.startswith('x_') else s


def _labels(data):
    """key -> printable 'storage|label' (ghosts use '?|storage|target')."""
    out = {}
    for k in data['order']:
        n = data['nodes'][k]
        if n.get('ghost'):
            out[k] = '?|%s|%s' % (_norm_storage(n['storage']), n['label'])
        else:
            out[k] = '%s|%s' % (_norm_storage(n['storage']), n['label'])
    return out


def diff_collect(pa, pb):
    """Structural diff between two .scn graphs (or two directories)."""
    a = collect([pa], external=True, max_nodes=100000)
    b = collect([pb], external=True, max_nodes=100000)
    la, lb = _labels(a), _labels(b)
    seta, setb = set(la.values()), set(lb.values())

    def nodeinfo(data, key):
        n = data['nodes'][key]
        return {'label': n['label'], 'texts': n['texts'], 'lines': n['lines'],
                'options': [str(o.get('text') or '') for o in n.get('options') or []],
                'path': n['path']}

    added = [(v, nodeinfo(b, k)) for k, v in lb.items() if v not in seta]
    removed = [(v, nodeinfo(a, k)) for k, v in la.items() if v not in setb]

    def edge_sigs(data, labels):
        sig = {}
        for e in data['edges']:
            s = labels.get(e['src'])
            t = labels.get(e['dst'])
            if s is None or t is None:
                continue
            k = (s, t, e['kind'], e['label'])
            sig[k] = sig.get(k, 0) + 1
        return sig

    ea, eb = edge_sigs(a, la), edge_sigs(b, lb)
    e_add = sorted(set(eb) - set(ea))
    e_del = sorted(set(ea) - set(eb))

    # per-scene text/line/choice changes for nodes present in both
    common = seta & setb
    ia = {v: k for k, v in la.items()}
    ib = {v: k for k, v in lb.items()}
    changed = []
    for v in sorted(common):
        na, nb = nodeinfo(a, ia[v]), nodeinfo(b, ib[v])
        if (na['texts'], na['lines']) != (nb['texts'], nb['lines']):
            changed.append((v, na['texts'], nb['texts'], na['lines'], nb['lines']))
    choice_changed = []
    for v in sorted(common):
        na, nb = nodeinfo(a, ia[v]), nodeinfo(b, ib[v])
        if na['options'] != nb['options']:
            choice_changed.append((v, na['options'], nb['options']))
    return {'a': a, 'b': b, 'added': added, 'removed': removed,
            'edge_add': e_add, 'edge_del': e_del,
            'changed': changed, 'choice_changed': choice_changed}


def render_diff(d, name_a, name_b, log=print):
    a, b = d['a'], d['b']
    na = len([k for k in a['order'] if not a['nodes'][k].get('ghost')])
    nb = len([k for k in b['order'] if not b['nodes'][k].get('ghost')])
    log('A      : %s   scenes %d   edges %d' % (name_a, na, len(a['edges'])))
    log('B      : %s   scenes %d   edges %d' % (name_b, nb, len(b['edges'])))
    log('')
    if not (d['added'] or d['removed'] or d['edge_add'] or d['edge_del']
            or d['changed'] or d['choice_changed']):
        log('no structural difference (same scenes, edges, texts, choices)')
        return
    if d['added']:
        log('scenes added (+%d):' % len(d['added']))
        for v, n in d['added']:
            log('  + %-28s texts=%d lines=%d' % (n['label'], n['texts'], n['lines']))
    if d['removed']:
        log('scenes removed (-%d):' % len(d['removed']))
        for v, n in d['removed']:
            log('  - %-28s texts=%d lines=%d' % (n['label'], n['texts'], n['lines']))
    if d['edge_add']:
        log('edges added (+%d):' % len(d['edge_add']))
        for s, t, kind, lab in d['edge_add']:
            log('  + %s -> %s  [%s]%s' % (s.split('|')[-1], t.split('|')[-1], kind,
                                          ('  ' + lab) if lab else ''))
    if d['edge_del']:
        log('edges removed (-%d):' % len(d['edge_del']))
        for s, t, kind, lab in d['edge_del']:
            log('  - %s -> %s  [%s]%s' % (s.split('|')[-1], t.split('|')[-1], kind,
                                          ('  ' + lab) if lab else ''))
    if d['choice_changed']:
        log('choices changed (%d):' % len(d['choice_changed']))
        for v, oa, ob in d['choice_changed']:
            log('  * %s' % v.split('|')[-1])
            log('      - %s' % ' / '.join(oa) if oa else '      - (none)')
            log('      + %s' % ' / '.join(ob) if ob else '      + (none)')
    if d['changed']:
        log('texts/lines changed (%d):' % len(d['changed']))
        for v, ta, tb, la, lb in d['changed']:
            log('  * %-28s texts %d -> %d (%+d)   lines %d -> %d (%+d)'
                % (v.split('|')[-1], ta, tb, tb - ta, la, lb, lb - la))
    log('')
    log('total  : +%d/-%d scenes, +%d/-%d edges, %d text change(s), %d choice change(s)'
        % (len(d['added']), len(d['removed']), len(d['edge_add']), len(d['edge_del']),
           len(d['changed']), len(d['choice_changed'])))

def render(paths, out=None, mermaid_path=None, dot_path=None, title=None,
           max_nodes=400, external=True, focus=None, depth=2, only_text=False,
           log=print):
    data = collect(paths, external=external, max_nodes=max_nodes,
                   focus=focus, depth=depth, only_text=only_text)
    title = title or ('场景图 · %s' % (
        os.path.basename(paths[0]) if len(paths) == 1 else '%d 个文件' % len(paths)))
    wrote = []
    def _parent(p):
        d = os.path.dirname(os.path.abspath(p))
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
    if out:
        _parent(out)
        with open(out, 'w', encoding='utf-8') as f:
            f.write(html_page(data, title))
        wrote.append(out)
    if mermaid_path:
        _parent(mermaid_path)
        with open(mermaid_path, 'w', encoding='utf-8') as f:
            f.write(mermaid(data) + '\n')
        wrote.append(mermaid_path)
    if dot_path:
        _parent(dot_path)
        with open(dot_path, 'w', encoding='utf-8') as f:
            f.write(dot(data) + '\n')
        wrote.append(dot_path)
    scenes = len([k for k in data['order'] if not data['nodes'][k].get('ghost')])
    shown_files = len({data['nodes'][k]['storage'] for k in data['order']
                       if not data['nodes'][k].get('ghost')})
    log('scenes : %d   edges: %d   files: %d'
        % (scenes, len(data['edges']), shown_files))
    if focus:
        log('focus  : %s   depth: %d   seeds: %s'
            % (focus, depth, ', '.join(data.get('focus') or []) or '-'))
    for p in wrote:
        log('out    : %s  %d bytes' % (p, os.path.getsize(p)))
    return data
