"""Static offline search UI template for both local and shareable library builds.

Zero external dependencies; compatible with direct file:// opening (Windows/macOS/Linux)
and local loopback HTTP serving via dynamic <script> loading of fulltext4.js + fulltext_delta.js.
"""
from __future__ import annotations
import json

HTML_HEAD = """<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>文献检索 · Research Library</title>
<style>
:root{
  --bg:#f3f5f2;--bg-grad:radial-gradient(1200px 420px at 18% -8%,rgba(24,102,83,.09),transparent 65%),radial-gradient(900px 360px at 88% -10%,rgba(56,142,120,.08),transparent 60%);
  --surface:#ffffff;--surface-soft:#eef4f0;--surface-hover:#e4efe9;
  --border:#d7e3dd;--border-strong:#b8cdc4;
  --text:#162926;--text-muted:#546b66;--text-subtle:#6f8680;
  --accent:#156552;--accent-hover:#0e4c3d;--accent-soft:#e2f1ea;--accent-text:#0f5242;
  --mark:#fde68a;--mark-text:#1f2937;
  --warn-bg:#fff8e6;--warn-border:#ead39b;--warn-text:#6c4b0f;
  --shadow-sm:0 1px 2px rgba(17,45,38,.05);
  --shadow-md:0 6px 20px rgba(17,45,38,.07);
  --glass:rgba(243,245,242,.86);
}
[data-theme="dark"]{
  --bg:#0f1615;--bg-grad:radial-gradient(1100px 420px at 18% -8%,rgba(45,170,138,.14),transparent 65%),radial-gradient(900px 360px at 88% -10%,rgba(34,130,108,.10),transparent 60%);
  --surface:#16211f;--surface-soft:#1c2a27;--surface-hover:#233532;
  --border:#263935;--border-strong:#35504a;
  --text:#e6efec;--text-muted:#9eb5af;--text-subtle:#7c9690;
  --accent:#2ea889;--accent-hover:#3bc09e;--accent-soft:#19352e;--accent-text:#7ee2c6;
  --mark:#855f12;--mark-text:#fffbeb;
  --warn-bg:#2a2210;--warn-border:#594418;--warn-text:#f3d285;
  --shadow-sm:0 1px 2px rgba(0,0,0,.28);
  --shadow-md:0 8px 24px rgba(0,0,0,.35);
  --glass:rgba(15,22,21,.84);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);background-image:var(--bg-grad);background-attachment:fixed;color:var(--text);font:15px/1.62 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1080px;margin:0 auto;padding:0 22px}
header.hero{padding:30px 0 14px}
.hero-top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.brand-kicker{display:inline-flex;align-items:center;gap:8px;font-size:12px;font-weight:600;letter-spacing:1.6px;text-transform:uppercase;color:var(--accent-text);background:var(--accent-soft);padding:4px 10px;border-radius:999px}
.hero h1{margin:10px 0 4px;font-size:30px;font-weight:750;letter-spacing:-.4px;line-height:1.2}
.hero-sub{margin:0;font-size:14px;color:var(--text-muted)}
.hero-stats{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:4px}
.stat-pill{display:inline-flex;align-items:center;gap:6px;padding:6px 11px;border-radius:999px;background:var(--surface);border:1px solid var(--border);font-size:13px;color:var(--text-muted);box-shadow:var(--shadow-sm)}
.stat-pill b{color:var(--text);font-weight:650}
.icon-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:6px 12px;border-radius:999px;background:var(--surface);border:1px solid var(--border);color:var(--text);font:inherit;font-size:13px;cursor:pointer;box-shadow:var(--shadow-sm);transition:.15s}
.icon-btn:hover{border-color:var(--border-strong);background:var(--surface-soft)}

.toolbar-wrap{position:sticky;top:0;z-index:20;background:var(--glass);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-bottom:1px solid var(--border);padding:12px 0;margin-bottom:16px}
.search-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.search-box{position:relative;flex:1 1 320px;display:flex;align-items:center}
.search-box svg{position:absolute;left:13px;width:17px;height:17px;color:var(--text-subtle);pointer-events:none}
.search-box input{width:100%;padding:11px 42px 11px 40px;font:inherit;font-size:15px;color:var(--text);background:var(--surface);border:1px solid var(--border-strong);border-radius:10px;outline:none;box-shadow:var(--shadow-sm);transition:border-color .15s,box-shadow .15s}
.search-box input:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 18%,transparent)}
.search-box .kbd{position:absolute;right:11px;font-size:11px;color:var(--text-subtle);background:var(--surface-soft);border:1px solid var(--border);padding:1px 6px;border-radius:5px;pointer-events:none}
select,button.ctrl{font:inherit;font-size:13.5px;padding:9px 11px;border-radius:9px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer;box-shadow:var(--shadow-sm);transition:.15s}
select:hover,button.ctrl:hover{border-color:var(--border-strong);background:var(--surface-soft)}
button.ctrl.ghost{background:transparent;box-shadow:none}
button.ctrl:disabled{opacity:.42;cursor:not-allowed}

.filter-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:9px}
.tags-row{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:9px}
.tags-label{font-size:12px;color:var(--text-subtle);margin-right:2px}
.tag-chip{font:inherit;font-size:12.5px;padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--accent-text);cursor:pointer;transition:.15s}
.tag-chip:hover{background:var(--accent-soft);border-color:var(--accent)}
.tag-chip.active{background:var(--accent);color:#fff;border-color:var(--accent)}

.file-tip{display:none;background:var(--warn-bg);border:1px solid var(--warn-border);color:var(--warn-text);padding:10px 14px;border-radius:10px;font-size:13px;margin:0 0 14px}
.help-panel{display:none;background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:12px 16px;margin:0 0 14px;font-size:13.5px;color:var(--text-muted);line-height:1.7}
.help-panel.open{display:block}

.list-bar{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin:4px 0 12px;font-size:14px;color:var(--text-muted)}
.list-bar strong{color:var(--accent-text);font-size:15px}
.list-actions{display:flex;gap:8px;align-items:center}

#list{display:flex;flex-direction:column;gap:14px}
article.card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:18px 20px;box-shadow:var(--shadow-sm);overflow-wrap:anywhere;transition:border-color .15s,box-shadow .15s}
article.card:hover{border-color:var(--border-strong);box-shadow:var(--shadow-md)}
.card-meta{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;font-size:12.5px;color:var(--text-muted)}
.num-pill{font-weight:700;font-variant-numeric:tabular-nums;color:var(--accent-text);background:var(--accent-soft);padding:2px 8px;border-radius:6px}
.yr-pill{font-weight:600;font-variant-numeric:tabular-nums;color:var(--text);background:var(--surface-soft);padding:2px 8px;border-radius:6px}
.journal-name{font-weight:500;color:var(--text-muted)}
.badge-new{padding:2px 8px;border-radius:999px;background:#16a34a;color:#fff;font-size:11.5px;font-weight:600}
a.doi{display:inline-flex;align-items:center;gap:3px;padding:2px 8px;border-radius:6px;background:var(--surface-soft);border:1px solid var(--border);color:var(--accent-text);text-decoration:none;font-size:12px;transition:.15s}
a.doi:hover{background:var(--accent-soft);border-color:var(--accent)}

article.card h3{margin:0 0 6px;font-size:18px;font-weight:680;line-height:1.42;color:var(--text)}
.authors{margin:0 0 8px;font-size:13.5px;color:var(--text-muted)}
.meta-note{margin:4px 0 8px;font-size:12.5px;color:var(--warn-text);background:var(--warn-bg);border:1px solid var(--warn-border);padding:5px 10px;border-radius:8px;display:inline-block}

.excerpt{background:var(--surface-soft);border-left:3px solid var(--accent);padding:10px 14px;margin:10px 0;border-radius:0 9px 9px 0;font-size:13px}
.excerpt-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:6px;color:var(--text-muted);font-weight:500}
.excerpt a{display:inline-block;padding:2px 8px;border-radius:6px;background:var(--surface);color:var(--accent-text);border:1px solid var(--border);text-decoration:none;font-size:12px;transition:.15s}
.excerpt a:hover{background:var(--accent);color:#fff;border-color:var(--accent)}
.excerpt p{margin:0;color:var(--text);line-height:1.6}
mark{background:var(--mark);color:var(--mark-text);padding:0 2px;border-radius:3px}

.keys{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:10px 0}
.keys button{font:inherit;font-size:12px;padding:3px 9px;border-radius:999px;background:var(--surface-soft);color:var(--text-muted);border:1px solid transparent;cursor:pointer;transition:.15s}
.keys button:hover{background:var(--accent-soft);color:var(--accent-text);border-color:var(--border-strong)}

details.abs{margin:10px 0;border:1px solid var(--border);border-radius:10px;background:color-mix(in srgb,var(--surface-soft) 55%,var(--surface))}
details.abs summary{list-style:none;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 13px;cursor:pointer;font-size:13.5px;font-weight:500;color:var(--text-muted);user-select:none}
details.abs summary::-webkit-details-marker{display:none}
details.abs summary:hover{color:var(--text)}
.src-dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:7px;vertical-align:middle}
.src-1{background:#16a34a}.src-2{background:#d97706}.src-3{background:#94a3b8}
.abs-body{padding:0 14px 13px;border-top:1px solid var(--border)}
.abs-authors{font-size:12.5px;color:var(--text-subtle);margin:9px 0 6px}
.abs-text{margin:0;font-size:14.5px;line-height:1.74;color:var(--text)}

nav.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center}
nav.actions a.btn-primary{display:inline-flex;align-items:center;gap:6px;padding:7px 14px;border-radius:8px;background:var(--accent);color:#fff;font-size:13.5px;font-weight:550;text-decoration:none;border:none;transition:.15s}
nav.actions a.btn-primary:hover{background:var(--accent-hover)}
nav.actions a.btn-primary svg{width:15px;height:15px}
nav.actions button.btn-sec{display:inline-flex;align-items:center;gap:5px;padding:7px 12px;border-radius:8px;background:var(--surface-soft);color:var(--accent-text);border:1px solid var(--border);font:inherit;font-size:13px;cursor:pointer;transition:.15s}
nav.actions button.btn-sec:hover{background:var(--accent-soft);border-color:var(--accent)}

.empty-state{text-align:center;padding:48px 20px;background:var(--surface);border:1px dashed var(--border-strong);border-radius:14px;color:var(--text-muted)}
footer#bar{display:flex;justify-content:center;align-items:center;flex-wrap:wrap;gap:6px;padding:24px 0 48px}
footer#bar button{font:inherit;font-size:13.5px;min-width:36px;height:36px;padding:0 11px;border-radius:8px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer;transition:.15s}
footer#bar button:hover:not(:disabled){border-color:var(--accent);color:var(--accent-text);background:var(--accent-soft)}
footer#bar button.active{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:600}
footer#bar button:disabled{opacity:.38;cursor:not-allowed}
footer#bar .pg-ellipsis{padding:0 4px;color:var(--text-subtle)}
@media (max-width:640px){
  .hero h1{font-size:24px}
  article.card{padding:15px}
  .search-box .kbd{display:none}
}
</style>
<header class="hero"><div class="wrap">
  <div class="hero-top">
    <div>
      <span class="brand-kicker">Research Library · 离线馆藏</span>
      <h1>本地学术文献检索</h1>
      <p class="hero-sub">支持标题、作者、期刊、DOI、摘要与 PDF 全文检索；连续中文词（如“钙钛矿缺陷”）自动拆分映射英文术语</p>
    </div>
    <div class="hero-stats">
      <span class="stat-pill" id="statTotal">馆藏 <b>-</b> 篇</span>
      <span class="stat-pill" id="statAbs">含摘要 <b>-</b></span>
      <button type="button" class="icon-btn" id="helpBtn" title="检索说明">说明</button>
      <button type="button" class="icon-btn" id="themeBtn" title="切换浅色/深色主题">深色</button>
    </div>
  </div>
</div></header>

<div class="toolbar-wrap"><div class="wrap">
  <div class="search-row">
    <div class="search-box">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input id=q type=search placeholder="输入关键词，例如 COHP、Bader、Sn vacancy 或 钙钛矿缺陷" aria-label="检索">
      <span class="kbd">/</span>
    </div>
    <select id=scope aria-label="检索范围"><option>全部字段及全文</option><option>仅标题</option><option>仅作者</option><option>仅 DOI</option><option>内容关键词</option><option>英文摘要</option><option>仅 PDF 全文</option><option>PDF 完整单词</option></select>
    <select id=sort aria-label="排序方式"><option value="rel">相关度优先</option><option value="id">默认编号</option><option value="year_desc">年份最新</option><option value="year_asc">年份最早</option><option value="hits">全文命中最多</option></select>
    <button type="button" class="ctrl ghost" id=clear>重置</button>
  </div>
  <div class="filter-row">
    <select id=year aria-label="年份"><option value="">全部年份</option></select>
    <select id=status aria-label="摘要来源"><option value="">全部摘要状态</option><option value="1">原文 / 数据库核验</option><option value="2">版面 / 导语推断</option><option value="3">无摘要</option></select>
    <div class="tags-row" id=tags><span class="tags-label">常用：</span></div>
  </div>
</div></div>

<main class="wrap">
  <div id=filetip class=file-tip>提示：当前以本地文件协议（<code>file://</code>）打开，macOS Safari 等浏览器会拦截跨目录 PDF 链接。如需一键点开和跳页预览全部本机 PDF，请双击同目录下的 <strong>打开本机文献检索.command</strong>（Windows 解压分享包直接双击 <code>index.html</code> 即可正常打开）。</div>
  <div id=helpPanel class=help-panel>
    <strong>使用提示：</strong>多个词用空格隔开（需同时命中）；选择「PDF 完整单词」可精确区分 <code>COHP</code> 与 <code>ICOHP</code>；按键盘 <code>/</code> 聚焦搜索框，按 <code>Esc</code> 清空。全文覆盖可提取文字的正文、图注、参考文献与补充材料，页码为 PDF 文件页码，点击页码胶囊可直接跳页预览。
  </div>
  <div class="list-bar">
    <div id=num></div>
    <div class="list-actions">
      <button type="button" class="ctrl" id="toggleAbs">展开本页摘要</button>
    </div>
  </div>
  <section id=list></section>
  <footer id=bar></footer>
</main>
<script>
"""

