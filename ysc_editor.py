# -*- coding: utf-8 -*-
"""Static single-page editor served by ysc_serve.py."""

HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>YSC 编辑器</title>
<style>
:root{--bg:#14161a;--panel:#1c2027;--line:#2a303b;--fg:#dfe4ec;--dim:#8b95a5;--acc:#4ea1ff;--ok:#5ac878;--warn:#e0b34e}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:13px/1.5 "Segoe UI","Microsoft YaHei",sans-serif;height:100vh;display:flex;flex-direction:column}
header{display:flex;gap:8px;align-items:center;padding:8px 10px;background:var(--panel);border-bottom:1px solid var(--line);flex-wrap:wrap}
header b{color:var(--acc);font-size:14px;margin-right:6px}
input,select,textarea,button{background:#151a21;color:var(--fg);border:1px solid var(--line);border-radius:4px;padding:4px 6px;font:inherit}
button{cursor:pointer}button:hover{border-color:var(--acc)}button.primary{border-color:var(--acc);color:#bcdcff}
main{flex:1;display:grid;grid-template-columns:230px 1fr 420px;min-height:0}
section{border-right:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
section:last-child{border-right:0}
h4{margin:0;padding:6px 10px;font-size:12px;color:var(--dim);border-bottom:1px solid var(--line);letter-spacing:.05em}
.list{overflow:auto;flex:1}
.item{padding:3px 10px;cursor:pointer;border-bottom:1px solid #1f242c;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.item:hover{background:#222936}.item.on{background:#1c3350;color:#cfe6ff}
.item small{color:var(--dim);margin-left:6px}
#findBox{display:flex;gap:4px;padding:6px 8px;border-bottom:1px solid var(--line)}
#findBox input{flex:1;min-width:0}
.hit{padding:4px 9px;border-bottom:1px solid #1f242c;cursor:pointer;line-height:1.35}
.hit:hover{background:#222936}
.hit .h{color:#9ecbff}
.hit.back{color:var(--dim)}
#midTop{display:flex;gap:6px;padding:6px 8px;border-bottom:1px solid var(--line);align-items:center}
#tabs span{padding:3px 10px;border:1px solid var(--line);border-radius:4px;cursor:pointer;color:var(--dim)}
#tabs span.on{color:#cfe6ff;border-color:var(--acc)}
table{width:100%;border-collapse:collapse}
td,th{padding:2px 8px;border-bottom:1px solid #1f242c;text-align:left;vertical-align:top}
th{color:var(--dim);font-weight:normal;font-size:12px;position:sticky;top:0;background:var(--panel)}
td.i{color:var(--dim);width:48px}
td.sp{color:#9ecbff;width:90px}
tr.line:hover{background:#222936}tr.line.on{background:#1c3350}
#steps .row{display:flex;gap:8px;padding:2px 10px;border-bottom:1px solid #1f242c}
#steps .op{color:#e0b34e;min-width:90px}
#steps .t{color:#9ecbff;min-width:70px}
#steps .arg{color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#right{display:flex;flex-direction:column;gap:6px;padding:8px}
#overlay{display:none;position:fixed;left:250px;right:440px;top:60px;bottom:40px;background:#161a21;border:1px solid var(--acc);border-radius:6px;padding:10px;overflow:auto;z-index:9;box-shadow:0 10px 40px #000a}
#overlay .g{margin:6px 0 10px}
#overlay b{color:#9ecbff}
.chip{display:inline-block;margin:2px 3px;padding:1px 6px;border:1px solid var(--line);border-radius:10px;cursor:pointer;font-size:12px}
.chip:hover{border-color:var(--acc);color:#cfe6ff}
.chip small{color:var(--dim);margin-left:4px}
#overlay .close{float:right;cursor:pointer;color:var(--dim)}
#play{flex:1;min-height:180px;font-family:Consolas,monospace;font-size:12px;white-space:pre;resize:none}
#log{height:150px;overflow:auto;background:#10141a;border:1px solid var(--line);border-radius:4px;padding:6px;font-family:Consolas,monospace;font-size:12px;white-space:pre-wrap}
.bar{display:flex;gap:6px;flex-wrap:wrap}
#tedit{width:100%}
.hint{color:var(--dim);font-size:12px}
#timelineWrap{display:none;overflow:auto;flex:1;padding:8px 10px}
.tl-lane{display:flex;align-items:center;height:24px}
.tl-name{width:92px;flex:none;color:var(--dim);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding-right:8px;text-align:right}
.tl-track{position:relative;flex:1;height:18px;background:#171c24;border:1px solid #232a35;border-radius:3px;background-image:repeating-linear-gradient(90deg,#232a35 0 1px,transparent 1px 12.5%)}
.tl-seg{position:absolute;top:1px;bottom:1px;border-radius:2px;overflow:hidden;font-size:11px;line-height:16px;padding:0 4px;white-space:nowrap;cursor:pointer;color:#0d1117}
.tl-seg:hover{outline:1px solid #fff}
.tl-dot{position:absolute;top:6px;width:6px;height:6px;border-radius:50%;transform:translateX(-3px);cursor:pointer}
.tl-axis{display:flex;margin:0 0 4px 92px;color:var(--dim);font-size:11px;position:relative;height:16px}
.tl-axis span{position:absolute;transform:translateX(-50%)}
.tl-legend{color:var(--dim);font-size:12px;margin-bottom:6px}
.tl-legend b{color:#9ecbff;font-weight:normal}
.tl-empty{color:var(--dim);padding:20px}
td.alt{color:#b8c4d6;border-left:1px solid #263042;cursor:pointer}
td.alt:hover{background:#1b2536;color:#fff}
tr.line.on td.alt{color:#fff}
</style>
</head>
<body>
<header>
  <b>YSC 编辑器</b>
  <input id="dir" size="42">
  <button onclick="refreshFiles()">加载目录</button>
  <select id="file" onchange="pickFile()"></select>
  <select id="scene" onchange="pickScene()"></select>
  <select id="lang" onchange="pickScene()">
    <option>cn</option><option>jp</option><option>en</option><option>tw</option>
  </select>
  <select id="compare" onchange="pickScene()">
    <option value="">对照:关</option><option value="jp">对照 jp</option><option value="en">对照 en</option><option value="tw">对照 tw</option>
  </select>
  <span class="hint">（点对照列可改译文）</span>
  <span class="hint" id="stat"></span>
</header>
<div id="overlay"><span class="close" onclick="document.getElementById('overlay').style.display='none'">× 关闭</span><div id="ovbody"></div></div>
<main>
  <section>
    <h4>场景 <span id="findCount" class="hint"></span></h4>
    <div id="findBox"><input id="q" placeholder="搜本文件台词… Enter" onkeydown="if(event.key==='Enter')searchText()"><button onclick="searchText()">搜</button></div>
    <div class="list" id="scenes"></div>
  </section>
  <section>
    <div id="midTop">
      <div id="tabs"><span class="on" data-tab="texts" onclick="setTab('texts')">台词</span>
      <span data-tab="steps" onclick="setTab('steps')">步骤</span>
      <span data-tab="timeline" onclick="setTab('timeline')">时间轴</span></div>
      <span class="hint" id="midInfo"></span>
    </div>
    <div class="list" id="textsWrap"><table id="texts"><thead><tr><th>#</th><th>说话人</th><th>文本</th><th id="altHead" style="display:none">对照</th></tr></thead><tbody></tbody></table></div>
    <div class="list" id="steps" style="display:none"></div>
    <div id="timelineWrap"><div class="tl-legend" id="tlLegend"></div><div id="timeline"></div></div>
  </section>
  <section id="right">
    <h4>剧本 / 操作</h4>
    <label class="hint">部署名（游戏 unencrypted 下的文件名；t01_cn.scn 对应 x_【共通】01.ks.scn）</label>
    <input id="deployName" list="targets"><datalist id="targets"></datalist>
    <div class="bar">
      <button onclick="exportPlay()">导出 play</button>
      <button onclick="compilePlay()" class="primary">编译</button>
      <button onclick="compileAppend()">追加编译</button>
      <button onclick="deploy()">部署</button>
      <button onclick="check()">check</button>
      <button onclick="restore()">恢复</button>
      <button onclick="S.view='';pickScene()">看原文件</button>
    </div>
    <div class="bar">
      <button onclick="runDemo()" class="primary">一键示例（分支演出）</button>
      <button onclick="loadDemo()">示例：分支演出</button>
      <button onclick="showAssets()">素材</button>
      <button onclick="showGraph()">分支图</button>
      <button onclick="showDiff()">差分</button>
      <button onclick="batchExport()">批量导出</button>
      <button onclick="previewPlay()">预览</button>
      <button onclick="saveProject()">保存项目</button>
      <button onclick="loadProject()">载入项目</button>
      <button onclick="batchImport()">批量导入</button>
    </div>
    <div class="hint">「编译」= 改写当前场景（单场景）；「追加编译」= 把 play 里的多个 scene 追加进文件并从入口场景跳进来（适合分支/新剧情）；「一键示例」= 自动做一遍截图里的分支演出并部署。</div>
    <textarea id="play" placeholder="点「导出 play」把当前场景导成可编辑文本，改完点「编译」；或多个 scene 块点「追加编译」"></textarea>
    <div class="bar">
      <input id="tidx" placeholder="句号" size="6">
      <input id="tspeaker" placeholder="说话人(可空)" size="10">
      <input id="ttext" placeholder="改这句台词…" style="flex:1">
      <button onclick="saveText()">保存台词</button>
      <button onclick="insertLine()">插入下句</button>
      <button onclick="deleteLine()">删除本句</button>
    </div>
    <div id="log"></div>
  </section>
</main>
<script>
const S = {files:[], scenes:[], detail:null, timeline:null, file:'', scene:'', lang:'cn', compare:'', out:'', targets:[]};
const $ = id => document.getElementById(id);
const TARGET_ALIAS = {'t01_cn.scn':'x_【共通】01.ks.scn', 't02_cn.scn':'x_【共通】02.ks.scn', 't10_cn.scn':'x_【乃愛】10.ks.scn'};
function targetFor(base){
  const T = S.targets || [];
  if (T.includes(base)) return base;
  if (TARGET_ALIAS[base.toLowerCase()]) return TARGET_ALIAS[base.toLowerCase()];
  const m = base.match(/^t0*(\d+).*\.scn$/i);
  if (m){
    const suffix = '】' + String(+m[1]).padStart(2, '0') + '.ks.scn';
    const hit = T.find(x => x.endsWith(suffix));
    if (hit) return hit;
  }
  return base;
}
async function loadTargets(){
  const d = await api('/api/targets');
  S.targets = (d && d.targets) || [];
  $('targets').innerHTML = S.targets.map(n => '<option value="' + esc(n) + '">').join('');
}
function log(msg){ $('log').textContent += msg + '\n'; $('log').scrollTop = 1e9; }
function api(path, params){
  const q = params ? '?' + new URLSearchParams(params) : '';
  return fetch(path + q).then(r => r.json());
}
async function post(path, body){
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  return r.json();
}
async function refreshFiles(){
  S.dir = $('dir').value.trim();
  const d = await api('/api/files', {dir:S.dir});
  if (d.error){ log('ERR ' + d.error); return; }
  S.files = d.files;
  $('file').innerHTML = d.files.map(f => '<option value="' + f.path + '">' + f.name + '</option>').join('');
  $('stat').textContent = d.files.length + ' files';
  if (d.files.length) pickFile();
}
async function pickFile(){
  S.file = $('file').value; S.view = '';
  S.out = 'out/serve/' + (S.file.split(/[\\/]/).pop().replace(/\.scn$/i, '')) + '.scn';
  $('deployName').value = targetFor(S.file.split(/[\\/]/).pop());
  const d = await api('/api/scenes', {file:S.file});
  if (d.error){ log('ERR ' + d.error); return; }
  S.scenes = d.scenes;
  $('scene').innerHTML = d.scenes.map(s => '<option value="' + s.label + '">' + s.label + ' (' + s.texts + ')</option>').join('');
  renderScenes();
  if (d.scenes.length) await pickScene();
}
function renderScenes(){
  $('scenes').innerHTML = S.scenes.map(s => '<div class="item" data-label="' + s.label + '" onclick="pickSceneFrom(\'' + s.label + '\')">' + s.label + '<small>' + s.texts + '句' + (s.choices ? ' / ' + s.choices + '选项' : '') + '</small></div>').join('');
}
async function searchText(){
  const q = $('q').value.trim();
  if (!q){ log('先输入要搜的台词'); return; }
  const d = await api('/api/find', {file:baseFile(), text:q, lang:S.lang, limit:200});
  if (d.error){ log('ERR ' + d.error); return; }
  $('findCount').textContent = d.total ? d.total + ' 条' : ' 无';
  if (!d.hits.length){
    $('scenes').innerHTML = '<div class="hit back" data-back="1">← 返回场景列表</div><div class="hit">没有匹配「' + esc(q) + '」（当前文件 / ' + esc(S.lang) + '）</div>';
    document.querySelector('#scenes .hit.back').onclick = backToScenes;
    log('搜索「' + q + '」: 0 条');
    return;
  }
  $('scenes').innerHTML = '<div class="hit back" data-back="1">← 返回场景列表</div>' + d.hits.map(h =>
    '<div class="hit" data-scene="' + esc(h.scene) + '" data-idx="' + h.idx + '"><span class="h">' + esc(h.scene) + ' #' + h.idx + '</span><br>' + esc(h.speaker) + ' ' + esc(h.text) + '</div>').join('');
  document.querySelector('#scenes .hit.back').onclick = backToScenes;
  document.querySelectorAll('#scenes .hit[data-idx]').forEach(el => el.onclick = () => gotoHit(el.dataset.scene, +el.dataset.idx));
  log('搜索「' + q + '」: ' + d.total + ' 条（显示 ' + d.hits.length + '）');
}
function backToScenes(){ $('findCount').textContent = ''; renderScenes(); }
async function gotoHit(scene, idx){
  if (![...$('scene').options].some(o => o.value === scene)){
    const o = document.createElement('option'); o.value = scene; o.textContent = scene; $('scene').appendChild(o);
  }
  $('scene').value = scene;
  renderScenes();
  await pickScene();
  pickText(idx);
  setTab('texts');
  const tr = document.querySelector('tr.line[data-i="' + idx + '"]');
  if (tr) tr.scrollIntoView({block:'center'});
  log('定位 ' + scene + ' #' + idx);
}
async function pickSceneFrom(label){ $('scene').value = label; pickScene(); }
async function editAlt(idx){
  if (!S.compare){ log('先在右上角选一个对照语言'); return; }
  const t = (S.detail.texts || []).find(x => x.i === idx);
  if (!t) return;
  const val = prompt('编辑 ' + S.compare + ' 轨第 ' + idx + ' 句（主语言 ' + S.lang + ' 不动）：', t.alt || '');
  if (val == null) return;
  await runEdit('settext', editArgs(['--idx', String(idx), '--lang', S.compare, '--text', val]), '已写入 ' + S.compare + ' 轨');
}
async function pickScene(){
  S.scene = $('scene').value; S.lang = $('lang').value; S.compare = $('compare').value;
  const label = S.scene, file = S.view || S.file;
  const d = await api('/api/scene', {file:file, scene:label, lang:S.lang, compare:S.compare});
  if (label !== S.scene || file !== (S.view || S.file)) return;  // a newer pick won the race
  if (d.error){ log('ERR ' + d.error); return; }
  S.detail = d;
  $('midInfo').textContent = d.texts.length + ' 句 / ' + d.steps.length + ' 行 / ' + d.languages.join(',');
  const alt = d.compare;
  $('altHead').style.display = alt ? '' : 'none';
  $('altHead').textContent = alt ? '对照 ' + alt : '对照';
  $('texts').querySelector('tbody').innerHTML = d.texts.map(t =>
    '<tr class="line" data-i="' + t.i + '" onclick="pickText(' + t.i + ')"><td class="i">' + t.i + '</td><td class="sp">' + esc(t.speaker) + '</td><td>' + esc(t.text) + (t.missing ? ' <span style="color:#e0b34e">[缺]</span>' : '') + '</td>'
    + (alt ? '<td class="alt" data-i="' + t.i + '" onclick="event.stopPropagation();editAlt(' + t.i + ')" title="点这里改 ' + alt + ' 译文">' + esc(t.alt || '') + (t.altMissing ? ' <span style="color:#e0b34e">[缺]</span>' : '') + '</td>' : '') + '</tr>').join('');
  $('steps').innerHTML = d.steps.map(s => '<div class="row" data-step="' + s.i + '">' + (s.kind === 'text'
    ? '<span class="t">#' + s.text + '</span><span class="arg">台词</span>'
    : s.kind === 'op'
      ? '<span class="op">' + s.op + '</span><span class="arg">' + esc(s.args) + '</span>'
      : '<span class="op">' + s.kind + '</span><span class="arg">' + esc(s.repr || s.slot || s.value || '') + '</span>') + '</div>').join('');
  document.querySelectorAll('#scenes .item').forEach(el => el.classList.toggle('on', el.dataset.label === S.scene));
  if ($('timelineWrap').style.display === 'block') loadTimeline();
}
function esc(s){ return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function pickText(i){
  $('tidx').value = i;
  const t = S.detail.texts.find(x => x.i === i);
  $('ttext').value = t ? t.text : '';
  document.querySelectorAll('tr.line').forEach(tr => tr.classList.toggle('on', +tr.dataset.i === i));
}
function setTab(name){
  document.querySelectorAll('#tabs span').forEach(s => s.classList.toggle('on', s.dataset.tab === name));
  $('textsWrap').style.display = name === 'texts' ? '' : 'none';
  $('steps').style.display = name === 'steps' ? '' : 'none';
  $('timelineWrap').style.display = name === 'timeline' ? 'block' : 'none';
  if (name === 'timeline') loadTimeline();
}
function baseFile(){ return S.view || S.file; }
function editArgs(extra){
  return [baseFile(), '--scene', S.scene].concat(extra, ['--out', S.out]);
}
async function runEdit(cmd, args, okNote){
  const r = await post('/api/run', {cmd:cmd, args:args});
  const msg = (r.output || r.error || 'no output').trim();
  log((r.exit === 0 ? 'OK ' : 'ERR ') + msg.split('\n').slice(-3).join('\n'));
  if (r.exit !== 0) return false;
  S.view = S.out;
  log('输出: ' + S.out + (okNote ? '（' + okNote + '）' : ''));
  await pickScene();
  return true;
}
async function saveText(){
  const idx = +$('tidx').value, text = $('ttext').value;
  if (!idx){ log('先选一句台词'); return; }
  await runEdit('settext', editArgs(['--idx', String(idx), '--lang', S.lang, '--text', text]), '表格已切到结果文件');
}
async function insertLine(){
  const idx = +$('tidx').value, text = $('ttext').value;
  if (!idx){ log('先选一句台词（插在它后面）'); return; }
  if (!text){ log('新句子是空的'); return; }
  const extra = ['--idx', String(idx), '--text', text, '--lang', S.lang, '--fill', 'all'];
  const sp = $('tspeaker').value.trim();
  if (sp) extra.push('--speaker', sp);
  await runEdit('addline', editArgs(extra), '新句已插入，四语同文');
}
async function deleteLine(){
  const idx = +$('tidx').value;
  if (!idx){ log('先选一句台词'); return; }
  if (!confirm('真正删掉第 ' + idx + ' 句？后面的文本下标会前移（引用行同步修正）。')) return;
  await runEdit('deltext', editArgs(['--idx', String(idx)]), '本句已删除');
}
async function exportPlay(){
  const play = 'out/serve/' + S.scene.replace(/[^\w\u4e00-\u9fff-]+/g, '_') + '.play';
  const r = await post('/api/run', {cmd:'unplay', args:[baseFile(), '--scene', S.scene, '--lang', S.lang, '--out', play]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-2).join('\n'));
  if (r.exit !== 0) return;
  const t = await api('/api/read', {path: play});
  if (t.text != null){ $('play').value = t.text; log('已载入 ' + play); }
}
async function compilePlay(){
  const play = 'out/serve/' + S.scene.replace(/[^\w\u4e00-\u9fff-]+/g, '_') + '.play';
  const w = await post('/api/write', {path: play, text: $('play').value});
  if (w.error){ log('ERR ' + w.error); return; }
  S.out = 'out/serve/' + S.scene.replace(/[^\w\u4e00-\u9fff-]+/g, '_') + '.scn';
  const r = await post('/api/run', {cmd:'play', args:[play, '--scn', baseFile(), '--replace', S.scene, '--lang', S.lang, '--out', S.out]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-4).join('\n'));
  if (r.exit === 0){ S.view = S.out; await pickScene(); }
}
async function compileAppend(autoAttach){
  const txt = $('play').value;
  if (!txt.trim()){ log('先导出/填写 play 文本'); return false; }
  const m = txt.match(/^\s*scene\s+(\S+)/m);
  if (!m){ log('play 文本里没有 scene *标签'); return false; }
  const first = m[1];
  const safe = first.replace(/[^\w\u4e00-\u9fff-]+/g, '_');
  const play = 'out/serve/append_' + safe + '.play';
  const w = await post('/api/write', {path: play, text: txt});
  if (w.error){ log('ERR ' + w.error); return false; }
  const attach = (typeof autoAttach === 'string') ? autoAttach : prompt('从哪个已有场景接进新剧情？（入口场景，默认 *dummy1）', '*dummy1');
  if (!attach){ log('已取消（没有入口场景）'); return false; }
  const out = 'out/serve/append_' + safe + '.scn';
  let base = baseFile();
  if (base.replace(/\\/g, '/') === out.replace(/\\/g, '/')) base = S.file;
  const r = await post('/api/run', {cmd:'play', args:[play, '--scn', base, '--attach', attach, '--lang', S.lang, '--out', out]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + (r.output || '').trim().split('\n').slice(-6).join('\n'));
  if (r.exit !== 0) return false;
  S.out = out;
  S.view = out;
  const d = await api('/api/scenes', {file:out});
  if (d.error){ log('ERR ' + d.error); return false; }
  S.scenes = d.scenes;
  $('scene').innerHTML = d.scenes.map(s => '<option value="' + s.label + '">' + s.label + ' (' + s.texts + ')</option>').join('');
  if (![...$('scene').options].some(o => o.value === first)){
    const o = document.createElement('option'); o.value = first; o.textContent = first; $('scene').appendChild(o);
  }
  $('scene').value = first;
  renderScenes(); await pickScene();
  if (!(S.targets || []).includes($('deployName').value.trim())){
    $('deployName').value = targetFor(S.file.split(/[\\/]/).pop());
    log('部署名已设为 ' + $('deployName').value);
  }
  log('追加编译完成：入口 ' + attach + ' 现在跳到 ' + first + '（新场景见左侧列表）');
  return true;
}
async function deploy(noConfirm){
  const name = $('deployName').value.trim();
  const valid = S.targets || [];
  if (valid.length && !valid.includes(name)){
    log('ERR 部署名「' + name + '」不在游戏 overlay 中；可用：' + valid.join(' / ') + '（out\\t01_cn.scn 对应 x_【共通】01.ks.scn）');
    return false;
  }
  if (!noConfirm && !confirm('把 ' + S.out + ' 部署为 ' + name + '？\n这会改写游戏文件（可点「恢复」还原），请先关闭游戏。')) return false;
  const r = await post('/api/run', {cmd:'deploy', args:[S.out, '--name', name]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + (r.output || '').trim().split('\n').slice(-3).join('\n'));
  if (r.exit === 0) log('部署完成：启动游戏 → 点「从头开始 / New Game」就能看到新剧情。玩完回这里点「恢复」。');
  return r.exit === 0;
}
async function check(){
  const r = await post('/api/run', {cmd:'check', args:[S.out]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-3).join('\n'));
}
async function restore(){
  const r = await post('/api/run', {cmd:'deployed', args:['--restore']});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-3).join('\n'));
}
async function showAssets(){
  const d = await api('/api/assets', {file:baseFile()});
  if (d.error){ log('ERR ' + d.error); return; }
  const groups = [['bgs','背景'],['chars','立绘'],['bgms','BGM'],['voices','语音']];
  let html = '<h4>素材：' + esc(d.file) + '</h4>'
    + '<input id="assetq" placeholder="搜索素材名…（背景/立绘/BGM/语音）" oninput="filterAssets()" style="width:100%;margin:4px 0 10px;padding:4px 6px;background:#0f1218;border:1px solid var(--line);color:#dbe6f5;border-radius:4px">';
  for (const g of groups){
    const key = g[0], title = g[1], arr = d[key] || [];
    html += '<div class="g"><b>' + title + ' (' + arr.length + ')</b><br>' + arr.map(x =>
      '<span class="chip" onclick="useAsset(this.dataset.k,this.dataset.n)" data-k="' + key + '" data-n="' + esc(x.name) + '">' + esc(x.name) + '<small>' + x.count + '</small></span>').join('') + '</div>';
  }
  document.getElementById('ovbody').innerHTML = html;
  document.getElementById('overlay').style.display = 'block';
}
function filterAssets(){
  const q = (document.getElementById('assetq').value || '').trim().toLowerCase();
  document.querySelectorAll('#ovbody .chip').forEach(c => {
    c.style.display = !q || (c.dataset.n || '').toLowerCase().includes(q) ? '' : 'none';
  });
}
function useAsset(kind, name){
  const map = {bgs:'@bg ', chars:'@show ', bgms:'@bgm ', voices:'@voice '};
  const tail = kind === 'bgs' ? ' 300' : '';
  const ta = document.getElementById('play');
  ta.value += (ta.value && !ta.value.endsWith('\n') ? '\n' : '') + map[kind] + name + tail + '\n';
  document.getElementById('overlay').style.display = 'none';
  log('已插入 ' + map[kind] + name);
}
async function showGraph(){
  const r = await post('/api/graph', {file:baseFile(), focus:S.scene, depth:2});
  if (r.exit !== 0){ log('ERR ' + r.output.slice(-300)); return; }
  window.open('/file?path=' + encodeURIComponent(r.path), '_blank');
  log('分支图: ' + r.path);
}
async function showDiff(){
  const other = prompt('和哪个 .scn 比？', S.file);
  if (!other) return;
  const r = await post('/api/diffbook', {base:S.file, edit:other});
  if (r.exit !== 0){ log('ERR ' + r.output.slice(-300)); return; }
  window.open('/file?path=' + encodeURIComponent(r.path), '_blank');
  log('差分: ' + r.path);
}
async function previewPlay(){
  const txt = document.getElementById('play').value;
  const multi = (txt.match(/^\s*scene\s+/gm) || []).length > 1;
  const r = await post('/api/preview', {text:txt, scn:S.file, template:S.scene, attach: multi ? '*dummy1' : ''});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').filter(Boolean).slice(-6).join('\n'));
}
async function saveProject(){
  const r = await post('/api/project', {save:true, file:S.file, scene:S.scene, lang:S.lang, play:document.getElementById('play').value, deploy:$('deployName').value.trim()});
  log(r.ok ? '项目已保存: ' + r.path : 'ERR ' + r.error);
}
async function loadProjectData(d){
  $('dir').value = d.file.replace(/[\\/][^\\/]+$/, '');
  await refreshFiles();
  $('file').value = d.file; await pickFile();
  $('scene').value = d.scene; S.lang = d.lang || 'cn';
  $('lang').value = S.lang;
  await pickScene();
  $('play').value = d.play || '';
  $('deployName').value = d.deploy || targetFor(d.file.split(/[\\/]/).pop());
  log('已载入: ' + d.file + ' ' + d.scene + '（' + (d.saved || '') + '）');
}
async function loadProject(){
  const d = await api('/api/project');
  if (d.error){ log('ERR ' + d.error); return; }
  if (!confirm('载入 ' + d.saved + ' 保存的项目（' + d.file + ' ' + d.scene + '）？当前编辑内容会被替换。')) return;
  await loadProjectData(d);
}
async function loadDemo(){
  const d = await api('/api/demo');
  if (d.error){ log('ERR ' + d.error); return; }
  if (!confirm('载入示例：4 个场景（入口 + 选择支 + 汇合），带 @bg/@bgm/@show。当前编辑内容会被替换。')) return;
  await loadProjectData(d);
  log('下一步：点「追加编译」（入口 *dummy1）或直接点「部署」前先追加编译；想一步到位可点「一键示例」。');
}
async function runDemo(){
  const d = await api('/api/demo');
  if (d.error){ log('ERR ' + d.error); return; }
  if (!confirm('一键示例：载入分支演出脚本 → 追加编译到 t01_cn.scn → 部署为 ' + d.deploy + '。\n这会改写游戏文件（可用「恢复」还原），请先关闭游戏。继续？')) return;
  await loadProjectData(d);
  const ok = await compileAppend('*dummy1');
  if (!ok){ log('示例编译失败，没有部署'); return; }
  if (await deploy(true)) log('完成：现在启动游戏 → 从头开始，就能看到天空 + 由月 + BGM + 选择支。');
}

async function batchExport(){
  const dir = prompt('对哪个目录批量导出 TSV？（默认当前文件所在目录）', S.file.replace(/[\\/][^\\/]+$/, ''));
  if (!dir) return;
  const outdir = prompt('导出到哪个目录？', 'out/serve/sheets');
  if (!outdir) return;
  const r = await post('/api/run', {cmd:'export', args:[dir, '--lang', S.lang, '--all-texts', '--outdir', outdir]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-4).join('\n'));
}
async function batchImport(){
  const tsvdir = prompt('从哪个目录读 TSV？', 'out/serve/sheets');
  if (!tsvdir) return;
  const outdir = prompt('写回的 .scn 放哪？', 'out/serve/batch');
  if (!outdir) return;
  const dir = S.file.replace(/[\\/][^\\/]+$/, '');
  const r = await post('/api/run', {cmd:'import', args:[dir, '--tsvdir', tsvdir, '--lang', S.lang, '--outdir', outdir]});
  log((r.exit === 0 ? 'OK ' : 'ERR ') + r.output.trim().split('\n').slice(-5).join('\n'));
}

async function loadTimeline(){
  if (!S.scene) return;
  const t = await api('/api/timeline', {file:S.view || S.file, scene:S.scene, lang:S.lang});
  if (t.error){ log('ERR ' + t.error); return; }
  S.timeline = t;
  renderTimeline(t);
}
function pct(x, n){ return Math.max(0, Math.min(100, x / Math.max(1, n) * 100)); }
function renderTimeline(t){
  const n = Math.max(1, t.texts), evs = t.events || [];
  const lanes = [{key:'bg', title:'背景'}, {key:'bgm', title:'BGM'}, {key:'msgwin', title:'文本框'}];
  for (const c of (t.chars || [])){
    if (evs.some(e => e.track === 'char' && e.name === c)) lanes.push({key:'char:' + c, title:c, char:c});
  }
  lanes.push({key:'voice', title:'语音'});
  if (evs.some(e => e.track === 'choice')) lanes.push({key:'choice', title:'选项'});
  const counts = {};
  let html = '<div class="tl-axis">';
  for (let k = 0; k <= 8; k++) html += '<span style="left:' + (k * 12.5) + '%">' + Math.round(n * k / 8) + '</span>';
  html += '</div>';
  for (const lane of lanes){
    const own = evs.filter(e => lane.char ? (e.track === 'char' && e.name === lane.char) : e.track === lane.key);
    counts[lane.key] = (counts[lane.key] || 0) + own.length;
    html += '<div class="tl-lane"><div class="tl-name" title="' + esc(lane.title) + '">' + esc(lane.title) + '</div><div class="tl-track">';
    if (lane.key === 'voice' || lane.key === 'choice'){
      for (const e of own){
        html += '<div class="tl-dot" style="left:' + pct(e.x, n) + '%;background:' + (lane.key === 'voice' ? '#e0b34e' : '#ff6b6b') + '" title="' + esc(e.label + (e.detail ? ' / ' + e.detail : '')) + ' @ 第' + e.x + '句附近" onclick="jumpStep(' + e.step + ')"></div>';
      }
    } else {
      for (let k = 0; k < own.length; k++){
        const e = own[k], nx = k + 1 < own.length ? own[k + 1].x : n;
        if (lane.key === 'char' && e.state !== 1) continue;
        let w = pct(nx, n) - pct(e.x, n); if (w < 0.3) w = 0.3;
        let bg = lane.key === 'bg' ? '#4a7fb5' : lane.key === 'bgm' ? '#8a6fb5' : lane.key === 'msgwin' ? '#5b6b7d' : '#4a9c78';
        if (lane.key === 'msgwin' && e.state !== 1) bg = '#6b3a3a';
        const tip = e.detail ? e.label + ' / ' + e.detail : e.label;
        const label = lane.key === 'char' ? '' : e.label;
        html += '<div class="tl-seg" style="left:' + pct(e.x, n) + '%;width:' + w + '%;background:' + bg + '" title="' + esc(tip + ' @ 第' + e.x + '句附近') + '" onclick="jumpStep(' + e.step + ')">' + (w >= 6 ? esc(label) : '') + '</div>';
      }
    }
    html += '</div></div>';
  }
  $('timeline').innerHTML = html;
  $('tlLegend').innerHTML = '<b>' + n + '</b> 句台词 · <b>' + evs.length + '</b> 个舞台事件 · 背景 ' + (counts.bg || 0) + ' · BGM ' + (counts.bgm || 0) + ' · 立绘 ' + (t.chars || []).length + ' 人 · 语音 ' + (counts.voice || 0) + (counts.choice ? ' · 选项 ' + counts.choice : '') + '（点色块跳到对应步骤）';
}
function jumpStep(i){
  setTab('steps');
  const el = document.querySelector('#steps .row[data-step="' + i + '"]');
  if (el){ el.scrollIntoView({block:'center'}); el.classList.add('on'); setTimeout(() => el.classList.remove('on'), 1500); }
}
(async function(){
  await loadTargets();
  const d = await api('/api/files');
  $('dir').value = d.dir || '';
  refreshFiles();
})();
</script>
</body>
</html>"""
