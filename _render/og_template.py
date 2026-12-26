"""1200x630 share card: one HTML layout, drawn in CSS/SVG. Used by og_images.py.

window.draw(data) fills the card, shrinks text until it fits and returns a list
of layout problems (empty list = no overflow, no overlap).
"""

# Lucide-style stroke icons, 24x24.
ICONS = {
    "briefcase": '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V4H8v3M2 13h20"/>',
    "file-text": '<path d="M14 2H6v20h12V6zM14 2v4h4M9 13h6M9 17h6"/>',
    "trophy": '<path d="M7 3h10v6a5 5 0 0 1-10 0zM7 5H3c0 4 2 5 4 5M17 5h4c0 4-2 5-4 5M12 14v4M8 21h8M9 21l1-3h4l1 3"/>',
    "id-card": '<rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="8" cy="11" r="2"/><path d="M5 16c1-3 5-3 6 0M14 10h5M14 14h4"/>',
    "file-check": '<path d="M14 2H6v20h12V6zM14 2v4h4M9 14l2 2 4-4"/>',
    "graduation-cap": '<path d="M2 9l10-5 10 5-10 5zM6 11v5c3 3 9 3 12 0v-5M22 9v6"/>',
    "book-open": '<path d="M12 6C9 3 5 4 3 5v14c2-1 6-2 9 1 3-3 7-2 9-1V5c-2-1-6-2-9 1zM12 6v14"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4"/>',
    "landmark": '<path d="M3 9l9-6 9 6zM5 10v8M10 10v8M14 10v8M19 10v8M3 21h18"/>',
    "map": '<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14"/>',
    "grid": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
}

