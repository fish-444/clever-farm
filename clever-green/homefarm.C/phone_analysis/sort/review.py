"""Build the local review page data/sorted/review.html (no server).

Python only READS human/labels.json (to show earlier answers). The page writes it: connect the
folder data/sorted/human once (Chrome / Edge), or download labels.json and put it there yourself.
Usage: python -m phone_analysis.sort.review --config config/config.json
"""

import json
from pathlib import Path

from phone_analysis.common import EXIT_OK, load, make_parser, run_cli
from phone_analysis.sort.common import (CLASSES, EXCLUDED_VIDEO, HUMAN_CHOICES, SOURCES_PATH,
                                        inventory_path, load_sources, proposals_path, read_csv,
                                        read_human_labels, read_human_views, sorted_dir)
from phone_analysis.sort.rules import rule_label, rule_proposal

PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>사진 분류 검토</title>
<style>
:root{--bg:#fff;--fg:#1c1c1c;--mut:#666;--line:#ddd;--card:#f6f6f4;--ok:#1b7f3b;--warn:#b3261e}
@media (prefers-color-scheme:dark){:root{--bg:#161616;--fg:#eee;--mut:#9a9a9a;--line:#333;--card:#222}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:8px 12px}
.row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:3px 0}
button{font:inherit;padding:4px 9px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button:hover{border-color:var(--fg)} .prog span{margin-right:12px}
section,details{padding:6px 12px} h2{font-size:15px;margin:10px 0 4px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px}
.card{background:var(--card);border:2px solid transparent;border-radius:6px;padding:3px;cursor:pointer;position:relative}
.card.sel{border-color:#2f6fed} .card.mismatch{outline:2px dashed var(--warn)}
.card img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:4px;display:block}
.tag{font-size:11px;margin-top:2px;line-height:1.3;word-break:break-all}
.human{color:var(--ok);font-weight:600} .rule{color:var(--mut)} .none{color:var(--warn)}
.mut{color:var(--mut);font-size:12px}
</style></head><body>
<header>
 <div class="row prog" id="prog"></div>
 <div class="row" id="btns"></div>
 <div class="row"><button id="connect">human 폴더 연결(자동 저장)</button>
  <button id="download">labels.json 내려받기</button>
  <label><button id="loadbtn">labels.json 불러오기</button><input id="loadfile" type="file" accept=".json" hidden></label>
  <span class="mut" id="status"></span></div>
 <div class="mut">클릭=선택/해제, Shift+클릭=범위, 키 1-6=라벨, 0=제안대로 적용, T/S=촬영 방향 위/옆(X=지움), Esc=선택 해제. 초록=내 답, 회색=규칙, 빨강=아직 없음. 점선 테두리=규칙과 제안이 다름.</div>
</header>
<main id="main"></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const CL=D.classes, CH=D.choices, items=D.items;
const KEY='sortlabels_'+D.stamp;
let human=Object.assign({},D.human), views=Object.assign({},D.views);
try{const s=JSON.parse(localStorage.getItem(KEY)||'{}');Object.assign(human,s.labels||{});Object.assign(views,s.views||{})}catch(e){}
let sel=new Set(), last=null, dirHandle=null, saveTimer=null;
const byId=Object.fromEntries(items.map(i=>[i.id,i]));
const eff=i=>human[i.id]||(i.rule?i.rule.cls:null);
function save(){try{localStorage.setItem(KEY,JSON.stringify({labels:human,views:views}))}catch(e){}
 clearTimeout(saveTimer);saveTimer=setTimeout(writeFile,400)}
function payload(){return JSON.stringify({schema:2,saved_at:new Date().toISOString(),labels:human,views:views},null,1)}
async function writeFile(){if(!dirHandle)return;
 try{const fh=await dirHandle.getFileHandle('labels.json',{create:true});const w=await fh.createWritable();
  await w.write(payload());await w.close();status('저장됨 '+new Date().toLocaleTimeString())}catch(e){status('저장 실패: '+e.message)}}
function status(t){document.getElementById('status').textContent=t}
function render(){
 const prog=document.getElementById('prog');const cnt={};let none=0;
 items.forEach(i=>{if(i.kind!=='image')return;const e=eff(i);if(e)cnt[e]=(cnt[e]||0)+1;else none++});
 prog.innerHTML=CH.map(c=>`<span>${c}: <b>${cnt[c]||0}</b></span>`).join('')+`<span class="none">라벨 없음: <b>${none}</b></span><span>선택: ${sel.size}</span>`;
 const main=document.getElementById('main');main.innerHTML='';
 CL.forEach(c=>{
  const rp=items.filter(i=>i.kind==='image'&&!i.rule&&i.rule_prop===c)
   .sort((a,b)=>(a.proposal?a.proposal.margin:0)-(b.proposal?b.proposal.margin:0));
  if(rp.length)main.appendChild(section(`소스 규칙 제안: ${c} (${rp.length}) — 확정 전, 모델 margin 낮은 순`,rp,true));
  const list=items.filter(i=>i.kind==='image'&&!i.rule&&!i.rule_prop&&i.proposal&&i.proposal.top===c)
   .sort((a,b)=>a.proposal.margin-b.proposal.margin);
  main.appendChild(section(`모델 제안: ${c} (${list.length}) — margin 낮은 순`,list,true));});
 const noProp=items.filter(i=>i.kind==='image'&&!i.rule&&!i.rule_prop&&!i.proposal);
 if(noProp.length)main.appendChild(section(`제안 없음 (${noProp.length})`,noProp,true));
 const rl=items.filter(i=>i.kind==='image'&&i.rule);
 const det=document.createElement('details');det.innerHTML=`<summary>규칙 라벨 (${rl.length}) — 펼쳐서 틀린 규칙 고치기</summary>`;
 CL.forEach(c=>{const l=rl.filter(i=>i.rule.cls===c);if(l.length)det.appendChild(section(`규칙 → ${c} (${l.length}, 제안과 다른 것 먼저)`,
   l.sort((a,b)=>(a.proposal&&a.proposal.top===c)-(b.proposal&&b.proposal.top===c)),false))});
 main.appendChild(det);
 const vid=items.filter(i=>i.kind==='video');
 if(vid.length){const d=document.createElement('details');d.innerHTML=`<summary>${D.excluded} (${vid.length}) — 영상, 분류 안 함</summary><div class="mut">`+vid.map(v=>v.name).join(', ')+'</div>';main.appendChild(d)}
}
function section(title,list,withAll){
 const s=document.createElement('section');const h=document.createElement('h2');h.textContent=title;s.appendChild(h);
 if(withAll&&list.length){const b=document.createElement('button');b.textContent='이 묶음 전체 선택';
  b.onclick=()=>{list.forEach(i=>sel.add(i.id));render()};s.appendChild(b)}
 const g=document.createElement('div');g.className='grid';
 list.forEach((i,idx)=>{const c=document.createElement('div');
  const e=eff(i);const p=i.proposal;
  c.className='card'+(sel.has(i.id)?' sel':'')+(i.rule&&p&&p.top!==i.rule.cls?' mismatch':'');
  let tag;if(human[i.id])tag=`<span class="human">${human[i.id]}</span>`;
  else if(i.rule)tag=`<span class="rule">${i.rule.cls} (${i.rule.how})</span>`;
  else if(i.rule_prop)tag=`<span class="none">미확정 (소스 제안 ${i.rule_prop})</span>`;
  else tag=`<span class="none">없음</span>`;
  if(views[i.id])tag+=` <b>[${views[i.id]}]</b>`;
  c.innerHTML=`<img loading="lazy" src="${i.preview}" title="${i.path}"><div class="tag">${tag}<br>`+
   (p?`<span class="mut">제안 ${p.top} ${p.score.toFixed(2)} / ${p.second} · m ${p.margin.toFixed(2)}</span>`:'')+
   `<br><span class="mut">${i.name}${i.flags?' ⚑'+i.flags:''}</span></div>`;
  c.onclick=ev=>{if(ev.shiftKey&&last&&byId[last]){const ids=list.map(x=>x.id);const a=ids.indexOf(last),b=idx;
    if(a>=0){const [lo,hi]=[Math.min(a,b),Math.max(a,b)];for(let k=lo;k<=hi;k++)sel.add(ids[k]);}
    else sel.add(i.id)}else if(sel.has(i.id))sel.delete(i.id);else sel.add(i.id);
   last=i.id;render()};
  g.appendChild(c)});
 s.appendChild(g);return s}
function apply(label){if(!sel.size)return;sel.forEach(id=>{human[id]=label});sel.clear();save();render()}
function applyProposals(){if(!sel.size)return;sel.forEach(id=>{const i=byId[id];const c=i.rule_prop||(i.proposal&&i.proposal.top);if(c)human[id]=c});sel.clear();save();render()}
function setView(v){if(!sel.size)return;sel.forEach(id=>{if(v)views[id]=v;else delete views[id]});sel.clear();save();render()}
const btns=document.getElementById('btns');
CH.forEach((c,k)=>{const b=document.createElement('button');b.textContent=`${k+1} ${c}`;b.onclick=()=>apply(c);btns.appendChild(b)});
const pb=document.createElement('button');pb.textContent='0 제안대로 (소스 제안 우선)';pb.onclick=applyProposals;btns.appendChild(pb);
[['T 위(top)','top'],['S 옆(side)','side'],['X 방향 지우기','']].forEach(([t,v])=>{const b=document.createElement('button');b.textContent=t;b.onclick=()=>setView(v);btns.appendChild(b)});
const cb=document.createElement('button');cb.textContent='선택 해제';cb.onclick=()=>{sel.clear();render()};btns.appendChild(cb);
document.addEventListener('keydown',e=>{if(e.ctrlKey||e.metaKey||e.altKey)return;
 if(e.key>='1'&&e.key<='6')apply(CH[+e.key-1]);else if(e.key==='0')applyProposals();else if(e.key==='t'||e.key==='T')setView('top');else if(e.key==='s'||e.key==='S')setView('side');else if(e.key==='x'||e.key==='X')setView('');else if(e.key==='Escape'){sel.clear();render()}});
document.getElementById('connect').onclick=async()=>{
 if(!window.showDirectoryPicker){status('이 브라우저는 폴더 연결 미지원: 내려받기를 쓰세요');return}
 try{dirHandle=await showDirectoryPicker({mode:'readwrite'});status('연결: '+dirHandle.name+' (data/sorted/human 을 고르세요)');writeFile()}catch(e){status('취소')}};
document.getElementById('download').onclick=()=>{const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([payload()],{type:'application/json'}));a.download='labels.json';a.click()};
document.getElementById('loadbtn').onclick=()=>document.getElementById('loadfile').click();
document.getElementById('loadfile').onchange=async e=>{try{const j=JSON.parse(await e.target.files[0].text());
 Object.assign(human,j.labels||{});Object.assign(views,j.views||{});save();render();status('불러옴')}catch(x){status('읽기 실패')}};
render();
</script></body></html>
"""


def build_items(cfg: dict) -> list[dict]:
    sources = {s["name"]: s for s in cfg["sources"]}
    proposals = {r["file_id"]: r for r in read_csv(proposals_path(cfg))} \
        if proposals_path(cfg).exists() else {}
    items = []
    for row in read_csv(inventory_path(cfg)):
        if row["dup_of"] or row["kind"] == "other" or row["error"]:
            continue
        rule = rule_label(row, sources[row["source"]], cfg)
        p = proposals.get(row["file_id"])
        items.append({
            "id": row["file_id"], "kind": row["kind"], "name": Path(row["path"]).name,
            "path": row["path"], "flags": row["flags"], "preview": f"previews/{row['file_id']}.jpg",
            "rule": {"cls": rule[0], "how": rule[1]} if rule and row["kind"] == "image" else None,
            "rule_prop": rule_proposal(row, sources[row["source"]], cfg),
            "proposal": {"top": p["top_class"], "score": float(p["top_score"]),
                         "second": p["second_class"], "margin": float(p["margin"])} if p else None})
    return items


def run(args) -> tuple[int, dict]:
    load(args.config)
    cfg = load_sources(args.sources)
    items = build_items(cfg)
    data = {"classes": CLASSES, "choices": HUMAN_CHOICES, "excluded": EXCLUDED_VIDEO,
            "stamp": Path(inventory_path(cfg)).stat().st_mtime_ns.__str__(),
            "human": read_human_labels(cfg), "views": read_human_views(cfg), "items": items}
    page = PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = sorted_dir(cfg) / "review.html"
    out.write_text(page, encoding="utf-8", newline="\n")
    return EXIT_OK, {"review_page": str(out), "photos": sum(i["kind"] == "image" for i in items),
                     "videos": sum(i["kind"] == "video" for i in items),
                     "human_labels_loaded": len(data["human"])}


def main(argv: list[str] | None = None) -> int:
    parser = make_parser("sort.review", "Build the local review page (no server).")
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    return run_cli("sort.review", parser, run, argv)


if __name__ == "__main__":
    raise SystemExit(main())
