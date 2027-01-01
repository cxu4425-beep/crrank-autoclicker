(function(){
if(window.__crac){if(!window.__cracAuto)window.__crac.show();window.__cracAuto=0;return;}
window.__cracAuto=0;
var K='crac_cfg',c={iv:60,mode:'auto',x:50,y:50,px:10,py:90};
try{var o=JSON.parse(localStorage.getItem(K)||'{}');for(var k in o)c[k]=o[k];}catch(e){}
function save(){try{localStorage.setItem(K,JSON.stringify(c));}catch(e){}}
var t=null,tick=null,n=0,next=0,last='';
var p=document.createElement('div');
p.style.cssText='position:fixed;z-index:2147483647;background:#1e2230;color:#fff;font:14px sans-serif;padding:10px;border-radius:12px;box-shadow:0 4px 18px rgba(0,0,0,.45);width:220px;max-height:85vh;overflow:auto;touch-action:none;line-height:1.7';
p.innerHTML='<div data-h style="font-weight:bold;cursor:move;user-select:none;display:flex;align-items:center;gap:4px;min-height:34px">'+
'<span style="flex:1;white-space:nowrap">&#9776; 自動收成 <span data-ms style="font-size:12px"></span> <span data-vl style="font-weight:normal;font-size:11px;opacity:.6">v2.9.3</span></span>'+
'<span data-hb data-mn title="收起（繼續執行）" style="cursor:pointer;font-size:18px;line-height:1;padding:10px 14px;border-radius:8px;background:#2d3346">&#8211;</span>'+
'<span data-hb data-x title="關閉（停止全部）" style="cursor:pointer;font-size:18px;line-height:1;padding:10px 14px;border-radius:8px;background:#3a2d36">&#10005;</span></div>'+
'<div data-body>'+
'<label>間隔(秒) <input data-iv type="number" min="1" style="width:80px;font-size:14px"></label><br>'+
'<label title="從資源列讀每小時產量，在金幣或建材快滿（90%）之前才收"><input type="checkbox" data-sm> 聰明間隔（快滿前才收）</label><br>'+
'<label><input type="radio" name="cracm" value="auto"> 自動找「收成」按鈕</label><br>'+
'<label><input type="radio" name="cracm" value="pos"> 點自訂位置</label> <button data-pk style="font-size:13px">選位置</button><br>'+
'<button data-go style="width:100%;margin-top:4px;padding:7px;font-size:15px;font-weight:bold;border:0;border-radius:8px;background:#ffc93c;color:#222">開始</button>'+
'<div data-s style="font-size:12px;opacity:.85;margin-top:4px">未開始</div>'+
'<div style="border-top:1px solid #3a4052;margin-top:6px;padding-top:4px"><div data-bt style="font-weight:bold;cursor:pointer;user-select:none">&#128722; 自動購買 <span data-ba>&#9662;</span></div>'+
'<div data-bb style="display:none"><div data-bl style="max-height:min(45vh,300px);overflow:auto;font-size:13px;margin:2px 0"></div>'+
'<button data-br style="font-size:13px">更新商品</button> <button data-b1 style="font-size:13px">立即買一次</button><br>'+
'<label><input type="radio" name="cracb" value="restock"> 每次補貨後買</label><br>'+
'<label><input type="radio" name="cracb" value="min"> 每 <input data-bm type="number" min="1" style="width:52px;font-size:14px"> 分鐘檢查</label><br>'+
'<div title="買之前會看價格和目前金幣，超過就不買；0＝不限制">至少留 <input data-kp type="number" min="0" style="width:78px;font-size:13px"> 金幣<br>每輪最多花 <input data-mb type="number" min="0" style="width:78px;font-size:13px"></div>'+
'<button data-bg style="width:100%;margin-top:4px;padding:6px;font-size:14px;font-weight:bold;border:0;border-radius:8px;background:#8fd3ff;color:#222">開始自動購買</button>'+
'<div data-bs style="font-size:12px;opacity:.85;margin-top:4px">勾選要買的商品後按開始</div></div></div>'+
'<div style="border-top:1px solid #3a4052;margin-top:6px;padding-top:4px"><div data-gt style="font-weight:bold;cursor:pointer;user-select:none">&#127937; 目標 <span data-ga>&#9662;</span></div>'+
'<div data-gb style="display:none;font-size:13px">'+
'<select data-gk style="font-size:13px"><option value="gold">金幣</option><option value="mat">建材</option></select> 存到 <input data-gv placeholder="1M" title="可以打 1000000、1M、50萬；+100k＝現在再多 100k" style="width:78px;font-size:13px"><br>'+
'期限 <input data-gd type="datetime-local" title="可以直接打日期，或按右邊的日曆選；留空＝不設期限" style="width:166px;font-size:13px;box-sizing:border-box;color-scheme:dark"><br>'+
'<span title="自動購買花的會自動算，這裡填其他的花費">其他花費 每小時 <input data-gx placeholder="0" style="width:56px;font-size:13px"></span><br>'+
'<button data-gs style="font-size:13px">設定目標</button> <button data-gc style="font-size:13px">清除</button>'+
'<div data-gp style="display:none;height:6px;border-radius:3px;background:#3a4052;margin-top:6px;overflow:hidden"><div style="height:100%;background:#ffc93c;width:0"></div></div>'+
'<div data-go2 style="font-size:12px;margin-top:4px;line-height:1.55"></div>'+
'<div data-ut style="cursor:pointer;user-select:none;margin-top:4px;font-weight:bold">&#128736; 升級清單 <span data-ua>&#9662;</span></div>'+
'<div data-ub style="display:none"><div style="font-size:12px;opacity:.75;line-height:1.5">填可以做幾個（0＝不做）。打開商店、點一下自己的建築，就會自動加入最新價格。</div><div data-ul style="max-height:min(40vh,260px);overflow:auto;font-size:12px"></div></div></div></div>'+
'<div style="border-top:1px solid #3a4052;margin-top:6px;padding-top:4px"><div data-lt style="font-weight:bold;cursor:pointer;user-select:none">&#128202; 收成紀錄 <span data-la>&#9662;</span></div>'+
'<div data-lb style="display:none;font-size:12px;line-height:1.55"></div></div>'+
'<div style="border-top:1px solid #3a4052;margin-top:6px;padding-top:4px"><div data-xt style="font-weight:bold;cursor:pointer;user-select:none">&#9881;&#65039; 領取與提醒 <span data-xa>&#9662;</span></div>'+
'<div data-xb style="display:none;font-size:13px">'+
'<label><input type="checkbox" data-cl> 自動領取任務／成就／補給</label><br>每 <input data-clm type="number" min="5" style="width:52px;font-size:14px"> 分鐘 <button data-cl1 style="font-size:13px">立即領取</button><br>'+
'<label><input type="checkbox" data-en> 能量快滿時提醒</label> 達 <input data-enp type="number" min="10" max="100" style="width:46px;font-size:14px">%<br>'+
'Discord Webhook（選填）<input data-wh placeholder="https://discord.com/api/webhooks/…" style="width:100%;font-size:12px;box-sizing:border-box">'+
'<button data-nt style="font-size:13px;margin-top:4px">測試通知</button>'+
'<div data-xs style="font-size:12px;opacity:.85;margin-top:4px"></div></div></div></div>';
document.body.appendChild(p);
[].forEach.call(p.querySelectorAll('button'),function(b){if(!b.style.background)b.style.cssText+=';background:#2d3346;color:#fff;border:0;border-radius:6px;padding:3px 8px;cursor:pointer';});
var mk=document.createElement('div');
mk.style.cssText='position:fixed;z-index:2147483646;width:22px;height:22px;margin:-11px 0 0 -11px;border:3px solid #ff3b5c;border-radius:50%;pointer-events:none;display:none';
document.body.appendChild(mk);
function q(s){return p.querySelector('['+s+']');}
function place(){var w=innerWidth,h=innerHeight;c.px=Math.min(Math.max(0,c.px),w-60);c.py=Math.min(Math.max(0,c.py),h-40);p.style.left=c.px+'px';p.style.top=c.py+'px';}
function showMk(){mk.style.left=(c.x*innerWidth/100)+'px';mk.style.top=(c.y*innerHeight/100)+'px';mk.style.display=c.mode=='pos'?'block':'none';}
place();showMk();addEventListener('resize',function(){place();showMk();});
var iv=q('data-iv');iv.value=c.iv;
iv.onchange=function(){c.iv=Math.max(1,parseFloat(iv.value)||60);iv.value=c.iv;save();if(t){stop();start();}};
var rs=p.querySelectorAll('input[name=cracm]');
for(var i=0;i<rs.length;i++){(function(r){r.checked=r.value==c.mode;r.onchange=function(){c.mode=r.value;save();showMk();};})(rs[i]);}
function findBtn(){var b=document.querySelector('button[title="領取領地產出"]');if(b)return b;var a=document.querySelectorAll('button');for(var j=0;j<a.length;j++){if(/^收成\s*\+/.test((a[j].textContent||'').trim()))return a[j];}return null;}
function fire(el,x,y){var o={bubbles:true,cancelable:true,view:window,clientX:x,clientY:y,button:0,pointerId:1,isPrimary:true,pointerType:'touch'};
try{el.dispatchEvent(new PointerEvent('pointerdown',o));}catch(e){}el.dispatchEvent(new MouseEvent('mousedown',o));
try{el.dispatchEvent(new PointerEvent('pointerup',o));}catch(e){}el.dispatchEvent(new MouseEvent('mouseup',o));
if(el.click)el.click();else el.dispatchEvent(new MouseEvent('click',o));}
function doClick(){
if(c.mode=='auto'){var b=findBtn();if(b){var tx=b.textContent.trim();b.click();n++;last='已收成 '+tx;return true;}else{last='目前沒有可收成';}}
else{var x=c.x*innerWidth/100,y=c.y*innerHeight/100;p.style.visibility='hidden';var el=document.elementFromPoint(x,y);p.style.visibility='';if(el){fire(el,x,y);n++;last='已點位置';return true;}else last='位置沒有元素';}
return false;}
function num(s){s=String(s).replace(/,/g,'').trim();var k=1;if(/[kK]$/.test(s)){k=1e3;s=s.slice(0,-1);}else if(/[mM]$/.test(s)){k=1e6;s=s.slice(0,-1);}else if(/[bB]$/.test(s)){k=1e9;s=s.slice(0,-1);}else if(/萬$/.test(s)){k=1e4;s=s.slice(0,-1);}return (parseFloat(s)||0)*k;}
function resInfo(kw){var el=document.querySelector('[title^="'+kw+'・每小時產出"]');if(!el)return null;var a=/每小時產出\s*([\d,.]+[kKmM萬]?)/.exec(el.title),b=/累積到\s*([\d,.]+[kKmM萬]?)/.exec(el.title);return a&&b?{rate:num(a[1]),cap:num(b[1])}:null;}
function pendingNow(){var b=findBtn();if(!b)return [0,0];var m=/\+\s*([\d,.]+[kKmM萬]?)\s*\/\s*([\d,.]+[kKmM萬]?)/.exec(b.textContent);return m?[num(m[1]),num(m[2])]:[0,0];}
var smartWho='';
function smartDelay(empty){var pd=empty?[0,0]:pendingNow(),best=null;[['金幣',0],['建材',1]].forEach(function(a){var r=resInfo(a[0]);if(!r||r.rate<=0||r.cap<=0)return;var h=(r.cap*0.9-pd[a[1]])/r.rate;if(best===null||h<best){best=h;smartWho=a[0];}});
if(best===null)return null;return Math.min(3*3600e3,Math.max(60e3,best*3600e3));}
function nextDelay(harvested){if(c.smart&&c.mode=='auto'){var d=smartDelay(harvested);if(d!==null)return d;}return c.iv*1000;}
function arm(harvested){clearTimeout(t);var d=nextDelay(harvested);next=Date.now()+d;t=setTimeout(function(){arm(doClick());},d);upd();}
function upd(){var s=Math.max(0,Math.ceil((next-Date.now())/1000)),mm=Math.floor(s/60)+':'+('0'+s%60).slice(-2);
q('data-s').textContent=(t?'執行中 · 下次 '+(s>=60?mm:s+' 秒')+(c.smart&&c.mode=='auto'&&smartWho?'（聰明間隔，'+smartWho+'先滿）':''):'已停止')+' · 共 '+n+' 次'+(last?' · '+last:'');}
function start(){if(t)return;c.run=true;save();var g=q('data-go');g.textContent='停止';g.style.background='#ff6b6b';t=-1;arm(doClick());tick=setInterval(upd,1000);upd();}
function stop(){c.run=false;save();clearTimeout(t);clearInterval(tick);t=null;var g=q('data-go');g.textContent='開始';g.style.background='#ffc93c';upd();}
q('data-go').onclick=function(){t?stop():start();};
q('data-x').onclick=function(){stop();c.closed=true;save();p.style.display='none';mk.style.display='none';};
function setMin(v){c.min=!!v;save();q('data-body').style.display=v?'none':'';p.style.width=v?'auto':'220px';
q('data-mn').innerHTML=v?'&#9634;':'&#8211;';q('data-mn').title=v?'展開':'收起（繼續執行）';q('data-vl').style.display=v?'none':'';}
q('data-mn').onclick=function(){setMin(!c.min);place();};
q('data-pk').onclick=function(){var ov=document.createElement('div');
ov.style.cssText='position:fixed;inset:0;z-index:2147483647;background:rgba(0,0,0,.35);color:#fff;font:bold 20px sans-serif;display:flex;align-items:center;justify-content:center;text-align:center;touch-action:none';
ov.textContent='點一下要自動點擊的位置';document.body.appendChild(ov);
ov.addEventListener('pointerdown',function(e){e.preventDefault();e.stopPropagation();c.x=e.clientX/innerWidth*100;c.y=e.clientY/innerHeight*100;c.mode='pos';
for(var j=0;j<rs.length;j++)rs[j].checked=rs[j].value=='pos';save();showMk();setTimeout(function(){ov.remove();},50);},{once:true});};
var hd=q('data-h'),dx=0,dy=0,dr=false;
hd.addEventListener('pointerdown',function(e){if(e.target.closest&&e.target.closest('[data-hb]'))return;dr=true;dx=e.clientX-c.px;dy=e.clientY-c.py;hd.setPointerCapture(e.pointerId);});
hd.addEventListener('pointermove',function(e){if(!dr)return;c.px=e.clientX-dx;c.py=e.clientY-dy;place();});
hd.addEventListener('pointerup',function(){dr=false;save();});
if(!c.buy)c.buy=[];if(!c.items)c.items=[];if(!c.bmode)c.bmode='restock';if(!c.bmin)c.bmin=10;
if(!c.info||typeof c.info!='object')c.info={};
var B={nw:{},auto:false,on:false,t:null,busy:false,log:'',next:0,at:0};
function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
function waitFor(fn,ms){return new Promise(function(res){try{if(fn()){res(true);return;}}catch(e){}var done=false,tm=null;
var ob=new MutationObserver(function(){try{if(!done&&fn()){done=true;ob.disconnect();clearTimeout(tm);res(true);}}catch(e){}});
ob.observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true});
tm=setTimeout(function(){if(!done){done=true;ob.disconnect();var v=false;try{v=!!fn();}catch(e){}res(v);}},ms||8000);});}
function tabSel(t){return t&&t.getAttribute('aria-selected')=='true';}
function shopDlg(){var ds=document.querySelectorAll('[role=dialog]');for(var i=0;i<ds.length;i++){var h=ds[i].querySelector('h1,h2,h3');if(h&&h.textContent.trim()=='商店')return ds[i];}return null;}
function byText(sel,txt,root){var a=(root||document).querySelectorAll(sel);for(var i=0;i<a.length;i++){if(!p.contains(a[i])&&a[i].textContent.trim().indexOf(txt)==0)return a[i];}return null;}
async function openShop(){await ensureGame();var d=shopDlg();if(d){await waitFor(shopReady,8000);return{opened:false};}var t0=byText('[role=tab]','商店');if(t0){t0.click();if(await waitFor(shopDlg,5000)){await waitFor(shopReady,8000);return{opened:false};}}var b=document.querySelector('button[title^="物品"]')||byText('button','物品');if(!b)return null;b.click();
await waitFor(function(){return shopDlg()||byText('[role=tab]','商店');},6000);if(!shopDlg()){var t=byText('[role=tab]','商店');if(t){t.click();await waitFor(shopDlg,6000);}}if(!shopDlg())return null;await waitFor(shopReady,8000);return{opened:true};}
function shopReady(){var d=shopDlg();return !!d&&(cards().length>0||/暫停營業|沒有商品/.test(d.textContent));}
function closeShop(){var d=shopDlg();if(!d)return;var x=d.querySelector('button[title^="關閉"],button[aria-label^="關閉"]');if(x)x.click();}
function cards(){var d=shopDlg(),out=[];if(!d)return out;var bs=d.querySelectorAll('li button');for(var i=0;i<bs.length;i++){var bt=bs[i].textContent.trim(),pd=bs[i].disabled&&(bt==''||/^購買.+/.test(bt));if(bt!='購買'&&!pd)continue;var li=bs[i].closest('li');var im=li.firstElementChild&&li.firstElementChild.getAttribute('title'),q=li.querySelector('p');var nm=im||'';if(!nm&&q){for(var j=0;j<q.childNodes.length;j++){if(q.childNodes[j].nodeType==3)nm+=q.childNodes[j].textContent;}}nm=nm.trim();var pc=li.querySelector('svg.lucide-coins'),pt=pc&&pc.parentElement.textContent.trim();var m=null,es=li.querySelectorAll('*');for(var e1=0;e1<es.length&&!m;e1++)m=/^\s*庫存\s*[×x]\s*(\d+)\s*$/.exec(es[e1].textContent);if(nm)out.push({name:nm,btn:bs[i],pend:pd,stock:m?+m[1]:1,pt:pt||'',li:li,price:pt&&/^[\d,.]+[kKmMbB萬]?$/.test(pt)?num(pt):null});}return out;}
function goldNow(){return resNow('金幣');}
function resNow(kw){var e=document.querySelector('[title^="'+kw+'・每小時產出"]');var m=e&&/^\s*([\d,.]+)([kKmMbB萬]?)/.exec(e.innerText||e.textContent||'');if(!m)return null;var v=num(m[1]+m[2]),u=m[2]?num('1'+m[2]):0,d=(m[1].split('.')[1]||'').length;return v-(u?u/Math.pow(10,d)/2:0);}
function budgetOk(price,spent){if(!c.keep&&!c.maxb)return true;if(price===null){B.why='讀不到價格，為了不超過預算先不買';return false;}
if(c.maxb&&spent+price>c.maxb){B.why='這一輪已花 '+spent+'，再買會超過上限 '+c.maxb;return false;}
if(c.keep){var g=goldNow();if(g===null||g-price<c.keep){B.why=g===null?'讀不到金幣，先不買':'再買會低於要保留的 '+c.keep+' 金幣';return false;}}return true;}
async function ensureGame(){var b=document.querySelector('[data-testid="menu-continue"]')||byText('button','繼續遊戲');if(!b)return;b.click();await waitFor(function(){return !document.querySelector('[data-testid="menu-continue"]')&&!byText('button','繼續遊戲');},6000);await sleep(500);}
function findCard(nm){var cs=cards();for(var i=0;i<cs.length;i++){if(cs[i].name==nm)return cs[i];}return null;}
function catTabs(){var d=shopDlg(),l=d&&(d.querySelector('[role=tablist][aria-label="商店分類"]')||d.querySelectorAll('[role=tablist]')[1]);return l?l.querySelectorAll('[role=tab]'):[];}
function catNow(){var a=catTabs();for(var i=0;i<a.length;i++)if(tabSel(a[i]))return a[i].textContent.trim();return '';}
async function eachCat(fn){var d=shopDlg();var tl=d&&(d.querySelector('[role=tablist][aria-label="商店分類"]')||d.querySelectorAll('[role=tablist]')[1]);var n=tl?tl.querySelectorAll('[role=tab]').length:0;if(!n){await fn();return;}
for(var i=0;i<n;i++){d=shopDlg();if(!d)return;tl=d.querySelector('[role=tablist][aria-label="商店分類"]')||d.querySelectorAll('[role=tablist]')[1];if(!tl)return;var tb=tl.querySelectorAll('[role=tab]')[i];var was=tabSel(tb);tb.click();
await waitFor(function(){var dd=shopDlg();var ll=dd&&(dd.querySelector('[role=tablist][aria-label="商店分類"]')||dd.querySelectorAll('[role=tablist]')[1]);var t2=ll&&ll.querySelectorAll('[role=tab]')[i];return !t2||tabSel(t2)||(was&&t2);},5000);
await waitFor(shopReady,6000);await fn();}}
function restockAt(){var d=shopDlg();var m=d&&/下次補貨\s*(\d+(?::\d+)+)/.exec(d.textContent);if(!m)return 0;var s=0,a=m[1].split(':');for(var i=0;i<a.length;i++)s=s*60+(+a[i]);return Date.now()+s*1000+5000;}
/* 商店清單：遊戲會一直加新商品，所以每次看到商店都順便更新（新的標「新」） */
function absorb(cs,cat){var ch=false,had=c.items.length>0;for(var i=0;i<cs.length;i++){var nm=cs[i].name,o=c.info[nm];
if(c.items.indexOf(nm)<0){var at=-1;for(var j=0;j<c.items.length;j++)if((c.info[c.items[j]]||{}).c==cat)at=j;if(at<0)c.items.push(nm);else c.items.splice(at+1,0,nm);if(had)B.nw[nm]=1;ch=true;}
if(!cs[i].pend)upShop(cs[i]);if(!o||o.p!=cs[i].pt||o.c!=cat){c.info[nm]={p:cs[i].pt,c:cat};ch=true;}}
if(ch){save();renderList();}return ch;}
function newN(){var k=0;for(var x in B.nw)k++;return k;}
/* 買東西時整個商店的按鈕都會暫時變灰，要等它恢復才能買下一個。買到了沒有，看右下角的「買到了「○○」」提示 */
var TT={buy:[],at:0,err:'',hv:0};
function toastSeen(e){if(!e||e.nodeType!=1||p.contains(e)||(e.closest&&e.closest('[role=dialog]')))return;var x=e.textContent||'';if(x.length>300)return;var m=/買到了\s*「([^」]+)」/.exec(x);if(m)TT.buy.push(m[1].trim());
if(x.indexOf('領取產出')>=0&&Date.now()-TT.hv>5000){TT.hv=Date.now();var hs=x.slice(x.indexOf('領取產出')).slice(0,60),hg=/([\d,]+(?:\.\d+)?[kKmM萬]?)\s*金幣/.exec(hs),hm=/([\d,]+(?:\.\d+)?[kKmM萬]?)\s*建材/.exec(hs);glog('h',[TT.hv,hg?num(hg[1]):0,hm?num(hm[1]):0]);logShow();}
m=/購買失敗([\s\S]{0,40})/.exec(x);if(m)TT.err=m[1].trim()||'購買失敗';
m=/商店補貨了([\s\S]*)/.exec(x);if(m)restocked(m[1]);}
/* 右下角「商店補貨了：…」有勾選的商品 → 馬上去買，不用等倒數（普通商品不會出現在提示裡，還是照倒數） */
function restocked(x){if(!B.on||c.bmode!='restock'||Date.now()-TT.at<10000)return;var a=x.replace(/（.*$/,'').split(/[、,，\n]/).map(function(v){return v.replace(/^[\s：:]+|\s+$/g,'').replace(/地形卡$/,'');});
if(!c.buy.some(function(nm){return a.indexOf(nm)>=0;}))return;TT.at=Date.now();B.ask=true;if(!B.busy)askBuy();}
function askBuy(){clearTimeout(B.t);B.at=Date.now()+1500;B.t=setTimeout(function(){buyRun().then(bsched);},1500);}
new MutationObserver(function(ms){for(var i=0;i<ms.length;i++)for(var j=0;j<ms[i].addedNodes.length;j++)toastSeen(ms[i].addedNodes[j]);}).observe(document.body,{childList:true,subtree:true});
function bought(nm){var k=0;for(var i=0;i<TT.buy.length;i++)if(TT.buy[i]==nm||TT.buy[i]==nm+'地形卡')k++;return k;}
function shopIdle(){var cs=cards();for(var i=0;i<cs.length;i++)if(cs[i].pend)return false;return cs.length>0;}
function left(nm){var cd=findCard(nm);return !cd||cd.pend?null:/庫存/.test(cd.btn.closest('li').textContent)?cd.stock:0;}
async function buyOne(nm){var cd=findCard(nm),n0=bought(nm),s0=left(nm),seen=false;TT.err='';cd.btn.click();
await waitFor(function(){if(bought(nm)>n0||TT.err)return true;if(!shopIdle()){seen=true;return false;}var l=left(nm);return seen||(l!==null&&l<s0);},15000);
await waitFor(shopIdle,15000);var ok=function(){var l=left(nm);return bought(nm)>n0||(l!==null&&l<s0);};return ok()||await waitFor(ok,1500);}
async function buyRun(){if(B.busy||(typeof X!='undefined'&&X.busy))return;B.busy=true;B.ask=false;B.why='';var spent=0,ra=[],rb=[],short=[],fail=[];bupd();var got=[];try{var o=await openShop();if(!o){B.log='打不開商店（先關掉其他視窗）';return;}
await eachCat(async function(){var cs=cards(),r=restockAt(),want=false;absorb(cs,catNow());for(var i=0;i<cs.length;i++){var nm=cs[i].name;if(c.buy.indexOf(nm)<0)continue;want=true;var k=0,cap=Math.max(1,cs[i].stock);
while(k<cap){await waitFor(shopIdle,15000);var cd=findCard(nm);if(!cd||!budgetOk(cd.price,spent))break;if(cd.btn.disabled){if(cd.stock>0&&/庫存/.test(cd.btn.closest('li').textContent))short.push(nm);break;}
if(!await buyOne(nm)){fail.push(nm+(TT.err?'（'+TT.err+'）':''));break;}k++;spent+=cd.price||0;if(cd.price)glog('b',[Date.now(),cd.price]);B.log='買到 '+nm+' ×'+k;bupd();}if(k)got.push(nm+' ×'+k);}if(r)(want?ra:rb).push(r);});
B.next=(ra.length||rb.length)?Math.min.apply(null,ra.length?ra:rb):0;  /* 地形 5 分鐘、道具 30 分鐘補一次：照有勾選的分類裡最快的 */
if(o.opened)closeShop();B.log=(got.length?'買到 '+got.join('、')+(spent?'（'+spent+' 金幣）':''):B.why?'':'沒有可買的（缺貨或已買完）')+(B.why?(got.length?' · ':'')+B.why:'')+(short.length?' · 金幣或建材不夠：'+short.join('、'):'')+(fail.length?' · 沒買成：'+fail.join('、'):'');}
catch(e){B.log='錯誤：'+e.message;}finally{B.busy=false;bupd();}}
async function scanItems(){if(B.busy||(typeof X!='undefined'&&X.busy))return;B.busy=true;B.log='讀取中…';bupd();try{var o=await openShop();if(!o){B.log='打不開商店（先關掉其他視窗）';return;}var names=[],cats=[],had=c.items.length>0;
await eachCat(async function(){var cs=cards(),ct=catNow();if(cs.length&&cats.indexOf(ct)<0)cats.push(ct);for(var i=0;i<cs.length;i++)if(names.indexOf(cs[i].name)<0){names.push(cs[i].name);if(had&&c.items.indexOf(cs[i].name)<0)B.nw[cs[i].name]=1;c.info[cs[i].name]={p:cs[i].pt,c:ct};}});
if(o.opened)closeShop();if(names.length){c.items.forEach(function(nm){if(names.indexOf(nm)<0){var ic=(c.info[nm]||{}).c;if(c.buy.indexOf(nm)>=0||(ic&&cats.indexOf(ic)<0)){names.push(nm);if(!ic||cats.indexOf(ic)>=0)c.info[nm]={p:'',c:'現在沒賣'};}else delete c.info[nm];}});c.items=names;save();}
var nn=newN();B.log='讀到 '+names.length+' 樣商品'+(nn?'，新的 '+nn+' 樣':'');}catch(e){B.log='錯誤：'+e.message;}finally{B.busy=false;renderList();bupd();}}
function renderList(){var l=q('data-bl'),top=l.scrollTop,last=null;l.innerHTML='';if(!c.items.length){l.textContent='按「更新商品」載入商店清單';return;}
c.items.forEach(function(nm){var o=c.info[nm]||{};if((o.c||'')!=(last||'')){var h=document.createElement('div');h.textContent=o.c||'其他';h.style.cssText='font-size:12px;opacity:.65;margin-top:3px';l.appendChild(h);last=o.c;}
var lb=document.createElement('label');lb.style.cssText='display:flex;align-items:center;gap:5px';var cb=document.createElement('input');cb.type='checkbox';cb.checked=c.buy.indexOf(nm)>=0;
cb.onchange=function(){var i=c.buy.indexOf(nm);if(cb.checked&&i<0)c.buy.push(nm);if(!cb.checked&&i>=0)c.buy.splice(i,1);save();};lb.appendChild(cb);
var a=document.createElement('span');a.style.flex='1';a.textContent=nm;lb.appendChild(a);
if(B.nw[nm]){var w=document.createElement('span');w.textContent='新';w.style.cssText='font-size:11px;background:#ffc93c;color:#222;border-radius:5px;padding:0 4px;line-height:16px';lb.appendChild(w);}
if(o.p){var g=document.createElement('span');g.textContent=o.p;g.title='金幣價格';g.style.cssText='font-size:12px;opacity:.7';lb.appendChild(g);}l.appendChild(lb);});l.scrollTop=top;}
setInterval(function(){try{if(!B.busy&&shopDlg())absorb(cards(),catNow());upTile();}catch(e){}},3000);
/* 升級清單 c.up：{名稱:[金幣,建材,每小時多幾金幣,每小時多幾建材,自動數量,種類,自己填的數量]}。商店、背包、點開的建築看到就更新 */
if(!c.up||typeof c.up!='object')c.up={"農田 Lv1→2":[66,0,8,0,10,"up"],"農田 Lv2→3":[109,0,8,0,10,"up"],"農田 Lv3→4":[180,0,8,0,10,"up"],"農田 Lv4→5":[296,0,8,0,10,"up"],"伐木場 Lv2→3":[109,0,1,5,0,"up"],"伐木場 Lv3→4":[180,0,1,5,0,"up"],"城鎮 Lv3→4":[359,180,5,0,0,"up"],"淘金棚 Lv1→2":[2470,330,20,10,0,"up"],"101 第三節 Lv2→3":[817,599,4,0,0,"up"],"花田":[120,0,5,0,0,"shop"],"竹林":[100,30,0,5,0,"shop"],"綠洲":[220,60,6,0,0,"shop"],"水晶礦脈":[400,250,4,10,0,"shop"],"黃金麥田":[3000,0,18,0,0,"shop"],"金沙丘":[3000,0,15,0,0,"shop"],"黃金森林":[6000,0,30,0,0,"shop"],"金礦脈":[6000,0,10,36,0,"shop"],"黃金神殿遺址":[15000,0,60,0,0,"shop"],"彩虹聖地":[2400,1500,10,0,0,"shop"],"帝國王座":[40000,0,150,0,0,"shop"]};
function upGain(t,kw){var m=new RegExp(kw+'\\s*\\+([\\d,.]+[kKmM萬]?)\\/時').exec(t);return m?num(m[1]):0;}
function upSet(nm,a){var o=c.up[nm];if(o&&o.length>6)a.push(o[6]);if(JSON.stringify(o)==JSON.stringify(a))return;c.up[nm]=a;save();upList();}
function upShop(cd){var x=cd.li.textContent,dg=upGain(x,'金幣'),dm=upGain(x,'建材');if(!dg&&!dm)return;var ic=cd.li.querySelector('svg.lucide-package'),mt=ic?num(ic.parentElement.textContent.trim()):0,b=/背包\s*(\d+)/.exec(x);
if(cd.price!==null)upSet(cd.name,[cd.price,mt,dg,dm,/庫存/.test(x)?cd.stock:0,'shop']);if(b||c.up[cd.name+'（背包）'])upSet(cd.name+'（背包）',[0,0,dg,dm,b?+b[1]:0,'bag']);}
function upTile(){var ps=document.querySelectorAll('[role=dialog] p,aside p');for(var i=0;i<ps.length;i++){var m=/^升級到\s*(.+?)\s*Lv(\d+)$/.exec(ps[i].textContent.trim());if(!m||p.contains(ps[i]))continue;
var bx=ps[i].closest('[role=dialog],aside'),t=bx.textContent,k=t.indexOf(ps[i].textContent.trim()),a=t.slice(0,k),b=t.slice(t.indexOf('升級後',k)),j=a.search(/Lv\d+\/\d+ ·(?![\s\S]*Lv\d+\/\d+ ·)/);if(j<0||t.indexOf('升級後',k)<0)return;a=a.slice(j);
var g=0,mt=0,sp=ps[i].parentElement.querySelectorAll('p span');for(var q1=0;q1<sp.length;q1++){var sv=sp[q1].querySelector('svg');if(!sv)continue;if(/lucide-coins/.test(sv.getAttribute('class')))g=num(sp[q1].textContent);else if(/lucide-package/.test(sv.getAttribute('class')))mt=num(sp[q1].textContent);}
var dg=upGain(b,'金幣')-upGain(a,'金幣'),dm=upGain(b,'建材')-upGain(a,'建材');if((dg>0||dm>0)&&(g||mt)){var nm=m[1]+' Lv'+(m[2]-1)+'→'+m[2],o=c.up[nm];upSet(nm,[g,mt,dg,dm,o&&o[4]?o[4]:1,'up']);}return;}}
function upOpts(k,all){var i=k=='mat'?1:0,out=[];for(var nm in c.up){var o=c.up[nm],n=o.length>6?o[6]:o[4];if(o[2+i]>0&&(all||n>0))out.push({n:nm,c:o[i],o:o[1-i],d:o[2+i],q:n});}return out.sort(goalSort);}
function bsched(){clearTimeout(B.t);if(!B.on)return;if(B.ask){askBuy();return;}var ms=(c.bmode=='restock'&&B.next>Date.now())?B.next-Date.now():c.bmin*60000;B.at=Date.now()+ms;
B.t=setTimeout(function(){buyRun().then(bsched);},ms);bupd();}
function bupd(){var g=q('data-bg');g.textContent=B.on?'停止自動購買':'開始自動購買';g.style.background=B.on?'#ff6b6b':'#8fd3ff';
var s=Math.max(0,Math.ceil((B.at-Date.now())/1000));q('data-bs').textContent=(B.busy?'購買中…':B.on?'執行中 · 下次 '+Math.floor(s/60)+':'+('0'+s%60).slice(-2):'已停止')+(B.log?' · '+B.log:'');}
q('data-bt').onclick=function(){var bb=q('data-bb'),o=bb.style.display=='none';bb.style.display=o?'':'none';q('data-ba').innerHTML=o?'&#9652;':'&#9662;';if(o&&!B.auto&&!B.on){B.auto=true;scanItems();}};
q('data-br').onclick=scanItems;q('data-b1').onclick=function(){buyRun();};
var bm=q('data-bm');bm.value=c.bmin;bm.onchange=function(){c.bmin=Math.max(1,parseFloat(bm.value)||10);bm.value=c.bmin;save();if(B.on)bsched();};
var brs=p.querySelectorAll('input[name=cracb]');for(var bi=0;bi<brs.length;bi++){(function(r){r.checked=r.value==c.bmode;r.onchange=function(){c.bmode=r.value;save();if(B.on)bsched();};})(brs[bi]);}
var kp=q('data-kp'),mb=q('data-mb');kp.value=c.keep||0;mb.value=c.maxb||0;
kp.onchange=function(){c.keep=Math.max(0,parseFloat(kp.value)||0);kp.value=c.keep;save();};mb.onchange=function(){c.maxb=Math.max(0,parseFloat(mb.value)||0);mb.value=c.maxb;save();};
function bstop(){B.on=false;c.bon=false;save();clearTimeout(B.t);bupd();}
q('data-bg').onclick=function(){if(B.on){bstop();return;}if(!c.buy.length){B.log='先勾選要買的商品';bupd();return;}B.on=true;c.bon=true;save();buyRun().then(bsched);};
setInterval(function(){if(B.on||B.busy)bupd();},1000);renderList();bupd();
var oldX=q('data-x').onclick;q('data-x').onclick=function(){bstop();oldX();};
var sm=q('data-sm');sm.checked=!!c.smart;sm.onchange=function(){c.smart=sm.checked;save();if(t)arm(false);};
if(!c.clm)c.clm=30;if(!c.enp)c.enp=95;
var X={busy:false,t:null,log:'',enSent:false};
function xupd(){q('data-xs').textContent=X.busy?'領取中…':X.log;}
function dlgWithTab(name){var ds=document.querySelectorAll('[role=dialog]');for(var i=0;i<ds.length;i++){var ts=ds[i].querySelectorAll('[role=tab]');for(var j=0;j<ts.length;j++)if(ts[j].textContent.trim().indexOf(name)==0)return ds[i];}return null;}
function claimBtns(d){var out=[];if(!d)return out;var bs=d.querySelectorAll('button');for(var i=0;i<bs.length;i++){if(!bs[i].disabled&&bs[i].textContent.trim()=='領取'&&!p.contains(bs[i]))out.push(bs[i]);}return out;}
async function claimAll(){if(X.busy||B.busy)return;X.busy=true;xupd();var got=0;try{var opened=false;
await ensureGame();if(!dlgWithTab('成就')){var b=document.querySelector('button[title^="任務"]')||byText('button','任務');if(!b){X.log='找不到「任務」按鈕';return;}b.click();opened=true;await waitFor(function(){return dlgWithTab('成就');},6000);}
var d=dlgWithTab('成就');if(!d){X.log='打不開任務視窗（先關掉其他視窗）';return;}
var tabs=['任務','成就'];for(var ti=0;ti<tabs.length;ti++){d=dlgWithTab('成就');if(!d)break;var tb=byText('[role=tab]',tabs[ti],d);if(tb&&!tabSel(tb)){tb.click();await waitFor(function(){var x=byText('[role=tab]',tabs[ti],dlgWithTab('成就'));return tabSel(x);},4000);}
await waitFor(function(){var dd=dlgWithTab('成就');return dd&&/領取|已完成|未完成|\d+\s*\/\s*\d+/.test(dd.textContent);},4000);
for(var k=0;k<40;k++){var bs=claimBtns(dlgWithTab('成就'));if(!bs.length)break;var btn=bs[0],before=btn.closest('li,div').textContent;btn.click();got++;
await waitFor(function(){return !document.contains(btn)||btn.textContent.trim()!='領取'||(!btn.disabled&&btn.closest('li,div').textContent!=before);},8000);}}
if(opened){var dd=dlgWithTab('成就');var x=dd&&dd.querySelector('button[title^="關閉"],button[aria-label^="關閉"]');if(x)x.click();}
X.log=new Date().toTimeString().slice(0,5)+' '+(got?'領取了 '+got+' 個獎勵':'沒有可以領的');}catch(e){X.log='錯誤：'+e.message;}finally{X.busy=false;xupd();}}
function clSched(){clearTimeout(X.t);if(!c.cl)return;var ms=Math.max(5,c.clm)*60000;X.at=Date.now()+ms;X.t=setTimeout(function(){claimAll().then(clSched);},ms);}
function energy(){var el=document.querySelector('[title^="能量"]');if(!el)return null;var m=/([\d,.]+[kKmM萬]?)\s*\/\s*([\d,.]+[kKmM萬]?)/.exec(el.textContent);return m?{cur:num(m[1]),max:num(m[2])}:null;}
function notify(tt,body){var ok=false;try{if(window.CRAndroid&&CRAndroid.notify){CRAndroid.notify(tt,body);ok=true;}else if('Notification' in window&&Notification.permission=='granted'){new Notification(tt,{body:body});ok=true;}}catch(e){}
if(c.wh&&/^https:\/\/(canary\.|ptb\.)?(discord|discordapp)\.com\/api\/webhooks\//.test(c.wh)){var fd=new FormData();fd.append('content','**'+tt+'** '+body);fetch(c.wh,{method:'POST',mode:'no-cors',body:fd}).catch(function(){});ok=true;}
X.log=new Date().toTimeString().slice(0,5)+(ok?' 已通知：'+tt:' 沒有可用的通知方式（允許瀏覽器通知或填 Webhook）');xupd();return ok;}
function askPerm(){try{if(!window.CRAndroid&&'Notification' in window&&Notification.permission=='default')Notification.requestPermission();}catch(e){}}
function checkEnergy(){if(!c.en)return;var e=energy();if(!e||!e.max)return;var pct=e.cur/e.max*100;if(pct>=c.enp){if(!X.enSent){X.enSent=true;notify('知識領土：能量快滿了','目前 '+Math.floor(e.cur)+'/'+Math.floor(e.max)+'，回來答題吧！');}}else if(pct<c.enp-5)X.enSent=false;}
setInterval(checkEnergy,30000);
q('data-xt').onclick=function(){var bb=q('data-xb'),o=bb.style.display=='none';bb.style.display=o?'':'none';q('data-xa').innerHTML=o?'&#9652;':'&#9662;';};
var cl=q('data-cl'),clm=q('data-clm'),en=q('data-en'),enp=q('data-enp'),wh=q('data-wh');
cl.checked=!!c.cl;clm.value=c.clm;en.checked=!!c.en;enp.value=c.enp;wh.value=c.wh||'';
cl.onchange=function(){c.cl=cl.checked;save();if(c.cl){claimAll().then(clSched);}else clearTimeout(X.t);};
clm.onchange=function(){c.clm=Math.max(5,parseFloat(clm.value)||30);clm.value=c.clm;save();clSched();};
en.onchange=function(){c.en=en.checked;save();X.enSent=false;if(c.en){askPerm();checkEnergy();}};
enp.onchange=function(){c.enp=Math.min(100,Math.max(10,parseFloat(enp.value)||95));enp.value=c.enp;save();X.enSent=false;};
wh.onchange=function(){c.wh=wh.value.trim();save();};
q('data-cl1').onclick=function(){claimAll();};
q('data-nt').onclick=function(){askPerm();setTimeout(function(){notify('測試通知','CR Rank 自動收成器的通知可以用了 ✅');},300);};
if(c.cl)setTimeout(function(){claimAll().then(clSched);},10000);
if(c.run)setTimeout(start,1500);
if(c.bon&&c.buy.length)setTimeout(function(){if(!B.on){B.on=true;B.log='自動接續';buyRun().then(bsched);}},4000);
/* crac_log：h＝這個面板看到的收成 [毫秒,金幣,建材]，r＝電腦版（或 Android App）給的紀錄，b＝自動購買花費；收成留 8 天 */
var GL={s:null,o:null};
function glRead(){var x=null,o=null;try{x=localStorage.getItem('crac_log');if(x&&x===GL.s)o=GL.o;else o=JSON.parse(x||'null');}catch(e){}if(!o||!o.h||!o.b)o={h:[],b:[],s:Date.now()};if(!o.r)o.r=[];GL.s=x;GL.o=o;
var n=Date.now(),cut=n-864e5,c8=n-8*864e5;o.h=o.h.map(function(t){return typeof t=='number'?[t,0,0]:t;}).filter(function(r){return r[0]>c8;}).slice(-12000);o.r=o.r.filter(function(r){return r[0]>c8;});o.b=o.b.filter(function(r){return r[0]>cut;}).slice(-1500);return o;}
function glSave(o){try{var x=JSON.stringify(o);localStorage.setItem('crac_log',x);GL.s=x;GL.o=o;}catch(e){}}
function glog(k,v){var o=glRead();o[k].push(v);glSave(o);}
function sameAmt(a,b){var lo=Math.min(a,b),hi=Math.max(a,b);return lo==hi||(lo>=1000&&hi-lo<(hi<1e4?10:hi<1e5?100:1000));}
/* 兩邊的紀錄合在一起，20 秒內一樣多的是同一次收成（留電腦版的，數字比較準） */
function glRows(){var o=glRead(),a=o.r.map(function(r){return [r[0],r[1],r[2],1];}).concat(o.h.map(function(r){return [r[0],r[1],r[2],0];})).sort(function(x,y){return x[0]-y[0];}),out=[];
a.forEach(function(r){for(var i=out.length-1;i>=0&&r[0]-out[i][0]<=20000;i--){var e=out[i];if(e[3]!=r[3]&&((sameAmt(e[1],r[1])&&sameAmt(e[2],r[2]))||(!r[3]&&!(r[1]+r[2]))||(!e[3]&&!(e[1]+e[2])))){if(r[3])out[i]=r;return;}}out.push(r);});return out;}
/* 和電腦版同步：logReq＝要送過去的（還沒送過的），logGot＝收到回覆 */
function logReq(){var o=glRead();return {id:o.id||'',ver:o.ver||'',rows:o.h.filter(function(r){return r[0]>(o.u||0)&&r[1]+r[2]>0;}).slice(0,3000).map(function(r){return [r[0]/1000,r[1],r[2]];})};}
function logGot(res,req){if(!res||!res.id)return false;var o=glRead();if(res.id!=o.id){o.id=res.id;o.ver='';o.u=0;glSave(o);return true;}
if(res.cleared){var cl=res.cleared*1000;o.h=o.h.filter(function(r){return r[0]>cl;});o.r=o.r.filter(function(r){return r[0]>cl;});}
if(req.rows.length)o.u=Math.max(o.u||0,Math.round(req.rows[req.rows.length-1][0]*1000));if(res.all)o.h=[];
if(res.rows)o.r=res.rows.map(function(r){return [Math.round(r[0]*1000),r[1],r[2]];});o.ver=res.ver;o.at=Date.now();o.app=res.app||'電腦版';glSave(o);logShow();return req.rows.length>=3000;}
function logShow(){var b=q('data-lb');if(b.style.display=='none')return;var o=glRead(),a=glRows().filter(function(r){return r[1]+r[2]>0;}),d=new Date();d.setHours(0,0,0,0);var t0=d.getTime();d.setDate(d.getDate()-6);var t7=d.getTime(),L=[],F=goalFmt;
function sum(x){var g=0,m=0;x.forEach(function(r){g+=r[1];m+=r[2];});return [g,m];}
var td=a.filter(function(r){return r[0]>=t0;}),wk=a.filter(function(r){return r[0]>=t7;}),s1=sum(td),s7=sum(wk),sp=td.length?(td[td.length-1][0]-td[0][0])/36e5:0;
if(sp>=1/6){var sh=sum(td.slice(1));L.push('今天平均每小時：🪙 '+F(sh[0]/sp)+'　📦 '+F(sh[1]/sp));}
L.push('今天：🪙 '+F(s1[0])+'　📦 '+F(s1[1])+'（'+td.length+' 次）');L.push('最近 7 天：🪙 '+F(s7[0])+'　📦 '+F(s7[1])+'（'+wk.length+' 次）');
a.slice(-5).reverse().forEach(function(r){L.push('・'+goalAt(r[0]/1000,0)+'　+'+F(r[1])+'／+'+F(r[2]));});if(!a.length)L.push('還沒有紀錄，收成一次就會出現');
L.push(G.err=='old'?'⚠️ 擴充功能還在跑舊版，沒辦法同步：到 chrome://extensions 按這個擴充功能的「重新載入」(↻)':G.err=='perm'?'⚠️ 擴充功能沒有權限，沒辦法同步：按一下瀏覽器右上角的「CR Rank 自動收成」圖示（找不到就先按拼圖圖示），再按「允許」':G.err=='orphan'?'⚠️ 擴充功能換新版了：重新整理遊戲就會同步':o.at&&Date.now()-o.at<15e4?'🔄 已和'+(o.app||'電腦版')+'同步（'+new Date(o.at).toTimeString().slice(0,5)+'）':G.ext?'⚪ 電腦版沒開，打開後會自動補上':window.CRAndroid?'':'要和電腦版同步，請用擴充功能');
b.innerHTML='';L.forEach(function(x){if(!x)return;var e=document.createElement('div');e.textContent=x;b.appendChild(e);});}
function appLog(){try{if(window.CRAndroid&&CRAndroid.harvestLog){var rq=logReq(),x=JSON.parse(CRAndroid.harvestLog(rq.id=='app'?rq.ver:''));if(logGot(x,rq))logGot(x,rq);}}catch(e){}}
function buyPerHour(){if(!B.on)return 0;var o=glRead(),s=0;o.b.forEach(function(r){s+=r[1];});return s/Math.min(24,Math.max(3,(Date.now()-o.s)/36e5));}
/*goal*/
function goalNum(t){var m=/^(\+?)\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*([kKmMbB萬億]?)$/.exec(String(t).trim());if(!m)return null;var u={'':1,k:1e3,m:1e6,b:1e9,'萬':1e4,'億':1e8}[m[3].toLowerCase()];return {v:parseFloat(m[2].replace(/,/g,''))*u,add:!!m[1]};}
function goalFmt(v){v=Math.floor(v+0.5);if(v<1e4)return String(v).replace(/(\d)(\d{3})$/,'$1,$2');var a=v<1e6?[1e3,10,'k']:v<1e9?[1e6,100,'M']:[1e9,100,'B'];return Math.floor(v/a[0]*a[1]+0.5)/a[1]+a[2];}
function goalDur(h){if(h>87600)return '超過 10 年';var m=Math.ceil(h*60-1e-6);if(m<60)return Math.max(1,m)+' 分鐘';if(m<2880)return Math.floor(m/60)+' 小時'+(m%60?' '+m%60+' 分':'');var d=Math.floor(m/1440),r=Math.floor(m%1440/60);return d+' 天'+(r?' '+r+' 小時':'');}
function goalAt(now,h){if(h>87600)return '';var d=new Date((now+h*3600)*1000),z=function(x){return ('0'+x).slice(-2);};return z(d.getMonth()+1)+'/'+z(d.getDate())+' '+z(d.getHours())+':'+z(d.getMinutes());}
function goalUp(ts,rate,cap,every,now){var a=ts.filter(function(t){return t>now-86400&&t<=now;}).sort(function(x,y){return x-y;});if(a.length<2||now-a[0]<1800||rate<=0)return null;var ok=Math.max(cap/rate*3600,every||60),dn=0;for(var i=0;i<a.length;i++)dn+=Math.max(0,(i+1<a.length?a[i+1]:now)-a[i]-ok);return Math.max(0.01,1-dn/(now-a[0]));}
function goalPlan(have,target,rate,cap,up,every,spend,left){var ls=cap*60,lim=every?cap*3600/every:ls,top=Math.max(ls,lim),u=up===null?1:up,g=Math.min(rate,lim),rem=target-have,p={rem:rem,full:rate-g,idle:g*(1-u),net:g*u-spend,best:Math.min(rate,top)-spend,u:u,st:''};
p.eta=p.net>0?rem/p.net:null;p.etaBest=p.best>0?rem/p.best:null;if(left===null||rem<=0)return p;if(left<=0){p.st='late';return p;}
var nn=rem/left,gr=nn+spend;p.gross=gr;p.need=gr/u;if(p.net>=nn)p.st='ok';else if(p.best>=nn)p.st='tidy';else if(gr>top){p.st='no';p.min=top>spend?rem/(top-spend):null;}else if(p.need>top)p.st='both';else p.st='rate';
if((p.st=='rate'||p.st=='both')&&(p.st=='both'?gr:p.need)>lim)p.every=cap*3600/(p.st=='both'?gr:p.need);return p;}
function goalSort(a,b){return a.c/a.d-b.c/b.d||b.d-a.d||(a.n<b.n?-1:a.n>b.n?1:0);}
/* 現在先花錢升級：從回本最快的開始一個一個加，找出最早達成的做法（best）和剛好趕上期限的最少花費（hit） */
function goalInvest(have,other,target,rate,cap,up,every,spend,left,opts){var lim=every?cap*3600/every:cap*60,u=up===null?1:up,rem=target-have,n0=Math.min(rate,lim)*u-spend,r={t0:n0>0?rem/n0:null,best:null,hit:null},C=0,O=0,G=0,cnt=[],bt=r.t0===null?1e18:r.t0,os=opts.slice().sort(goalSort);
for(var k=0;k<os.length;k++){var o=os[k],i=0;while(i<Math.min(o.q,2000)&&rate+G<lim&&C+o.c<=have&&(other===null||O+o.o<=other)){i++;C+=o.c;O+=o.o;G+=o.d;var net=Math.min(rate+G,lim)*u-spend;if(net<=0)continue;var t=(rem+C)/net,b=t<bt-1e-9,h=!r.hit&&left!==null&&t<=left;if(!b&&!h)continue;
var x={t:t,c:C,o:O,g:G,back:C/net,pass:n0>0&&net>n0?C/(net-n0):null,k:k,i:i};if(b){bt=t;r.best=x;}if(h)r.hit=x;}cnt.push(i);}
[r.best,r.hit].forEach(function(x){if(x){x.items=[];for(var k=0;k<=x.k;k++){var n=k<x.k?cnt[k]:x.i;if(n)x.items.push([os[k].n,n,os[k].c*n,os[k].d*n]);}}});return r;}
function goalUpLines(nm,onm,rate,r,left,now,any){var F=goalFmt,late=left!==null&&left>0&&(r.t0===null||r.t0>left),x=late&&r.hit?r.hit:r.best;if(!any)return ['🚀 想更快：在「升級清單」填可以做幾個，會算要花多少、多久回本'];
if(!x)return ['🚀 清單裡的升級，現在買不起或達成前回不了本，直接存比較快'];
var L=[(late?r.hit?'🚀 要趕上期限：':'🚀 清單裡的升級做了還是趕不上期限，最快的做法：':'🚀 想更快：')+'產量升到 '+F(rate+x.g)+'／時（+'+F(x.g)+'），'+(x.c>0?'要花 '+F(x.c)+' '+nm:'不用花'+nm)+(x.o>0?'，另外要 '+F(x.o)+' '+onm:'')];
x.items.slice(0,5).forEach(function(a){L.push('　・'+a[0]+' ×'+a[1]+'：+'+F(a[3])+'／時，'+(a[2]>0?F(a[2])+' '+nm:'免費'));});if(x.items.length>5)L.push('　・還有 '+(x.items.length-5)+' 種，看升級清單');
if(x.c>0)L.push('💰 存款約 '+goalDur(x.back)+'回到升級前'+(x.pass!==null?'；約 '+goalDur(x.pass)+'回本，之後進度就超過不升級':''));
L.push('⏱ 升級後'+(x.t>87600?'要超過 10 年才會達成':'約 '+goalDur(x.t)+'後達成（'+goalAt(now,x.t)+'）'+(r.t0!==null&&r.t0<=87600&&r.t0-x.t>=1/60?'，提早 '+goalDur(r.t0-x.t):'')));return L;}
function goalLines(nm,have,target,rate,cap,up,every,spend,left,now,onm,other,opts){var F=goalFmt,p=goalPlan(have,target,rate,cap,up,every,spend,left),L=[];
L.push(nm+' '+F(have)+'／'+F(target)+'（'+Math.min(100,Math.floor(have/target*100+0.01))+'%）');if(p.rem<=0){L.push('🎉 已經達成！');return L;}
var r=goalInvest(have,other,target,rate,cap,up,every,spend,left,opts);
if(p.eta===null)L.push('⏱ 現在賺的不夠花，達不到');else L.push(p.eta>87600?'⏱ 照目前狀況要超過 10 年才會達成':'⏱ 照目前狀況約 '+goalDur(p.eta)+'後達成（'+goalAt(now,p.eta)+'）');
var a=[];if(p.full>=1)a.push('滿倉停產 −'+F(p.full));if(p.idle>=1)a.push('沒準時收 −'+F(p.idle));if(spend>=1)a.push('花費 −'+F(spend));
L.push('📉 每小時產出 '+F(rate)+(a.length?'，扣掉'+a.join('、')+' → 實際 '+(p.net<0?'−':'+')+F(Math.abs(p.net)):''));
if(up===null)L.push('（收成紀錄還不夠，先當作都準時收）');
if(p.etaBest!==null&&p.etaBest<=87600&&(p.eta===null||p.etaBest<p.eta*0.95))L.push('💡 一直準時收的話約 '+goalDur(p.etaBest)+'就會達成');
if(p.st=='late')L.push('📅 期限已經過了，請重新設定期限');
else if(left!==null){var h='📅 期限 '+goalAt(now,left)+'（剩 '+goalDur(left)+'）：',up2=function(x){return F(x)+'／時（現在 '+F(rate)+'，還差 '+F(x-rate)+'）';};
if(p.st=='ok')L.push(h+'✅ 來得及，會提早 '+goalDur(left-p.eta));
else if(p.st=='tidy')L.push(h+'⚠️ 現在這樣來不及，但產量夠了：一直準時收（開聰明間隔、不要中斷）就來得及');
else if(r.hit)L.push(h+'❌ 照現在的產量來不及，升級就來得及');
else if(p.st=='rate')L.push(h+'❌ 來不及，產量至少要 '+up2(p.need)+(p.u<0.97&&p.gross>rate?'；一直準時收的話 '+F(p.gross)+'／時就夠':''));
else if(p.st=='both')L.push(h+'❌ 來不及，產量至少要 '+up2(p.gross)+'，而且要一直準時收');
else L.push(h+'❌ 辦不到：倉庫最多放 '+F(cap)+'，產量再高也收不了那麼快'+(p.min?'，期限至少要 '+goalDur(p.min):''));
if(p.every&&!r.hit)L.push('⏲ 收成間隔也要縮到 '+Math.floor(p.every)+' 秒以內（或開聰明間隔）');}
return L.concat(goalUpLines(nm,onm,rate,r,left,now,opts.length>0));}
/*goal-end*/
function goalShow(){var g=c.goal,out=q('data-go2'),bar=q('data-gp');bar.style.display=g?'':'none';if(!g){out.textContent=G.msg;return;}
var nm=g.k=='mat'?'建材':'金幣',r=resInfo(nm),h=resNow(nm);if(!r||h===null){out.textContent='讀不到'+nm+'，進到遊戲畫面就會開始算';return;}
var now=Date.now()/1000,ev=t&&!(c.smart&&c.mode=='auto')?c.iv:null,sp=(g.k=='gold'?buyPerHour():0)+(g.x||0),up=goalUp(glRows().map(function(r){return r[0]/1000;}),r.rate,r.cap,ev,now);
bar.firstChild.style.width=Math.min(100,h/g.t*100)+'%';out.innerHTML='';goalLines(nm,h,g.t,r.rate,r.cap,up,ev,sp,g.dl?(g.dl/1000-now)/3600:null,now,g.k=='mat'?'金幣':'建材',resNow(g.k=='mat'?'金幣':'建材'),upOpts(g.k)).forEach(function(x){var d=document.createElement('div');d.textContent=x;out.appendChild(d);});
if(h>=g.t&&!g.done){g.done=true;save();notify('🎉 目標達成',nm+'已經存到 '+goalFmt(g.t)+' 了！');}}
var G={msg:'設定想存到多少，會算出多久達成',ext:false};
q('data-lt').onclick=function(){var b=q('data-lb'),o=b.style.display=='none';b.style.display=o?'':'none';q('data-la').innerHTML=o?'&#9652;':'&#9662;';logShow();};
setTimeout(appLog,3000);setInterval(function(){appLog();logShow();},30000);
function upList(){var l=q('data-ul');if(q('data-ub').style.display=='none'||l.contains(document.activeElement))return;var top=l.scrollTop,k=q('data-gk').value,a=upOpts(k,true);l.innerHTML='';
a.forEach(function(o){var d=document.createElement('label');d.style.cssText='display:flex;align-items:center;gap:5px;line-height:1.4;margin:3px 0';var t=document.createElement('span');t.style.flex='1';t.textContent=o.n;var s=document.createElement('div');s.style.opacity='.65';s.textContent=(o.c?goalFmt(o.c):'免費')+' → +'+goalFmt(o.d)+'／時'+(o.c?'，'+goalDur(o.c/o.d)+'回本':'');t.appendChild(s);
var i=document.createElement('input');i.type='number';i.min=0;i.value=o.q;i.style.cssText='width:48px;font-size:13px';i.onchange=function(){var v=Math.min(2000,Math.max(0,Math.floor(+i.value||0)));i.value=v;c.up[o.n][6]=v;save();goalShow();};d.appendChild(t);d.appendChild(i);l.appendChild(d);});l.scrollTop=top;}
(function(){var g=c.goal,gk=q('data-gk'),gv=q('data-gv'),gd=q('data-gd'),gx=q('data-gx');
if(g){gk.value=g.k;gv.value=goalFmt(g.t);gx.value=g.x||'';if(g.dl)gd.value=new Date(g.dl-new Date(g.dl).getTimezoneOffset()*6e4).toISOString().slice(0,16);}
gk.onchange=upList;q('data-ut').onclick=function(){var b=q('data-ub'),o=b.style.display=='none';b.style.display=o?'':'none';q('data-ua').innerHTML=o?'&#9652;':'&#9662;';upList();};
q('data-gt').onclick=function(){var b=q('data-gb'),o=b.style.display=='none';b.style.display=o?'':'none';q('data-ga').innerHTML=o?'&#9652;':'&#9662;';if(o)goalShow();};
q('data-gs').onclick=function(){var n=goalNum(gv.value),x=gx.value.trim()?goalNum(gx.value):{v:0},out=q('data-go2');if(!n||!(n.v>0)||!x){out.textContent='請填數字，例如 1000000、1M、50萬';return;}
if(n.add){var h=resNow(gk.value=='mat'?'建材':'金幣');if(h===null){out.textContent='讀不到現在有多少，請直接填要存到多少';return;}n.v+=h;}
var dl=gd.value?new Date(gd.value).getTime():0;if(gd.validity.badInput||dl!==dl){out.textContent='期限沒有填完整：年、月、日、時間都要填，或整個清空';return;}if(dl&&dl<=Date.now()){out.textContent='期限要選現在之後的時間';return;}c.goal={k:gk.value,t:n.v,x:x.v,dl:dl,done:false};save();gv.value=goalFmt(n.v);goalShow();};
q('data-gc').onclick=function(){c.goal=null;save();gv.value=gd.value=gx.value='';goalShow();};
setTimeout(goalShow,3000);setInterval(function(){try{if(c.goal)goalShow();}catch(e){}},5000);})();
/* 喚醒：擴充功能每 30 秒叫一次，把被背景節流拖延的工作補做 */
function wake(){var now=Date.now();p.setAttribute('data-last-tick',String(now));
if(t&&t!==-1&&next&&now>=next+1000)arm(doClick());
if(B.on&&!B.busy&&B.at&&now>=B.at+1000){clearTimeout(B.t);buyRun().then(bsched);}
if(c.cl&&!X.busy&&X.at&&now>=X.at+1000){clearTimeout(X.t);claimAll().then(clSched);}
checkEnergy();}
function mini(){var on=!!t||B.on||c.cl;q('data-ms').textContent=c.min?(on?'🟢':'⚪'):'';}
setInterval(mini,1000);
if(c.closed){c.closed=false;c.min=true;}  /* 關掉後重新載入：只顯示收起的小條，不擋畫面 */
setMin(!!c.min);mini();
window.__crac={busy:function(){return B.busy||X.busy;},syncErr:function(e){if(G.err!==e){G.err=e;logShow();}},spend:buyPerHour,ups:function(){return c.up;},logReq:function(){G.ext=true;return logReq();},logGot:logGot,show:function(){c.closed=false;p.style.display='';setMin(false);place();showMk();},stop:function(){stop();bstop();},tick:wake,
ensureHarvest:function(){if(t)return;c.mode='auto';for(var j=0;j<rs.length;j++)rs[j].checked=rs[j].value=='auto';start();},
stopHarvest:function(){if(t)stop();}};
})();