HTML_SCRIPT_TAIL = r"""const $=id=>document.getElementById(id),dict={
'双钙钛矿':'double perovskite','钙钛矿':'perovskite','无铅':'lead-free','太阳能电池':'solar cell',
'非辐射':'nonradiative','载流子':'carrier','离子迁移':'ion migration','复合':'recombination',
'第一性原理':'first principles','密度泛函':'density functional','能带':'band','带隙':'band gap',
'态密度':'density of states','缺陷':'defect','空位':'vacancy','间隙':'interstitial','晶界':'grain boundary',
'钝化':'passivation','光致发光':'photoluminescence','机器学习势':'machine learning interatomic potential',
'机器学习':'machine learning','深度学习':'deep learning','图神经网络':'graph neural network',
'分子动力学':'molecular dynamics','二维':'2d','电催化':'electrocatalysis','水分解':'water splitting',
'析氧':'oxygen evolution','二氧化碳还原':'co2 reduction','热电':'thermoelectric','铁电':'ferroelectric',
'固态电解质':'solid-state electrolyte','电解质':'electrolyte','电池':'battery'
};
const dictKeys=Object.keys(dict).sort((a,b)=>b.length-a.length);
const isHttp=location.protocol==='http:'||location.protocol==='https:';
function pdfHref(g,idx,rawUrl){
 if(isHttp&&String(rawUrl||'').startsWith('file://'))return '/pdf/'+encodeURIComponent(g.n)+'/'+(idx+1)+'.pdf';
 return rawUrl||'#';
}
if(!isHttp&&data.length&&String(((data[0].p||[])[0]||[])[0]||'').startsWith('file://')){$('filetip').style.display='block'}

// Theme persistence (light/dark)
(function initTheme(){
 let saved='';
 try{saved=localStorage.getItem('research_lib_theme')||''}catch(e){}
 if(!saved&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches)saved='dark';
 const apply=t=>{
  document.documentElement.dataset.theme=t;
  $('themeBtn').textContent=t==='dark'?'浅色':'深色';
  try{localStorage.setItem('research_lib_theme',t)}catch(e){}
 };
 if(saved==='dark')apply('dark');
 $('themeBtn').onclick=()=>apply(document.documentElement.dataset.theme==='dark'?'light':'dark');
})();
$('helpBtn').onclick=()=>$('helpPanel').classList.toggle('open');

const norm=s=>String(s||'').normalize('NFKC').toLowerCase().replace(/[\s._–−‐‑-]/g,''),esc=s=>String(s||'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const byId=new Map();
let withAbsCount=0;
for(let g of data){
 byId.set(String(g.n),g);
 g.idx=[[g.a,g.u,g.j,g.d,g.y,g.s,...(g.k||[])].join('|'),g.a,g.u,g.d,(g.k||[]).join('|'),g.s].map(norm);
 g.yr=parseInt(g.y,10)||0;
 g.num=parseInt(g.n,10)||0;
 if((g.s||'').trim())withAbsCount++;
}
$('statTotal').innerHTML='馆藏 <b>'+data.length+'</b> 篇';
$('statAbs').innerHTML='含摘要 <b>'+Math.round(withAbsCount/Math.max(data.length,1)*1000)/10+'%</b>';
for(let y of [...new Set(data.map(g=>g.y).filter(Boolean))].sort().reverse())$('year').add(new Option(y,y));

function expandQuery(q){
 let out=[];
 for(let raw of q.split(/\s+/).filter(Boolean)){
  if(Object.hasOwn(dict,raw)){out.push([raw,dict[raw]]);continue}
  if(/[\u4e00-\u9fff]/.test(raw)){
   let rem=raw,matched=[];
   for(let k of dictKeys){
    if(rem.includes(k)){matched.push([k,dict[k]]);rem=rem.split(k).join(' ')}
   }
   let rest=rem.trim();
   if(matched.length){
    out.push(...matched);
    if(rest)out.push([rest]);
    continue;
   }
  }
  out.push([raw]);
 }
 return out;
}

function highlightText(txt,reList){
 let s=esc(txt);
 if(!reList||!reList.length)return s;
 let flat=reList.flat().filter(w=>w&&w.length>=2);
 if(!flat.length)return s;
 let uniq=[...new Set(flat)].sort((a,b)=>b.length-a.length).slice(0,12);
 let re=new RegExp('('+uniq.map(v=>v.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')+')','giu');
 return s.replace(re,'<mark>$1</mark>');
}

function makeBibtex(g){
 let first=(g.u||'anon').split(',')[0].trim().split(/\s+/).pop().replace(/[^a-zA-Z0-9]/g,'')||'ref';
 let key=(first+(g.y||'nd')+'_'+g.n).toLowerCase();
 let lines=['@article{'+key+','];
 if(g.a)lines.push('  title = {'+g.a+'},');
 if(g.u)lines.push('  author = {'+g.u.replaceAll(', ',' and ')+'},');
 if(g.j)lines.push('  journal = {'+g.j+'},');
 if(g.y)lines.push('  year = {'+g.y+'},');
 if(g.d)lines.push('  doi = {'+g.d+'},');
 lines.push('}');
 return lines.join('\n');
}
function makeCitation(g){
 let au=g.u?g.u.split(', ').slice(0,3).join(', ')+(g.u.split(', ').length>3?' et al.':''):'';
 return [au,g.y?'('+g.y+')':'',g.a?g.a+'.':'',g.j?g.j+'.':'',g.d?'https://doi.org/'+g.d:''].filter(Boolean).join(' ');
}
function copyText(txt,btn){
 const done=()=>{let old=btn.textContent;btn.textContent='已复制 ✓';setTimeout(()=>btn.textContent=old,1400)};
 if(navigator.clipboard&&navigator.clipboard.writeText){
  navigator.clipboard.writeText(txt).then(done).catch(()=>fallbackCopy(txt,done));
 }else fallbackCopy(txt,done);
}
function fallbackCopy(txt,done){
 let t=document.createElement('textarea');t.value=txt;t.style.position='fixed';t.style.opacity='0';
 document.body.append(t);t.select();try{document.execCommand('copy');done()}finally{t.remove()}
}

$('list').onclick=e=>{
 let btn=e.target.closest('button');
 if(!btn)return;
 let k=btn.dataset.key;
 if(k){$('scope').selectedIndex=4;$('q').value=k;draw();scrollTo(0,0);return}
 let cid=btn.dataset.bib;
 if(cid){let g=byId.get(cid);if(g)copyText(makeBibtex(g),btn);return}
 let rid=btn.dataset.cite;
 if(rid){let g=byId.get(rid);if(g)copyText(makeCitation(g),btn);return}
};

let allAbsOpen=false;
$('toggleAbs').onclick=()=>{
 allAbsOpen=!allAbsOpen;
 document.querySelectorAll('#list details.abs').forEach(d=>d.open=allAbsOpen);
 $('toggleAbs').textContent=allAbsOpen?'收起本页摘要':'展开本页摘要';
};

let busy=false,ftReady=false,last='',cache=new Map(),patterns=[],termPairs=[];
function loadScript(src,onDone,onErr){
 let f=document.createElement('script');f.src=src;f.onload=onDone;f.onerror=onErr;document.head.append(f);
}
function prepare(){
 let q=$('q').value.trim().normalize('NFKC'),mode=$('scope').selectedIndex;
 if(!q||![0,6,7].includes(mode))return true;
 if(!ftReady){
  $('num').textContent='正在加载本机全文索引…';$('list').replaceChildren();$('bar').replaceChildren();
  if(!busy){
   busy=true;
   loadScript('./fulltext4.js',()=>{
    $('num').textContent='正在合并增量全文索引…';
    loadScript('./fulltext_delta.js',()=>{busy=false;ftReady=true;draw()},()=>{busy=false;ftReady=true;draw()});
   },()=>{
    busy=false;$('num').textContent='全文索引加载失败。请完整解压并将 fulltext4.js 放在网页旁，仍可按标题/作者查找。';
   });
  }
  return false;
 }
 if(q+':'+mode!==last){
  last=q+':'+mode;cache.clear();
  termPairs=expandQuery(q);
  patterns=termPairs.map(pair=>new RegExp((mode===7?'(?<![a-zA-Z0-9_])(?:':'')+pair.map(v=>v.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')+(mode===7?')(?![a-zA-Z0-9_])':''),'iu'));
 }
 return true;
}
function getFulltext(g){return (window.pdfText&&window.pdfText[g.n])||[]}
function matches(g,terms){
 let m=$('scope').selectedIndex;
 if(!$('q').value.trim())return true;
 if(m!==0&&m!==6&&m!==7)return terms.every(pair=>pair.some(t=>g.idx[m].includes(t)));
 if(!cache.has(g.n)){
  let docs=getFulltext(g);
  let found=patterns.map(re=>{let rows=[];docs.forEach((pages,i)=>(pages||[]).forEach((s,j)=>{if(re.test(s))rows.push([i,j])}));return rows});
  cache.set(g.n,found);
 }
 return cache.get(g.n).every((a,i)=>a.length||(m===0&&terms[i].some(t=>g.idx[0].includes(t))));
}
function hitPagesCount(g){return (cache.get(g.n)||[]).reduce((acc,a)=>acc+a.length,0)}
function scoreItem(g,terms){
 if(!terms.length)return 0;
 let sc=0;
 for(let pair of terms){
  if(pair.some(t=>g.idx[1].includes(t)))sc+=20;
  if(pair.some(t=>g.idx[4].includes(t)))sc+=10;
  if(pair.some(t=>g.idx[5].includes(t)))sc+=5;
  if(pair.some(t=>g.idx[2].includes(t)))sc+=4;
 }
 sc+=Math.min(hitPagesCount(g),40);
 return sc;
}
function excerpts(g){
 if(!$('q').value.trim()||![0,6,7].includes($('scope').selectedIndex))return '';
 let docs=getFulltext(g);
 return (cache.get(g.n)||[]).map((a,i)=>{
  if(!a.length)return '';
  let [fi,pi]=a[0],s=(docs[fi]&&docs[fi][pi])||'';
  let m=patterns[i].exec(s);if(!m)return '';
  let x=m.index,y=x+m[0].length;
  let links=a.slice(0,12).map(([f,p])=>{
   let target=(g.p&&g.p[f])||g.p[0]||['#','PDF'];
   return `<a href="${esc(pdfHref(g,f,target[0]))}#page=${p+1}" target="_blank" rel="noopener">${g.p.length>1?esc(target[1])+(f+1)+' · ':''}第 ${p+1} 页</a>`;
  }).join('');
  return `<div class="excerpt"><div class="excerpt-head"><span>全文命中 ${a.length} 页</span>${links}${a.length>12?'<span>…</span>':''}</div><p>${x>90?'…':''}${esc(s.slice(Math.max(x-90,0),x))}<mark>${esc(m[0])}</mark>${esc(s.slice(y,y+150))}${s.length>y+150?'…':''}</p></div>`;
 }).join('');
}

const PDF_ICON='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>';
let pg=0;
const quickTags=['COHP','ICOHP','Bader','HSE06','NEB','钙钛矿','缺陷','机器学习','离子迁移','钝化'];
for(let k of quickTags){
 let b=document.createElement('button');b.type='button';b.className='tag-chip';b.textContent=k;b.dataset.tag=k;
 b.onclick=()=>{$('q').value=k;$('scope').selectedIndex=0;draw();scrollTo(0,0)};
 $('tags').append(b);
}
function syncTagState(){
 let cur=$('q').value.trim();
 $('tags').querySelectorAll('.tag-chip').forEach(b=>b.classList.toggle('active',b.dataset.tag===cur));
}

function renderActions(g){
 let links='';
 if(g.broken_pdf&&(g.ext_url||g.d)){
  let url=g.ext_url||('https://doi.org/'+g.d);
  links=`<a class="btn-primary" href="${esc(url)}" target="_blank" rel="noopener">出版社页面 ↗</a>`;
 }else{
  links=(g.p||[]).map(([url,label],i)=>`<a class="btn-primary" target="_blank" rel="noopener" href="${esc(pdfHref(g,i,url))}">${PDF_ICON}${label==='PDF'?'打开 PDF':esc(label)}${g.p.length>1?' '+(i+1):''} ↗</a>`).join('');
 }
 return `<nav class="actions">${links}<button type="button" class="btn-sec" data-bib="${esc(g.n)}">复制 BibTeX</button><button type="button" class="btn-sec" data-cite="${esc(g.n)}">复制引用</button></nav>`;
}

function renderPagination(p,totalPages){
 $('bar').replaceChildren();
 if(totalPages<=1)return;
 const go=n=>{draw(n);scrollTo({top:0,behavior:'smooth'})};
 const mk=(label,fn,off=false,act=false)=>{
  let b=document.createElement('button');b.type='button';b.textContent=label;b.disabled=off;if(act)b.className='active';b.onclick=fn;$('bar').append(b);
 };
 mk('上一页',()=>go(p-1),p<=0);
 let pages=new Set([0,totalPages-1,p-2,p-1,p,p+1,p+2].filter(i=>i>=0&&i<totalPages));
 let sorted=[...pages].sort((a,b)=>a-b),prev=-1;
 for(let i of sorted){
  if(prev!==-1&&i-prev>1){let sp=document.createElement('span');sp.className='pg-ellipsis';sp.textContent='…';$('bar').append(sp)}
  mk(String(i+1),()=>go(i),false,i===p);
  prev=i;
 }
 mk('下一页',()=>go(p+1),p>=totalPages-1);
}

function draw(p=0){
 syncTagState();
 if(!prepare())return;pg=p;
 let q=$('q').value.trim().normalize('NFKC');
 let rawPairs=q?expandQuery(q):[];
 let terms=rawPairs.map(pair=>pair.map(norm).filter(Boolean));
 let y=$('year').value,st=$('status').value,ord=$('sort').value;
 let hits=data.filter(g=>(!st||st==g.type)&&(!y||g.y===y)&&matches(g,terms));
 if(ord==='rel'&&terms.length){
  let sc=new Map(hits.map(g=>[g.n,scoreItem(g,terms)]));
  hits.sort((a,b)=>(sc.get(b.n)-sc.get(a.n))||(b.yr-a.yr)||(a.num-b.num));
 }else if(ord==='year_desc'){
  hits.sort((a,b)=>(b.yr-a.yr)||(a.num-b.num));
 }else if(ord==='year_asc'){
  hits.sort((a,b)=>((a.yr||9999)-(b.yr||9999))||(a.num-b.num));
 }else if(ord==='hits'&&terms.length){
  hits.sort((a,b)=>(hitPagesCount(b)-hitPagesCount(a))||(b.yr-a.yr)||(a.num-b.num));
 }else{
  hits.sort((a,b)=>a.num-b.num);
 }
 $('num').innerHTML='找到 <strong>'+hits.length+'</strong> 条文献 / 共 '+data.length+' 篇'+(q?'（当前第 '+(p+1)+' / '+Math.max(Math.ceil(hits.length/25),1)+' 页）':'');
 $('list').innerHTML=hits.slice(p*25,p*25+25).map(g=>{
  let authors=g.u?g.u.split(', ').slice(0,5).join(', ')+(g.u.split(', ').length>5?' 等':''):'';
  let doiHtml=g.d?`<a class="doi" href="https://doi.org/${esc(g.d)}" target="_blank" rel="noopener">DOI: ${esc(g.d)} ↗</a>`:'';
  let badge=g.added?'<span class="badge-new">新增</span>':'';
  let noteHtml=g.note?`<div class="meta-note">${esc(g.note)}</div>`:'';
  let titleHtml=q?highlightText(g.a,rawPairs):esc(g.a);
  let absHtml=g.s?(q?highlightText(g.s,rawPairs):esc(g.s)):'未提取到可靠摘要，请打开原文查看。';
  let srcCls='src-'+(g.type===1?'1':(g.type===2?'2':'3'));
  return `<article class="card"><div class="card-meta"><span class="num-pill">#${esc(g.n)}</span>${g.y?`<span class="yr-pill">${esc(g.y)}</span>`:''}${g.j?`<span class="journal-name">${esc(g.j)}</span>`:''}${badge}${doiHtml}</div><h3>${titleHtml}</h3>${authors?`<p class="authors">${esc(authors)}</p>`:''}${noteHtml}${excerpts(g)}<div class="keys">${(g.k||[]).map(k=>`<button type="button" data-key="${esc(k)}">${esc(k)}</button>`).join('')}</div><details class="abs"${allAbsOpen?' open':''}><summary><span><span class="src-dot ${srcCls}"></span>摘要 · ${esc(g.src||'')}</span><span>展开 / 收起</span></summary><div class="abs-body">${g.u?`<p class="abs-authors">全部作者：${esc(g.u)}</p>`:''}<p class="abs-text">${absHtml}</p></div></details>${renderActions(g)}</article>`;
 }).join('')||'<div class="empty-state">未找到匹配文献，请减少关键词、切换检索范围或点击「重置」。</div>';
 renderPagination(p,Math.ceil(hits.length/25));
}

let debounce;
for(let id of ['q','scope','sort','year','status'])$(id).oninput=()=>{clearTimeout(debounce);debounce=setTimeout(()=>draw(),id==='q'?280:0)};
$('clear').onclick=()=>{$('q').value='';$('year').value='';$('status').value='';$('scope').selectedIndex=0;$('sort').value='rel';draw()};
document.addEventListener('keydown',e=>{
 if(e.key==='/'&&document.activeElement!==$('q')&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)){e.preventDefault();$('q').focus();$('q').select()}
 else if(e.key==='Escape'&&document.activeElement===$('q')){$('q').value='';$('q').blur();draw()}
});
draw();
</script></html>
"""


def normalize_row_for_ui(row: dict, *, added: bool = False) -> dict:
    """Ensure rows carry clean UI metadata without hardcoded numeric IDs in JS."""
    out = dict(row)
    note = out.get('note') or ''
    if '原文件被截断' in note and out.get('d'):
        out['broken_pdf'] = True
        out.setdefault('ext_url', f"https://doi.org/{out['d']}")
    if added:
        out['added'] = True
    return out


def render_html(rows: list[dict]) -> str:
    """Render complete standalone offline search HTML."""
    data_json = json.dumps(rows, ensure_ascii=False).replace('<', '\\u003c')
    return HTML_HEAD + 'const data=' + data_json + ';\n' + HTML_SCRIPT_TAIL


def render_fulltext_delta_js(entries: list[tuple[str, list[str]]]) -> str:
    """Render incremental JS that merges new papers' page texts into window.pdfText."""
    lines = ['Object.assign(window.pdfText=window.pdfText||{},{']
    for n, pages in entries:
        lines.append(f'{n}:{json.dumps([pages], ensure_ascii=False)},')
    lines.append('});')
    return '\n'.join(lines) + '\n'
