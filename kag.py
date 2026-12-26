# -*- coding: utf-8 -*-
"""kag.py - tiny KAG (.ks) toolchain (read-only first cut).

Commands:
  index PATH...       labels / tags / jump refs per file
  check PATH...       structural problems (unbalanced tags, dup/missing labels)
  labels PATH...      list labels
  roundtrip PATH...   re-encode and verify bytes are identical
"""

import os
import sys
import argparse

import kag_io
import kag_parse


def cmd_index(a):
    data = kag_parse.index(a.path)
    t = data['totals']
    print('files   : %d   labels: %d   refs: %d   dynamic: %d'
          % (t['files'], t['labels'], t['refs'], t['dynamic']))
    print('')
    for f in data['files']:
        print('%-34s lines %-5d labels %-4d refs %-3d dyn %-2d msgs %d'
              % (f['name'][:34], f['lines'], len(f['labels']), len(f['refs']),
                 sum(1 for r in f['refs'] if r['dynamic']), f['messages']))
    if data['tags']:
        print('')
        print('top tags: ' + ', '.join('%s:%d' % kv for kv in data['tags'][:15]))
    if a.json:
        import json
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_labels(a):
    for p in kag_parse.iter_ks(a.path):
        kf = kag_parse.parse_file(p)
        print('== %s  (%d labels)' % (kf.name(), len(kf.labels)))
        for lab in kf.labels:
            print('   *' + lab)
    return 0


def cmd_check(a):
    kfs, problems = kag_parse.check_files(a.path)
    files = len(kfs)
    if not problems:
        print('files   : %d' % files)
        print('OK: no structural problem found')
        return 0
    print('files   : %d   problems: %d' % (files, len(problems)))
    for name, line, msg in problems[:a.limit]:
        print('  %-34s line %-5d %s' % (name, line, msg))
    if len(problems) > a.limit:
        print('  ... %d more (use --limit to show)' % (len(problems) - a.limit))
    return 1


def cmd_roundtrip(a):
    bad = 0
    n = 0
    for p in kag_parse.iter_ks(a.path):
        n += 1
        doc = kag_io.read(p)
        data = doc.encode()
        if data != doc.raw:
            bad += 1
            print('MISMATCH %s (%d -> %d bytes)' % (p, len(doc.raw), len(data)))
    print('files   : %d   mismatches: %d' % (n, bad))
    return 1 if bad else 0


def cmd_messages(a):
    import json
    total = 0
    rows = []
    for p in kag_parse.iter_ks(a.path):
        kf = kag_parse.parse_file(p)
        ms = kag_parse.messages(kf, a.label)
        total += len(ms)
        if a.json:
            rows.append({'file': kf.name(), 'messages': ms})
        else:
            if ms:
                print('== %s  (%d)' % (kf.name(), len(ms)))
            for m in (ms[:a.limit] if a.limit else ms):
                print('%s:%d *%s | %s' % (kf.name(), m['line'], m['label'] or '-', m['text']))
    if a.json:
        print(json.dumps({'files': rows, 'total': total}, ensure_ascii=False, indent=2))
    else:
        print('messages: %d' % total)
    return 0


def _mermaid(g):
    ids = {}
    i = 0
    for n in g['nodes']:
        ids[n['id']] = 'n%d' % i
        i += 1
    lines = ['flowchart LR']
    by_file = {}
    for n in g['nodes']:
        by_file.setdefault(n['file'], []).append(n)
    for fi, (fname, ns) in enumerate(by_file.items()):
        lines.append('  subgraph f%d["%s"]' % (fi, fname))
        for n in ns:
            lab = '(entry)' if n.get('entry') else '*' + n['label']
            lines.append('    %s["%s"]' % (ids[n['id']], lab))
        lines.append('  end')
    missing = {}
    for e in g['edges']:
        src = e['from']
        dst = e['to']
        if dst == '?':
            lines.append('  %s -.-> dyn["?"]' % ids[src])
            continue
        if dst not in ids:
            if dst not in missing:
                missing[dst] = 'x%d' % len(missing)
                parts = dst.split('|')
                lines.append('  %s["%s"]:::missing' % (missing[dst], dst))
            lines.append('  %s -.-> %s' % (ids[src], missing[dst]))
            continue
        style = '-->' if e['kind'] == 'ref' else '-.->'
        label = e['tag'].lstrip('@')
        lines.append('  %s %s|%s| %s' % (ids[src], style, label, ids[dst]))
    lines.append('  classDef missing fill:#3a1f1f,stroke:#c05050,color:#ff9a9a')
    return '\n'.join(lines)