HTML = r"""<!doctype html><meta charset="utf-8"><style>
@font-face{font-family:N;src:url(data:font/ttf;base64,__FONT__);font-weight:100 900}
*{margin:0;padding:0;box-sizing:border-box}
body{width:1200px;height:630px;overflow:hidden;font-family:N,sans-serif;font-weight:700;color:#fff;
 background:linear-gradient(135deg,var(--main),color-mix(in srgb,var(--main) 55%,#000))}
.a{position:absolute}
svg{fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#head{left:0;top:0;width:1200px;height:128px;background:#fff;border-bottom:8px solid #FFD400}
#logo{left:20px;top:8px;width:108px;height:108px;border-radius:18px}
#brand{left:142px;top:4px;font-size:62px;line-height:78px;color:#0B2A8F;white-space:nowrap}
#brand b{color:#E0101B}
#site{left:144px;top:78px;font-size:31px;line-height:40px;color:#0A1F4D;white-space:nowrap}
#halo{left:752px;top:150px;width:470px;height:470px;border-radius:50%;background:#FFD400}
#who{right:4px;bottom:64px;height:520px;width:420px;object-fit:contain;object-position:bottom}
#tag{left:24px;top:146px;height:64px;padding:0 24px;border-radius:12px;background:#E0101B;display:flex;
 align-items:center;gap:14px;font-size:36px;white-space:nowrap;text-transform:uppercase;border:3px solid #fff}
#tag svg{width:40px;height:40px}
#title{left:24px;top:214px;width:750px;height:216px;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
#t{line-height:1.22;overflow-wrap:anywhere;text-shadow:0 3px 8px rgba(0,0,0,.45)}
#t b{color:#FFE600}
#facts{left:24px;top:434px;width:750px;height:116px;display:flex;gap:14px}
.f{flex:1 1 0;min-width:0;background:#fff;color:#0A1F4D;border-radius:18px;padding:6px 18px;display:flex;
 flex-direction:column;justify-content:center}
.f small{font-size:25px;line-height:32px;color:#4A5578;white-space:nowrap;overflow:hidden}
.f p{line-height:62px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#facts.many{display:grid;grid-template-columns:1fr 1fr;gap:10px 14px}
#facts.many .f{padding:2px 18px;border-radius:14px}
#facts.many .f small{font-size:23px;line-height:28px}
#facts.many .f p{line-height:50px}
#facts.odd .f:first-child{grid-column:1/3}
.f.hot{background:#FFE600}
.f.hot p{color:#C1121A}
#items{left:24px;top:390px;width:750px;display:flex;flex-direction:column;gap:6px}
#items div{height:50px;background:#fff;color:#0A1F4D;border-radius:10px;border-left:12px solid #FFD400;
 padding:0 14px;font-size:30px;line-height:48px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#foot{left:0;bottom:0;width:1200px;height:66px;background:#060F33;display:flex;align-items:center;
 justify-content:center;gap:22px;font-size:34px}
#foot b{color:#FFE600}
</style>
<div class="a" id="halo"></div>
<div class="a" id="head"></div>
<img class="a" id="logo"><div class="a" id="brand">Top <b>Sarkari</b> Jobs</div><div class="a" id="site">www.topsarkarijobs.com</div>
<div class="a" id="tag"></div>
<div class="a" id="title"><div id="t"></div></div>
<div class="a" id="facts"></div>
<div class="a" id="items"></div>
<img class="a" id="who">
<div class="a" id="foot"><b>TopSarkariJobs.com</b>|<span>सरकारी नौकरी की भरोसेमंद वेबसाइट</span></div>
<script>
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const svg=n=>'<svg viewBox="0 0 24 24">'+ICONS[n]+'</svg>';
function fit(el,max,min,over){let s=max;el.style.fontSize=s+'px';while(s>min&&over()){s-=2;el.style.fontSize=s+'px';}}
window.draw=async d=>{
  await document.fonts.load('700 40px N','Aअ');   // measure with the real font: the first card of a run was cut
  document.documentElement.style.setProperty('--main',d.main);
  $('#logo').src=d.logo;$('#who').src=d.who;
  $('#tag').innerHTML=svg(d.icon)+'<span>'+esc(d.label)+'</span>';
  const listing=d.items.length>0;
  const t=$('#t'),box=$('#title');
  // Detail pages (hot): every fact given, the first one yellow. 3 or 4 facts = two rows, the title gets less room.
  const n=d.hot?d.chips.length:0,many=n>2;
  $('#facts').className='a'+(many?' many':'')+(n===3?' odd':'');
  box.style.height=listing?'92px':(many?'150px':(n?'216px':'330px'));
  $('#facts').style.top=listing?'312px':(many?'368px':'434px');
  $('#facts').style.height=listing?'72px':(many?'184px':'116px');
  const words=d.title.split(/\s+/);
  const paint=w=>{const c=Math.ceil(w.length*.55);t.innerHTML=esc(w.slice(0,c).join(' '))+' <b>'+esc(w.slice(c).join(' '))+'</b>';};
  paint(words);
  const tall=()=>t.offsetHeight>box.clientHeight;
  fit(t,listing?62:(many?64:80),listing?38:(many?34:40),tall);
  let w=words.slice();while(tall()&&w.length>3){w.pop();paint(w.concat('…'));}
  // Other pages: at most two facts, big enough to read in a chat thumbnail.
  const facts=n?d.chips.map((c,i)=>[c[1],c[2],i?'':'hot']):[];
  if(!n&&d.banner)facts.push(['',d.banner,'hot']);
  if(!listing&&!n)for(const c of d.chips){if(facts.length<2)facts.push([c[1],c[2],'']);}
  $('#facts').innerHTML=facts.map(f=>'<div class="f '+f[2]+'">'+(f[0]?'<small>'+esc(f[0])+'</small>':'')+'<p>'+esc(f[1])+'</p></div>').join('');
  document.querySelectorAll('.f p').forEach(p=>fit(p,listing?44:(many?46:(n===1?64:50)),many?22:30,()=>{const r=document.createRange();r.selectNodeContents(p);return r.getBoundingClientRect().width>p.clientWidth-1;}));
  $('#items').innerHTML=d.items.map(i=>'<div>'+esc(i)+'</div>').join('');
  $('#items').style.top=facts.length?'392px':'326px';
  $('#items').style.display=listing?'flex':'none';
  await Promise.all([document.fonts.ready,$('#who').decode(),$('#logo').decode()]);
  const bad=[];
  if(tall())bad.push('title');
  const who=$('#who');const r=who.getBoundingClientRect();
  const k=Math.min(r.width/who.naturalWidth,r.height/who.naturalHeight);
  const left=r.right-r.width/2-who.naturalWidth*k/2, top=r.bottom-who.naturalHeight*k;
  for(const s of ['#tag','#title','.f','#items div','#brand','#site']){
    for(const e of document.querySelectorAll(s)){const a=e.getBoundingClientRect();
      if(a.width&&a.right>left&&a.bottom>top&&a.top<r.bottom)bad.push('overlap '+s);}}
  return bad;
};
</script>"""