def cmd_graph(a):
    g = kag_parse.graph(a.path)
    miss = sum(1 for e in g['edges'] if e['kind'] == 'missing')
    dyn = sum(1 for e in g['edges'] if e['kind'] == 'dynamic')
    print('files   : %d   nodes: %d   edges: %d   missing: %d   dynamic: %d'
          % (len(g['files']), len(g['nodes']), len(g['edges']), miss, dyn))
    if a.json:
        import json
        print(json.dumps(g, ensure_ascii=False, indent=2))
    if a.mermaid:
        text = _mermaid(g)
        with open(a.mermaid, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        print('mermaid : %s   %d bytes' % (a.mermaid, len(text.encode('utf-8'))))
    if not a.json and not a.mermaid:
        for e in g['edges'][:a.limit]:
            print('  %-30s %-8s %s' % (e['from'], e['tag'], e['to']))
        if len(g['edges']) > a.limit:
            print('  ... %d more (use --limit)' % (len(g['edges']) - a.limit))
    return 0

def cmd_edit(a):
    import kag_edit
    doc = kag_io.read(a.file)
    if a.text is not None:
        kag_edit.set_text(doc, a.line, a.text)
        what = 'text'
    elif a.target is not None:
        tag = kag_edit.set_attr(doc, a.line, a.tag, 'target', a.target)
        what = '%s target' % tag
    elif a.storage is not None:
        tag = kag_edit.set_attr(doc, a.line, a.tag, 'storage', a.storage)
        what = '%s storage' % tag
    else:
        raise SystemExit('nothing to change: pass --text, --target or --storage')
    out = a.out
    ok, why = kag_edit.write_checked(doc, out, a.line)
    print('edit   : %s -> line %d' % (what, a.line))
    print('out    : %s   %d bytes' % (out, os.path.getsize(out)))
    print('gate   : ' + ('OK (other lines byte-identical)' if ok else 'FAIL ' + why))
    return 0 if ok else 1


def cmd_diff(a):
    import kag_edit
    da = kag_io.read(a.a)
    db = kag_io.read(a.b)
    ok, why = kag_edit._lines_equal_except(da.lines, db.lines, -1)
    import kag_parse
    ka = kag_parse.parse_file(a.a)
    kb = kag_parse.parse_file(a.b)
    ja = set(ka.labels)
    jb = set(kb.labels)
    print('lines  : %d -> %d' % (len(da.lines), len(db.lines)))
    print('labels : %d -> %d   added: %s   removed: %s'
          % (len(ja), len(jb), ', '.join(sorted(jb - ja)) or '-', ', '.join(sorted(ja - jb)) or '-'))
    if ok:
        print('text   : identical')
    else:
        print('text   : ' + why)
    return 0

def main(argv=None):
    ap = argparse.ArgumentParser(prog='kag.py', description='KAG (.ks) toolchain')
    sub = ap.add_subparsers(dest='cmd')

    p = sub.add_parser('index')
    p.add_argument('path', nargs='+')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_index)

    p = sub.add_parser('labels')
    p.add_argument('path', nargs='+')
    p.set_defaults(func=cmd_labels)

    p = sub.add_parser('check')
    p.add_argument('path', nargs='+')
    p.add_argument('--limit', type=int, default=25)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser('roundtrip')
    p.add_argument('path', nargs='+')
    p.set_defaults(func=cmd_roundtrip)

    p = sub.add_parser('messages')
    p.add_argument('path', nargs='+')
    p.add_argument('--label')
    p.add_argument('--limit', type=int, default=0, help='cap message lines printed (0 = all)')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_messages)

    p = sub.add_parser('edit')
    p.add_argument('file')
    p.add_argument('--line', type=int, required=True)
    p.add_argument('--text')
    p.add_argument('--target')
    p.add_argument('--storage')
    p.add_argument('--tag')
    p.add_argument('--out', required=True)
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser('diff')
    p.add_argument('a')
    p.add_argument('b')
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser('graph')
    p.add_argument('path', nargs='+')
    p.add_argument('--mermaid', help='write Mermaid flowchart to this path')
    p.add_argument('--json', action='store_true')
    p.add_argument('--limit', type=int, default=40)
    p.set_defaults(func=cmd_graph)

    a = ap.parse_args(argv)
    if not getattr(a, 'func', None):
        ap.print_help()
        return 2
    return a.func(a)


if __name__ == '__main__':
    sys.exit(main())