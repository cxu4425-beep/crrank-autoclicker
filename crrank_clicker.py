# -*- coding: utf-8 -*-
"""CR Rank 自動收成器 - 單一 exe：電腦定點連點 + 手機（書籤/腳本 + 遙控）"""
import base64
import ctypes
import json
import os
import random
import re
import secrets
import socket
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import filedialog, messagebox, ttk

APP_NAME = "CR Rank 自動收成器"
APP_VERSION = "2.9.3"
REPO = "cxu4425-beep/crrank-autoclicker"
GAME_URL = "https://crrank.xpgs25.com/game"

# ---------- DPI：讓座標和實際螢幕像素一致 ----------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

user32 = ctypes.windll.user32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_F8, VK_F9, VK_F10 = 0x77, 0x78, 0x79
CLICK_LOCK = threading.Lock()  # 收成連點和自動購買不會同時點
HALT = [0]  # 按一次緊急停止就 +1；做到一半的動作看到數字變了就馬上收手
_SELF_INPUT = {"start": 0.0, "end": 0.0, "user": 0.0}  # 這個程式自己送出的滑鼠鍵盤（算「你多久沒動」時要扣掉）


class self_input:
    """包住自己送出的點擊／按鍵，user_idle() 才不會把它當成你在用電腦。"""
    def __enter__(self):
        now = time.time()
        _SELF_INPUT["user"] = now - user_idle()
        _SELF_INPUT["start"] = now

    def __exit__(self, *a):
        _SELF_INPUT["end"] = time.time()


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_cursor():
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def click_at(x, y, restore=True):
    with CLICK_LOCK, self_input():
        old = get_cursor()
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.03)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if restore:
            time.sleep(0.03)
            user32.SetCursorPos(*old)


MOUSEEVENTF_WHEEL = 0x0800


def scroll_at(x, y, down=True, notches=3, restore=True):
    """把滑鼠移到 (x, y) 轉滾輪；down=True 往下捲。"""
    with CLICK_LOCK, self_input():
        old = get_cursor()
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
        delta = -120 if down else 120
        for _ in range(max(1, int(notches))):
            user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
            time.sleep(0.06)
        if restore:
            time.sleep(0.03)
            user32.SetCursorPos(*old)


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


SETTINGS_FILE = os.path.join(app_dir(), "crrank_clicker_settings.json")
DEFAULTS = {"x": 0, "y": 0, "interval": 60, "unit": "秒", "jitter": 0,
            "limit": 0, "restore": True, "click_now": True, "port": 8765,
            "buy_mode": "restock", "buy_every": 30, "buy_offset": 10, "buy_now": True,
            "buy_slot": 0, "buy_rotate": False, "auto_rate": True, "remote_on": True, "remote_click": True,
            "auto_find": True, "idle_on": True, "idle_sec": 5,
            "alert_on": True, "alert_local": True, "alert_webhook": "", "alert_ntfy": "",
            "sched_on": False, "sched_from": "08:00", "sched_to": "24:00", "sched_mode": "pause", "sched_slow": 60,
            "budget_on": False, "budget_keep": 0, "budget_max": 0,
            "tray_close": False, "auto_open": True, "auto_update": True,
            "acct_single": True, "acct_ctl": True,
            "retry_on": True, "retry_n": 2, "img_find": True, "btn_img": "", "fix_on": True, "fix_reload": True,
            "alert_after": 3, "panic_key": "F7", "profile": 0,
            "goal_res": "gold", "goal_target": 0, "goal_deadline": 0, "goal_spend": 0, "goal_done": False}
NUM_SLOTS = 3


def default_slots():
    return [{"name": f"存檔{i + 1}", "steps": []} for i in range(NUM_SLOTS)]


def step_action(st):
    """步驟在列表上顯示的動作文字"""
    if st.get("type") == "scroll":
        return f"滾動{'↓' if st.get('dir', 'down') == 'down' else '↑'}{st.get('amount', 3)}格"
    return "點擊"
UNIT_SEC = {"秒": 1, "分": 60, "時": 3600}
RESTOCK_SEC = 300  # 商店每 5 分鐘（:00、:05、:10…）全服補貨

# 購買範本：(步驟名稱, 點幾次, 點完等幾秒)
BUY_TEMPLATE = [("打開「物品」", 1, 1.2), ("點「商店」分頁", 1, 1.0), ("點商品分類（道具／地形）", 1, 1.0),
                ("點商品的「購買」", 3, 1.0), ("關閉商店 ×", 1, 0.5)]


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    # 存檔：舊版的 buy_steps 搬到「存檔1」
    slots = s.get("buy_slots")
    if not isinstance(slots, list) or not slots:
        slots = default_slots()
        if s.get("buy_steps"):
            slots[0]["steps"] = s["buy_steps"]
    while len(slots) < NUM_SLOTS:
        slots.append({"name": f"存檔{len(slots) + 1}", "steps": []})
    s["buy_slots"] = slots
    s.pop("buy_steps", None)
    if not (0 <= int(s.get("buy_slot", 0)) < len(slots)):
        s["buy_slot"] = 0
    ps = s.get("profiles")
    if not isinstance(ps, list) or not ps or not all(isinstance(p, dict) and isinstance(p.get("data"), dict) and p.get("name") for p in ps):
        s["profiles"] = [{"name": "主要", "data": {}}]  # 目前這組的內容就是上面的設定，切換時才存進去
    if not isinstance(s.get("profile"), int) or not 0 <= s["profile"] < len(s["profiles"]):
        s["profile"] = 0
    return s


_SAVE_LOCK = threading.Lock()


def save_settings(s):
    """先寫到暫存檔再換掉，好幾個執行緒同時存也不會把設定檔寫壞。"""
    try:
        with _SAVE_LOCK:
            data = json.dumps(s, ensure_ascii=False, indent=2)
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, SETTINGS_FILE)
    except Exception:
        pass


# ---------- 手機用的網頁腳本（在網頁裡直接點按鈕） ----------
# 🏁 目標用的升級清單，還沒讀到遊戲內容時先用這些（2026-12 遊戲上看到的；升到下一級的價格是上一級的 1.65 倍）。
# 名稱: [金幣, 建材, 每小時多幾金幣, 每小時多幾建材, 預設做幾個, 種類]；商店的預設 0 個，看到庫存才會填
GOAL_OPTS = {
    "農田 Lv1→2": [66, 0, 8, 0, 10, "up"], "農田 Lv2→3": [109, 0, 8, 0, 10, "up"],
    "農田 Lv3→4": [180, 0, 8, 0, 10, "up"], "農田 Lv4→5": [296, 0, 8, 0, 10, "up"],
    "伐木場 Lv2→3": [109, 0, 1, 5, 0, "up"], "伐木場 Lv3→4": [180, 0, 1, 5, 0, "up"], "城鎮 Lv3→4": [359, 180, 5, 0, 0, "up"],
    "淘金棚 Lv1→2": [2470, 330, 20, 10, 0, "up"], "101 第三節 Lv2→3": [817, 599, 4, 0, 0, "up"],
    "花田": [120, 0, 5, 0, 0, "shop"], "竹林": [100, 30, 0, 5, 0, "shop"], "綠洲": [220, 60, 6, 0, 0, "shop"],
    "水晶礦脈": [400, 250, 4, 10, 0, "shop"], "黃金麥田": [3000, 0, 18, 0, 0, "shop"], "金沙丘": [3000, 0, 15, 0, 0, "shop"],
    "黃金森林": [6000, 0, 30, 0, 0, "shop"], "金礦脈": [6000, 0, 10, 36, 0, "shop"], "黃金神殿遺址": [15000, 0, 60, 0, 0, "shop"],
    "彩虹聖地": [2400, 1500, 10, 0, 0, "shop"], "帝國王座": [40000, 0, 150, 0, 0, "shop"],
}
MOBILE_JS = r"""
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
'<span style="flex:1;white-space:nowrap">&#9776; 自動收成 <span data-ms style="font-size:12px"></span> <span data-vl style="font-weight:normal;font-size:11px;opacity:.6">v__VER__</span></span>'+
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
if(!c.up||typeof c.up!='object')c.up=__OPTS__;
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
"""


MOBILE_JS = MOBILE_JS.replace("__VER__", APP_VERSION).replace("__OPTS__", json.dumps(GOAL_OPTS, ensure_ascii=False, separators=(",", ":")))


def minify_js(js):
    return "".join(line.strip() for line in js.strip().splitlines())


def bookmarklet():
    return "javascript:" + urllib.parse.quote(minify_js(MOBILE_JS), safe="()';,/=+:!*.-_~[]{}?&<>|@$^`\"")


def userscript():
    return ("// ==UserScript==\n// @name         CR Rank 自動收成\n// @namespace    crrank-auto-harvest\n"
            "// @version      1.0\n// @description  定時點擊知識領土的「收成」按鈕，可自訂間隔與位置\n"
            "// @match        https://crrank.xpgs25.com/*\n// @grant        none\n// @run-at       document-idle\n"
            "// ==/UserScript==\n" + MOBILE_JS.strip() + "\n")


# ---------- 手機網頁 ----------
PHONE_HTML = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>自動收成 · 手機</title>
<style>
body{font-family:sans-serif;background:#141722;color:#eee;margin:0;padding:16px;line-height:1.6}
h1{font-size:20px;margin:0 0 12px}h2{font-size:17px;margin:22px 0 8px;color:#ffc93c}
.card{background:#1f2433;border-radius:12px;padding:14px;margin-bottom:12px}
button{font-size:16px;padding:10px 14px;border:0;border-radius:8px;background:#ffc93c;color:#222;font-weight:bold;margin:4px 4px 4px 0}
button.red{background:#ff6b6b}textarea{width:100%;height:90px;font-size:11px;box-sizing:border-box}
input,select{font-size:16px;padding:6px;width:90px}ol{padding-left:20px}a{color:#7cc4ff}
#st{font-size:14px;opacity:.9}
details{background:#262c3e;border-radius:10px;padding:8px 12px;margin:10px 0}
summary{font-weight:bold;font-size:16px;cursor:pointer;padding:4px 0}
.step{display:flex;gap:10px;margin:12px 0;align-items:flex-start}
.n{flex:none;width:26px;height:26px;border-radius:50%;background:#ffc93c;color:#222;font-weight:bold;text-align:center;line-height:26px}
.mock{background:#f2f2f7;color:#222;border-radius:12px;padding:8px 10px;margin-top:6px;font-size:13px}
.bar{display:flex;justify-content:space-around;align-items:center;background:#fff;border-radius:10px;padding:6px 0;margin-top:6px}
.bar svg{width:24px;height:24px;stroke:#007aff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.hl{outline:3px solid #ff9f0a;outline-offset:3px;border-radius:6px}
.row{display:flex;justify-content:space-between;background:#fff;border-radius:8px;padding:7px 10px;margin-top:4px}
.blue{color:#007aff}.k{background:#ffc93c33;border-radius:4px;padding:0 4px;color:#ffd66b}
.mock .k{color:#b06d00;background:#ffc93c55}
</style></head><body>
<h1>CR Rank 自動收成 · 手機</h1>
<h2>方法一：在手機瀏覽器裡自動點（推薦）</h2>
<div class="card">
<p>先按這個按鈕複製書籤碼，再照你的手機選下面的教學：</p>
<button onclick="cp()">📋 複製書籤碼</button>
<textarea id="bm" readonly>__BM__</textarea>

<details id="ios"><summary>🍎 iPhone / iPad（Safari）教學</summary>
<div class="step"><div class="n">1</div><div>按上面的 <span class="k">📋 複製書籤碼</span>。如果跳出「請手動複製」，就長按文字框 → 全選 → 拷貝。</div></div>
<div class="step"><div class="n">2</div><div>在 Safari 開著這一頁，點下方的 <b>分享</b> 按鈕，選 <b>加入書籤</b> → 右上角 <b>儲存</b>。
<div class="mock">Safari 下方工具列
<div class="bar"><svg viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></svg><svg viewBox="0 0 24 24"><path d="M9 18l6-6-6-6"/></svg>
<span class="hl"><svg viewBox="0 0 24 24"><path d="M12 3v12M8 7l4-4 4 4M5 11v9h14v-9"/></svg></span>
<svg viewBox="0 0 24 24"><path d="M3 5h7a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H3zM21 5h-7a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h7z"/></svg>
<svg viewBox="0 0 24 24"><rect x="4" y="4" width="12" height="12" rx="2"/><path d="M8 20h10a2 2 0 0 0 2-2V8"/></svg></div>
<div class="row"><span>加入書籤</span><span class="blue">📖</span></div></div></div></div>
<div class="step"><div class="n">3</div><div>點 <b>書籤</b> 按鈕（打開的書）→ 右下角 <b>編輯</b> → 點剛剛新增的那個書籤。
<div class="mock"><div class="bar"><svg viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></svg><svg viewBox="0 0 24 24"><path d="M9 18l6-6-6-6"/></svg>
<svg viewBox="0 0 24 24"><path d="M12 3v12M8 7l4-4 4 4M5 11v9h14v-9"/></svg>
<span class="hl"><svg viewBox="0 0 24 24"><path d="M3 5h7a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H3zM21 5h-7a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h7z"/></svg></span>
<svg viewBox="0 0 24 24"><rect x="4" y="4" width="12" height="12" rx="2"/><path d="M8 20h10a2 2 0 0 0 2-2V8"/></svg></div>
<div class="row"><span>自動收成 · 手機</span><span class="blue">›</span></div>
<div style="text-align:right;margin-top:4px" class="blue"><span class="hl">編輯</span></div></div></div></div>
<div class="step"><div class="n">4</div><div>把<b>名稱</b>改成 <span class="k">收成</span>；把<b>網址</b>那一格<b>全部刪掉</b>，長按 → <b>貼上</b>剛剛複製的書籤碼（開頭是 <span class="k">javascript:</span>）→ 完成。
<div class="mock"><div class="row"><span>收成</span></div><div class="row" style="color:#888">javascript:(function(){if(window.__crac…</div></div></div></div>
<div class="step"><div class="n">5</div><div>打開 <a href="https://crrank.xpgs25.com/game" target="_blank">知識領土遊戲頁</a> 並登入 → 點 <b>書籤</b> 按鈕 → 點 <span class="k">收成</span>，畫面左上就會出現「自動收成」面板。設定間隔、選「自動找收成按鈕」或「點自訂位置」，按 <b>開始</b>。</div></div>
<div class="step"><div class="n">6</div><div><b>重要：</b>iPhone 鎖定畫面或切到別的 App 時，Safari 會暫停計時。請到 <b>設定 → 螢幕顯示與亮度 → 自動鎖定 → 永不</b>，並讓遊戲分頁停在畫面上（可以把亮度調低省電）。</div></div>
<p style="font-size:13px;opacity:.85"><b>想要每次進遊戲自動出現面板？</b>到 App Store 安裝免費的「<b>Userscripts</b>」→ 到 設定 → App → Safari → 延伸功能（舊版 iOS：設定 → Safari → 延伸功能）開啟 Userscripts，並允許所有網站 → 用 Safari 開
<a href="/crrank.user.js">使用者腳本</a> → 點網址列旁的 <b>ᴀA</b> / 拼圖按鈕 → Userscripts → <b>安裝</b>。</p>
</details>

<details id="android"><summary>🤖 Android（Chrome）教學</summary>
<div class="step"><div class="n">1</div><div>按上面的 <span class="k">📋 複製書籤碼</span>。</div></div>
<div class="step"><div class="n">2</div><div>點右上角 <b>⋮</b> → <b>☆</b> 把這頁加入書籤 → 點下方出現的 <b>編輯</b>，名稱改成 <span class="k">收成</span>，網址整個換成剛複製的內容。</div></div>
<div class="step"><div class="n">3</div><div>打開 <a href="https://crrank.xpgs25.com/game" target="_blank">知識領土遊戲頁</a> 並登入 → 在<b>網址列輸入「收成」</b>，點選下面出現的書籤那一項，面板就會出現。</div></div>
<p style="font-size:13px;opacity:.85">也可以安裝 Android App（GitHub Release 的 CRRank-AutoHarvest.apk），或在 Firefox／Kiwi／Edge 裝 Tampermonkey 後安裝
<a href="/crrank.user.js">使用者腳本</a>。手機請保持螢幕亮著、遊戲分頁在前景。</p>
</details>
</div>
<h2>方法二：用手機遙控電腦連點</h2>
<div class="card">
<div id="st">讀取中…</div>
<p>間隔 <input id="iv" type="number" min="1"> <select id="un"><option>秒</option><option>分</option><option>時</option></select>
<button onclick="api('set?interval='+iv.value+'&unit='+encodeURIComponent(un.value))">套用</button></p>
<button onclick="api('start')">開始</button><button class="red" onclick="api('stop')">停止</button>
<button onclick="api('once')">立即點一次</button>
</div>
<script>
var T='__TOKEN__';
(function(){var ua=navigator.userAgent,ios=/iPhone|iPad|iPod/.test(ua)||(/Macintosh/.test(ua)&&navigator.maxTouchPoints>1);
document.getElementById(ios?'ios':(/Android/.test(ua)?'android':'ios')).open=true;})();
function cp(){var t=document.getElementById('bm');t.removeAttribute('readonly');t.contentEditable=true;t.focus();
var r=document.createRange();r.selectNodeContents(t);var s=window.getSelection();s.removeAllRanges();s.addRange(r);
t.select();t.setSelectionRange(0,t.value.length);
var ok=false;try{ok=document.execCommand('copy');}catch(e){}
t.setAttribute('readonly','');t.contentEditable=false;t.blur();
if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t.value);ok=true;}
alert(ok?'已複製！請照下面的教學新增書籤並貼到網址欄。':'請長按文字框 → 全選 → 拷貝');}
var first=true;
function show(s){document.getElementById('st').innerHTML=(s.running?'<b style="color:#7f7">執行中</b>':'<b>已停止</b>')+
' · 位置 ('+s.x+', '+s.y+') · 已點 '+s.count+' 次'+(s.running?' · 下次 '+s.next_in+' 秒':'');
if(first){iv.value=s.interval;un.value=s.unit;first=false;}}
function api(p){fetch('/api/'+p+(p.indexOf('?')<0?'?':'&')+'t='+T).then(function(r){return r.json()}).then(show).catch(function(){
document.getElementById('st').textContent='連不到電腦（確認電腦程式開著、在同一個 Wi-Fi）';});}
api('status');setInterval(function(){api('status')},2000);
</script></body></html>"""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


class Clicker:
    def __init__(self, settings):
        self.s = settings
        self.running = False
        self.count = 0
        self.next_at = 0.0
        self.stop_evt = threading.Event()
        self.thread = None
        self.lock = threading.Lock()
        self.on_change = lambda: None
        self.smart_fn = None      # (after_click, stop_evt) -> 到快滿還有幾秒或 None
        self.click_fn = None      # (stop_evt 或 None) -> "ok" 或沒點成的原因
        self.post_fn = None       # (點擊時間, stop_evt)：點完讀「領取產出」、記錄
        self.gate_fn = None       # (stop_evt) -> False 代表被停止（休息時段在這裡等）
        self.retry_fn = None      # (原因) -> 沒點成時多久後再試
        self.adjust_fn = None     # (秒) -> 依時段調整後的秒數

    def interval_sec(self):
        return max(0.1, float(self.s["interval"]) * UNIT_SEC.get(self.s["unit"], 1))

    def start(self):
        with self.lock:
            if self.running:
                return
            self.running = True
            self.stop_evt = threading.Event()  # 每次開始都用新的：上一輪還卡在讀取時也會乖乖結束
            self.thread = threading.Thread(target=self._loop, args=(self.stop_evt,), daemon=True)
            self.thread.start()
        self.on_change()

    def stop(self):
        with self.lock:
            self.running = False
            self.stop_evt.set()
        self.on_change()

    def once(self, evt=None):
        """點一次收成。evt＝自動連點那一輪的停止事件；None＝手動點（不用等使用者停手）。
        回傳 "ok" 或沒點成的原因。"""
        if self.click_fn:
            res = self.click_fn(evt)
        else:
            click_at(self.s["x"], self.s["y"], self.s["restore"])
            res = "ok"
        if res == "ok":
            self.count += 1
        return res

    def _sleep(self, evt, sec):
        """等 sec 秒；中途被停止回傳 True。"""
        self.next_at = time.time() + sec
        return evt.wait(max(0, sec))

    def _loop(self, evt):
        done = 0
        if not self.s.get("click_now", True):
            if self._sleep(evt, self._wait(evt=evt)):
                return
        while not evt.is_set():
            if self.gate_fn and not self.gate_fn(evt):
                return
            res = self.once(evt)
            t_click = time.time()
            if evt.is_set():
                return
            if res != "ok":  # 沒點成（遊戲被擋住、沒開…）→ 等一下再試
                if self._sleep(evt, self.retry_fn(res) if self.retry_fn else self.interval_sec()):
                    return
                continue
            done += 1
            self.next_at = t_click + self.interval_sec()  # 讀遊戲畫面時先顯示原本的間隔
            if self.post_fn:
                self.post_fn(t_click, evt)
                if evt.is_set():
                    return
            lim = int(self.s.get("limit") or 0)
            if lim and done >= lim:
                self.running = False
                self.on_change()
                return
            w = self._wait(after_click=True, evt=evt, t_click=t_click)
            if evt.is_set() or self._sleep(evt, w):
                return

    def _wait(self, after_click=False, evt=None, t_click=None):
        j = float(self.s.get("jitter") or 0)
        base = None
        if self.s.get("auto_rate") and self.smart_fn:
            base = self.smart_fn(after_click, evt or self.stop_evt)  # 自動判斷：讀遊戲畫面算出快滿前的時間
        if base is None:
            base = self.interval_sec() - (time.time() - t_click if t_click else 0)
        w = max(0.1, base + (random.uniform(-j, j) if j else 0))
        return self.adjust_fn(w) if self.adjust_fn else w

    def status(self):
        return {"running": self.running, "count": self.count, "x": self.s["x"], "y": self.s["y"],
                "interval": self.s["interval"], "unit": self.s["unit"],
                "next_in": max(0, int(round(self.next_at - time.time()))) if self.running else 0}


class BuyRunner:
    """自動購買：照順序點擊步驟（打開物品→商店→分類→購買→關閉），在每次補貨後或每 N 分鐘執行。"""

    def __init__(self, settings):
        self.s = settings
        self.running = False
        self.busy = False
        self.runs = 0
        self.next_at = 0.0
        self.log = ""
        self.stop_evt = threading.Event()
        self.thread = None
        self.on_change = lambda: None
        self.gate_fn = None   # () -> False 代表現在是休息時段
        self.gold_fn = None   # () -> 目前金幣（保守值）或 None
        self.alert_fn = None  # (原因)：預算擋下來時通知
        self.hold_fn = None   # () -> True 代表遊戲正在重新整理，先等一下

    @staticmethod
    def nap(sec, gen):
        """等 sec 秒；中途按了緊急停止就回傳 True。"""
        end = time.time() + sec
        while HALT[0] == gen:
            left = end - time.time()
            if left <= 0:
                return False
            time.sleep(min(0.1, left))
        return True

    def next_time(self):
        now = time.time()
        if self.s.get("buy_mode") == "restock":
            base = (int(now) // RESTOCK_SEC + 1) * RESTOCK_SEC
            return base + float(self.s.get("buy_offset") or 0)
        return now + max(1.0, float(self.s.get("buy_every") or 30)) * 60

    def run_once(self, check_stop=False):
        if self.busy:
            return
        if check_stop and self.gate_fn and not self.gate_fn():
            self.log = "休息時段，先不買"
            self.on_change()
            return
        slots = self.s.get("buy_slots") or []

        def ready(sl):
            return [st for st in sl.get("steps", []) if st.get("x") is not None]

        if self.s.get("buy_rotate"):  # 自動輪播：存檔1 做完接存檔2、存檔3…
            order = [sl for sl in slots if ready(sl)]
        else:
            cur = slots[int(self.s.get("buy_slot", 0))] if slots else {"steps": []}
            order = [cur] if ready(cur) else []
        if not order:
            self.log = "沒有設定好位置的步驟"
            self.on_change()
            return
        gen = HALT[0]
        self.busy = True
        self.on_change()
        restore = self.s.get("restore", True)
        try:
            done = []
            gold = self.gold_fn() if self.s.get("budget_on") and self.s.get("budget_keep") and self.gold_fn else None
            bud = Budget(self.s, gold)
            why = bud.blocked()
            if why:
                self.log = time.strftime("%H:%M:%S") + " " + why
                if self.alert_fn:
                    self.alert_fn(why)
                return
            end = time.time() + 120
            while self.hold_fn and self.hold_fn() and time.time() < end:
                if self.nap(0.5, gen):
                    break
            for sl in order:
                self.current = sl.get("name", "")
                self.on_change()
                for st in ready(sl):
                    times = max(1, int(st.get("times", 1)))
                    for i in range(times):
                        if HALT[0] != gen or (check_stop and self.stop_evt.is_set()):
                            self.log = "已緊急停止" if HALT[0] != gen else "已中途停止"
                            return
                        if not bud.allow(step_price(st)):
                            break  # 超過預算：這個商品不買了，後面的步驟（例如關閉商店）照做
                        if st.get("type") == "scroll":
                            scroll_at(st["x"], st["y"], st.get("dir", "down") == "down", st.get("amount", 3), restore)
                        else:
                            click_at(st["x"], st["y"], restore)
                        if i < times - 1:
                            self.nap(1.0, gen)
                    if self.nap(max(0.1, float(st.get("wait", 1.0))), gen):
                        self.log = "已緊急停止"
                        return
                done.append(sl.get("name", ""))
            self.runs += 1
            self.log = time.strftime("%H:%M:%S") + " 已執行 " + "→".join(done)
            if bud.on and bud.spent:
                self.log += f"（最多花 {int(bud.spent):,} 金幣）"
            if bud.why:
                self.log += f" · {bud.why}"
                if self.alert_fn:
                    self.alert_fn(bud.why)
        finally:
            self.busy = False
            self.on_change()

    def start(self):
        if self.running:
            return
        self.running = True
        self.stop_evt.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        self.on_change()

    def stop(self):
        self.running = False
        self.stop_evt.set()
        self.on_change()

    def _loop(self):
        if self.s.get("buy_now", True):
            self.run_once(True)
        while not self.stop_evt.is_set():
            self.next_at = self.next_time()
            self.on_change()
            if self.stop_evt.wait(max(0, self.next_at - time.time())):
                return
            self.run_once(True)

    def status(self):
        if self.busy:
            return f"購買中…（{getattr(self, 'current', '')}）"
        if not self.running:
            return "已停止" + (f" · {self.log}" if self.log else "")
        s = max(0, int(self.next_at - time.time()))
        return f"執行中 · 下次 {time.strftime('%H:%M:%S', time.localtime(self.next_at))}（{s // 60}:{s % 60:02d} 後）" \
               + f" · 已買 {self.runs} 輪"


def ver_tuple(v):
    import re
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def fetch_latest_release():
    import urllib.request
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"User-Agent": "CRRank-AutoHarvest", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def finish_update_if_requested():
    """自我更新的後半段：新版 exe 從暫存資料夾啟動，等舊程式關掉後把自己複製過去再重新開啟。"""
    import shutil
    import subprocess
    argv = sys.argv
    if "--finish-update" in argv:
        i = argv.index("--finish-update")
        target, pid = argv[i + 1], int(argv[i + 2])
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if h:
            ctypes.windll.kernel32.WaitForSingleObject(h, 30000)
            ctypes.windll.kernel32.CloseHandle(h)
        for _ in range(20):
            try:
                shutil.copy2(sys.executable, target)
                break
            except OSError:
                time.sleep(0.5)
        subprocess.Popen([target, "--cleanup", sys.executable, "--resume"])
        sys.exit(0)
    if "--cleanup" in argv:
        path = argv[argv.index("--cleanup") + 1]

        def rm():
            for _ in range(15):
                time.sleep(1)
                try:
                    os.remove(path)
                    return
                except OSError:
                    pass
        threading.Thread(target=rm, daemon=True).start()


def smart_interval_minutes(gold_rate, mat_rate, gold_cap=2000, mat_cap=1500, ratio=0.9):
    """依每小時產量算出「快滿（90%）之前」的收成間隔（分鐘）。"""
    hours = [cap * ratio / rate for cap, rate in ((gold_cap, gold_rate), (mat_cap, mat_rate)) if rate > 0]
    return max(1, int(min(hours) * 60)) if hours else None



# ---------- 自動判斷每小時產量：直接讀你開著的遊戲分頁（Windows 輔助功能介面，不用登入、不用擴充功能） ----------
_IACC = None


def _iaccessible():
    global _IACC
    if _IACC is None:
        from ctypes import POINTER, c_int
        from comtypes import BSTR, COMMETHOD, GUID, HRESULT, dispid
        from comtypes.automation import IDispatch, VARIANT

        class IAccessible(IDispatch):
            _iid_ = GUID("{618736E0-3C3D-11CF-810C-00AA00389B71}")
            _methods_ = [
                COMMETHOD([dispid(-5000), "hidden", "propget"], HRESULT, "accParent",
                          (["out", "retval"], POINTER(POINTER(IDispatch)), "p")),
                COMMETHOD([dispid(-5001), "hidden", "propget"], HRESULT, "accChildCount",
                          (["out", "retval"], POINTER(c_int), "p")),
                COMMETHOD([dispid(-5002), "hidden", "propget"], HRESULT, "accChild",
                          (["in"], VARIANT, "v"), (["out", "retval"], POINTER(POINTER(IDispatch)), "p")),
                COMMETHOD([dispid(-5003), "hidden", "propget"], HRESULT, "accName",
                          (["in", "optional"], VARIANT, "v"), (["out", "retval"], POINTER(BSTR), "p")),
                COMMETHOD([dispid(-5004), "hidden", "propget"], HRESULT, "accValue",
                          (["in", "optional"], VARIANT, "v"), (["out", "retval"], POINTER(BSTR), "p")),
                COMMETHOD([dispid(-5005), "hidden", "propget"], HRESULT, "accDescription",
                          (["in", "optional"], VARIANT, "v"), (["out", "retval"], POINTER(BSTR), "p")),
            ]
        _IACC = IAccessible
    return _IACC


def game_num(t):
    t = str(t).replace(",", "").strip()
    mul = 1
    if t[-1:] in ("k", "K"):
        mul, t = 1e3, t[:-1]
    elif t[-1:] in ("m", "M"):
        mul, t = 1e6, t[:-1]
    elif t[-1:] == "萬":
        mul, t = 1e4, t[:-1]
    return float(t) * mul


_RE_RATE = re.compile(r"(金幣|建材)・每小時產出\s*([\d,.]+[kKmM萬]?)(?:.*?累積到\s*([\d,.]+[kKmM萬]?))?")
_RE_PEND = re.compile(r"收成\s*\+\s*([\d,.]+[kKmM萬]?)\s*/\s*([\d,.]+[kKmM萬]?)")


def parse_game_texts(texts):
    """從畫面文字找出每小時產量、上限和還沒收成的數量。"""
    st = {}
    for t in texts:
        m = _RE_RATE.search(t)
        if m:
            key = "gold" if m.group(1) == "金幣" else "mat"
            cap = game_num(m.group(3)) if m.group(3) else (2000 if key == "gold" else 1500)
            st.setdefault(key, {"rate": game_num(m.group(2)), "cap": cap})
            continue
        m = _RE_PEND.search(t)
        if m and "pending" not in st:
            st["pending"] = (game_num(m.group(1)), game_num(m.group(2)))
    return st if ("gold" in st or "mat" in st) else None


BROWSER_EXES = ("chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe")


def _chromium_pages():
    """找所有 Chrome／Edge 視窗（含安裝成 App 的網頁），名字像知識領土的排前面。"""
    import ctypes.wintypes as wt
    k32 = ctypes.windll.kernel32
    found = []

    def cls_of(h):
        b = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, b, 64)
        return b.value

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def top(h, l):
        if cls_of(h) != "Chrome_WidgetWin_1" or not user32.IsWindowVisible(h):
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(h, title, 512)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        exe = ""
        hp = k32.OpenProcess(0x1000, 0, pid)
        if hp:
            buf, n = ctypes.create_unicode_buffer(300), wt.DWORD(300)
            if k32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n)):
                exe = os.path.basename(buf.value).lower()
            k32.CloseHandle(hp)
        if exe not in BROWSER_EXES:
            return True
        t = title.value
        mine = "自動收成器" in t or "crrank-autoclicker" in t or "遠端遙控" in t  # 這個工具自己的網頁，不是遊戲
        other = 2 if user32.IsIconic(h) else 1
        pri = other if mine else (0 if "知識領土" in t else (0.5 if "CR Rank" in t or "CR World" in t or "crrank.xpgs25.com" in t else other))
        found.append((pri, t, h))  # 直接讀整個視窗（Chrome 會自動打開網頁的輔助功能樹）
        return True

    user32.EnumWindows(top, 0)
    found = _only_target(found)
    found.sort(key=lambda f: f[0])
    return found


TARGET = {}  # 這組設定指定的遊戲視窗 {"win": {"hwnd": …, "rect": [左, 上, 右, 下]}}


def _only_target(found):
    """同時開好幾個遊戲視窗（不同帳號）時，只留下這組設定指定的那一個。
    Chrome 重開後視窗編號會變 → 用位置最接近的。"""
    win, games = TARGET.get("win"), [f for f in found if f[0] < 1]
    if not win or len(games) < 2:
        return found
    hit = next((f for f in games if f[2] == win.get("hwnd")), None)
    if hit is None:
        r0 = win.get("rect") or [0, 0, 0, 0]
        hit = min(games, key=lambda f: sum(abs(a - b) for a, b in zip(window_rect(f[2]), r0)))
    return [f if f[0] >= 1 or f is hit else (3,) + f[1:] for f in found]


def _acc_texts(hwnd, budget=4.0, limit=6000, full=False):
    from comtypes.automation import VARIANT
    IAcc = _iaccessible()
    oleacc = ctypes.oledll.oleacc
    p = ctypes.POINTER(IAcc)()
    oleacc.AccessibleObjectFromWindow(ctypes.c_void_p(hwnd), ctypes.c_long(-4), ctypes.byref(IAcc._iid_), ctypes.byref(p))
    out, end, stack = [], time.time() + budget, [p]
    me = VARIANT(0)
    while stack and len(out) < limit and time.time() < end:
        a = stack.pop()
        for get in ("accName", "accDescription"):
            try:
                v = getattr(a, get)(me)
                if v:
                    out.append(v)
            except Exception:
                pass
        try:
            n = a.accChildCount
        except Exception:
            n = 0
        if n:
            arr, got = (VARIANT * n)(), ctypes.c_long()
            try:
                oleacc.AccessibleChildren(a, 0, n, arr, ctypes.byref(got))
            except Exception:
                continue
            kids = []
            for i in range(got.value):
                v = arr[i].value
                if v is None or isinstance(v, int):
                    continue
                try:
                    kids.append(v.QueryInterface(IAcc))
                except Exception:
                    pass
            stack.extend(reversed(kids))  # 保持文件順序
        if not full and any("每小時產出" in t for t in out) and any(_RE_PEND.search(t) for t in out):
            break
    return out


def money_from_texts(texts):
    """從網頁內容讀目前的 (金幣, 建材)，是沒有縮寫的準確數字（例如 42,108）；讀不到回傳 None。"""
    out = []
    for key in ("金幣・每小時產出", "建材・每小時產出"):
        i = next((i for i, t in enumerate(texts) if key in t), None)
        v = None if i is None else next((t for t in texts[i + 1:i + 5] if re.fullmatch(r"\d{1,3}(,\d{3})*|\d+", t.strip())), None)
        if v is None:
            return None
        out.append(game_num(v))
    return tuple(out)


def read_money():
    """讀開著的遊戲現在有多少 (金幣, 建材)。只有 Chrome 讓外面讀網頁內容時才讀得到，否則 None。"""
    try:
        import comtypes
        comtypes.CoInitialize()
        for pri, t, h in _chromium_pages():
            if pri < 1 and not user32.IsIconic(ctypes.c_void_p(h)):
                got = money_from_texts(_acc_texts(h, budget=2.0))
                if got:
                    return got
    except Exception:
        pass
    return None


_IA2 = None


def wake_chrome(hwnd, deep=True):
    """叫 Chrome 打開網頁的輔助功能樹。

    Chrome（包含「在應用程式中開啟」的 App 視窗）平常會把它關著，偵測到輔助工具才打開，
    而且要等幾秒；閒置一陣子又會自己關掉。deep=False 只是輕輕問一下，讓它保持開著。"""
    global _IA2
    try:
        import comtypes
        from comtypes import GUID, IServiceProvider, IUnknown
        comtypes.CoInitialize()
        IAcc = _iaccessible()
        p = ctypes.POINTER(IAcc)()
        ctypes.oledll.oleacc.AccessibleObjectFromWindow(ctypes.c_void_p(hwnd), ctypes.c_long(-4),
                                                        ctypes.byref(IAcc._iid_), ctypes.byref(p))
        p.accChildCount
        if deep:
            if _IA2 is None:
                class IAccessible2(IUnknown):
                    _iid_ = GUID("{E89F726E-C4F4-4c19-BB19-B647D7FA8478}")
                    _methods_ = []
                _IA2 = IAccessible2
            try:  # 螢幕閱讀器會要 IAccessible2，Chrome 看到就會打開網頁內容
                p.QueryInterface(IServiceProvider).QueryService(IAcc._iid_, _IA2)
            except Exception:
                pass
    except Exception:
        pass


def chrome_keepalive():
    """每 20 秒左右呼叫：輕輕問一下遊戲視窗，Chrome 才不會把輔助功能樹關掉（之後讀取就是立即的）。"""
    try:
        for pri, title, hwnd in _chromium_pages():
            if pri < 1:
                wake_chrome(hwnd, deep=False)
    except Exception:
        pass


def read_game_state(patience=6):
    """讀取開著的知識領土分頁：每小時產量、上限、還沒收成的數量。找不到回傳 None。"""
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        return None

    def done(st, title):
        st["where"] = title
        st["at"] = time.time()
        return st

    pages = _chromium_pages()
    t_end = time.time() + 8
    for pri, title, hwnd in pages:
        if time.time() > t_end:
            break
        try:
            st = parse_game_texts(_acc_texts(hwnd, budget=4.0 if pri < 1 else 1.5))
        except Exception:
            st = None
        if st:
            return done(st, title)
    # 有知識領土／CR Rank 的視窗卻讀不到 → Chrome 的輔助功能樹關著：叫醒它，最多等 patience 秒
    cands = [(t, h) for pri, t, h in pages if pri < 1 and not user32.IsIconic(h)]
    if not cands or patience <= 0:
        return None
    for t, h in cands:
        wake_chrome(h)
    end = time.time() + patience
    while time.time() < end:
        time.sleep(1)
        for t, h in cands:
            try:
                st = parse_game_texts(_acc_texts(h, budget=2.0))
            except Exception:
                st = None
            if st:
                return done(st, t)
    return None


OCR_PS1 = r"""
param([string]$img)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($img)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$eng = $null
foreach ($t in @("zh-Hant-TW", "zh-TW", "zh-Hans-CN", "ja-JP")) { try { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language($t))) } catch {} ; if ($eng) { break } }
if (-not $eng) { exit 3 }
$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [Text.Encoding]::UTF8
foreach ($l in $res.Lines) { ($l.Words | ForEach-Object { $r = $_.BoundingRect; "{0}|{1}|{2}|{3}|{4}" -f [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height, $_.Text }) -join "`t" }
"""


def print_window(hwnd):
    """擷取視窗內容（被別的視窗蓋住也可以），回傳 PIL 圖片。"""
    from PIL import Image
    import ctypes.wintypes as wt
    gdi = ctypes.windll.gdi32
    r = wt.RECT()
    user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 50 or h < 50:
        return None
    vp = ctypes.c_void_p
    user32.GetWindowDC.restype = vp
    user32.GetWindowDC.argtypes = [vp]
    user32.ReleaseDC.argtypes = [vp, vp]
    user32.PrintWindow.argtypes = [vp, vp, ctypes.c_uint]
    gdi.CreateCompatibleDC.restype = vp
    gdi.CreateCompatibleDC.argtypes = [vp]
    gdi.CreateCompatibleBitmap.restype = vp
    gdi.CreateCompatibleBitmap.argtypes = [vp, ctypes.c_int, ctypes.c_int]
    gdi.SelectObject.restype = vp
    gdi.SelectObject.argtypes = [vp, vp]
    gdi.DeleteObject.argtypes = [vp]
    gdi.DeleteDC.argtypes = [vp]
    gdi.GetDIBits.argtypes = [vp, vp, ctypes.c_uint, ctypes.c_uint, vp, vp, ctypes.c_uint]
    hdc = user32.GetWindowDC(hwnd)
    if not hdc:
        return None
    mdc = gdi.CreateCompatibleDC(hdc)
    bmp = gdi.CreateCompatibleBitmap(hdc, w, h) if mdc else None
    if not bmp:
        if mdc:
            gdi.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)
        return None
    old = gdi.SelectObject(mdc, bmp)
    try:
        user32.PrintWindow(hwnd, mdc, 2)  # PW_RENDERFULLCONTENT

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                        ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                        ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                        ("biClrImportant", wt.DWORD)]
        bi = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).copy()
    finally:
        gdi.SelectObject(mdc, old)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)


def game_bar_visible(hwnd):
    """遊戲上方的資源列有沒有真的顯示在螢幕上（沒縮小、沒被別的視窗擋住）。
    被擋住的 Chrome 視窗不會重畫，擷取到的會是好幾分鐘前的舊數字，所以只讀看得到的。"""
    import ctypes.wintypes as wt
    try:
        if user32.IsIconic(ctypes.c_void_p(hwnd)):
            return False
        r = wt.RECT()
        user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if w < 200 or h < 150:
            return False
        user32.WindowFromPoint.restype = ctypes.c_void_p
        user32.WindowFromPoint.argtypes = [wt.POINT]
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        y = r.top + max(70, int(h * 0.06))
        me, hit = os.getpid(), False
        for fx in (0.15, 0.3, 0.45):
            top = user32.WindowFromPoint(wt.POINT(int(r.left + w * fx), y))
            root = user32.GetAncestor(top, 2) if top else None  # GA_ROOT
            if root == hwnd:
                hit = True
                continue
            pid = wt.DWORD()
            if root:
                user32.GetWindowThreadProcessId(ctypes.c_void_p(root), ctypes.byref(pid))
            if pid.value != me:  # 被別的程式擋住（自己這個程式的視窗不算，擷取時不會擋到）
                return False
        return hit
    except Exception:
        return False


def _ocr_ps1():
    import tempfile
    ps1 = os.path.join(tempfile.gettempdir(), "crrank_ocr.ps1")
    try:
        if not os.path.isfile(ps1) or open(ps1, encoding="utf-8-sig").read() != OCR_PS1:
            with open(ps1, "w", encoding="utf-8-sig") as f:
                f.write(OCR_PS1)
    except OSError:
        return None
    return ps1


def _ocr_norm(t):
    return t.replace(" ", "").replace("＋", "+").replace("十", "+").replace("／", "/")


def _ocr_lines(img):
    """用 Windows 內建的文字辨識讀一張圖，回傳 [一行的字 [(左, 上, 寬, 高, 文字)…]…]。"""
    import subprocess
    import tempfile
    ps1 = _ocr_ps1()
    if not ps1:
        return []
    png = None
    try:
        fd, png = tempfile.mkstemp(prefix="crrank_ocr_", suffix=".png")
        os.close(fd)
        img.save(png)
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, png],
                             capture_output=True, timeout=30, creationflags=0x08000000)  # 不跳出黑色視窗
        text = out.stdout.decode("utf-8", "replace")
    except Exception:
        return []
    finally:
        if png:
            try:
                os.remove(png)
            except OSError:
                pass
    lines = []
    for ln in text.splitlines():
        ws = []
        for w in ln.split("\t"):
            p = w.split("|", 4)
            if len(p) == 5:
                try:
                    ws.append((int(p[0]), int(p[1]), int(p[2]), int(p[3]), p[4]))
                except ValueError:
                    pass
        if ws:
            lines.append(ws)
    return lines


def _ocr_lines_2x(img):
    """放大兩倍再讀（螢幕縮放 100% 時字太小，直接讀會漏）。太寬就切成幾段疊起來，一次讀完再換算回原本的位置。"""
    from PIL import Image
    seg, lap = 1200, 240
    xs = [0]
    while xs[-1] + seg < img.width:
        xs.append(xs[-1] + seg - lap)
    gap = 12
    out = Image.new("RGB", (min(seg, img.width) * 2, len(xs) * (img.height * 2 + gap)))
    for i, x in enumerate(xs):
        p = img.crop((x, 0, min(img.width, x + seg), img.height)).convert("RGB")
        out.paste(p.resize((p.width * 2, p.height * 2), Image.LANCZOS), (0, i * (img.height * 2 + gap)))
    lines = []
    for ln in _ocr_lines(out):
        i = min(len(xs) - 1, ln[0][1] // (img.height * 2 + gap))
        lines.append([(xs[i] + w[0] // 2, (w[1] - i * (img.height * 2 + gap)) // 2, max(1, w[2] // 2), max(1, w[3] // 2), w[4])
                      for w in ln])
    return lines


def _bar_lines(img, pattern):
    """讀遊戲最上面那一排：先照原大小讀，沒有想找的字再放大讀。"""
    lines = _ocr_lines(img.crop((0, 0, img.width, max(60, int(img.height * 0.3)))))
    if not _find_words(lines, pattern):
        big = _ocr_lines_2x(img.crop((0, 0, img.width, min(img.height, max(70, int(img.height * 0.1), min(int(img.height * 0.2), 270))))))
        if _find_words(big, pattern):
            return big
    return lines


def _ocr_image(img):
    """讀一張圖，回傳文字（已去掉空白、統一 +／）。"""
    return "\n".join(_ocr_norm("".join(w[4] for w in ln)) for ln in _ocr_lines(img))


_AMT = r"(\d[\d,]*(?:[.．·・。]\d{1,2})?[kKｋmM萬]?)"


def _amt(t):
    return game_num(re.sub("[．·・。]", ".", t).replace("ｋ", "k"))


def parse_toast(text):
    """從「領取產出 +443 金幣、+1.8k 建材」讀出 (金幣, 建材)；只產一種時另一種是 0；沒有回傳 None。
    1000 以上遊戲會縮寫成 1.8k、2k。"""
    text = text.replace("\n", "")
    i = text.find("領取產")
    if i >= 0:
        seg = text[i:i + 50]
        g = re.search(_AMT + "金幣", seg)
        m = re.search(_AMT + "建材", seg)
        if g or m:
            return (_amt(g.group(1)) if g else 0.0), (_amt(m.group(1)) if m else 0.0)
    m = re.search(r"\+?" + _AMT + r"金幣.{0,4}?\+?" + _AMT + "建材", text)
    return (_amt(m.group(1)), _amt(m.group(2))) if m else None


def exact_amount(shown, diff):
    """提示寫 1.8k（其實是 1,800～1,899）時，用「金幣前後差多少」補成準確的數字；對不起來就用提示上的。"""
    if diff is None or shown < 1000:
        return shown
    step = 10 if shown < 10000 else (100 if shown < 100000 else 1000)
    return float(diff) if shown <= diff < shown + step else shown


def _visible_game_windows(visible_only=True):
    return [(t, h) for pri, t, h in _chromium_pages() if pri < 1 and not user32.IsIconic(h)
            and (not visible_only or game_bar_visible(h))]


def ocr_pending(visible_only=True):
    """讀遊戲上方的「收成 +金幣/建材」。回傳 (金幣, 建材) 或 None。
    visible_only＝只讀真的顯示在螢幕上的遊戲（被擋住的視窗畫面會停住，數字不準）。"""
    for t, h in _visible_game_windows(visible_only):
        img = print_window(h)
        if img is None:
            continue
        got = pending_from_bar("\n".join(_ocr_norm("".join(w[4] for w in ln)) for ln in _bar_lines(img, r"(?<!動)收成")))
        if got:
            return got
    return None


def pending_from_bar(text):
    """從最上面那排的文字讀還沒收成的 (金幣, 建材)；剛收完按鈕會不見（或沒有數字）→ (0, 0)。"""
    if text:
        m = re.search(r"收成\+?\D{0,2}?(\d[\d,.]*[kK萬]?)/(\d[\d,.]*[kK萬]?)", text)
        if m:
            try:
                return game_num(m.group(1)), game_num(m.group(2))
            except ValueError:
                return None
        hits = [text[i.end():i.end() + 4] for i in re.finditer("收成", text)]
        if hits and all(not re.search(r"\d", x) for x in hits):
            return 0.0, 0.0  # 剛收完：按鈕只寫「收成」
        if not hits and len(re.findall(r"/[時吋日]", text)) >= 2:
            return 0.0, 0.0  # 金幣和建材的產量都看得到，只有「收成」不見了 → 剛收完
    return None


def ocr_harvest_toast():
    """點收成後，遊戲右下角會跳出「領取產出 +443 金幣、+322 建材」。讀出這次收了多少 (金幣, 建材)，沒有就回傳 None。"""
    for t, h in _visible_game_windows(True):
        img = print_window(h)
        if img is None:
            continue
        got = parse_toast(_ocr_image(img.crop((int(img.width * 0.5), int(img.height * 0.5), img.width, img.height))))
        if not got:  # 字太小 → 只放大右下角再讀一次
            c = img.crop((max(0, img.width - 700), max(0, img.height - 400), img.width, img.height))
            got = parse_toast("\n".join(_ocr_norm("".join(w[4] for w in ln)) for ln in _ocr_lines_2x(c)))
        if got:
            return got
    return None


class OcrRateTracker:
    """沒有擴充功能、也讀不到網頁內容時估算每小時產量。

    遊戲上的「收成 +x/y」在 Chrome 節流時不會更新（量到會停好幾分鐘），不能拿來算；
    但每次點收成，右下角都會跳出「領取產出 +金幣、+建材」，那是遊戲當下算好的實際收成量：
      產量 = 這次收了多少 ÷ 距離上次收成多久
    最近 5 次取中位數；和中位數差很多時要連續兩次一樣才採用（例如升級後產量真的變了）。
    """

    KEEP = 5

    def __init__(self, s):
        self.s = s
        self.lock = threading.Lock()
        self.last_t = None          # 上一次確定有收到的時間（未收從 0 開始算）
        self.pending_change = {}    # 和中位數差很多的估計，等下一次確認
        self.cand = {}              # 還沒有歷史時的第一個估計：要下一次也差不多才採用
        self.prev_amt = {}          # 上一次的收成量和經過時間 {key: (量, 秒)}：用來發現倉庫上限
        self.unconfirmed = False    # 上一次點完沒確認有收到
        self.unconf_n = 0           # 連續幾次沒確認
        self.stale_t = None         # 沒確認時，最後一次「確定有收到」的時間（只拿來估離滿還多久）

    def caps(self):
        c = self.s.get("game_caps") or {}
        return float(c.get("gold") or 2000), float(c.get("mat") or 1500)

    def history(self):
        h = self.s.get("ocr_rates2")
        if not isinstance(h, dict):
            h = {}
        return {k: [float(x) for x in h.get(k, []) if isinstance(x, (int, float)) and x > 0][-self.KEEP:]
                for k in ("gold", "mat")}

    def rates(self):
        h, out = self.history(), {}
        for k in ("gold", "mat"):
            if h[k]:
                v = sorted(h[k])
                n = len(v)
                out[k] = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
        return out or None

    def rounds(self):
        h, r = self.history(), self.rates() or {}
        return min((len(h[k]) for k in r), default=0)

    def needs_measure(self):
        """還有資源沒有可信的產量 → 要用短間隔多收幾次來量。"""
        h = self.history()
        return not h["gold"] or not h["mat"]

    def harvested(self, t, amounts=None, emptied=False):
        """我們點了收成。amounts＝提示上的 (金幣, 建材)；沒讀到提示時 emptied＝「收成 +x/y」有沒有歸零。"""
        with self.lock:
            self.unconfirmed = not amounts and not emptied
            if self.unconfirmed:
                self.unconf_n += 1
                if self.last_t:
                    self.stale_t = self.last_t
            else:
                self.unconf_n, self.stale_t = 0, None
            if amounts:
                prev, self.last_t = self.last_t, t
                if prev is None:
                    return
                dt = t - prev
                if dt < 60:
                    return
                cg, cm = self.caps()
                known = self.s.get("game_caps") or {}
                for key, v, cap in (("gold", amounts[0], cg), ("mat", amounts[1], cm)):
                    pa = self.prev_amt.get(key)
                    self.prev_amt[key] = (v, dt)
                    if key not in known and pa and v >= 50 and abs(v - pa[0]) <= max(2, v * 0.02) \
                            and abs(dt - pa[1]) > 0.15 * min(dt, pa[1]):
                        # 兩次收到一樣多、但間隔差很多 → 倉庫滿了，這個量就是上限
                        self.s["game_caps"] = dict(known, **{key: float(v)})
                        known = self.s["game_caps"]
                        save_settings(self.s)
                        cap = float(v)
                    if v >= cap * 0.98:
                        # 倉庫滿了：算不出產量，但至少知道 產量 ≥ 上限 ÷ 經過時間；
                        # 目前的估計比這還低 → 估錯了（例如中途有人收成），丟掉重新量
                        r = (self.rates() or {}).get(key)
                        if r and r < cap / dt * 3600 * 0.97:
                            h = self.history()
                            h[key] = []
                            self.s["ocr_rates2"] = h
                            self.cand.pop(key, None)
                            self.pending_change.pop(key, None)
                            save_settings(self.s)
                        continue
                    if v < 10:
                        continue  # 太少算不準
                    est = v / dt * 3600
                    if 0 < est <= cap * 60:
                        self._push(key, round(est, 1))
            elif emptied:
                self.last_t = t  # 確定收到了，但不知道收了多少 → 只更新起點
            else:
                # 不確定有沒有收到（遊戲被擋住、沒讀到）：不知道起點了 → 不拿下一次來算，
                # 收成時間交給 App 改成 5 分鐘後再試（不會每 60 秒一直點）
                self.last_t = None

    def retry_seconds(self, now=None, default=300.0):
        """沒確認有收到時，多久後再試：在倉庫可能滿之前（最快 60 秒、最慢 5 分鐘）；
        連續 3 次都沒確認（遊戲多半被擋住了）就固定 5 分鐘，不會一直點。"""
        now = now or time.time()
        with self.lock:
            r = self.rates() or {}
            if self.unconf_n > 2 or not self.stale_t or not r:
                return default
            cg, cm = self.caps()
            el = now - self.stale_t
            left = [(cap * 0.98 - r[k] * el / 3600) / r[k] * 3600 for k, cap in (("gold", cg), ("mat", cm)) if r.get(k)]
            return max(60.0, min(default, min(left))) if left else default

    def _push(self, k, est):
        h = self.history()
        if not h[k]:  # 第一個估計不直接相信：要連續兩次差不多（10% 內）才採用
            c = self.cand.get(k)
            if c and abs(est - c) / c <= 0.10:
                h[k] = [c, est]
                self.cand.pop(k, None)
                self.s["ocr_rates2"] = h
                save_settings(self.s)
            else:
                self.cand[k] = est
            return
        med = (self.rates() or {}).get(k)
        if med and abs(est - med) / med > 0.25:
            prev = self.pending_change.get(k)
            if prev and abs(est - prev) / prev <= 0.10:
                h[k] = [prev, est]  # 連續兩次都一樣 → 產量真的變了
                self.pending_change.pop(k, None)
            else:
                self.pending_change[k] = est  # 先記著，等下一次確認（多半是中途有人手動收成）
                return
        else:
            self.pending_change.pop(k, None)
            h[k] = (h[k] + [est])[-self.KEEP:]
        self.s["ocr_rates2"] = h
        save_settings(self.s)

    def state(self, now=None, fallback=None):
        """fallback＝還沒有估計值時先用的產量（使用者在「依產量算」填的）。"""
        now = now or time.time()
        with self.lock:
            own = self.rates() or {}
            r = dict(fallback or {}, **own)  # 還沒算出來的那種資源先用手動填的
            src = "ocr" if own and set(r) <= set(own) else "manual"
            if not r:
                return None
            cg, cm = self.caps()
            if self.last_t:
                el = max(0.0, now - self.last_t) / 3600
                pending = (min(cg, r.get("gold", 0) * el), min(cm, r.get("mat", 0) * el))
            else:
                pending = None
        st = {"pending": pending, "src": src, "where": "畫面辨識", "at": now, "rounds": self.rounds()}
        if r.get("gold"):
            st["gold"] = {"rate": r["gold"], "cap": cg}
        if r.get("mat"):
            st["mat"] = {"rate": r["mat"], "cap": cm}
        return st


def smart_wait_seconds(st, ratio=0.9):
    """離「金幣或建材快滿（90%）」還有幾秒；最少 1 分鐘、最多 6 小時。"""
    if not st:
        return None
    pg, pm = st.get("pending") or (0, 0)
    hours = []
    for key, pend in (("gold", pg), ("mat", pm)):
        r = st.get(key)
        if r and r["rate"] > 0 and r["cap"] > 0:
            hours.append((r["cap"] * ratio - pend) / r["rate"])
    if not hours:
        return None
    return max(60.0, min(6 * 3600.0, min(hours) * 3600))


def describe_state(st):
    if not st:
        return ""
    parts = []
    for key, name in (("gold", "金幣"), ("mat", "建材")):
        r = st.get(key)
        if r:
            parts.append(f"{name} +{int(r['rate'])}/時")
    s = "、".join(parts)
    if st.get("pending"):
        s += f"，未收 {int(st['pending'][0])}/{int(st['pending'][1])}"
    return s


EXT_BACKGROUND_JS = r"""
// 每 30 秒喚醒知識領土分頁上的面板，並防止 Chrome 把分頁卸載（不需要重新登入，用你原本的 Chrome）
const GAME = 'https://crrank.xpgs25.com/*';
function ensureAlarm() {
  chrome.alarms.get('crac-tick', a => { if (!a) chrome.alarms.create('crac-tick', { periodInMinutes: 0.5 }); });
}
chrome.runtime.onInstalled.addListener(d => {
  ensureAlarm();
  // 擴充功能換新版 → 已經開著的遊戲分頁還是舊面板，重新整理才會換（正在做的事會自動接續）
  if (d.reason === 'update') chrome.tabs.query({ url: GAME }).then(ts => ts.forEach(t => { if (!t.discarded) chrome.tabs.reload(t.id).catch(() => {}); }));
});
chrome.runtime.onStartup.addListener(ensureAlarm);
ensureAlarm();
// Chrome 可以把網站權限改成「按一下才允許」，那時連不到電腦版，也叫不醒面板 → 按一下工具列的圖示就會問要不要允許
const NEED = { origins: [GAME, 'http://127.0.0.1/*'] };
const allowed = () => chrome.permissions.contains(NEED).catch(() => true);
async function badge() {
  const ok = await allowed();
  chrome.action.setBadgeBackgroundColor({ color: '#ff6b6b' });
  chrome.action.setBadgeText({ text: ok ? '' : '!' });
  chrome.action.setTitle({ title: ok ? 'CR Rank 自動收成' : 'CR Rank 自動收成：按一下，再按「允許」才能和電腦版同步' });
}
badge();
chrome.permissions.onAdded.addListener(async () => {
  badge();
  for (const t of await chrome.tabs.query({ url: GAME })) chrome.tabs.sendMessage(t.id, { type: 'crac-sync' }).catch(() => chrome.tabs.reload(t.id).catch(() => {}));
});
chrome.permissions.onRemoved.addListener(badge);
chrome.action.onClicked.addListener(t => {
  chrome.permissions.request(NEED).then(ok => { badge(); if (ok && t && t.id) chrome.tabs.sendMessage(t.id, { type: 'crac-show' }).catch(() => {}); }).catch(() => {});
});
// 面板讀到的每小時產量 → 交給電腦版程式（只送到這台電腦的 127.0.0.1，給「自動判斷每小時產量」用）
let cracPort = 0, cracBusy = false, cracNext = 0;
const cracQueue = [];
async function cracPost(p, body) {
  const ac = new AbortController(); const t = setTimeout(() => ac.abort(), 800);
  try {
    const r = await fetch(`http://127.0.0.1:${p}/api/ext_rates`, { method: 'POST', signal: ac.signal, headers: { 'X-CRAC': '1', 'Content-Type': 'application/json' }, body });
    return r.ok;
  } catch (e) { return false; } finally { clearTimeout(t); }
}
chrome.runtime.onMessage.addListener(m => {
  if (!m || m.type !== 'crac-rates') return;
  if (m.state && m.state.harvest && (cracBusy || Date.now() < cracNext)) { cracQueue.push(m.state); if (cracQueue.length > 20) cracQueue.shift(); return; }
  if (cracBusy || Date.now() < cracNext) return;
  cracBusy = true;
  (async () => {
    const body = JSON.stringify(m.state);
    if (cracPort && await cracPost(cracPort, body)) return;
    cracPort = 0;
    for (let i = 0; i < 20; i++) { if (await cracPost(8765 + i, body)) { cracPort = 8765 + i; return; } }
    cracNext = Date.now() + 60 * 1000;  // 電腦版沒開：1 分鐘後再找
    if (m.state && m.state.harvest) cracQueue.push(m.state);
  })().then(async () => { while (cracPort && cracQueue.length) { if (!await cracPost(cracPort, JSON.stringify(cracQueue[0]))) break; cracQueue.shift(); } })
    .finally(() => { cracBusy = false; });
});
// 收成紀錄雙向同步：面板還沒送過的紀錄 → 電腦版；電腦版（含登入帳號的其他裝置）的紀錄 → 面板
async function cracLog(p, body) {
  const ac = new AbortController(); const t = setTimeout(() => ac.abort(), 4000);
  try {
    const r = await fetch(`http://127.0.0.1:${p}/api/ext_log`, { method: 'POST', signal: ac.signal, headers: { 'X-CRAC': '1', 'Content-Type': 'application/json' }, body });
    return r.ok ? await r.json() : null;
  } catch (e) { return null; } finally { clearTimeout(t); }
}
chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (!m || m.type !== 'crac-log') return;
  (async () => {
    if (!await allowed()) return reply({ err: 'perm' });
    const body = JSON.stringify(m.req);
    let r = cracPort ? await cracLog(cracPort, body) : null;
    for (let i = 0; !r && i < 20; i++) { r = await cracLog(8765 + i, body); if (r) cracPort = 8765 + i; }
    reply(r);
  })();
  return true;  // 等一下才回覆
});
// 電腦版更新後會把新檔案寫進這個資料夾，但 Chrome 會一直跑記住的舊版（重開瀏覽器也一樣）→ 發現版本不一樣就自己重新載入。
// 遊戲分頁正在用的時候先等；同一版只試一次，免得一直重來。
const VER = '__VER__';
async function selfUpdate(tabs) {
  try {
    const v = (await (await fetch(chrome.runtime.getURL('manifest.json'), { cache: 'no-store' })).json()).version;
    if (!v || v === VER) return;
    const box = await caches.open('crac'), key = 'https://crac.invalid/tried';
    const old = await box.match(key);
    if (old && await old.text() === v) return;
    for (const t of tabs) {
      if (t.discarded) continue;
      const r = await chrome.tabs.sendMessage(t.id, { type: 'crac-idle' }).catch(() => null);
      if (!r || !r.idle) return;
    }
    await box.put(key, new Response(v));
    chrome.runtime.reload();
  } catch (e) {}
}
chrome.alarms.onAlarm.addListener(async a => {
  if (a.name !== 'crac-tick') return;
  const tabs = await chrome.tabs.query({ url: GAME });
  selfUpdate(tabs);
  for (const t of tabs) {
    if (t.discarded) { chrome.tabs.reload(t.id).catch(() => {}); continue; }   // 被卸載了就重新載入（面板會自動接續）
    if (t.autoDiscardable) chrome.tabs.update(t.id, { autoDiscardable: false }).catch(() => {});
    chrome.tabs.sendMessage(t.id, { type: 'crac-tick' }).catch(() => {});
  }
});
"""

EXT_RATES_JS = r"""
// 每 30 秒讀遊戲上方的「每小時產出」和「收成 +x/y」，交給電腦版的「自動判斷每小時產量」（應用程式視窗也可以）
(function(){
  function n(t){t=String(t).replace(/,/g,'');var m=1;if(/[kK]$/.test(t))m=1e3;else if(/[mM]$/.test(t))m=1e6;else if(/萬$/.test(t))m=1e4;return parseFloat(t)*m;}
  function report(){
    try{
      var o={};
      ['金幣','建材'].forEach(function(k,i){
        var el=document.querySelector('[title^="'+k+'・每小時產出"]');if(!el)return;
        var a=/每小時產出\s*([\d,.]+[kKmM萬]?)/.exec(el.title),b=/累積到\s*([\d,.]+[kKmM萬]?)/.exec(el.title);
        if(a)o[i?'mat':'gold']={rate:n(a[1]),cap:b?n(b[1]):(i?1500:2000)};
      });
      var btn=[].slice.call(document.querySelectorAll('button')).filter(function(b){return /收成/.test(b.innerText||'');})[0];
      var m=btn&&/收成\s*\+\s*([\d,.]+[kKmM萬]?)\s*\/\s*([\d,.]+[kKmM萬]?)/.exec(btn.innerText);
      if(m)o.pending=[n(m[1]),n(m[2])];else if(btn)o.pending=[0,0];
      var gt=document.querySelector('[title^="金幣・每小時產出"]'),gm=gt&&/^\s*([\d,.]+[kKmM萬]?)/.exec(gt.innerText||'');if(gm)o.have=gm[1];
      var mt=document.querySelector('[title^="建材・每小時產出"]'),mm=mt&&/^\s*([\d,.]+[kKmM萬]?)/.exec(mt.innerText||'');if(mm)o.haveM=mm[1];
      if(window.__crac&&window.__crac.spend){o.spend=Math.round(window.__crac.spend());o.ups=window.__crac.ups();}
      if(o.gold||o.mat){var r=chrome.runtime.sendMessage({type:'crac-rates',state:o});if(r&&r.catch)r.catch(function(){});}
    }catch(e){}
  }
  /* 每次收成跳出的「領取產出 +金幣、+建材」（面板、手動、電腦版點的都算）→ 給電腦版做收成紀錄 */
  var lastT='';
  new MutationObserver(function(ms){ms.forEach(function(m){m.addedNodes.forEach(function(e){
    if(e.nodeType!==1)return;var t=e.textContent||'';if(t.length>400)return;var i=t.indexOf('領取產出');if(i<0)return;
    var seg=t.slice(i,i+60),g=/([\d,]+(?:\.\d+)?[kKmM萬]?)\s*金幣/.exec(seg),b=/([\d,]+(?:\.\d+)?[kKmM萬]?)\s*建材/.exec(seg);if(!g&&!b)return;
    var h=[g?n(g[1]):0,b?n(b[1]):0],k=h.join('/')+'@'+Math.floor(Date.now()/5000);if(k===lastT)return;lastT=k;
    try{var r=chrome.runtime.sendMessage({type:'crac-rates',state:{harvest:h,at:Date.now()}});if(r&&r.catch)r.catch(function(){});}catch(x){}
    setTimeout(report,1500);setTimeout(function(){syncLog();},2500);
  });});}).observe(document.documentElement,{childList:true,subtree:true});
  var syncing=0,bad=0;
  function syncLog(n){
    if(!window.__crac||!window.__crac.logReq||(syncing&&Date.now()-syncing<120000))return;syncing=Date.now();
    if(!chrome.runtime||!chrome.runtime.id){window.__crac.syncErr('orphan');return;}
    try{var rq=window.__crac.logReq();chrome.runtime.sendMessage({type:'crac-log',req:rq},function(res){
      syncing=0;
      if(chrome.runtime.lastError){if(++bad>1)window.__crac.syncErr('old');else setTimeout(function(){syncLog();},5000);return;}  /* 背景程式還是舊版，不認得同步 */
      bad=0;window.__crac.syncErr(res&&res.err||'');if(!res||res.err)return;
      var more=window.__crac.logGot(res,rq);if(more&&(n||0)<9)syncLog((n||0)+1);  /* 第一次連到這台電腦版：從頭送一次 */
    });}catch(e){syncing=0;}
  }
  setTimeout(report,3000);setInterval(report,30000);setTimeout(function(){syncLog();},4000);setInterval(function(){syncLog();},60000);
  /* 沒有人在用遊戲（2 分鐘沒點沒按；開著視窗就等 10 分鐘，可能在答題）、面板也沒在買東西 → 可以換新版 */
  var lastIn=Date.now();['pointerdown','keydown','wheel'].forEach(function(k){addEventListener(k,function(e){if(e.isTrusted)lastIn=Date.now();},{capture:true,passive:true});});
  function idle(){return Date.now()-lastIn>(document.querySelector('[role=dialog]')?600000:120000)&&!window.__crac.busy();}
  chrome.runtime.onMessage.addListener(function(m,s,reply){if(m&&m.type==='crac-tick')report();else if(m&&m.type==='crac-sync'){report();syncLog();}else if(m&&m.type==='crac-show')window.__crac.show();else if(m&&m.type==='crac-idle')reply({idle:idle()});});
})();
"""

EXT_README = """CR Rank 自動收成 — Chrome／Edge 擴充功能

用你原本的 Chrome（已經登入的那個），不用重新登入 Discord。
安裝一次就好：
1. Chrome 網址列輸入 chrome://extensions （Edge：edge://extensions）
2. 打開右上角（Edge 在左下）的「開發人員模式」
3. 按「載入未封裝項目」，選這個資料夾
4. 打開或重新整理知識領土，面板會自動出現
   沒有出現、或和電腦版沒有同步：按一下右上角的「CR Rank 自動收成」圖示（找不到就先按拼圖圖示），再按「允許」

之後就算遊戲分頁在背景、被其他視窗蓋住，面板也會繼續收成、購買、領取；
擴充功能每 30 秒會喚醒面板一次，並防止 Chrome 把遊戲分頁卸載。
v2.9.3 以後：打開新的電腦版，擴充功能會在你沒在用遊戲時自己換成新版。
要馬上換，或是從 v2.9.2 以前的版本更新，到 chrome://extensions 按這個擴充功能的「重新載入」(↻)。
"""


def extension_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA", app_dir()), "CRRankAutoHarvest", "chrome-extension")


def write_extension(path=None):
    """產生 Chrome／Edge 擴充功能（MV3）：自動放入面板＋定時喚醒＋防止分頁卸載。"""
    path = path or extension_dir()
    os.makedirs(path, exist_ok=True)
    manifest = {
        "manifest_version": 3,
        "name": "CR Rank 自動收成",
        "version": APP_VERSION,
        "description": "在知識領土頁面自動放入自動收成面板，背景分頁也會繼續運作（非官方玩家工具）。",
        "permissions": ["alarms"],
        "host_permissions": ["https://crrank.xpgs25.com/*", "http://127.0.0.1/*"],
        "background": {"service_worker": "background.js"},
        "action": {"default_title": "CR Rank 自動收成"},
        "content_scripts": [{"matches": ["https://crrank.xpgs25.com/*"], "js": ["panel.js"], "run_at": "document_idle"}],
    }
    panel = MOBILE_JS.strip() + "\nchrome.runtime.onMessage.addListener(function(m){if(m&&m.type==='crac-tick'&&window.__crac&&window.__crac.tick)window.__crac.tick();});\n" + EXT_RATES_JS
    # manifest 最後寫：擴充功能看到版本號變了，其他檔案一定已經換好
    files = {"background.js": EXT_BACKGROUND_JS.strip().replace("__VER__", APP_VERSION) + "\n", "panel.js": panel, "安裝說明.txt": EXT_README,
             "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2)}
    for name, text in files.items():
        with open(os.path.join(path, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    return path


class BgBrowser:
    """背景模式：開一個專用的 Chrome／Edge 視窗（關掉背景節流），自動把面板放進遊戲頁。
    視窗可以縮小或被蓋住，面板照樣運作；用模擬點擊（點網頁上的按鈕），不需要遊戲畫面在前台。"""

    FLAGS = ["--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
             "--disable-renderer-backgrounding",
             "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",
             "--no-first-run", "--no-default-browser-check"]

    def __init__(self):
        self.proc = None
        self.port = 0
        self.injected = 0
        self.state = "未開啟"
        self.stop_evt = threading.Event()

    @staticmethod
    def find_browser():
        pf = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        cands = [os.path.join(b, r) for b in pf if b for r in (
            r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")]
        for c in cands:
            if os.path.isfile(c):
                return c
        return None

    @staticmethod
    def profile_dir():
        d = os.path.join(os.environ.get("LOCALAPPDATA", app_dir()), "CRRankAutoHarvest", "browser")
        os.makedirs(d, exist_ok=True)
        return d

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        import subprocess
        if self.running():
            return True
        exe = self.find_browser()
        if not exe:
            self.state = "找不到 Chrome 或 Edge"
            return False
        for p in range(9333, 9353):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", p)) != 0:
                    self.port = p
                    break
        args = [exe, f"--user-data-dir={self.profile_dir()}", f"--remote-debugging-port={self.port}",
                "--remote-allow-origins=http://127.0.0.1", *self.FLAGS, "--new-window", GAME_URL]
        self.proc = subprocess.Popen(args)
        self.stop_evt.clear()
        self.injected = 0
        self.state = "啟動中…"
        threading.Thread(target=self._watch, daemon=True).start()
        # 背景模式期間不要讓電腦進入睡眠
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        return True

    def stop(self):
        self.stop_evt.set()
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if self.running():
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.proc = None
        self.state = "未開啟"

    def stop_panels(self):
        """緊急停止時：把背景視窗裡的面板也停下來。"""
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=3) as r:
                targets = json.loads(r.read().decode("utf-8"))
            for t in targets:
                if t.get("type") == "page" and "crrank.xpgs25.com" in t.get("url", ""):
                    cdp_call(t["webSocketDebuggerUrl"], "Runtime.evaluate",
                             {"expression": "window.__crac&&window.__crac.stop&&window.__crac.stop()"})
        except Exception:
            pass

    def _watch(self):
        import urllib.request
        wrapper = ("(function(){if(window.__crac)return 'skip';var run=function(){" + minify_js(MOBILE_JS) +
                   "};if(document.body)run();else document.addEventListener('DOMContentLoaded',run);return 'ok';})()")
        while not self.stop_evt.wait(3):
            if not self.running():
                self.state = "視窗已關閉"
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
                return
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=3) as r:
                    targets = json.loads(r.read().decode("utf-8"))
            except Exception:
                continue
            pages = [t for t in targets if t.get("type") == "page" and "crrank.xpgs25.com" in t.get("url", "")]
            if not pages:
                self.state = "執行中（請在視窗裡打開知識領土）"
                continue
            for t in pages:
                try:
                    res = cdp_call(t["webSocketDebuggerUrl"], "Runtime.evaluate", {"expression": wrapper})
                    if res.get("result", {}).get("result", {}).get("value") == "ok":
                        self.injected += 1
                except Exception:
                    pass
            self.state = f"執行中 · 面板已放進遊戲頁（{len(pages)} 個分頁）"


def cdp_call(ws_url, method, params, timeout=5):
    """最小的 WebSocket 用戶端：送一個 DevTools 指令並等回覆。"""
    import base64
    import struct
    u = urllib.parse.urlparse(ws_url)
    s = socket.create_connection((u.hostname, u.port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                raise ConnectionError("handshake failed")
            buf += chunk
        head, buf = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError(head.split(b"\r\n")[0].decode(errors="replace"))
        payload = json.dumps({"id": 1, "method": method, "params": params}).encode()
        n = len(payload)
        hdr = bytearray([0x81])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        s.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

        def need(k):
            nonlocal buf
            while len(buf) < k:
                chunk = s.recv(65536)
                if not chunk:
                    raise ConnectionError("closed")
                buf += chunk
            out, buf = buf[:k], buf[k:]
            return out

        msg = b""
        while True:
            b0, b1 = need(2)
            ln = b1 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", need(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", need(8))[0]
            data = need(ln)
            op = b0 & 0x0F
            if op in (0x1, 0x0):
                msg += data
                if b0 & 0x80:
                    obj = json.loads(msg.decode("utf-8"))
                    msg = b""
                    if obj.get("id") == 1:
                        return obj
            elif op == 0x8:
                raise ConnectionError("closed")
    finally:
        s.close()


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """Windows 上 SO_REUSEADDR 會讓兩個程式綁同一個埠（要求被別的程式收走）→ 改成獨佔。"""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# ---------- v2.6：自動找按鈕、通知、等使用者停手、收成紀錄、預算、時段、系統匣、備份 ----------
_HARVEST_BTN = r"(?<!動)收成\+?\D{0,2}?\d[\d,.]*[kK萬]?/\d"
_MENU_BTN = r"繼.?遊.?"


def _find_words(lines, pattern):
    """在有位置的辨識結果裡找文字，回傳 [(符合的文字, (左, 上, 右, 下))]，由上到下。"""
    out = []
    for ln in lines:
        txt, owner = "", []
        for w in ln:
            t = _ocr_norm(w[4])
            txt += t
            owner += [w] * len(t)
        for m in re.finditer(pattern, txt):
            ws = owner[m.start():m.end()]
            if ws:
                out.append((m.group(0), (min(w[0] for w in ws), min(w[1] for w in ws),
                                         max(w[0] + w[2] for w in ws), max(w[1] + w[3] for w in ws))))
    return sorted(out, key=lambda r: r[1][1])


def window_rect(hwnd):
    import ctypes.wintypes as wt
    r = wt.RECT()
    user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def point_owner(x, y):
    """螢幕上這一點最上面的視窗 (hwnd, 是不是這個程式自己的)。"""
    import ctypes.wintypes as wt
    user32.WindowFromPoint.restype = ctypes.c_void_p
    user32.WindowFromPoint.argtypes = [wt.POINT]
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    top = user32.WindowFromPoint(wt.POINT(int(x), int(y)))
    root = user32.GetAncestor(top, 2) if top else None
    pid = wt.DWORD()
    if root:
        user32.GetWindowThreadProcessId(ctypes.c_void_p(root), ctypes.byref(pid))
    return root, pid.value == os.getpid()


# ---------- v2.8：以圖找按鈕（圖片比對，不怕視窗移動、縮放、換解析度） ----------
# 內建的「收成」兩個字（灰階小圖）；底色會閃爍、數字會變，所以只比對字的形狀
BTN_IMG = "iVBORw0KGgoAAAANSUhEUgAAAC4AAAAaCAAAAADtOTFQAAAB9klEQVR42pWUwW/ScBzFP7RQBrRjIIqNCwmUJabLEg6ayJHDEk47GE/8E/uvPBkPeOHGTQ5cmixDE1NYMs0vuERcyjZEaD20lYHF6Pfyy+/9Xl/ee/21sVOAGNHjbQJSNLxtJP6JP1/6q/wiAD5/udLidO9maXndi3h3Jmvvr3aTAPHwyLEoMROCVoT4UGDXywF9NkLbB/BuwYwKaua6ZEP1pUXNh69BmQIkE7xePWBZQIcTdWUGgIvgiMbj6AKk+xtH/L111tXHYGg4NkYSPDhRgWkbWsyVP+hOHyoFPsBhZkNw+Ubfr8jr9C7wvcAYUj7QBmgAMweRPtjwXgP67kxg3kc1AxZDKG2aKeHYfF3Ag7BuxbFBg3M7ANeiVuVb8TGNVwj36siGHNhQV0K6C2PHBhJUhQBjJ6Ar3AF+7Ce/c48hLLwIeAcAU8AvLwPQcL/l/ajuzcpOwsTzb4cL+mhggfITMPVFZzQHCaQSxvEr/9ZcDICzJXADxbgFhtsDfgC9a9+M2sz52u6wjweDyXOVMeQyUEu9BbAfLSDl0xMBe9IXUM92EO3j1AA0tcWnHlCz6IGurr+m7B7Uy/km1B9iYKhAxURvmiZAdaN36XD+dBfyLy/LqM+SRQD5SKnscFSckNOB2Om2r3kpb/8TRIzMf9Ej5xcbVZcpIbyx9QAAAABJRU5ErkJggg=="


def img_to_b64(img):
    import base64
    import io
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return base64.b64encode(b.getvalue()).decode()


def b64_to_img(t):
    import base64
    import io
    from PIL import Image
    raw = base64.b64decode(str(t), validate=True)
    if len(raw) > 300_000:
        raise ValueError("圖片太大")
    img = Image.open(io.BytesIO(raw))
    if img.format != "PNG" or not (8 <= img.width <= 800 and 8 <= img.height <= 400):
        raise ValueError("圖片大小不對")
    return img.convert("RGB")


class _Matcher:
    """在一張灰階圖裡找小圖（正規化相關係數，亮度、對比變了也不影響）。1＝一模一樣。"""

    def __init__(self, img):
        import numpy as np
        self.np = np
        self.a = np.asarray(img.convert("L"), dtype=np.float64)
        self.H, self.W = self.a.shape
        self.size = tuple(self._good(n) for n in (self.H, self.W))
        self.F = np.fft.rfft2(self.a, self.size)
        pad = lambda x: np.pad(x.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        self.s1, self.s2 = pad(self.a), pad(self.a ** 2)

    @staticmethod
    def _good(n):
        while True:
            m = n
            for p in (2, 3, 5):
                while m % p == 0:
                    m //= p
            if m == 1:
                return n
            n += 1

    def best(self, tpl):
        """回傳 (分數, 左, 上)。"""
        np = self.np
        t = np.asarray(tpl.convert("L"), dtype=np.float64)
        h, w = t.shape
        if h > self.H or w > self.W or h < 8 or w < 8:
            return 0.0, 0, 0
        t = t - t.mean()
        tn = float(np.sqrt((t * t).sum()))
        if tn < 1:
            return 0.0, 0, 0
        num = np.fft.irfft2(self.F * np.conj(np.fft.rfft2(t, self.size)), self.size)[:self.H - h + 1, :self.W - w + 1]
        box = lambda s: s[h:, w:] - s[:-h, w:] - s[h:, :-w] + s[:-h, :-w]
        var = box(self.s2) - box(self.s1) ** 2 / (h * w)
        r = num / (np.sqrt(np.maximum(var, h * w * 25.0)) * tn)  # 幾乎單色的地方不算
        i = int(r.argmax())
        y, x = divmod(i, r.shape[1])
        return float(r[y, x]), x, y


class ButtonFinder:
    """用圖片找「收成」按鈕：先試上次的大小，不像再試各種縮放。
    依序比對：你自己框的圖片 → 文字辨識找到時自動學的 → 內建的。"""
    SCALES = [0.42 * 1.07 ** i for i in range(27)]  # 0.42～2.4 倍
    OK, OK_OWN = 0.80, 0.82

    def __init__(self):
        self.s = {}
        self.scale = {}      # {圖片: 上次的縮放}
        self.score = 0.0     # 最近一次找到的吻合度
        self._cache = {}
        self.part = 0.13     # 上次在視窗最上面多少的範圍裡找到

    def _img(self, b64):
        if b64 not in self._cache:
            try:
                self._cache[b64] = b64_to_img(b64)
            except Exception:
                self._cache[b64] = None
        return self._cache[b64]

    @staticmethod
    def _yellow(img, box):
        """按鈕底色是黃的（閃爍時會變暗，但一樣是黃的）：同樣形狀但不是按鈕的字就不算。"""
        px = sorted(img.crop(box).convert("RGB").getdata(), key=sum)
        r, g, b = px[int(len(px) * 0.8)]
        return r > 70 and r >= g > r * 0.6 and b < r * 0.5

    def _search(self, img, key, tpl, ok, check):
        from PIL import Image
        mt = _Matcher(img)

        def at(sc):
            w, h = max(1, round(tpl.width * sc)), max(1, round(tpl.height * sc))
            q, x, y = mt.best(tpl if (w, h) == tpl.size else tpl.resize((w, h), Image.LANCZOS))
            return q, (x, y, x + w, y + h), sc
        last = self.scale.get(key)
        if last:
            r = at(last)
            if r[0] >= max(ok, 0.9) and (not check or check(img, r[1])):
                return r
        r = max((at(sc) for sc in self.SCALES), key=lambda r: r[0])
        if r[0] > 0.5:
            r = max([r] + [at(r[2] * k) for k in (0.96, 0.98, 1.02, 1.04)], key=lambda r: r[0])
        if r[0] >= ok and (not check or check(img, r[1])):
            self.scale[key] = r[2]
            return r
        return None

    def find(self, img):
        """回傳 (左, 上, 右, 下)，找不到回傳 None。"""
        if not self.s.get("img_find", True):
            return None
        try:
            own = self.s.get("btn_img")
            if own and self._img(own):
                r = self._search(img, own, self._img(own), self.OK_OWN, None)
                if r:
                    self.score = r[0]
                    return r[1]
            # 一般分頁上面還有分頁列和網址列，視窗不高時按鈕會在 13% 以下 → 再找到 30%
            for part in sorted((0.13, 0.3), key=lambda p: p != self.part):
                top = img.crop((0, 0, img.width, min(img.height, max(80, int(img.height * part)))))
                for b in (self.s.get("btn_learn"), BTN_IMG):
                    if b and self._img(b):
                        r = self._search(top, b, self._img(b), self.OK, self._yellow)
                        if r:
                            self.score, self.part = r[0], part
                            return r[1]
        except Exception:
            pass  # 圖片比對出問題就用文字辨識
        return None

    def learn(self, img, box):
        """文字辨識找到、圖片比對卻找不到（遊戲換了字型…）→ 把現在的樣子記下來，下次就認得。"""
        if not self.s.get("img_find", True):
            return
        try:
            c = img.crop((box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3)).convert("L")
            if c.width >= 12 and c.height >= 8:
                self.s["btn_learn"] = img_to_b64(c)
        except Exception:
            pass


FINDER = ButtonFinder()


def locate_harvest():
    """在遊戲畫面上找「收成」按鈕。回傳 dict：
    state = ok（x, y＝按鈕中心）／menu（停在主選單，x, y＝「繼續遊戲」）／empty（看得到遊戲但沒找到按鈕）
          ／site（停在 CR Rank 網站的其他頁，還沒進遊戲）／covered（被別的視窗擋住）／min（縮小了）／none（沒開遊戲）"""
    cands = [(t, h) for pri, t, h in _chromium_pages() if pri < 1]
    if not cands:
        return {"state": "none"}
    vis = [h for t, h in cands if game_bar_visible(h)]
    if not vis:
        return {"state": "min" if all(user32.IsIconic(h) for t, h in cands) else "covered", "hwnd": cands[0][1]}
    imgs, zero = [], False
    for h in vis:
        img = print_window(h)
        if img is None:
            continue
        l, t, _, _ = window_rect(h)
        imgs.append((h, img, l, t))
        box = FINDER.find(img)
        if box:
            return {"state": "ok", "x": l + (box[0] + box[2]) // 2, "y": t + (box[1] + box[3]) // 2, "hwnd": h,
                    "by": "img", "score": round(FINDER.score, 3)}
        lines = _bar_lines(img, _HARVEST_BTN)
        hit = _find_words(lines, _HARVEST_BTN)
        if hit:
            x0, y0, x1, y1 = hit[0][1]
            w = _find_words(lines, r"(?<!動)收成")
            if w:
                FINDER.learn(img, w[0][1])
            return {"state": "ok", "x": l + (x0 + x1) // 2, "y": t + (y0 + y1) // 2, "hwnd": h, "text": hit[0][0], "by": "ocr"}
        zero = zero or pending_from_bar("\n".join(_ocr_norm("".join(w[4] for w in ln)) for ln in lines)) == (0.0, 0.0)
    site = None
    for h, img, l, t in imgs:
        lines = _ocr_lines(img)
        hit = _find_words(lines, _MENU_BTN)
        if hit:
            x0, y0, x1, y1 = hit[0][1]
            return {"state": "menu", "x": l + (x0 + x1) // 2, "y": t + (y0 + y1) // 2, "hwnd": h}
        if site is None and is_site_page(lines, img.height):
            site = h
    return {"state": "site", "hwnd": site} if site and len(imgs) == 1 else {"state": "empty", "hwnd": vis[0], "zero": zero}


def is_site_page(lines, height):
    """是不是 CR Rank 網站的一般頁面（首頁、排行榜…）：最上面一排有網站選單，遊戲裡沒有。"""
    txt = "".join(_ocr_norm(w[4]) for ln in lines for w in ln if w[1] < max(120, height * 0.12))
    return "知識領土" not in txt and sum(k in txt for k in ("首頁", "排行榜", "資訊", "社群", "回主站", "搜尋")) >= 3


def click_through_self(x, y, restore=True):
    """點 (x, y)；如果被這個程式自己的視窗蓋住，先把它藏起來、點完再放回來。"""
    hidden = []
    try:
        for _ in range(3):
            root, mine = point_owner(x, y)
            if not (root and mine):
                break
            user32.ShowWindow(ctypes.c_void_p(root), 0)
            hidden.append(root)
            time.sleep(0.05)
        click_at(x, y, restore)
    finally:
        for root in hidden:
            user32.ShowWindow(ctypes.c_void_p(root), 8)  # SW_SHOWNA：放回來但不搶焦點


def idle_seconds():
    """滑鼠鍵盤多久沒動了。"""
    class LII(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LII(ctypes.sizeof(LII), 0)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return 1e9
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


def user_idle():
    """「你」多久沒動滑鼠鍵盤了：這個程式自己點的不算。"""
    idle, now = idle_seconds(), time.time()
    if _SELF_INPUT["start"] - 0.05 <= now - idle <= _SELF_INPUT["end"] + 0.2:
        return now - _SELF_INPUT["user"]
    return idle


# ---------- v2.8：卡住自動恢復（關掉彈出視窗、重新整理） ----------
_OFFLINE = r"網路連線中斷|檢查網路後再試"
_BROKEN = _OFFLINE + r"|沒有網際網路|未連上網際網路|無法連上這個網站|無法存取這個網站|連線逾時|沒有回應|連線失敗|ERR_[A-Z]|Applicationerror|Thispagecouldn"
_QUIZ = r"抽題中|答錯[−\-一]|答對過的題目|選擇答案|送出答案|下一題"
VK_ESCAPE, VK_F5 = 0x1B, 0x74


def net_ok(host="crrank.xpgs25.com"):
    """連得到遊戲的伺服器嗎？（只連線看看，不送任何東西）"""
    try:
        socket.create_connection((host, 443), 5).close()
        return True
    except OSError:
        return False


def focus_window(hwnd):
    """把視窗切到最前面，成功才回傳 True（不成功就不能送按鍵，會打到別的程式）。"""
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    k32, h = ctypes.windll.kernel32, ctypes.c_void_p(hwnd)
    for i in range(3):
        if user32.GetForegroundWindow() == hwnd:
            return True
        fg = user32.GetForegroundWindow()
        me, other = k32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(ctypes.c_void_p(fg), None) if fg else 0
        tied = bool(other and other != me and user32.AttachThreadInput(me, other, True))
        try:
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
        finally:
            if tied:
                user32.AttachThreadInput(me, other, False)
        time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def send_key(hwnd, vk):
    """對遊戲視窗按一個鍵，按完把原本的視窗切回來。沒辦法切到遊戲就不按、回傳 False。"""
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    with CLICK_LOCK, self_input():
        old = user32.GetForegroundWindow()
        if not focus_window(hwnd):
            return False
        user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), 0, 0)
        time.sleep(0.05)
        user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), 2, 0)
        time.sleep(0.25)
        if old and old != hwnd and user32.IsWindow(ctypes.c_void_p(old)):
            focus_window(old)
        return True


def page_trouble(hwnd, bar_visible):
    """看遊戲畫面怎麼了："quiz"（正在答題，不要動）、"offline"（斷線或網頁壞了）或 ""（多半是彈出視窗）。"""
    if user32.IsHungAppWindow(ctypes.c_void_p(hwnd)):
        return "offline"
    try:
        import comtypes
        comtypes.CoInitialize()
        if "答題" in _acc_texts(hwnd, budget=3.0, full=True):
            return "quiz"
    except Exception:
        pass
    img = print_window(hwnd)
    text = _ocr_image(img).replace("\n", "") if img else ""
    if re.search(_QUIZ, text):
        return "quiz"
    return "offline" if re.search(_OFFLINE if bar_visible else _BROKEN, text) else ""


# ---- 讀金幣（給購買預算用） ----
def _number_before_rate(img, box):
    """「收成」左邊第一個綠色「+產量/時」前面的白色數字（＝金幣）的範圍，找不到回傳 None。"""
    x0, y0, x1, y1 = box
    h = max(8, y1 - y0)
    cy = (y0 + y1) // 2
    top, bot = max(0, cy - h), min(img.height, cy + h)
    px = img.load()

    def green(x):
        for y in range(top, bot):
            r, g, b = px[x, y]
            if g > 120 and g - r > 45 and g - b > 15:
                return True
        return False
    runs = []
    for x in range(0, x0):
        if green(x):
            if runs and x - runs[-1][1] <= h:
                runs[-1][1] = x
            else:
                runs.append([x, x])
    runs = [r for r in runs if r[1] - r[0] > h * 1.5]
    if len(runs) < 2:  # 一定要同時看到金幣和建材兩格，才確定第一格是金幣
        return None
    a = runs[-2][0]
    first = last = None
    x = a - 1
    while x > 0 and a - x < h * 9:
        if any(min(px[x, y]) > 190 for y in range(top + h // 3, bot - h // 3)):
            last = last or x
            first = x
        elif last and first - x > h * 0.32:
            break
        x -= 1
    return (max(0, first - 3), top + h // 4, last + 4, bot - h // 4) if last else None


def _tiled_number(img, box):
    """把同一個數字用幾種倍數、重複排成一張圖，一次讀完再挑最完整的。
    遊戲的數字很粗，直接讀常認不出 7（337k 變成 33~k）→ 大部分先把筆畫變細再讀。"""
    from PIL import Image, ImageFilter, ImageOps
    c = ImageOps.invert(ImageOps.grayscale(img.crop(box)))
    bg, rows = c.getpixel((1, 1)), []
    for sc, thin in ((3, 3), (4, 3), (4, 5), (5, 5), (3.5, 0)):
        z = c.resize((max(1, int(c.width * sc)), max(1, int(c.height * sc))), Image.LANCZOS)
        if thin:
            z = z.filter(ImageFilter.MaxFilter(thin))  # 白底黑字：取最亮＝筆畫變細
        gap = int(z.height * 1.2)
        strip = Image.new("L", ((z.width + gap) * 5 + gap, z.height * 3), bg)
        for i in range(5):
            strip.paste(z, (gap + i * (z.width + gap), z.height))
        rows.append(strip)
    out = Image.new("L", (max(r.width for r in rows), sum(r.height for r in rows)), bg)
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height
    return out


def best_number(tokens):
    """從很多份辨識結果挑出最完整的數字：至少出現兩次、最長的那個。"""
    from collections import Counter
    good = Counter(t for t in tokens if re.fullmatch(r"\d[\d,]*(?:\.\d+)?[kKmM萬]?", t))
    good = [t for t, n in good.items() if n >= 2]
    if not good:
        return None
    longest = max(len(t) for t in good)
    odd = Counter(len(t) for t in tokens if len(t) > longest and re.fullmatch(r"\d[^\s]*[kKmM萬]", t))
    if any(n >= 3 for n in odd.values()):  # 常常讀到更長、但有字認不出來（33~k）→ 現在這個是漏字的，不能用
        return None
    top = [t for t in good if len(t) == longest]
    return top[0] if len(top) == 1 else None  # 一樣長但不同 → 不確定，寧可不用


def number_floor(text):
    """「333k」這種四捨五入過的數字，實際最少是多少（保守估計，買東西才不會超過）。"""
    t = text.replace(",", "")
    unit = {"k": 1e3, "m": 1e6, "萬": 1e4}.get(t[-1:].lower() if t[-1:] != "萬" else "萬", 1)
    digits = t[:-1] if unit != 1 else t
    step = unit / 10 ** (len(digits.split(".")[1]) if "." in digits else 0)
    return float(digits) * unit - (step / 2 if unit != 1 else 0)


# 遊戲數字用的字型 Lilita One（只留 0-9 . , k K M）。Copyright (c) 2011 Juan Montoreano，SIL Open Font License 1.1（http://scripts.sil.org/OFL）
_NUM_FONT = """
AAEAAAAOAIAAAwBgR0RFRgARABAAAAjUAAAAFkdQT1MAGQAMAAAI7AAAABBHU1VCbIx0hQAACPwAAAAaT1MvMmXhXRYAAAFoAAAAYGNtYXABTAEZAAACCAAAAFxnYXNwAA
AAEAAACMwAAAAIZ2x5Zg83ZPQAAAKIAAAE2mhlYWQc/oKlAAAA7AAAADZoaGVhBwECwQAAASQAAAAkaG10eCAdAf0AAAHIAAAAQGxvY2EJfggqAAACZAAAACJtYXhwABQA
KgAAAUgAAAAgbmFtZRocKcUAAAdkAAABSHBvc3T/uAAyAAAIrAAAACAAAQAAAAEAg9MPI2ZfDzz1CAkD6AAAAADLLQnKAAAAAOdQNRcACv+VA1oCxwAAAAgAAgAAAAAAAA
ABAAADm/8kAAADiwAJAAEDWwABAAAAAAAAAAAAAAAAAAAAEAABAAAAEAApAAMAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAAIBpwGQAAUAAAK8AooAAACMArwCigAAAd0AMgD6
AAACAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAFBZUlMAQAAsAGsDmv8lAAADmwDcAAAAAQAAAAAB+gLAAAAAIAACAMcAAAExADUA5QAUAn8AIwGWAA8CDQArAhAAFAJWAA
kCDAArAj8AIwH0ABgCOgAbAjUAKAJsADIDiwAyAhMALQAAAAIAAAADAAAAFAADAAEAAAAUAAQASAAAAA4ACAACAAYALAAuADkASwBNAGv//wAAACwALgAwAEsATQBr////
1f/U/9P/wv/B/6QAAQAAAAAAAAAAAAAAAAAAAAAAAAAZACkASABiAJIAzAD4ASoBXgF+AbUB4gITAkkCbQAAAAEANv+VARwApAAMAAA3NjIVBwcGIicmNDc3eAaeAjoNhx
IEAT2UEBVViB0WBQkEfAAAAQAU//YA0QC5AAcAABcUIjU1NDIV0b29AwcGtAkFAAACACP/9gJcAsUABwAPAAAWJhA2MhYQBgIGFBYyNjQmwp+g/ZyfpDUzUTM1CrgBYrW0
/paxAg9XoFVWoFYAAAEADwAAAWQCvAAOAAAlFCI1EQciNTQ2MyEyFhUBZMtsHg0QARIRFREREQHtAWAhPg8LAAABACsAAAHuAscAHgAAISEiJyY0NzY1NCYiBgcmJyY0Nz
Y2MzIVFAYHNxYUBgGx/rQjDgcG4B0/PxInDwUFCIVK4HhQygUgRCUmBudTHBwYDi80ER0NGi7HWLVCCDVONgABABT/9gHoAsYAKAAANzQ2NjMWMzI2NCYnIyImNTQ3NzI2
NTQjIgcmNDYyFhUUBxYVFAYjIiYUHBoCOkAoMS0xJAwVHB0bO0s4NC1/wGxofoZ9T4JCHEcrIyA5EAM7HC8BAR8YKhZRWy5QRXlBM3pfdS0AAAIACgAAAi0CwQAXABoAAA
EyFCMHFRQGIycmNTUjJiY0NxM2NjIVEwc1BwIjCgpCUh4pM8caKgbbBHN+Aa91ASuXAX4LCgIEDnwaUyULAYQICAX+bwHR0QABACz/9gHaArwAIQAAATIVFAYjIwczMhYU
BiInJjQ2MzIXFjI2NTQjBwYmNRE0MwGrEwkMwwEha2mQ4jQIEA4BBUdLMVZWChQeArxTGkdJfMyBIA03ZQQdKSBQAQIVEQE5KQAAAgAj//YCFwLGABYAIQAAASYjIgc2Mz
IWFRQGIiY1NDYzMhUUBwYDNCYiBwYUFhYzMgGrKDVdDTQ7ZV+I6ISlhJYcClImTRQBByEbRQH8FngPaVtugamcttU9LDIW/s8fJw4NIC8tAAABABj//QHlArgAEQAAJQYi
JyY1EyMiNTQ2MyUyFxYXATkFygwEp8seDRABXigZDAUNEAkDBAHqYSE+ASwWFgAAAwAb//UCGgLFAA8AGAAhAAAlFAYiJjQ3JjQ2MhYGBxYWBRQWMjY1NCcGNzQmIyIHFB
c2AhqN64dhRILKeQFAKTX+xyM0IUUzbB8TMwJFItNifHfBSzumbGWZPh5fMB0jIx02Ix/hFh4xLSgmAAACACj/9gISAsYAFAAcAAA3FjI2NwYjIiY0NjIWFRQGIyI1NDYS
BhQWMjc0JnpLTD0FMh5pcoPkg4uJqhiPIylAFBquDzAzDnXXhqCcw9E5HmEBZClAJw5FPQABADL/+gJrAsAAHgAANxQjJyY1ETQyFRETNjMyFxQHAxMUBwYHBiMnJicnI/
peODLIegdJhQcBrsoTLj4TExggEnIQDg8DBAoCnxER/wABAA4XAgL+xv7pAg8oFwcCCCHaAAEAMf//A1oCvQAfAAAFIjUDAwYiJwMDBgYiJyY3EzQzMhYXExM2MzIWFRMU
BgLuWRV6BIACfg4BSjEXMAEXeiRoBnBiCYElZx1OARQBkf5qDAsBm/5xDwsDBxICihgLEP7FATwaCw79cAsKAAEALf/6Ag8CxAAVAAATNDMWFRE3NjIXBxMWBiMiJycVFC
I1LVtVYwecFoKWAk8aYAdjrwK0EAMK/oC3DwrU/ucEBQne3Q0MAAAAAAAEADYAAwABBAkAAAC8AAAAAwABBAkAAQAUALwAAwABBAkAAgAOANAAAwABBAkADgA0AN4AQwBv
AHAAeQByAGkAZwBoAHQAIAAoAGMAKQAgADIAMAAxADEAIABKAHUAYQBuACAATQBvAG4AdABvAHIAZQBhAG4AbwAgACgAagB1AGEAbgBAAHIAZQBtAG8AbABhAGMAaABhAC
4AYgBpAHoAKQAsACAAdwBpAHQAaAAgAFIAZQBzAGUAcgB2AGUAZAAgAEYAbwBuAHQAIABOAGEAbQBlAHMAIAAiAEwAaQBsAGkAdABhACAATwBuAGUAIgBMAGkAbABpAHQA
YQAgAE8AbgBlAFIAZQBnAHUAbABhAHIAaAB0AHQAcAA6AC8ALwBzAGMAcgBpAHAAdABzAC4AcwBpAGwALgBvAHIAZwAvAE8ARgBMAAMAAAAAAAD/tQAyAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAQAB//8ADwABAAAADAAAAAAAAAACAAEAAQAPAAEAAAABAAAACgAMAA4AAAAAAAAAAQAAAAoAFgAYAAFsYXRuAAgAAAAAAAAAAAAA
"""
_NUM_CAP = 30  # 比對時把數字放大／縮小到 30 點高
_NUM_PART = re.compile(r"\d+(?:\.\d?)?[kKM]?|\d{1,3}(?:,\d{3})*(?:,\d{0,3})?")
_NUM_FULL = re.compile(r"\d+(?:\.\d)?[kKM]?|\d{1,3}(?:,\d{3})+")
_num_cache = {}


def _num_glyph(c, blur):
    """一個字的樣子（稍微模糊，像螢幕上放大後那樣）：(圖, 左留白, 字的左緣, 字的右緣, 前進寬度)"""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    key = (c, round(blur, 1))
    if key not in _num_cache:
        if "font" not in _num_cache:
            import io
            _num_cache["font"] = ImageFont.truetype(io.BytesIO(base64.b64decode(_NUM_FONT)), round(_NUM_CAP / 45.5 * 64))
        f = _num_cache["font"]
        l, t, r, b = f.getbbox(c)
        im = Image.new("L", (r + 12, _NUM_CAP + 22))
        ImageDraw.Draw(im).text((6, 8 - f.getbbox("0")[1]), c, font=f, fill=255)
        _num_cache[key] = (im.filter(ImageFilter.GaussianBlur(blur)), 6, l, r, f.getlength(c))
    return _num_cache[key]


def match_number(crop):
    """拿遊戲的字型一個字一個字比對，回傳 [(差異, 文字)…]（差異小的在前）。crop＝深色底、淺色數字。"""
    from PIL import Image, ImageChops, ImageOps, ImageStat
    g = ImageOps.grayscale(crop)
    v = sorted(g.tobytes())
    lo, hi = v[len(v) // 5], v[-1 - len(v) // 50]
    if hi - lo < 80:
        return []
    g = g.point([max(0, min(255, (i - lo) * 255 // (hi - lo))) for i in range(256)])
    bb = g.point([255 if i > 100 else 0 for i in range(256)]).getbbox()
    if not bb or bb[3] - bb[1] < 7:
        return []
    g = ImageOps.expand(g, 6, 0)
    xl, y0, xr, y1 = (i + 6 for i in bb)
    best = {}
    for hh in (y1 - y0, (y1 - y0) * 0.87):  # 有逗號時，整串會比數字高一點
        for dc in (-1, -0.7, -0.4, -0.1, 0.2, 0.5):
            cap = hh + dc
            k = _NUM_CAP / cap
            w = round((xr - xl + 3) * k)
            blur = k * 0.45
            for dy in (-0.25, 0.25):
                z = g.transform((w, _NUM_CAP + 22), Image.AFFINE,
                                (1 / k, 0, xl - 1.5, 0, 1 / k, y0 + (hh - cap) / 2 + dy - 8 / k), Image.BICUBIC)
                ink = ImageStat.Stat(z).sum[0] / 255 or 1
                beam = [("", 1.5 * k, Image.new("L", z.size))]
                while beam:
                    nxt = []
                    for txt, x, base in beam:
                        for c in "0123456789.,kKM":
                            t = txt + c
                            if not _NUM_PART.fullmatch(t):
                                continue
                            im, pad, l, r, adv = _num_glyph(c, blur)
                            for d in (-0.6, 0, 0.6):
                                xx = x + d * k - (0 if txt else l)
                                if xx + r > w + 1.2 * k:
                                    continue
                                n = Image.new("L", z.size)
                                n.paste(im, (round(xx - pad), 0))
                                n = ImageChops.lighter(n, base)
                                df = ImageChops.difference(n, z)
                                cut = max(2, min(w, round(xx + r - 0.5 * k)))
                                nxt.append((ImageStat.Stat(df.crop((0, 0, cut, z.height))).sum2[0] / cut, t, xx + adv, n))
                                e = ImageStat.Stat(df).sum2[0] / 65025 / ink
                                if e < best.get(t, 9):
                                    best[t] = e
                    nxt.sort(key=lambda q: q[0])
                    beam, seen = [], set()
                    for q in nxt:
                        if q[1] not in seen:
                            seen.add(q[1])
                            beam.append(q[1:])
                            if len(beam) >= 4:
                                break
        if min(best.values(), default=9) < 0.062:
            break
    return sorted((e, t) for t, e in best.items() if _NUM_FULL.fullmatch(t))


def read_gold(top, box):
    """top＝遊戲上方的畫面，box＝「收成」的範圍 → 金幣（保守值），讀不準就回傳 None。"""
    nb = _number_before_rate(top, box)
    if not nb:
        return None
    r = match_number(top.crop(nb))
    if len(r) > 1 and r[0][0] < 0.07 and r[1][0] > r[0][0] * 1.05:
        return number_floor(r[0][1])
    # 對不上（例如遊戲換了字型）→ 改用 Windows 的文字辨識，它只會漏字、讀得偏少，不會多花錢
    toks = []
    for ln in _ocr_lines(_tiled_number(top, nb)):
        # 同一行的 5 份之間有大空隙 → 依空隙切開
        cur, end = "", None
        for w in ln:
            if end is not None and w[0] - end > w[3] * 0.6:
                toks.append(cur)
                cur = ""
            cur += w[4]
            end = w[0] + w[2]
        toks.append(cur)
    best = best_number(toks)
    return number_floor(best) if best else None


def ocr_gold():
    """用畫面辨識讀目前的金幣（保守值），讀不準就回傳 None。"""
    for t, h in _visible_game_windows(True):
        img = print_window(h)
        if img is None:
            continue
        top = img.crop((0, 0, img.width, max(60, int(img.height * 0.3)))).convert("RGB")
        for _, box in _find_words(_bar_lines(img, r"(?<!動)收成"), r"(?<!動)收成"):
            v = read_gold(top, box)
            if v is not None:
                return v
    return None


# ---- 收成紀錄 ----
def same_amount(a, b):
    """1,823 和提示上的 1.82k 算同一個數字。"""
    lo, hi = min(a, b), max(a, b)
    return lo == hi or (lo >= 1000 and hi - lo < (10 if hi < 10000 else 100 if hi < 100000 else 1000))


class HarvestLog:
    """每次收成記一行：時間、金幣、建材。存在設定檔旁邊，保留 180 天。"""
    KEEP_DAYS = 180

    def __init__(self, path=None):
        self.path = path or os.path.join(os.path.dirname(SETTINGS_FILE), "crrank_harvest_log.jsonl")
        self.lock = threading.Lock()
        self.rows = []
        self.changes = 0
        self.cloud, self.cloud_ver = {}, 0  # 登入帳號後，其他裝置的紀錄 {裝置: {天: [[時間, 金幣, 建材]…]}}
        self._all = (None, [])
        self.id, self.cleared = "", 0.0  # 這份紀錄的編號、上次清除的時間（擴充功能同步用）
        old = 0
        cut = time.time() - self.KEEP_DAYS * 86400
        try:
            with open(self.path, encoding="utf-8", errors="replace") as f:  # 檔案有壞掉的行就略過
                for line in f:
                    try:
                        d = json.loads(line)
                        if "id" in d:
                            self.id, self.cleared = str(d["id"])[:40], float(d.get("cleared") or 0)
                            continue
                        r = (float(d["t"]), float(d["g"]), float(d["m"]))
                    except (ValueError, KeyError, TypeError):
                        continue
                    if r[0] >= cut:
                        self.rows.append(r)
                    else:
                        old += 1
        except OSError:
            pass
        self.rows.sort()
        if old or not self.id:
            self.id = self.id or secrets.token_hex(8)
            self._rewrite()

    def _rewrite(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps({"id": self.id, "cleared": self.cleared}) + "\n")
                for t, g, m in self.rows:
                    f.write(json.dumps({"t": round(t), "g": g, "m": m}) + "\n")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def add(self, t, g, m):
        """同一次收成可能從畫面和擴充功能各來一次：20 秒內一樣的數量只記一次。"""
        return self.merge([(t, g, m)]) > 0

    def merge(self, rows):
        """加進一批紀錄（可以是以前的），已經有的、清除以前的不加；回傳加了幾筆。"""
        import bisect
        with self.lock:
            cut, n, tail = max(self.cleared, time.time() - self.KEEP_DAYS * 86400), 0, []
            for t, g, m in rows:
                t, g, m = float(t), float(g), float(m)
                if t <= cut:
                    continue
                i = bisect.bisect_left(self.rows, (t - 20,))
                while i < len(self.rows) and self.rows[i][0] <= t + 20:
                    if same_amount(self.rows[i][1], g) and same_amount(self.rows[i][2], m):
                        break
                    i += 1
                else:
                    n += 1
                    if tail is not None and (not self.rows or t >= self.rows[-1][0]):
                        self.rows.append((t, g, m))
                        tail.append((t, g, m))
                    else:
                        bisect.insort(self.rows, (t, g, m))
                        tail = None  # 插在中間 → 整份重寫
            if tail is None:
                self._rewrite()
            elif tail:
                try:
                    with open(self.path, "a", encoding="utf-8") as f:
                        for t, g, m in tail:
                            f.write(json.dumps({"t": round(t), "g": g, "m": m}) + "\n")
                except OSError:
                    pass
            if n:
                self.changes += 1
            return n

    def clear(self):
        with self.lock:
            self.rows, self.cleared = [], time.time()
            self.changes += 1
            self._rewrite()

    def for_panel(self, ver, days=8):
        """給擴充功能面板的紀錄（最近 8 天，含其他裝置）；和上次一樣（ver 沒變）就不附內容。"""
        since = time.time() - days * 86400
        rows = [[round(r[0], 1), r[1], r[2]] for r in self.all_rows() if r[0] > since]
        v = f"{len(rows)}:{rows[-1][0] if rows else 0}:{sum(r[1] + r[2] for r in rows):.0f}"
        out = {"id": self.id, "ver": v, "cleared": self.cleared}
        if v != ver:
            out["rows"] = rows
        return out

    def drop_until(self, t):
        """刪掉 t（含）以前的紀錄：在別的裝置按了「清除紀錄」。"""
        with self.lock:
            keep = [r for r in self.rows if int(r[0]) > t]
            if len(keep) != len(self.rows) or t > self.cleared:
                self.rows, self.cleared = keep, max(self.cleared, float(t))
                self.changes += 1
                self._rewrite()

    def set_cloud(self, cloud):
        with self.lock:
            self.cloud, self.cloud_ver = cloud, self.cloud_ver + 1

    @property
    def ver(self):
        return len(self.rows), self.cloud_ver, self.changes

    def all_rows(self):
        """這台＋其他裝置的紀錄，照時間排：(時間, 金幣, 建材, 裝置)，這台的裝置是空字串。同一次收成兩台都記到只算一次。"""
        with self.lock:
            if self._all[0] == self.ver:
                return self._all[1]
            cut = time.time() - self.KEEP_DAYS * 86400
            rows = [r + ("",) for r in self.rows]
            rows += [(float(r[0]), float(r[1]), float(r[2]), dev) for dev, days in self.cloud.items()
                     for day in days.values() for r in day if r[0] >= cut]
            rows.sort()
            out = []
            for r in rows:
                if not any(o[3] != r[3] and r[0] - o[0] <= 20 and same_amount(o[1], r[1]) and same_amount(o[2], r[2]) for o in out[-4:]):
                    out.append(r)
            self._all = (self.ver, out)
            return out

    @staticmethod
    def day_start(now=None, back=0):
        lt = time.localtime(now or time.time())
        return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - back, 0, 0, 0, 0, 0, -1))

    def total(self, since, until=None):
        r = [x for x in self.all_rows() if x[0] >= since and (until is None or x[0] < until)]
        return sum(x[1] for x in r), sum(x[2] for x in r), len(r)

    def days(self, n=14, now=None):
        """最近 n 天，每天 (月/日, 金幣, 建材, 次數)，舊的在前。"""
        edges = [self.day_start(now, b) for b in range(n - 1, -2, -1)]
        return [(time.strftime("%m/%d", time.localtime(a)),) + self.total(a, b) for a, b in zip(edges, edges[1:])]

    def hours(self, n=24, now=None):
        """最近 n 小時，每小時 (幾點, 金幣, 建材, 次數)，舊的在前。"""
        cur = (now or time.time()) // 3600 * 3600
        edges = [cur - 3600 * k for k in range(n - 1, -2, -1)]
        return [(time.strftime("%H:00", time.localtime(a)),) + self.total(a, b) for a, b in zip(edges, edges[1:])]

    def per_hour(self, since, until=None):
        """這段時間實際每小時賺多少 (金幣, 建材)：第一次收成之後收到的 ÷ 第一次到最後一次經過多久。不到 10 分鐘算不出來。"""
        r = [x for x in self.all_rows() if x[0] >= since and (until is None or x[0] < until)]
        span = r[-1][0] - r[0][0] if r else 0
        if span < 600:
            return None
        return sum(x[1] for x in r[1:]) / span * 3600, sum(x[2] for x in r[1:]) / span * 3600

    def summary(self, now=None):
        t = self.total(self.day_start(now))
        w = self.total(self.day_start(now, 6))
        return {"today": [round(t[0]), round(t[1]), t[2]], "week": [round(w[0]), round(w[1]), w[2]],
                "days": [[d, round(g), round(m)] for d, g, m, _ in self.days(7, now)]}


# ---- 🏁 目標：多久會存到、期限內要多少產量（和面板 /*goal*/ 那段算法一樣，改的時候兩邊要一起改） ----
def goal_num(t):
    """「1M」「50萬」「1,000,000」→ (數字, 是不是「+」開頭)；看不懂回傳 None。"""
    m = re.fullmatch(r"(\+?)\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*([kKmMbB萬億]?)", str(t).strip(), re.A)
    if not m:
        return None
    u = {"": 1, "k": 1e3, "m": 1e6, "b": 1e9, "萬": 1e4, "億": 1e8}[m.group(3).lower()]
    return float(m.group(2).replace(",", "")) * u, bool(m.group(1))


def goal_fmt(v):
    v = int(v + 0.5)
    if v < 10000:
        return f"{v:,}"
    div, k, unit = (1e3, 10, "k") if v < 1e6 else (1e6, 100, "M") if v < 1e9 else (1e9, 100, "B")
    x = int(v / div * k + 0.5) / k
    return (str(int(x)) if x == int(x) else repr(x)) + unit


def goal_dur(h):
    if h > 87600:
        return "超過 10 年"
    m = -int(-(h * 60 - 1e-6) // 1)
    if m < 60:
        return f"{max(1, m)} 分鐘"
    if m < 2880:
        return f"{m // 60} 小時" + (f" {m % 60} 分" if m % 60 else "")
    d, r = m // 1440, m % 1440 // 60
    return f"{d} 天" + (f" {r} 小時" if r else "")


def goal_at(now, h):
    return "" if h > 87600 else time.strftime("%m/%d %H:%M", time.localtime(now + h * 3600))


def goal_uptime(ts, rate, cap, every, now):
    """最近 24 小時有多少比例的時間倉庫沒有滿著停產（every＝固定間隔秒數，None＝自動判斷）。紀錄不到 30 分鐘回傳 None。"""
    a = sorted(t for t in ts if now - 86400 < t <= now)
    if len(a) < 2 or now - a[0] < 1800 or rate <= 0:
        return None
    ok = max(cap / rate * 3600, every or 60)
    down = sum(max(0.0, b - x - ok) for x, b in zip(a, a[1:] + [now]))
    return max(0.01, 1 - down / (now - a[0]))


def goal_plan(have, target, rate, cap, up, every, spend, left):
    """倉庫滿了會停產，所以每小時最多收到「上限 × 每小時收幾次」。left＝離期限幾小時，None＝沒設期限。"""
    smart_lim = cap * 60  # 自動判斷最快 1 分鐘收一次
    lim = cap * 3600 / every if every else smart_lim
    top = max(smart_lim, lim)
    u = 1.0 if up is None else up
    g, rem = min(rate, lim), target - have
    p = {"rem": rem, "full": rate - g, "idle": g * (1 - u), "net": g * u - spend, "best": min(rate, top) - spend, "u": u, "st": "", "every": None}
    p["eta"] = rem / p["net"] if p["net"] > 0 else None
    p["eta_best"] = rem / p["best"] if p["best"] > 0 else None
    if left is None or rem <= 0:
        return p
    if left <= 0:
        p["st"] = "late"
        return p
    nn = rem / left
    gross = p["gross"] = nn + spend
    need = p["need"] = gross / u
    if p["net"] >= nn:
        p["st"] = "ok"
    elif p["best"] >= nn:
        p["st"] = "tidy"
    elif gross > top:
        p["st"], p["min"] = "no", rem / (top - spend) if top > spend else None
    else:
        p["st"] = "both" if need > top else "rate"
        x = gross if p["st"] == "both" else need
        if x > lim:
            p["every"] = cap * 3600 / x
    return p


def goal_sort(o):
    return o["c"] / o["d"], -o["d"], o["n"]


def goal_invest(have, other, target, rate, cap, up, every, spend, left, opts):
    """現在先花錢升級：從回本最快的開始一個一個加，找出最早達成的做法（best）和剛好趕上期限的最少花費（hit）。
    opts＝[{"n": 名稱, "c": 花多少, "o": 另一種資源花多少, "d": 每小時多多少, "q": 最多幾個}]；只用現在手上有的錢。"""
    lim = cap * 3600 / every if every else cap * 60
    u, rem = 1.0 if up is None else up, target - have
    n0 = min(rate, lim) * u - spend
    r = {"t0": rem / n0 if n0 > 0 else None, "best": None, "hit": None}
    bt = 1e18 if r["t0"] is None else r["t0"]
    C = O = G = 0
    cnt, os_ = [], sorted(opts, key=goal_sort)
    for k, o in enumerate(os_):
        i = 0
        while i < min(o["q"], 2000) and rate + G < lim and C + o["c"] <= have and (other is None or O + o["o"] <= other):
            i, C, O, G = i + 1, C + o["c"], O + o["o"], G + o["d"]
            net = min(rate + G, lim) * u - spend
            if net <= 0:
                continue
            t = (rem + C) / net
            b, h = t < bt - 1e-9, not r["hit"] and left is not None and t <= left
            if not b and not h:
                continue
            x = {"t": t, "c": C, "o": O, "g": G, "back": C / net, "pass": C / (net - n0) if n0 > 0 and net > n0 else None, "k": k, "i": i}
            if b:
                bt, r["best"] = t, x
            if h:
                r["hit"] = dict(x)
        cnt.append(i)
    for x in (r["best"], r["hit"]):
        if x:
            ns = cnt[:x["k"]] + [x["i"]]
            x["items"] = [(o["n"], n, o["c"] * n, o["d"] * n) for o, n in zip(os_, ns) if n]
    return r


def goal_up_lines(nm, onm, rate, r, left, now, any_):
    F = goal_fmt
    late = left is not None and left > 0 and (r["t0"] is None or r["t0"] > left)
    x = r["hit"] if late and r["hit"] else r["best"]
    if not any_:
        return ["🚀 想更快：在「升級清單」填可以做幾個，會算要花多少、多久回本"]
    if not x:
        return ["🚀 清單裡的升級，現在買不起或達成前回不了本，直接存比較快"]
    head = ("🚀 要趕上期限：" if r["hit"] else "🚀 清單裡的升級做了還是趕不上期限，最快的做法：") if late else "🚀 想更快："
    out = [head + f"產量升到 {F(rate + x['g'])}／時（+{F(x['g'])}），" + (f"要花 {F(x['c'])} {nm}" if x["c"] > 0 else f"不用花{nm}")
           + (f"，另外要 {F(x['o'])} {onm}" if x["o"] > 0 else "")]
    out += [f"　・{n} ×{q}：+{F(d)}／時，" + (f"{F(c)} {nm}" if c > 0 else "免費") for n, q, c, d in x["items"][:5]]
    if len(x["items"]) > 5:
        out.append(f"　・還有 {len(x['items']) - 5} 種，看升級清單")
    if x["c"] > 0:
        out.append(f"💰 存款約 {goal_dur(x['back'])}回到升級前" + (f"；約 {goal_dur(x['pass'])}回本，之後進度就超過不升級" if x["pass"] is not None else ""))
    out.append("⏱ 升級後" + ("要超過 10 年才會達成" if x["t"] > 87600 else f"約 {goal_dur(x['t'])}後達成（{goal_at(now, x['t'])}）"
               + (f"，提早 {goal_dur(r['t0'] - x['t'])}" if r["t0"] is not None and r["t0"] <= 87600 and r["t0"] - x["t"] >= 1 / 60 else "")))
    return out


def goal_lines(nm, have, target, rate, cap, up, every, spend, left, now, onm, other, opts):
    F, p = goal_fmt, goal_plan(have, target, rate, cap, up, every, spend, left)
    out = [f"{nm} {F(have)}／{F(target)}（{min(100, int(have / target * 100 + 0.01))}%）"]
    if p["rem"] <= 0:
        return out + ["🎉 已經達成！"]
    r = goal_invest(have, other, target, rate, cap, up, every, spend, left, opts)
    if p["eta"] is None:
        out.append("⏱ 現在賺的不夠花，達不到")
    else:
        out.append("⏱ 照目前狀況要超過 10 年才會達成" if p["eta"] > 87600 else f"⏱ 照目前狀況約 {goal_dur(p['eta'])}後達成（{goal_at(now, p['eta'])}）")
    a = [f"{t} −{F(v)}" for t, v in (("滿倉停產", p["full"]), ("沒準時收", p["idle"]), ("花費", spend)) if v >= 1]
    out.append(f"📉 每小時產出 {F(rate)}" + (f"，扣掉{'、'.join(a)} → 實際 {'−' if p['net'] < 0 else '+'}{F(abs(p['net']))}" if a else ""))
    if up is None:
        out.append("（收成紀錄還不夠，先當作都準時收）")
    if p["eta_best"] is not None and p["eta_best"] <= 87600 and (p["eta"] is None or p["eta_best"] < p["eta"] * 0.95):
        out.append(f"💡 一直準時收的話約 {goal_dur(p['eta_best'])}就會達成")

    def up2(x):
        return f"{F(x)}／時（現在 {F(rate)}，還差 {F(x - rate)}）"
    if p["st"] == "late":
        out.append("📅 期限已經過了，請重新設定期限")
    elif left is not None:
        h = f"📅 期限 {goal_at(now, left)}（剩 {goal_dur(left)}）："
        if p["st"] == "ok":
            out.append(h + f"✅ 來得及，會提早 {goal_dur(left - p['eta'])}")
        elif p["st"] == "tidy":
            out.append(h + "⚠️ 現在這樣來不及，但產量夠了：一直準時收（開聰明間隔、不要中斷）就來得及")
        elif r["hit"]:
            out.append(h + "❌ 照現在的產量來不及，升級就來得及")
        elif p["st"] == "rate":
            out.append(h + f"❌ 來不及，產量至少要 {up2(p['need'])}" + (f"；一直準時收的話 {F(p['gross'])}／時就夠" if p["u"] < 0.97 and p["gross"] > rate else ""))
        elif p["st"] == "both":
            out.append(h + f"❌ 來不及，產量至少要 {up2(p['gross'])}，而且要一直準時收")
        else:
            out.append(h + f"❌ 辦不到：倉庫最多放 {F(cap)}，產量再高也收不了那麼快" + (f"，期限至少要 {goal_dur(p['min'])}" if p["min"] else ""))
        if p["every"] and not r["hit"]:
            out.append(f"⏲ 收成間隔也要縮到 {int(p['every'])} 秒以內（或開聰明間隔）")
    return out + goal_up_lines(nm, onm, rate, r, left, now, bool(opts))


def goal_date(text, now=None):
    """「2026/12/31 18:00」「12/31」「12月31日 6:30」「明天」「3天」「2天5小時」→ 時間戳；看不懂回傳 None。
    沒寫時間＝那天 23:59；沒寫年份而且已經過了＝明年。"""
    import datetime as D
    now = now or time.time()
    t = str(text).strip().replace("：", ":").replace("點", ":").replace("T", " ")
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)\s*天)?\s*(?:(\d+(?:\.\d+)?)\s*(?:個?小時|h))?\s*(?:內|後)?", t, re.A)
    if m and (m.group(1) or m.group(2)):
        return now + float(m.group(1) or 0) * 86400 + float(m.group(2) or 0) * 3600
    clock = r"(?:\s*(\d{1,2}):(\d{1,2})?分?)?"
    base = D.datetime.fromtimestamp(now)
    try:
        m = re.fullmatch(r"(今天|明天|後天)" + clock, t, re.A)
        if m:
            d, y = base.date() + D.timedelta(days="今明後".index(m.group(1)[0])), True
            hh, mm = m.group(2), m.group(3)
        else:
            m = re.fullmatch(r"(?:(\d{4})\s*[/.\-年]\s*)?(\d{1,2})\s*[/.\-月]\s*(\d{1,2})日?" + clock, t, re.A) \
                or re.fullmatch(r"(\d{4})(\d\d)(\d\d)" + clock, t, re.A)
            if not m:
                return None
            y, hh, mm = m.group(1), m.group(4), m.group(5)
            d = None if not y and (m.group(2), m.group(3)) in (("2", "29"), ("02", "29")) else D.date(int(y or base.year), int(m.group(2)), int(m.group(3)))
            if d is None:  # 2/29：找下一個閏年
                yy = next(x for x in range(base.year, base.year + 9) if (x % 4 == 0 and x % 100 or x % 400 == 0) and D.date(x, 2, 29) >= base.date())
                d, y = D.date(yy, 2, 29), True
        c = D.time(int(hh), int(mm or 0)) if hh else D.time(23, 59)
        ts = D.datetime.combine(d, c).timestamp()
        if ts <= now and not y:
            ts = D.datetime.combine(d.replace(year=d.year + 1), c).timestamp()
        return ts
    except (ValueError, OverflowError, OSError):
        return None


def clean_opts(v):
    """檢查升級清單（擴充功能送來的或備份檔裡的）：{名稱: [金幣, 建材, +金幣/時, +建材/時, 自動數量, 種類, 自己填的數量(可省略)]}。"""
    if not isinstance(v, dict) or len(v) > 200:
        raise ValueError
    out, n = {}, _num(0, 1e9)
    for k, o in v.items():
        if not isinstance(o, list) or not 6 <= len(o) <= 7 or o[5] not in ("up", "shop", "bag", "my"):
            raise ValueError
        out[str(k)[:40]] = [n(x) for x in o[:4]] + [_num(0, 1e6, True)(o[4]), o[5]] + [_num(0, 1e6, True)(x) for x in o[6:] if x is not None]
    return out


# ---- 通知 ----
WEBHOOK_RE = re.compile(r"https://(?:canary\.|ptb\.)?(?:discord|discordapp)\.com/api/webhooks/\d+/[\w-]+/?")
NTFY_RE = re.compile(r"[A-Za-z0-9_-]{6,64}")


def _post_json(url, body, timeout=10):
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "CRRank-AutoHarvest"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


class Alerts:
    """連續出問題才通知一次；同一個問題每小時最多提醒一次；恢復後說一聲。"""
    AFTER, REPEAT = 3, 3600

    def __init__(self, s, local=None):
        self.s = s
        self.local = local or (lambda title, text: None)  # 電腦右下角通知
        self.fail, self.active, self.last, self.text = 0, None, 0.0, ""
        self.once = {}

    def ok(self):
        self.fail = 0
        if self.active:
            self.active, self.text = None, ""
            self.send("恢復正常了 ✅", "又收成成功了。")

    def problem(self, kind, text, now=None):
        now = now or time.time()
        self.fail += 1
        try:
            after = max(1, int(self.s.get("alert_after", self.AFTER)))
        except (TypeError, ValueError):
            after = self.AFTER
        if self.fail < after:
            return False
        self.text = text
        if self.active == kind and now - self.last < self.REPEAT:
            return False
        if self.active and self.active != kind and now - self.last < 300:  # 原因換來換去時不要一直吵
            return False
        self.active, self.last = kind, now
        self.send("自動收成出問題了 ⚠️", text)
        return True

    def note(self, key, title, text, now=None):
        """單次事件（例如預算用完）：同一種每小時最多一次。"""
        now = now or time.time()
        if now - self.once.get(key, -1e9) < self.REPEAT:
            return False
        self.once[key] = now
        self.send(title, text)
        return True

    def send(self, title, text, wait=False):
        if not self.s.get("alert_on", True):
            return None
        th = threading.Thread(target=self._send, args=(title, text), daemon=True)
        th.start()
        if wait:
            th.join(25)
            return getattr(self, "result", {})

    def _send(self, title, text):
        res = {}
        if self.s.get("alert_local", True):
            try:
                self.local(title, text)
                res["電腦通知"] = True
            except Exception:
                res["電腦通知"] = False
        wh = str(self.s.get("alert_webhook") or "").strip()
        if WEBHOOK_RE.fullmatch(wh):
            try:
                res["Discord"] = _post_json(wh, {"content": f"**{title}**\n{text}", "allowed_mentions": {"parse": []}}) < 300
            except Exception:
                res["Discord"] = False
        tp = str(self.s.get("alert_ntfy") or "").strip()
        if NTFY_RE.fullmatch(tp):
            try:
                res["手機（ntfy）"] = _post_json("https://ntfy.sh/", {"topic": tp, "title": f"CR 自動收成：{title}", "message": text}) < 300
            except Exception:
                res["手機（ntfy）"] = False
        self.result = res


# ---- 時段 ----
def parse_hm(t):
    """「8:00」「24:00」→ 從 0 點起算的分鐘數，格式不對回傳 None。"""
    m = re.fullmatch(r"\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*", str(t))
    if not m:
        return None
    v = int(m.group(1)) * 60 + int(m.group(2))
    return v if int(m.group(2)) < 60 and v <= 1440 else None


def sched_wait(s, now=None):
    """現在在收成時段內回傳 0；時段外回傳離下一次開始還有幾秒。"""
    if not s.get("sched_on"):
        return 0.0
    a, b = parse_hm(s.get("sched_from", "08:00")), parse_hm(s.get("sched_to", "24:00"))
    if a is None or b is None or a % 1440 == b % 1440:
        return 0.0
    lt = time.localtime(now or time.time())
    x = lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec
    a, b = a % 1440 * 60, b * 60
    inside = a <= x < b if a < b else (x >= a or x < b)
    return 0.0 if inside else float((a - x) % 86400)


def sched_adjust(s, wait, now=None):
    """依時段調整「多久後再收成」：休息時段暫停就等到開始；改用較長間隔就拉長，但不會睡過頭。"""
    now = now or time.time()
    if not s.get("sched_on"):
        return wait
    if s.get("sched_mode", "pause") == "pause":
        return wait + sched_wait(s, now + wait)
    left = sched_wait(s, now)
    if left <= 0:
        return wait
    try:
        slow = max(60.0, float(s.get("sched_slow", 60)) * 60)
    except (TypeError, ValueError):
        slow = 3600.0
    return min(max(wait, slow), left)


# ---- 購買預算 ----
class Budget:
    """一輪購買的預算：至少留多少金幣、這一輪最多花多少。算不出來就不買。"""

    def __init__(self, s, gold):
        self.on = bool(s.get("budget_on"))
        self.keep = max(0.0, float(s.get("budget_keep") or 0))
        self.max = max(0.0, float(s.get("budget_max") or 0))
        self.gold, self.spent, self.skipped = gold, 0.0, 0
        self.why = ""

    def blocked(self):
        """整輪都不能買的原因（沒有就是空字串）。"""
        if not self.on or not self.keep:
            return ""
        if self.gold is None:
            return "讀不到目前的金幣，為了不超過預算先不買"
        if self.gold <= self.keep:
            return f"金幣約 {int(self.gold):,}，不超過要保留的 {int(self.keep):,}，先不買"
        return ""

    def allow(self, price):
        """這一下可不可以花 price；可以就記帳。price＝None 代表不知道價格。"""
        if not self.on or price == 0:
            return True
        if price is None:
            self.why = "有購買步驟沒填單價"
        elif self.max and self.spent + price > self.max:
            self.why = f"這一輪已花約 {int(self.spent):,}，再買會超過上限 {int(self.max):,}"
        elif self.keep and (self.gold is None or self.gold - self.spent - price < self.keep):
            self.why = f"再買會低於要保留的 {int(self.keep):,} 金幣"
        else:
            self.spent += price
            return True
        self.skipped += 1
        return False


def step_price(st):
    """步驟的單價：沒填時，名稱有「購買」的當作不知道價格（None），其他步驟不花錢（0）。"""
    v = st.get("price")
    if v in (None, ""):
        return None if st.get("type") != "scroll" and "購買" in str(st.get("name", "")) else 0.0
    return max(0.0, float(v))


# ---- 開機自動啟動 ----
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "CRRankAutoHarvest"


def autostart_get(key=RUN_KEY):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def autostart_set(on, key=RUN_KEY, exe=None):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{exe or sys.executable}" --autostart')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


class SingleInstance:
    """同時只開一個：第二次開啟時叫第一個把視窗打開，自己結束（不然會兩個一起點）。"""

    def __init__(self, name="CRRankAutoHarvest"):
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateMutexW.restype = self.k.CreateEventW.restype = ctypes.c_void_p
        self.name, self.mutex = name, None
        self.event = self.k.CreateEventW(None, False, False, name + "_show")

    def acquire(self, wait=0.0):
        end = time.time() + wait
        while True:
            h = self.k.CreateMutexW(None, False, self.name + "_mutex")
            if h and ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
                self.mutex = h
                return True
            if h:
                self.k.CloseHandle(ctypes.c_void_p(h))
            if time.time() >= end:
                return False
            time.sleep(0.5)

    def call_first(self):
        self.k.SetEvent(ctypes.c_void_p(self.event))

    def called(self):
        return self.k.WaitForSingleObject(ctypes.c_void_p(self.event), 0) == 0


# ---- 系統匣（右下角圖示） ----
def tray_image(running=False):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((2, 2, 61, 61), 15, fill="#1E2230")
    d.ellipse((13, 13, 50, 50), fill="#FFC93C")
    d.ellipse((23, 23, 40, 40), fill="#1E2230")
    if running:
        d.ellipse((38, 38, 62, 62), fill="#2ECC71", outline="#1E2230", width=3)
    return im


# ---- 設定備份 ----
def _num(lo, hi, integer=False):
    def f(v):
        import math
        if isinstance(v, bool):
            raise ValueError
        v = float(v)
        if not (math.isfinite(v) and lo <= v <= hi):
            raise ValueError
        return int(v) if integer or v == int(v) else v
    return f


def _flag(v):
    if not isinstance(v, bool):
        raise ValueError
    return v


def _choice(*opts):
    def f(v):
        if v not in opts:
            raise ValueError
        return v
    return f


def _hm(v):
    if parse_hm(v) is None:
        raise ValueError
    return str(v).strip()


def _clean_slots(v):
    if not isinstance(v, list) or not 1 <= len(v) <= 20:
        raise ValueError
    out = []
    for i, sl in enumerate(v):
        steps = []
        for st in sl.get("steps", [])[:200]:
            xy = _num(-100000, 100000, True)
            n = {"name": str(st.get("name", "步驟"))[:60], "type": _choice("click", "scroll")(st.get("type", "click")),
                 "x": None if st.get("x") is None else xy(st["x"]), "y": None if st.get("y") is None else xy(st["y"]),
                 "times": _num(1, 1000, True)(st.get("times", 1)), "wait": _num(0, 3600)(st.get("wait", 1))}
            if n["type"] == "scroll":
                n["dir"] = _choice("down", "up")(st.get("dir", "down"))
                n["amount"] = _num(1, 1000, True)(st.get("amount", 3))
            if st.get("price") not in (None, ""):
                n["price"] = _num(0, 1e9)(st["price"])
            steps.append(n)
        out.append({"name": str(sl.get("name", f"存檔{i + 1}"))[:30], "steps": steps})
    while len(out) < NUM_SLOTS:
        out.append({"name": f"存檔{len(out) + 1}", "steps": []})
    return out


_XY = _num(-100000, 100000, True)
BACKUP_KEYS = {
    "x": _XY, "y": _XY, "interval": _num(0.1, 1e6), "unit": _choice("秒", "分", "時"), "jitter": _num(0, 1e5),
    "limit": _num(0, 1e9, True), "restore": _flag, "click_now": _flag, "auto_rate": _flag, "auto_find": _flag,
    "rate_gold": _num(0, 1e9), "rate_mat": _num(0, 1e9),
    "buy_mode": _choice("restock", "interval"), "buy_every": _num(0.1, 1e6), "buy_offset": _num(0, 1e5), "buy_now": _flag,
    "buy_rotate": _flag, "buy_slot": _num(0, 19, True), "buy_slots": _clean_slots,
    "budget_on": _flag, "budget_keep": _num(0, 1e12), "budget_max": _num(0, 1e12),
    "idle_on": _flag, "idle_sec": _num(1, 600),
    "sched_on": _flag, "sched_from": _hm, "sched_to": _hm, "sched_mode": _choice("pause", "slow"), "sched_slow": _num(1, 1440),
    "goal_res": _choice("gold", "mat"), "goal_target": _num(0, 1e12), "goal_deadline": _num(0, 1e11), "goal_spend": _num(0, 1e9), "goal_done": _flag, "goal_opts": clean_opts,
    "alert_on": _flag, "alert_local": _flag, "tray_close": _flag, "auto_update": _flag, "remote_click": _flag,
}


def _webhook(v):
    if v and not WEBHOOK_RE.fullmatch(str(v)):
        raise ValueError
    return str(v)


def _ntfy(v):
    if v and not NTFY_RE.fullmatch(str(v)):
        raise ValueError
    return str(v)


def _btn_img(v):
    if v:
        b64_to_img(v)
    return str(v or "")


BACKUP_KEYS.update({"retry_on": _flag, "retry_n": _num(1, 5, True), "img_find": _flag, "btn_img": _btn_img, "fix_on": _flag,
                    "fix_reload": _flag, "alert_after": _num(1, 50, True),
                    "panic_key": _choice("F7", "F6", "F11", "F12", "Pause", "Ctrl+Alt+Q")})

# 每組設定各自存的項目（通知、熱鍵、開機啟動、帳號這些是整個程式共用的）；後面幾項是每個帳號不一樣的產量紀錄和視窗
PROFILE_KEYS = ("x", "y", "interval", "unit", "jitter", "limit", "restore", "click_now", "auto_rate", "auto_find", "img_find", "btn_img",
                "rate_gold", "rate_mat", "buy_mode", "buy_every", "buy_offset", "buy_now", "buy_rotate", "buy_slot", "buy_slots",
                "budget_on", "budget_keep", "budget_max", "sched_on", "sched_from", "sched_to", "sched_mode", "sched_slow",
                "game_caps", "ocr_rates2", "win",
                "goal_res", "goal_target", "goal_deadline", "goal_spend", "goal_have", "goal_auto", "goal_done", "goal_opts")
MAX_PROFILES = 8


def profile_take(s):
    """把目前的設定存成一組。"""
    import copy
    return {k: copy.deepcopy(s[k]) for k in PROFILE_KEYS if k in s}


def profile_put(s, data):
    """換成另一組設定；那組沒有的項目用預設值。"""
    import copy
    for k in PROFILE_KEYS:
        if k in data:
            s[k] = copy.deepcopy(data[k])
        elif k == "buy_slots":
            s[k] = default_slots()
        elif k in DEFAULTS:
            s[k] = DEFAULTS[k]
        else:
            s.pop(k, None)


def _clean_profiles(v):
    if not isinstance(v, list) or not 1 <= len(v) <= MAX_PROFILES:
        raise ValueError
    out = []
    for i, p in enumerate(v):
        data = {}
        for k, x in (p.get("data") or {}).items():
            if k in PROFILE_KEYS and k in BACKUP_KEYS:
                try:
                    data[k] = BACKUP_KEYS[k](x)
                except Exception:
                    pass
        if int(data.get("buy_slot", 0)) >= len(data.get("buy_slots", default_slots())):
            data["buy_slot"] = 0
        out.append({"name": str(p.get("name") or f"設定{i + 1}")[:12], "data": data})
    return out


BACKUP_KEYS.update({"profiles": _clean_profiles, "profile": _num(0, MAX_PROFILES - 1, True)})
PRIVATE_KEYS = {"alert_webhook": _webhook, "alert_ntfy": _ntfy}


def backup_dump(s, private=False):
    """匯出成 dict。遙控金鑰永遠不匯出；通知網址只有 private=True 才放。"""
    keys = dict(BACKUP_KEYS, **(PRIVATE_KEYS if private else {}))
    if s.get("profiles"):  # 視窗編號和產量紀錄只對這台電腦有意義，不匯出
        s = dict(s, profiles=[{"name": p["name"], "data": {k: v for k, v in p["data"].items() if k in BACKUP_KEYS}} for p in s["profiles"]])
    return {"app": "crrank-autoclicker", "kind": "settings", "ver": APP_VERSION, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "settings": {k: s[k] for k in keys if k in s}}


def backup_load(d):
    """檢查匯入的內容，回傳 (可以用的設定, 被略過的項目)。不是這個程式的備份就丟 ValueError。"""
    if not isinstance(d, dict) or d.get("app") != "crrank-autoclicker" or not isinstance(d.get("settings"), dict):
        raise ValueError("不是 CR Rank 自動收成器的備份檔")
    good, bad = {}, []
    for k, v in d["settings"].items():
        chk = BACKUP_KEYS.get(k) or PRIVATE_KEYS.get(k)
        if not chk:
            bad.append(str(k)[:40])
            continue
        try:
            good[k] = chk(v)
        except Exception:
            bad.append(k)
    if "buy_slots" in good and int(good.get("buy_slot", 0)) >= len(good["buy_slots"]):
        good["buy_slot"] = 0
    if "profiles" in good and int(good.get("profile", 0)) >= len(good["profiles"]):
        good["profile"] = 0
    if "profiles" not in good:
        good.pop("profile", None)
    return good, bad


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            # 只接受這台電腦上擴充功能送來的產量（自訂標頭讓一般網頁沒辦法偷送）
            import math
            self.connection.settimeout(5)
            origin = self.headers.get("Origin", "")
            path = urllib.parse.urlparse(self.path).path
            if path not in ("/api/ext_rates", "/api/ext_log") or self.client_address[0] != "127.0.0.1" \
                    or self.headers.get("X-CRAC") != "1" or (origin and not origin.startswith("chrome-extension://")):
                return self._send(404, "not found", "text/plain")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= (262144 if path == "/api/ext_log" else 32768):
                    raise ValueError
                d = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(d, dict):
                    raise ValueError

                def num(v, lo, hi):
                    v = float(v)
                    if not (math.isfinite(v) and lo <= v <= hi):
                        raise ValueError
                    return v
                if path == "/api/ext_log":
                    rows, now = d.get("rows"), time.time()
                    if not isinstance(rows, list) or len(rows) > 3000:
                        raise ValueError
                    rows = [(num(r[0], 0, 1e11), num(r[1], 0, 1e9), num(r[2], 0, 1e9)) for r in rows]
                    # 第一次連到這份紀錄（編號不一樣）→ 先只回編號，面板會從頭送一次
                    if str(d.get("id", "")) == app.log.id and app.log.merge([r for r in rows if r[0] <= now + 60 and r[1] + r[2] > 0]):
                        app.log_changed()
                    app.ext_seen[2] = now
                    return self._send(200, json.dumps(app.log.for_panel(str(d.get("ver", "")))), "application/json")
                now = time.time()
                if now - app.ext_seen[1] > 90:
                    app.ext_seen[0] = now
                app.ext_seen[1] = now
                st = {}
                for k in ("gold", "mat"):
                    if isinstance(d.get(k), dict):
                        st[k] = {"rate": num(d[k]["rate"], 0.001, 1e7),
                                 "cap": num(d[k].get("cap") or (2000 if k == "gold" else 1500), 1, 1e8)}
                if isinstance(d.get("pending"), list) and len(d["pending"]) == 2:
                    st["pending"] = (num(d["pending"][0], 0, 1e9), num(d["pending"][1], 0, 1e9))
                if isinstance(d.get("have"), str) and re.fullmatch(r"\d[\d,]*(?:\.\d+)?[kKmM萬]?", d["have"]):
                    st["have"] = number_floor(d["have"])
                if isinstance(d.get("haveM"), str) and re.fullmatch(r"\d[\d,]*(?:\.\d+)?[kKmM萬]?", d["haveM"]):
                    st["have_mat"] = number_floor(d["haveM"])
                if isinstance(d.get("spend"), (int, float)) and not isinstance(d["spend"], bool):
                    st["spend"] = num(d["spend"], 0, 1e9)
                if isinstance(d.get("ups"), dict):
                    st["ups"] = clean_opts(d["ups"])
                if isinstance(d.get("harvest"), list) and len(d["harvest"]) == 2:
                    g, m = num(d["harvest"][0], 0, 1e9), num(d["harvest"][1], 0, 1e9)
                    t = num(d.get("at", 0), 0, 1e14) / 1000.0
                    now = time.time()
                    app.on_ext_harvest(t if now - 86400 < t <= now + 60 else now, g, m)
                if st.get("gold") or st.get("mat"):
                    st["at"], st["where"], st["src"] = time.time(), "擴充功能", "ext"
                    app.ext_state = st
            except Exception:
                return self._send(400, "bad", "text/plain")
            self._send(200, "ok", "text/plain")

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            qs = dict(urllib.parse.parse_qsl(u.query))
            if u.path == "/crrank.user.js":
                return self._send(200, userscript(), "application/javascript; charset=utf-8")
            if qs.get("t") != app.token:
                return self._send(403, "需要正確的連結（請重新掃描電腦上的 QR Code）", "text/plain; charset=utf-8")
            if u.path == "/":
                html = PHONE_HTML.replace("__BM__", bookmarklet().replace("&", "&amp;").replace("<", "&lt;")) \
                                 .replace("__TOKEN__", app.token)
                return self._send(200, html, "text/html; charset=utf-8")
            if u.path.startswith("/api/"):
                cmd = u.path[5:]
                if cmd == "start":
                    app.root.after(0, app.start)
                elif cmd == "stop":
                    app.root.after(0, app.stop)
                elif cmd == "once":
                    threading.Thread(target=app.clicker.once, daemon=True).start()
                elif cmd == "set":
                    try:
                        v = float(qs.get("interval", ""))
                        if v > 0:
                            app.root.after(0, lambda: app.set_interval(v, qs.get("unit", "秒")))
                    except ValueError:
                        pass
                time.sleep(0.15)
                return self._send(200, json.dumps(app.clicker.status()), "application/json")
            self._send(404, "not found", "text/plain")
    return H


# ---------- 🌍 遠端遙控（不用同一個 Wi-Fi）：經公共 MQTT 中繼，全程 AES-256-GCM 加密 ----------
REMOTE_PAGE = "https://cxu4425-beep.github.io/crrank-autoclicker/remote.html"
REMOTE_BROKERS = [("broker.emqx.io", 8883), ("test.mosquitto.org", 8886)]  # 手機頁面用對應的 wss 位址


class MiniMQTT:
    """最小的 MQTT 3.1.1 用戶端（TLS、QoS 0），只用來轉送加密過的資料。"""

    def __init__(self, host, port, on_message, keepalive=30):
        self.host, self.port, self.on_message, self.keepalive = host, port, on_message, keepalive
        self.cid = "crrank-" + secrets.token_hex(6)
        self.sock = None
        self.lock = threading.Lock()
        self.alive = False

    @staticmethod
    def _rl(n):
        out = bytearray()
        while True:
            b, n = n % 128, n // 128
            out.append(b | (0x80 if n else 0))
            if not n:
                return bytes(out)

    @staticmethod
    def _s(t):
        b = t.encode("utf-8")
        return len(b).to_bytes(2, "big") + b

    def _pkt(self, h, body):
        return bytes([h]) + self._rl(len(body)) + body

    def _recv(self, n):
        buf = bytearray()
        while len(buf) < n:
            c = self.sock.recv(n - len(buf))
            if not c:
                raise ConnectionError("連線中斷")
            buf += c
        return bytes(buf)

    def _read(self):
        h = self._recv(1)[0]
        mul = n = 0
        mul = 1
        while True:
            b = self._recv(1)[0]
            n += (b & 127) * mul
            mul *= 128
            if not b & 128:
                break
        return h, (self._recv(n) if n else b"")

    def connect(self, timeout=12):
        import ssl
        raw = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        body = self._s("MQTT") + bytes([4, 2]) + self.keepalive.to_bytes(2, "big") + self._s(self.cid)
        self.sock.sendall(self._pkt(0x10, body))
        h, b = self._read()
        if h >> 4 != 2 or len(b) < 2 or b[1] != 0:
            raise ConnectionError("中繼伺服器拒絕連線")
        self.sock.settimeout(self.keepalive * 2)
        self.alive = True
        self.last_ping = time.time()

    def subscribe(self, topic):
        self._send(self._pkt(0x82, (1).to_bytes(2, "big") + self._s(topic) + b"\x00"))

    def publish(self, topic, payload):
        self._send(self._pkt(0x30, self._s(topic) + payload))

    def _send(self, data):
        with self.lock:
            self.sock.sendall(data)

    def ping_if_due(self):
        if time.time() - self.last_ping > self.keepalive * 0.6:
            self.last_ping = time.time()
            self._send(b"\xc0\x00")

    def loop(self):
        """在自己的執行緒跑：收訊息直到斷線。"""
        try:
            while self.alive:
                h, b = self._read()
                if h >> 4 == 3:
                    tl = int.from_bytes(b[:2], "big")
                    topic = b[2:2 + tl].decode("utf-8", "replace")
                    off = 2 + tl + (2 if (h >> 1) & 3 else 0)
                    self.on_message(topic, b[off:])
        except Exception:
            pass
        self.alive = False

    def close(self):
        self.alive = False
        try:
            self._send(b"\xe0\x00")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def _b64u(b):
    import base64
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64u(t):
    import base64
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def capture_frame(s, max_w=900, quality=55):
    """擷取遊戲視窗（找不到就整個螢幕），標出點擊位置，回傳 (JPEG, 螢幕範圍 (左, 上, 寬, 高))。"""
    from PIL import Image, ImageDraw, ImageGrab
    import io
    import ctypes.wintypes as wt
    box = None
    try:
        for pri, title, h in _chromium_pages():
            if pri < 1 and not user32.IsIconic(h):
                r = wt.RECT()
                user32.GetWindowRect(h, ctypes.byref(r))
                if r.right - r.left > 200 and r.bottom - r.top > 200:
                    box = (r.left, r.top, r.right, r.bottom)
                break
    except Exception:
        box = None
    if box is None:
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        box = (vx, vy, vx + user32.GetSystemMetrics(78), vy + user32.GetSystemMetrics(79))
    img = ImageGrab.grab(box, all_screens=True).convert("RGB")
    x, y = int(s.get("x", 0)) - box[0], int(s.get("y", 0)) - box[1]
    if 0 <= x < img.width and 0 <= y < img.height:  # 紅圈＝自動收成會點的位置
        d = ImageDraw.Draw(img)
        rr = max(10, img.width // 60)
        for k in (0, 1, 2):
            d.ellipse((x - rr - k, y - rr - k, x + rr + k, y + rr + k), outline=(255, 60, 60))
        d.line((x - rr * 2, y, x + rr * 2, y), fill=(255, 60, 60), width=2)
        d.line((x, y - rr * 2, x, y + rr * 2), fill=(255, 60, 60), width=2)
    if img.width > max_w:
        img = img.resize((max_w, int(img.height * max_w / img.width)), Image.BILINEAR)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue(), (box[0], box[1], box[2] - box[0], box[3] - box[1])


class RemoteLink:
    """把電腦接到中繼伺服器：每秒送狀態、手機頁面開著時送實時畫面，收手機的指令。"""

    def __init__(self, app):
        self.app = app
        s = app.s
        if not s.get("remote_id") or not s.get("remote_key"):
            self.new_keys(save=False)
        self.state = "未啟動"
        self.ok = False
        self.mq = None
        self.watch_until = 0.0
        self.hq_until = 0.0
        self.last_tap = ""
        self.stats, self.stats_at, self.stats_n = {}, 0.0, None
        self.seen = {}
        self.stop_evt = threading.Event()
        self.kick = threading.Event()
        self.thread = None

    def new_keys(self, save=True):
        self.app.s["remote_id"] = secrets.token_hex(10)
        self.app.s["remote_key"] = _b64u(secrets.token_bytes(32))
        if save:
            save_settings(self.app.s)

    def url(self):
        s = self.app.s
        return f"{REMOTE_PAGE}#{s['remote_id']}.{s['remote_key']}.{int(s.get('remote_broker', 0))}"

    def topic(self, d):
        return f"crrank/v1/{self.app.s['remote_id']}/{d}"

    # --- 加密 ---
    def _aes(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(_unb64u(self.app.s["remote_key"]))

    def seal(self, kind, data, d="up"):
        n = secrets.token_bytes(12)
        return n + self._aes().encrypt(n, kind + data, ("crrank-v1|" + d).encode())

    def open_(self, payload, d="down"):
        return self._aes().decrypt(payload[:12], payload[12:], ("crrank-v1|" + d).encode())

    # --- 執行 ---
    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_evt.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_evt.set()
        self.kick.set()
        if self.mq:
            self.mq.close()
        self.state, self.ok = "已關閉", False

    def restart(self):
        self.stop()
        if self.thread:
            self.thread.join(3)
        self.start()

    def _run(self):
        wait = 3
        while not self.stop_evt.is_set():
            host, port = REMOTE_BROKERS[int(self.app.s.get("remote_broker", 0)) % len(REMOTE_BROKERS)]
            self.state, self.ok = f"連線到 {host} 中…", False
            try:
                mq = MiniMQTT(host, port, self._on_msg)
                mq.connect()
                self.mq = mq
                mq.subscribe(self.topic("down"))
                threading.Thread(target=mq.loop, daemon=True).start()
                self.state, self.ok = f"已連線（{host}）", True
                wait = 3
                self._send_loop(mq)
            except Exception as ex:
                self.state = f"連線失敗，{wait} 秒後重試（{ex.__class__.__name__}）"
            self.ok = False
            if self.mq:
                self.mq.close()
            self.stop_evt.wait(wait)
            wait = min(60, wait * 2)

    def _send_loop(self, mq):
        last_status = last_frame = 0.0
        while mq.alive and not self.stop_evt.is_set():
            now = time.time()
            watching = now < self.watch_until
            if now - last_status >= (1 if watching else 20):
                last_status = now
                mq.publish(self.topic("up"), self.seal(b"S", json.dumps(self.status(), ensure_ascii=False).encode()))
            if watching and now - last_frame >= 1.5:
                last_frame = now
                try:
                    hq = now < self.hq_until
                    jpg, box = capture_frame(self.app.s, max_w=1600 if hq else 900, quality=70 if hq else 55)
                    meta = json.dumps({"box": list(box)}).encode()  # 畫面在螢幕上的位置：手機點哪裡就換算成螢幕座標
                    mq.publish(self.topic("up"), self.seal(b"G", len(meta).to_bytes(2, "big") + meta + jpg))
                except Exception:
                    pass
            mq.ping_if_due()
            self.kick.wait(0.25)
            self.kick.clear()

    def status(self):
        a = self.app
        st = dict(a.clicker.status())
        st.update(remote_click=bool(a.s.get("remote_click", True)), last_tap=self.last_tap,
                  ver=APP_VERSION, name=os.environ.get("COMPUTERNAME") or socket.gethostname() or "電腦",
                  auto_rate=bool(a.s.get("auto_rate")), buy=a.buyer.running,
                  buy_text=a.buyer.status(), smart=bool(a.smart_used), ts=int(time.time() * 1000))
        rs = a.rate_state if a.rate_ok else None
        if rs:
            sec = smart_wait_seconds(rs)
            st["rate"] = describe_state(rs) + (f" → 約 {max(1, round(sec / 60))} 分鐘後快滿" if sec else "")
        else:
            st["rate"] = "還沒讀到遊戲" if a.s.get("auto_rate") else "自動判斷已關閉"
        st["note"] = a.note if st["running"] else ""
        st["alert"] = a.alerts.text if a.alerts.active and st["running"] else ""
        if time.time() - self.stats_at > 10 or self.stats_n != a.log.ver:
            self.stats, self.stats_at, self.stats_n = a.log.summary(), time.time(), a.log.ver
        st["stats"] = self.stats
        return st

    def _on_msg(self, topic, payload):
        try:
            data = self.open_(payload)
        except Exception:
            return  # 不是用這把金鑰加密的 → 忽略
        if data[:1] != b"C":
            return
        try:
            c = json.loads(data[1:].decode("utf-8"))
        except Exception:
            return
        now = time.time()
        ts, nonce = c.get("ts", 0) / 1000.0, str(c.get("n", ""))
        if abs(now - ts) > 300 or not nonce or nonce in self.seen:  # 擋掉重播的舊指令
            return
        self.seen = {k: v for k, v in self.seen.items() if now - v < 600}
        self.seen[nonce] = now
        self.handle(c)
        self.kick.set()

    def handle(self, c):
        a, cmd = self.app, c.get("cmd")
        if cmd == "watch":
            self.watch_until = time.time() + 20
            self.hq_until = time.time() + 20 if c.get("hq") else 0  # 手機在放大檢視 → 傳高解析度
        elif cmd == "start":
            a.root.after(0, a.start)
        elif cmd == "stop":
            a.root.after(0, a.stop)
        elif cmd == "once":
            threading.Thread(target=a.clicker.once, daemon=True).start()
        elif cmd == "set":
            try:
                v = float(c.get("interval"))
                if v > 0:
                    a.root.after(0, lambda: a.set_interval(v, c.get("unit", "秒")))
            except (TypeError, ValueError):
                pass
        elif cmd == "auto_rate":
            def f():
                a.vauto_rate.set(bool(c.get("on")))
                a.set_auto_rate()
            a.root.after(0, f)
        elif cmd == "read":
            threading.Thread(target=a.read_rates, daemon=True).start()
        elif cmd == "buy":
            a.root.after(0, a.toggle_buy)
        elif cmd == "tap":
            self.tap(c)

    def tap(self, c):
        """手機在實時畫面上點一下 → 在電腦螢幕的同一點點擊（只能點在傳過去的畫面範圍內）。"""
        if not self.app.s.get("remote_click", True):
            self.last_tap = "電腦端關閉了「允許從手機點擊畫面」"
            return
        try:
            fx, fy = float(c["fx"]), float(c["fy"])
            l, t, w, h = (int(v) for v in c["box"])
        except (KeyError, TypeError, ValueError):
            return
        if not (0 <= fx <= 1 and 0 <= fy <= 1 and 0 < w <= 20000 and 0 < h <= 20000):
            return
        x, y = int(round(l + fx * (w - 1))), int(round(t + fy * (h - 1)))
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        if not (vx <= x < vx + vw and vy <= y < vy + vh):
            return
        threading.Thread(target=click_at, args=(x, y, True), daemon=True).start()
        self.last_tap = f"已在電腦點擊 ({x}, {y}) {time.strftime('%H:%M:%S')}"
        self.watch_until = max(self.watch_until, time.time() + 20)


# ---------- ☁ 帳號：用 Discord 登入，手機和電腦同步 ----------
ACCOUNT_API = "https://crrank-account.cxu4425.workers.dev"  # 帳號伺服器網址（server/worker.js 部署後填上）；空的就不顯示登入
SYNC_KEYS = ("interval", "unit", "jitter", "limit", "click_now", "auto_rate", "auto_find",
             "sched_on", "sched_from", "sched_to", "sched_mode", "sched_slow", "budget_on", "budget_keep", "budget_max",
             "buy_mode", "buy_every", "buy_offset", "buy_now", "buy_rotate")  # 座標、購買步驟、通知網址不同步
KIND_ICON = {"pc": "💻", "android": "📱", "web": "🌐"}


def login_code(ch):
    return f"{int(ch[:12], 16) % 1000000:06d}"


class ApiError(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


class Account:
    """帳號同步：設定和收成紀錄經帳號伺服器；「誰在收、開始／停止」經加密的 MQTT，馬上就到。"""
    PEER_SEC = 75      # 這麼久沒有消息就當作離線
    PULL_SEC = 600     # 沒有任何改變時，多久問一次伺服器

    def __init__(self, app):
        self.app, self.s = app, app.s
        if not re.fullmatch(r"[0-9a-f]{16}", str(self.s.get("acct_dev", ""))):
            self.s["acct_dev"] = secrets.token_hex(8)
        self.dev = self.s["acct_dev"]
        self.path = os.path.join(os.path.dirname(SETTINGS_FILE), "crrank_cloud.json")
        self.lock = threading.RLock()
        self.kick = threading.Event()
        self.mkick = threading.Event()
        self.quit_evt = threading.Event()
        self.login_evt = None     # 正在登入：設定這個事件就取消
        self.code = ""
        self.msg = ""
        self.devices, self.peers, self.seen = [], {}, {}
        self.chan = None          # (頻道, 金鑰)
        self.online = False
        self.known = {}           # 上次和伺服器一致的設定 {名稱: [值, 時間]}
        self.pending = set()
        self._reset_cache()
        if self.logged_in:
            self._load_cache()

    @property
    def logged_in(self):
        return bool(ACCOUNT_API and self.s.get("acct_token"))

    # --- 存檔 ---
    def _reset_cache(self):
        self.since, self.up, self.cleared = 0, {}, None
        self.known, self.pending = {}, set()

    def _load_cache(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            cloud = {str(dev): {int(k): [[float(x) for x in r[:3]] for r in v] for k, v in days.items()} for dev, days in d["cloud"].items()}
            up = {int(k): int(v) for k, v in d["up"].items()}
            known = {k: [v[0], int(v[1])] for k, v in d["known"].items() if k in SYNC_KEYS}
            self.since, self.cleared, self.devices = int(d["since"]), int(d["cleared"]), list(d["devices"])
            # 紀錄檔換過（不見了、重建）→ 不記得上傳過什麼，免得把雲端的紀錄當成「這台刪掉的」清掉
            same = d["log"] == self.app.log.id if "log" in d else bool(self.app.log.rows)
            self.up, self.known = up if same else {}, known
            self.app.log.set_cloud(cloud)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            self._reset_cache()  # 壞掉或沒有 → 全部重新下載

    def _save_cache(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"since": self.since, "cleared": self.cleared or 0, "up": self.up, "log": self.app.log.id, "devices": self.devices,
                           "known": {k: v for k, v in self.known.items() if k not in self.pending}, "cloud": self.app.log.cloud}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # --- 連線 ---
    def call(self, path, body=None, token=None, timeout=20):
        import urllib.error
        import urllib.request
        h = {"Content-Type": "application/json", "User-Agent": "CRRank-AutoHarvest"}
        if token:
            h["Authorization"] = "Bearer " + token
        req = urllib.request.Request(ACCOUNT_API + "/api/" + path, data=json.dumps(body or {}).encode("utf-8"), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as ex:
            try:
                text = json.loads(ex.read().decode("utf-8"))["error"]
            except Exception:
                text = f"伺服器回應 {ex.code}"
            raise ApiError(ex.code, text)

    # --- 登入、登出 ---
    def login(self):
        """開瀏覽器登入 Discord，等使用者在網頁上按確認。"""
        self.cancel_login()
        import hashlib
        v = _b64u(secrets.token_bytes(32))
        ch = hashlib.sha256(v.encode()).hexdigest()
        self.code, self.msg = login_code(ch), "在瀏覽器登入 Discord，代碼一樣就按確認"
        self.login_evt = evt = threading.Event()
        name = os.environ.get("COMPUTERNAME") or socket.gethostname() or "電腦"
        webbrowser.open(f"{ACCOUNT_API}/login?" + urllib.parse.urlencode({"c": ch, "d": self.dev, "k": "pc", "n": name}))
        threading.Thread(target=self._wait_login, args=(v, evt), daemon=True).start()

    def cancel_login(self):
        if self.login_evt:
            self.login_evt.set()
        self.login_evt, self.code, self.msg = None, "", ""

    def _wait_login(self, v, evt):
        end = time.time() + 600
        while time.time() < end and not evt.wait(2.5):
            try:
                r = self.call("poll", {"v": v})
            except Exception:
                continue  # 網路斷一下 → 再問
            if r.get("token") and not evt.is_set():
                with self.lock:
                    self._reset_cache()
                    self.app.log.set_cloud({})
                    self.s["acct_token"], self.s["acct_name"] = r["token"], str(r.get("name", ""))[:40]
                    save_settings(self.s)
                self.login_evt, self.code, self.msg = None, "", ""
                self.start()
                self.kick.set()
                return
        if not evt.is_set():
            self.login_evt, self.code, self.msg = None, "", "登入逾時，請再按一次"

    def forget(self, msg=""):
        """這台登出：雲端的紀錄從畫面上拿掉，這台自己的紀錄留著。"""
        with self.lock:
            self.s["acct_token"] = ""
            save_settings(self.s)
            self._reset_cache()
            self.devices, self.peers, self.chan, self.msg = [], {}, None, msg
            self.app.log.set_cloud({})
            try:
                os.remove(self.path)
            except OSError:
                pass
        self.mkick.set()
        self.app.root.after(0, self.app.refresh_log)

    def act(self, path, done, body=None):
        """在背景呼叫一個 API；done(錯誤文字或 "") 在主執行緒執行。"""
        tok = self.s.get("acct_token")

        def work():
            err = ""
            try:
                self.call(path, body, tok)
                self.send({"t": "N"})  # 叫其他裝置重新同步
            except ApiError as ex:
                err = "" if ex.status == 401 and path == "logout" else str(ex)
            except Exception:
                err = "連不上帳號伺服器，請檢查網路。"
            self.app.root.after(0, lambda: done(err))
        threading.Thread(target=work, daemon=True).start()

    # --- 設定和紀錄 ---
    def start(self):
        if self.logged_in and not getattr(self, "th", None):
            self.th = threading.Thread(target=self._run, daemon=True)
            self.th.start()
            threading.Thread(target=self._run_live, daemon=True).start()

    def _diff(self):
        """這台有沒有還沒上傳的改變。"""
        first = self.cleared is None
        for k in SYNC_KEYS:
            if k in self.s and (k not in self.known or self.known[k][0] != self.s[k]):
                # 第一次登入：帳號裡已經有的設定優先，沒有的才用這台的
                ts = 1 if first else max(int(time.time() * 1000), self.known.get(k, [0, 0])[1] + 1)
                self.known[k] = [self.s[k], ts]
                self.pending.add(k)
        days = {}
        with self.app.log.lock:
            for t, g, m in self.app.log.rows:
                days.setdefault(int(t // 86400), []).append([int(t), int(round(g)), int(round(m))])
        for d, n in self.up.items():
            if n:
                days.setdefault(d, [])  # 上傳過、現在一筆都不剩的那天 → 也要上傳，雲端才會跟著清掉
        oldest = int(time.time() // 86400) - HarvestLog.KEEP_DAYS
        return [(d, r) for d, r in sorted(days.items(), reverse=True) if d >= oldest and self.up.get(d) != len(r)]

    def _run(self):
        last, fail = 0.0, 0
        while not self.quit_evt.is_set():
            kicked = self.kick.wait(3)
            self.kick.clear()
            if not self.logged_in:
                last = 0.0
                continue
            try:
                with self.lock:
                    days = self._diff()
                wait = min(600, 15 * 2 ** fail) if fail else (5 if days or self.pending else self.PULL_SEC)
                if time.time() - last < wait and not (kicked and not fail):
                    continue
                last = time.time()
                self.sync(days[:40])
                fail = 0
                self.msg = ""
                if len(days) > 40:
                    self.kick.set()
            except ApiError as ex:
                fail = min(fail + 1, 6)
                if ex.status == 401:
                    self.forget("這台已經登出了，要同步請再登入一次")
                else:
                    self.msg = f"同步失敗：{ex}"
            except Exception:
                fail = min(fail + 1, 6)
                self.msg = "連不上帳號伺服器，等一下會自己再試"

    def sync(self, days=()):
        with self.lock:
            tok, sent = self.s.get("acct_token"), {k: list(self.known[k]) for k in self.pending}
            since = self.since
        r = self.call("sync", {"since": since, "settings": sent, "days": [[d, rows] for d, rows in days]}, tok)
        with self.lock:
            if self.s.get("acct_token") != tok:
                return  # 同步到一半登出了
            first = self.cleared is None
            cloud = {} if r["full"] else {k: dict(v) for k, v in self.app.log.cloud.items()}
            changed = bool(r["days"]) or r["full"]
            for dev, day, rows in r["days"]:
                cloud.setdefault(str(dev), {})[int(day)] = [[float(x) for x in row[:3]] for row in rows]
            if not first and r["cleared"] > self.cleared:
                self.app.log.drop_until(r["cleared"])
                cloud = {k: {d: [x for x in rows if int(x[0]) > r["cleared"]] for d, rows in v.items()} for k, v in cloud.items()}
                changed = True
                self.up = {}
            else:
                self.up.update({d: len(rows) for d, rows in days})
            for k, v in sent.items():
                if self.known.get(k) == v:
                    self.pending.discard(k)
            self.since, self.cleared, self.devices = int(r["rev"]), int(r["cleared"]), list(r["devices"])
            self.s["acct_name"] = str(r["name"])[:40]
            if changed:
                self.app.log.set_cloud(cloud)
            chan = (r["topic"], r["key"])
            if chan != self.chan:
                self.chan, self.peers = chan, {}
                self.mkick.set()
        if sent or days:
            self.send({"t": "N"})  # 叫其他裝置來拿
        self.app.root.after(0, lambda: self._apply(r["settings"], changed))

    def _apply(self, remote, log_changed):
        """（主執行緒）把別台改的設定放進來；這台剛改、還沒上傳的不動。"""
        good = {}
        with self.lock:
            for k, x in remote.items():
                if k not in SYNC_KEYS or k in self.pending or (k in self.known and self.s.get(k) != self.known[k][0]):
                    continue
                try:
                    v = BACKUP_KEYS[k](x[0])
                    self.known[k] = [v, int(x[1])]
                except (ValueError, TypeError, IndexError):
                    continue
                if self.s.get(k) != v:
                    self.s[k] = good[k] = v
            if good:
                save_settings(self.s)
            if remote or log_changed:
                self._save_cache()
        if good:
            self.app.show_synced(good)
        if log_changed:
            self.app.refresh_log()

    # --- 即時狀態、開始／停止（MQTT，內容用帳號的金鑰加密） ---
    def _aes(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(_unb64u(self.chan[1]))

    def send(self, o):
        mq, chan = getattr(self, "mq", None), self.chan
        if not mq or not mq.alive or not chan:
            return False
        o = dict(o, ts=int(time.time() * 1000), n=secrets.token_hex(8), **{"from": self.dev})
        n = secrets.token_bytes(12)
        try:
            mq.publish("crrank/a1/" + chan[0], n + self._aes().encrypt(n, json.dumps(o, ensure_ascii=False).encode(), b"crrank-a1"))
            return True
        except Exception:
            mq.close()
            return False

    def status(self):
        a = self.app
        run = a.clicker.running
        return {"t": "S", "name": os.environ.get("COMPUTERNAME") or "電腦", "kind": "pc", "ver": APP_VERSION, "running": run,
                "next": int(a.clicker.next_at * 1000) if run else 0, "count": a.clicker.count, "note": a.note if run else "",
                "alert": a.alerts.text if a.alerts.active and run else "", "started": int(self.s.get("acct_started") or 0) if run else 0,
                "ctl": bool(self.s.get("acct_ctl", True))}

    def _run_live(self):
        wait = 3
        while not self.quit_evt.is_set():
            chan = self.chan
            if not self.logged_in or not chan:
                self.mkick.wait(5)
                self.mkick.clear()
                continue
            mq = None
            try:
                mq = MiniMQTT(*REMOTE_BROKERS[0], self._on_msg)
                mq.connect()
                self.mq = mq
                mq.subscribe("crrank/a1/" + chan[0])
                threading.Thread(target=mq.loop, daemon=True).start()
                self.online, wait = True, 3
                self.send({"t": "Q"})  # 問大家現在的狀態
                self.kick.set()        # 斷線時可能漏了改變
                last, sig = 0.0, None
                while mq.alive and self.chan == chan and not self.quit_evt.is_set():
                    st = self.status()
                    cur = tuple(st.items())
                    if cur != sig and time.time() - last > 1 or time.time() - last > 30 or self.ask:
                        self.ask, last, sig = False, time.time(), cur
                        self.send(st)
                    mq.ping_if_due()
                    self.mkick.wait(0.5)
                    self.mkick.clear()
            except Exception:
                pass
            self.online = False
            if mq:
                mq.close()
            if self.chan == chan:
                self.quit_evt.wait(wait)
                wait = min(60, wait * 2)

    ask = False

    def _on_msg(self, topic, payload):
        try:
            o = json.loads(self._aes().decrypt(payload[:12], payload[12:], b"crrank-a1").decode("utf-8"))
            src, t, now = str(o["from"]), o.get("t"), time.time()
            ts, nonce = o["ts"] / 1000.0, str(o["n"])
            if src == self.dev or abs(now - ts) > 300 or nonce in self.seen:
                return
        except Exception:
            return
        self.seen = {k: v for k, v in self.seen.items() if now - v < 600}
        self.seen[nonce] = now
        if t == "S":
            if ts >= self.peers.get(src, {}).get("ts", 0) / 1000.0:
                self.peers[src] = dict(o, rx=now)
                self._one_only(src, o)
        elif t == "Q":  # 有裝置剛連上：告訴它這台的狀態，也看看它帶來什麼新東西
            self.ask = True
            self.mkick.set()
            self.kick.set()
        elif t == "N":
            self.kick.set()
        elif t == "C" and o.get("to") == self.dev and self.s.get("acct_ctl", True):
            if o.get("cmd") == "start":
                self.app.root.after(0, self.app.start)
            elif o.get("cmd") == "stop":
                self.app.root.after(0, self.app.stop)

    def _one_only(self, src, o):
        """兩台同時在收 → 後來開始的那台繼續，先開始的停下來。"""
        if not (self.s.get("acct_single", True) and o.get("running") and self.app.clicker.running):
            return
        mine, his = (int(self.s.get("acct_started") or 0), self.dev), (int(o.get("started") or 0), src)
        if his > mine:
            name = str(o.get("name") or "另一台")[:30]

            def f():
                if self.app.clicker.running and (int(self.s.get("acct_started") or 0), self.dev) < his:
                    self.app.stop()
                    self.handed = f"已交給「{name}」收成"
            self.app.root.after(0, f)
        else:
            self.ask = True  # 讓對方知道這台比較晚開始
            self.mkick.set()

    handed = ""

    def rows(self):
        """其他裝置：[(編號, 圖示＋名稱, 狀態文字, 有沒有在收, 能不能控制)]。只看網頁的不列。"""
        out, now = [], time.time()
        for d in self.devices:
            if d.get("id") == self.dev or d.get("kind") == "web":
                continue
            p = self.peers.get(d["id"])
            nm = f"{KIND_ICON.get(d.get('kind'), '•')} {str(d.get('name'))[:24]}"
            if not p or now - p["rx"] > self.PEER_SEC:
                out.append((d["id"], nm, "離線", False, False))
                continue
            run = bool(p.get("running"))
            left = max(0, int(p.get("next", 0) / 1000 - now))
            txt = "已停止" if not run else ("⚠️ " + str(p["alert"])[:60] if p.get("alert") else str(p.get("note") or "")[:60]
                                            or "執行中 · 下次 " + (f"{left // 60} 分 {left % 60:02d} 秒" if left >= 120 else f"{left} 秒"))
            out.append((d["id"], nm, txt, run, bool(p.get("ctl", True))))
        return out

    def stop(self):
        self.quit_evt.set()
        self.cancel_login()
        self.kick.set()
        self.mkick.set()
        if getattr(self, "mq", None):
            self.mq.close()


# ---------- 介面外觀 ----------
PAL = dict(bg="#F4F1EA", card="#FFFFFF", ink="#1E2230", muted="#6B7080", line="#E4DFD3", soft="#F1EDE3",
           accent="#FFC93C", accent_h="#F2B622", sky="#8FD3FF", sky_h="#6FC3F7", red="#FF6B6B", red_h="#F25252",
           head="#1E2230", green="#2A8A4A", blue="#2F6FDE", sel="#FFE8A6")
FONT = "Microsoft JhengHei UI"
UI_K = 1.0  # 螢幕縮放比例（高 DPI 時大於 1）


def WRAP(px=430):
    return int(px * UI_K)


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _indicator_img(n, radio, on, bg):
    """畫手機版風格的勾選框／圓點（3x3 超取樣去鋸齒）。"""
    import math
    P = PAL
    img = tk.PhotoImage(width=n + int(7 * UI_K), height=n)  # 右邊留透明空白當間距
    cbg, cline, cfill, cmark = _hex(bg), _hex(P["line"] if not on else P["accent_h"]), _hex("#FFFFFF" if not on else P["accent"]), _hex(P["ink"])
    rad = n * 0.22
    bw = max(1.2, n / 14)

    def inside_shape(x, y, inset):
        if radio:
            return math.hypot(x - n / 2, y - n / 2) <= n / 2 - 0.5 - inset
        lo, hi = 0.5 + inset, n - 0.5 - inset
        r = max(0.1, rad - inset)
        cx, cy = min(max(x, lo + r), hi - r), min(max(y, lo + r), hi - r)
        return lo <= x <= hi and lo <= y <= hi and math.hypot(x - cx, y - cy) <= r

    def seg(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)

    rows = []
    for yy in range(n):
        row = []
        for xx in range(n):
            acc = [0.0, 0.0, 0.0]
            for sy in (0.17, 0.5, 0.83):
                for sx in (0.17, 0.5, 0.83):
                    x, y = xx + sx, yy + sy
                    col = cbg
                    if inside_shape(x, y, 0):
                        col = cline
                        if inside_shape(x, y, bw):
                            col = cfill
                            if on and radio and math.hypot(x - n / 2, y - n / 2) <= n * 0.2:
                                col = cmark
                            if on and not radio and min(seg(x, y, n * .24, n * .52, n * .43, n * .71),
                                                        seg(x, y, n * .43, n * .71, n * .77, n * .31)) <= n * .075:
                                col = cmark
                    for i in range(3):
                        acc[i] += col[i]
            row.append("#%02x%02x%02x" % tuple(int(v / 9) for v in acc))
        rows.append("{" + " ".join(row) + "}")
    img.put(" ".join(rows), to=(0, 0))
    return img


def _indicators(root, st):
    n = int(17 * UI_K)
    imgs = {}
    for radio in (False, True):
        for on in (False, True):
            imgs[(radio, on)] = _indicator_img(n, radio, on, PAL["card"])
    root._crac_imgs = imgs  # 保留參照，不然圖片會被回收
    for w, radio in (("Checkbutton", False), ("Radiobutton", True)):
        el = f"Crac.{w}.indicator"
        st.element_create(el, "image", imgs[(radio, False)], ("selected", imgs[(radio, True)]), sticky="w")
        st.layout("T" + w, [(f"{w}.padding", {"sticky": "nswe", "children": [
            (el, {"side": "left", "sticky": ""}),
            (f"{w}.label", {"side": "left", "sticky": "nswe"})]})])


def setup_theme(root):
    st = ttk.Style(root)
    st.theme_use("clam")
    P = PAL
    root.configure(bg=P["bg"])
    st.configure(".", background=P["bg"], foreground=P["ink"], font=(FONT, 10), bordercolor=P["line"],
                 lightcolor=P["card"], darkcolor=P["line"], troughcolor=P["soft"], focuscolor=P["accent"],
                 selectbackground=P["sel"], selectforeground=P["ink"], insertcolor=P["ink"])
    st.configure("TFrame", background=P["bg"])
    st.configure("Card.TFrame", background=P["card"], relief="solid", borderwidth=1, bordercolor=P["line"])
    st.configure("Row.TFrame", background=P["card"])
    for name, extra in (("Card.TLabel", {}), ("Muted.TLabel", dict(foreground=P["muted"], font=(FONT, 9))),
                        ("Title.TLabel", dict(font=(FONT, 13, "bold"))), ("Bold.TLabel", dict(font=(FONT, 10, "bold"))),
                        ("Ok.TLabel", dict(foreground=P["green"], font=(FONT, 9))),
                        ("Info.TLabel", dict(foreground=P["blue"], font=(FONT, 10, "bold")))):
        st.configure(name, background=P["card"], **extra)
    st.configure("TButton", padding=(12, 6), background=P["soft"], bordercolor=P["line"], relief="flat", font=(FONT, 10))
    st.map("TButton", background=[("pressed", P["line"]), ("active", "#ECE6D8")])
    st.configure("Accent.TButton", background=P["accent"], bordercolor=P["accent_h"], font=(FONT, 10, "bold"))
    st.map("Accent.TButton", background=[("pressed", P["accent_h"]), ("active", P["accent_h"])])
    st.configure("TEntry", fieldbackground="#FFFFFF", bordercolor=P["line"], lightcolor="#FFFFFF", darkcolor=P["line"], padding=(8, 5))
    st.map("TEntry", bordercolor=[("focus", P["blue"])], lightcolor=[("focus", P["blue"])])
    st.configure("TCombobox", fieldbackground="#FFFFFF", background=P["soft"], bordercolor=P["line"], padding=(6, 3), arrowsize=14)
    st.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")], bordercolor=[("focus", P["blue"])])
    for w in ("TCheckbutton", "TRadiobutton"):
        st.configure(w, background=P["card"], indicatorbackground="#FFFFFF", indicatorforeground=P["ink"], padding=(0, 4),
                     indicatorsize=int(15 * UI_K), indicatormargin=(0, 0, int(6 * UI_K), 0), upperbordercolor=P["line"],
                     lowerbordercolor=P["line"])
        st.map(w, background=[("active", P["card"])], indicatorbackground=[("selected", P["accent"])])
    _indicators(root, st)
    st.configure("TNotebook", background=P["bg"], borderwidth=0, tabmargins=(10, 8, 10, 0))
    st.configure("TNotebook.Tab", padding=(18, 8), background="#E7E1D3", foreground=P["muted"], font=(FONT, 10, "bold"), borderwidth=0)
    st.map("TNotebook.Tab", background=[("selected", P["card"])], foreground=[("selected", P["ink"])],
           expand=[("selected", (0, 2, 0, 0))])
    st.configure("Treeview", background=P["card"], fieldbackground=P["card"], bordercolor=P["line"], rowheight=int(26 * UI_K), font=(FONT, 10))
    st.configure("Treeview.Heading", background=P["soft"], font=(FONT, 9, "bold"), relief="flat", padding=(4, 4))
    st.map("Treeview", background=[("selected", P["sel"])], foreground=[("selected", P["ink"])])
    st.configure("TSeparator", background=P["line"])
    st.layout("Slim.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    st.configure("Slim.Vertical.TScrollbar", background="#D6D0C2", troughcolor=P["bg"], bordercolor=P["bg"],
                 lightcolor="#D6D0C2", darkcolor="#D6D0C2", gripcount=0, arrowsize=int(8 * UI_K))
    st.map("Slim.Vertical.TScrollbar", background=[("active", "#BDB6A6")])
    return st


def _bg_of(w):
    """取得父元件的底色（tk 或 ttk 都可以）。"""
    try:
        return w.cget("background")
    except Exception:
        pass
    try:
        return ttk.Style().lookup(w.cget("style") or w.winfo_class(), "background") or PAL["bg"]
    except Exception:
        return PAL["bg"]


def rrect(cv, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上畫圓角矩形。"""
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


class RoundBtn(tk.Canvas):
    """手機版風格的圓角按鈕（也可當不能按的膠囊標籤）。"""

    KINDS = None

    def __init__(self, parent, text="", command=None, kind="soft", big=False, style=None, small=False):
        import tkinter.font as tkfont
        P = PAL
        kinds = {"soft": (P["soft"], "#E9E3D5", P["ink"]), "accent": (P["accent"], P["accent_h"], P["ink"]),
                 "sky": (P["sky"], P["sky_h"], P["ink"]), "red": (P["red"], P["red_h"], P["ink"]),
                 "tab": ("#2D3346", "#3A4158", "#C9CEDC"), "chip": ("#2D3346", "#2D3346", "#C9CEDC"),
                 "white": ("#FFFFFF", "#FFF4D6", P["ink"])}
        if style == "Accent.TButton":
            kind = "accent"
        self._bg, self._hover, self._fg = kinds.get(kind, kinds["soft"])
        size = 13 if big else (9 if small else 10)
        bold = big or small or kind in ("accent", "sky", "red", "tab")
        self._font = tkfont.Font(family=FONT, size=size, weight="bold" if bold else "normal")
        self._h = int((54 if big else (26 if small else 38)) * UI_K)
        self._padx = int((12 if small else 16) * UI_K)
        self._r = int((16 if big else (13 if small else 12)) * UI_K)
        self._text, self._cmd, self._hot, self._down = text, command, False, False
        super().__init__(parent, height=self._h, width=self._need(), bg=_bg_of(parent), highlightthickness=0, bd=0,
                         cursor="hand2" if command else "arrow")
        self.bind("<Configure>", lambda e: self.draw())
        if command:
            self.bind("<Enter>", lambda e: self._set(hot=True))
            self.bind("<Leave>", lambda e: self._set(hot=False, down=False))
            self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
            self.bind("<ButtonRelease-1>", self._release)

    def _need(self):
        return self._font.measure(self._text) + self._padx * 2

    def _set(self, hot=None, down=None):
        if hot is not None:
            self._hot = hot
        if down is not None:
            self._down = down
        self.draw()

    def _release(self, e):
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        self._set(down=False)
        if inside and self._cmd:
            self._cmd()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            w, h = self._need(), self._h
        fill = self._hover if (self._hot or self._down) else self._bg
        o = 1 if self._down else 0
        rrect(self, 0, 0, w - 1, h - 1, self._r, fill=fill, outline=fill)
        self.create_text(w / 2, h / 2 + o, text=self._text, font=self._font, fill=self._fg)

    def set_colors(self, bg, hover, fg=None):
        if (bg, hover, fg or self._fg) != (self._bg, self._hover, self._fg):
            self._bg, self._hover = bg, hover
            if fg:
                self._fg = fg
            self.draw()

    def config(self, cnf=None, **kw):
        changed = False
        if "text" in kw:
            t = kw.pop("text")
            if t != self._text:
                self._text = t
                super().configure(width=self._need())
                changed = True
        if "bg" in kw or "fg" in kw:  # 膠囊標籤：bg/fg 代表填色和字色
            bg, fg = kw.pop("bg", self._bg), kw.pop("fg", self._fg)
            if (bg, fg) != (self._bg, self._fg):
                self._bg = self._hover = bg
                self._fg = fg
                changed = True
        if cnf or kw:
            super().configure(cnf, **kw)
        if changed:
            self.draw()

    configure = config


class RoundBox(tk.Canvas):
    """圓角底框，內容放在 .inner；高度跟著內容自動變。"""

    def __init__(self, parent, fill, outline=None, radius=18, pad=(16, 12, 16, 14)):
        super().__init__(parent, bg=_bg_of(parent), highlightthickness=0, bd=0, height=20)
        self._fill, self._outline, self._r = fill, outline or fill, int(radius * UI_K)
        self._pad = [int(p * UI_K) for p in pad]
        self.inner = tk.Frame(self, bg=fill)
        self._win = self.create_window(self._pad[0], self._pad[1], window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._fit)
        self.bind("<Configure>", lambda e: self._redraw())

    def _fit(self, e):
        h = e.height + self._pad[1] + self._pad[3]
        if int(self.cget("height")) != h:
            self.configure(height=h)

    def _redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        self.itemconfigure(self._win, width=max(10, w - self._pad[0] - self._pad[2]))
        self.delete("bg")
        rrect(self, 1, 1, w - 2, h - 2, self._r, fill=self._fill, outline=self._outline, tags="bg")
        self.tag_lower("bg")


class ScrollFrame(ttk.Frame):
    """可以用滑鼠滾輪捲動的分頁內容。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=PAL["bg"], highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Slim.Vertical.TScrollbar")
        self.inner = ttk.Frame(self.canvas, padding=(14, 8, 10, 24))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.bind_all("<MouseWheel>", self._wheel, add="+")

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            if w is self:
                if self.inner.winfo_height() > self.canvas.winfo_height():
                    self.canvas.yview_scroll(int(-e.delta / 120), "units")
                return
            w = w.master


def card(parent, title, subtitle=None):
    """白色卡片＋標題，回傳放內容的框。"""
    box = RoundBox(parent, PAL["card"], PAL["line"], 18)
    box.pack(fill="x", pady=6)
    outer = box.inner
    ttk.Label(outer, text=title, style="Title.TLabel").pack(anchor="w")
    if subtitle:
        ttk.Label(outer, text=subtitle, style="Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w", pady=(0, 4))
    body = ttk.Frame(outer, style="Row.TFrame")
    body.pack(fill="x", pady=(6, 0))
    return body


def row(parent, pady=3):
    r = ttk.Frame(parent, style="Row.TFrame")
    r.pack(fill="x", pady=pady)
    return r


def lbl(parent, text, style="Card.TLabel", **kw):
    return ttk.Label(parent, text=text, style=style, **kw)


class PanicKey:
    """緊急停止的熱鍵：自己一個執行緒，畫面卡住時也收得到。
    只有正在收成或購買時才佔用這個鍵（別的程式這時候收不到），平常完全不影響。"""
    KEYS = {"F7": (0, 0x76), "F6": (0, 0x75), "F11": (0, 0x7A), "F12": (0, 0x7B), "Pause": (0, 0x13), "Ctrl+Alt+Q": (3, 0x51)}

    def __init__(self, app):
        self.app, self.done = app, threading.Event()
        self.mode = ""     # "hot"＝已向 Windows 登記、"poll"＝被別的程式佔用，改用偵測按鍵
        threading.Thread(target=self._run, daemon=True).start()

    def quit(self):
        self.done.set()

    def _busy(self):
        a = self.app
        return a.clicker.running or a.buyer.running or a.buyer.busy

    def _run(self):
        import ctypes.wintypes as wt
        msg, cur, was = wt.MSG(), None, True
        try:
            while not self.done.wait(0.04):
                want = self.app.s.get("panic_key", "F7") if self._busy() else None
                if want != cur:
                    if self.mode == "hot":
                        user32.UnregisterHotKey(None, 1)
                    cur, self.mode, was = want, "", True
                    if want:
                        mod, vk = self.KEYS.get(want, self.KEYS["F7"])
                        self.mode = "hot" if user32.RegisterHotKey(None, 1, mod | 0x4000, vk) else "poll"
                hit = False
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    hit = hit or msg.message == 0x0312  # WM_HOTKEY
                if self.mode == "poll":
                    keys = [vk] + [k for bit, k in ((1, 0x12), (2, 0x11)) if mod & bit]
                    down = all(user32.GetAsyncKeyState(k) & 0x8000 for k in keys)
                    hit, was = hit or (down and not was), down
                if hit and cur:
                    self.app.panic()
        finally:
            if self.mode == "hot":
                user32.UnregisterHotKey(None, 1)


class App:
    def __init__(self, autostart=False, resume=False, single=None):
        self.single = single
        self.s = load_settings()
        FINDER.s = self.s
        TARGET["win"] = self.s.get("win")
        self.token = secrets.token_urlsafe(8)
        self.clicker = Clicker(self.s)
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        try:
            dpi = user32.GetDpiForWindow(self.root.winfo_id()) or 96
            self.root.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            pass
        self.root.attributes("-topmost", True)
        global UI_K
        try:
            UI_K = max(1.0, (user32.GetDpiForWindow(self.root.winfo_id()) or 96) / 96.0)
        except Exception:
            UI_K = 1.0
        setup_theme(self.root)
        self.root.geometry(f"{int(560 * UI_K)}x{min(int(800 * UI_K), self.root.winfo_screenheight() - 90)}")
        self.root.minsize(int(520 * UI_K), int(520 * UI_K))
        self.clicker.on_change = lambda: self.root.after(0, self.refresh_btn)
        self.clicker.smart_fn = self.smart_wait
        self.clicker.click_fn = self.harvest_click
        self.clicker.post_fn = self.after_harvest
        self.clicker.gate_fn = self.harvest_gate
        self.clicker.retry_fn = self.harvest_retry
        self.clicker.adjust_fn = lambda w: sched_adjust(self.s, w)
        self.note = ""               # 為什麼現在沒在收（等你停手、休息時段…），顯示在狀態列
        self.harvest_lock = threading.Lock()
        self.seen_game = False       # 這次執行有沒有看過遊戲視窗
        self.found_btn = False       # 有沒有成功找到過「收成」按鈕
        self.last_ok_t = 0.0         # 上一次確定有收到的時間
        self.last_result = ""        # 上一次收成的結果（顯示在狀態列）
        self.money0 = None           # 點收成前的 (金幣, 建材)
        self.fixing = False          # 正在重新整理遊戲
        self.fix_stage, self.fix_last, self.fix_n = 0, 0.0, 0
        self.halted = ""             # 按了緊急停止的時間
        self.new_ver = None          # 找到的新版本
        self.ext_harvest = None      # 擴充功能回報的收成 (時間, 金幣, 建材)
        self.log = HarvestLog()
        self.acct = Account(self)
        self.tray = None
        self.alerts = Alerts(self.s, self.local_notify)
        self.rate_lock = threading.Lock()
        self.last_click_at = 0.0
        self.ext_state = None
        self.ext_seen = [0.0, 0.0, 0.0]  # 擴充功能：這次連上、最近一次送產量、最近一次同步紀錄的時間
        self.ocr = OcrRateTracker(self.s)
        self.ocr_waiting = False
        self.ocr_quick_n = 0
        self.last_harvest_read = None
        self.rate_state, self.rate_ok, self.rate_checked, self.smart_used = None, None, 0, False
        self.buyer = BuyRunner(self.s)
        self.buyer.on_change = lambda: self.root.after(0, self.refresh_buy)
        self.buyer.gate_fn = lambda: self.s.get("sched_mode") != "pause" or sched_wait(self.s) <= 0
        self.buyer.gold_fn = self.read_gold
        self.buyer.hold_fn = lambda: self.fixing
        self.buyer.alert_fn = lambda why: self.alerts.note("budget", "自動購買先停一下 💰", why)
        self.bg = BgBrowser()
        self.server = None
        self.url = ""
        self.build_ui()
        self.refresh_rate_lbl()
        threading.Thread(target=self.rate_watch, daemon=True).start()
        t = self.s.get("tab", 0)
        self.show_tab(t if t in (0, 1, 2, 3, 4) else 0)
        self.start_server()
        self.remote = RemoteLink(self)
        save_settings(self.s)
        self.draw_remote_qr()
        if self.s.get("remote_on", True):
            self.remote.start()
        self.acct.start()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Unmap>", self.on_unmap)
        self.start_tray()
        if autostart_get() and getattr(sys, "frozen", False):  # exe 換了位置或更新過 → 更新開機啟動的路徑
            try:
                autostart_set(True)
            except OSError:
                pass
        if autostart and self.tray:
            self.root.withdraw()
        if autostart or resume:
            self.root.after(1500, lambda: self.resume_jobs(autostart))
        self.root.after(200, self.poll)
        self._keys = {VK_F8: False, VK_F9: False, VK_F10: False}
        for vk in self._keys:
            user32.GetAsyncKeyState(vk)  # 清掉開程式之前按過的紀錄
        if self.s.get("auto_update", True):
            self.root.after(3000, lambda: self.check_update(quiet=autostart))
        self.root.after(6 * 3600 * 1000, self.update_tick)
        self.panic_key = PanicKey(self)
        if os.path.isdir(extension_dir()):  # 已經裝過擴充功能 → 把檔案更新成這一版的面板
            try:
                write_extension()
            except Exception:
                pass

    # ----- ① 依產量算收成間隔 -----
    def calc_interval(self):
        w = tk.Toplevel(self.root)
        w.title("依產量算收成間隔")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=12)
        f.pack()
        ttk.Label(f, justify="left", wraplength=320, text=(
            "把滑鼠移到遊戲上方的金幣、建材上，會看到「每小時產出 ___」。\n"
            "沒收成的產出最多累積金幣 2000、建材 1500，滿了就停產；這裡會算出快滿（90%）之前收一次的間隔。")).grid(row=0, column=0, columnspan=2, sticky="w")
        rs = self.rate_state or {}
        vg = tk.StringVar(value=str(int(rs["gold"]["rate"]) if rs.get("gold") else self.s.get("rate_gold", "")))
        vm = tk.StringVar(value=str(int(rs["mat"]["rate"]) if rs.get("mat") else self.s.get("rate_mat", "")))
        ttk.Label(f, text="金幣 每小時產出").grid(row=1, column=0, sticky="e", pady=(8, 0))
        ttk.Entry(f, textvariable=vg, width=10).grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Label(f, text="建材 每小時產出").grid(row=2, column=0, sticky="e")
        ttk.Entry(f, textvariable=vm, width=10).grid(row=2, column=1, sticky="w")
        res = ttk.Label(f, text="", foreground="#2a6db0")
        res.grid(row=3, column=0, columnspan=2, sticky="w", pady=6)

        def compute(apply=False):
            try:
                g = float(vg.get() or 0)
                m = float(vm.get() or 0)
            except ValueError:
                res.config(text="請輸入數字")
                return
            mins = smart_interval_minutes(g, m)
            if not mins:
                res.config(text="至少要填一個大於 0 的產量")
                return
            res.config(text=f"建議每 {mins} 分鐘收一次")
            if apply:
                self.s.update(rate_gold=g, rate_mat=m)
                self.viv.set(str(mins))
                self.vun.set("分")
                self.collect()
                w.destroy()

        b = ttk.Frame(f)
        b.grid(row=4, column=0, columnspan=2, sticky="we")
        RoundBtn(b, text="計算", command=compute).pack(side="left")
        RoundBtn(b, text="套用到間隔", command=lambda: compute(True)).pack(side="left", padx=6)

    # ----- ⑤ 自動更新 -----
    def update_tick(self):
        """一直開著也會每 6 小時看一次有沒有新版；有的話在視窗上面和右下角提醒，不會跳視窗擋住遊戲。"""
        if self.s.get("auto_update", True):
            self.check_update(quiet=True)
        self.root.after(6 * 3600 * 1000, self.update_tick)

    def show_update(self, data):
        tag = data.get("tag_name", "")
        told = self.new_ver and self.new_ver.get("tag_name") == tag
        self.new_ver = data
        self.upd_btn.config(text=f"⬇ 有新版 {tag}，點這裡更新")
        self.upd_btn.pack(fill="x", padx=int(18 * UI_K), pady=(0, int(10 * UI_K)), before=self.tab_bar)
        if not told:
            try:
                self.local_notify(f"有新版本 {tag} ⬇", "打開程式，點最上面的按鈕就能更新。")
            except Exception:
                pass

    def check_update(self, manual=False, quiet=False):
        def work():
            try:
                data = fetch_latest_release()
            except Exception as ex:
                if manual:
                    self.root.after(0, lambda: messagebox.showerror(APP_NAME, f"檢查更新失敗：{ex}"))
                return
            tag = data.get("tag_name", "")
            if ver_tuple(tag) <= ver_tuple(APP_VERSION):
                if manual:
                    self.root.after(0, lambda: messagebox.showinfo(APP_NAME, f"已經是最新版（v{APP_VERSION}）"))
                return
            if not manual and self.s.get("skip_ver") == tag:
                return
            self.root.after(0, lambda: (self.show_update(data), None if quiet else self.offer_update(data)))
        threading.Thread(target=work, daemon=True).start()

    def offer_update(self, data):
        tag = data.get("tag_name", "")
        notes = (data.get("body") or "").strip()
        if len(notes) > 500:
            notes = notes[:500] + "…"
        ans = messagebox.askyesnocancel(APP_NAME, f"有新版本 {tag}（目前 v{APP_VERSION}）\n\n{notes}\n\n"
                                                  "「是」立即更新　「否」以後再說　「取消」略過這個版本")
        if ans is None:
            self.s["skip_ver"] = tag
            save_settings(self.s)
            self.upd_btn.pack_forget()
            return
        if not ans:
            return
        asset = next((a for a in data.get("assets", []) if a.get("name") == "CRRank.exe"), None)
        if not getattr(sys, "frozen", False) or not asset:
            webbrowser.open(data.get("html_url", f"https://github.com/{REPO}/releases/latest"))
            return
        self.root.title(f"{APP_NAME} — 下載 {tag} 中…")
        threading.Thread(target=self._download_update, args=(asset["browser_download_url"], tag), daemon=True).start()

    def _download_update(self, url, tag):
        import subprocess
        import tempfile
        import urllib.request
        tmp = os.path.join(tempfile.gettempdir(), f"CRRank_update_{tag}.exe")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CRRank-AutoHarvest"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        pct = got * 100 // total
                        self.root.after(0, lambda p=pct: self.root.title(f"{APP_NAME} — 下載 {tag} {p}%"))
            if total and got != total:
                raise IOError("下載不完整")
        except Exception as ex:
            self.root.after(0, lambda: (self.root.title(APP_NAME), messagebox.showerror(APP_NAME, f"下載更新失敗：{ex}")))
            return
        subprocess.Popen([tmp, "--finish-update", sys.executable, str(os.getpid())])
        self.root.after(0, lambda: self.quit(silent=True))

    # ----- 🧩 Chrome 擴充功能（用原本的 Chrome，不用重新登入） -----
    def install_extension(self):
        import subprocess
        path = write_extension()
        try:
            os.startfile(path)
        except Exception:
            pass
        exe = BgBrowser.find_browser()
        page = "edge://extensions" if exe and exe.lower().endswith("msedge.exe") else "chrome://extensions"
        if exe:
            try:
                subprocess.Popen([exe, page])  # 在你原本的瀏覽器（同一個設定檔）打開擴充功能頁
            except Exception:
                pass
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
        except Exception:
            pass
        messagebox.showinfo(APP_NAME, (
            "擴充功能檔案已經準備好（資料夾路徑也複製到剪貼簿了）：\n" + path + "\n\n"
            f"在剛打開的 {page} 頁面：\n"
            "1. 打開「開發人員模式」\n"
            "2. 按「載入未封裝項目」，選上面這個資料夾（可以直接貼上路徑）\n"
            "3. 打開或重新整理知識領土，面板就會自動出現\n\n"
            "只要裝一次。以後更新程式，到擴充功能頁按它的「重新載入」(↻) 就會換成新版面板。"))

    def toggle_bg(self):
        if self.bg.running():
            self.bg.stop()
        elif not self.bg.start():
            messagebox.showerror(APP_NAME, "找不到 Chrome 或 Edge，背景模式需要其中一個。")

    # ----- UI -----
    def build_ui(self):
        P = PAL
        # ---- 頂部標題列（和手機版一樣：深色標題＋膠囊分頁） ----
        head = tk.Frame(self.root, bg=P["head"])
        head.pack(fill="x")
        top = tk.Frame(head, bg=P["head"])
        top.pack(fill="x", padx=int(18 * UI_K), pady=(int(14 * UI_K), int(10 * UI_K)))
        tt = tk.Frame(top, bg=P["head"])
        tt.pack(side="left")
        tk.Label(tt, text="🌾 CR Rank 自動收成", bg=P["head"], fg="#FFFFFF", font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(tt, text=f"v{APP_VERSION} · 知識領土小幫手", bg=P["head"], fg="#A7ADBF", font=(FONT, 9)).pack(anchor="w")
        chips = tk.Frame(top, bg=P["head"])
        chips.pack(side="right")
        self.chip_h = RoundBtn(chips, "收成 ● 停止", kind="chip", small=True)
        self.chip_h.pack(anchor="e", pady=(0, 4))
        self.chip_b = RoundBtn(chips, "購買 ● 停止", kind="chip", small=True)
        self.chip_b.pack(anchor="e")
        bar = self.tab_bar = tk.Frame(head, bg=P["head"])
        bar.pack(fill="x", padx=int(12 * UI_K), pady=(0, int(12 * UI_K)))
        self.upd_btn = RoundBtn(head, "", lambda: self.offer_update(self.new_ver), kind="accent")  # 有新版才會出現
        content = tk.Frame(self.root, bg=P["bg"])
        content.pack(fill="both", expand=True)
        pcs, buys, phs, logs, sets = (ScrollFrame(content) for _ in range(5))
        self.pages = [pcs, buys, phs, logs, sets]
        self.tab_btns = []
        for i, name in enumerate(("🖱 連點", "🛒 購買", "📱 手機", "📊 紀錄", "⚙ 設定")):
            t = RoundBtn(bar, name, command=lambda k=i: self.show_tab(k), kind="tab")
            t.pack(side="left", padx=int(3 * UI_K))
            self.tab_btns.append(t)
        self.cur_tab = 0
        self.build_buy_tab(buys.inner)
        self.build_log_tab(logs.inner)
        self.build_set_tab(sets.inner)
        pc, ph = pcs.inner, phs.inner

        self.build_profiles(pc)

        # ---- 點擊位置 ----
        c = card(pc, "🎯 點擊位置")
        self.vfind = tk.BooleanVar(value=self.s.get("auto_find", True))
        ttk.Checkbutton(c, text="自動找「收成」按鈕（推薦）", variable=self.vfind,
                        command=lambda: self.put("auto_find", bool(self.vfind.get()))).pack(anchor="w")
        lbl(c, "每次收成前先在遊戲畫面上找按鈕，視窗移動、按鈕換位置都點得到；停在主選單會自動按「繼續遊戲」，被擋住就先不點。"
               "找不到才用下面的座標。", "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w", pady=(0, 6))
        self.vimg = tk.BooleanVar(value=self.s.get("img_find", True))
        ttk.Checkbutton(c, text="先用圖片比對找（快，換解析度、縮放也不會點歪）", variable=self.vimg,
                        command=lambda: self.put("img_find", bool(self.vimg.get()))).pack(anchor="w")
        r = row(c)
        RoundBtn(r, text="🔍 找找看", command=self.try_find).pack(side="left")
        RoundBtn(r, text="🖼 自己框按鈕圖片", command=self.pick_image).pack(side="left", padx=6)
        self.img_reset = RoundBtn(r, text="用回內建", command=self.reset_image)
        self.img_lbl = lbl(c, "", "Muted.TLabel", wraplength=WRAP(), justify="left")
        self.img_lbl.pack(anchor="w", pady=(0, 6))
        self.refresh_img()
        r = row(c)
        self.vx = tk.IntVar(value=self.s["x"])
        self.vy = tk.IntVar(value=self.s["y"])
        lbl(r, "X").pack(side="left")
        ttk.Entry(r, textvariable=self.vx, width=8).pack(side="left", padx=(6, 16))
        lbl(r, "Y").pack(side="left")
        ttk.Entry(r, textvariable=self.vy, width=8).pack(side="left", padx=6)
        r = row(c, 6)
        RoundBtn(r, text="🎯 在螢幕上選位置", style="Accent.TButton", command=self.pick).pack(side="left", fill="x", expand=True)
        RoundBtn(r, text="測試收成一次", command=self.test_click).pack(side="left", fill="x", expand=True, padx=(8, 0))
        lbl(c, "或把滑鼠移到「收成」按鈕上按 F8 記錄", "Muted.TLabel").pack(anchor="w")

        # ---- 自動判斷產量 ----
        c = card(pc, "🤖 自動判斷每小時產量",
                 "讀你開著的知識領土（分頁或「在應用程式中開啟」的視窗都可以），算出金幣或建材快滿（90%）前收成。"
                 "有裝擴充功能最準；沒有的話用畫面辨識估算。")
        self.vauto_rate = tk.BooleanVar(value=self.s.get("auto_rate", True))
        r = row(c)
        ttk.Checkbutton(r, text="自動判斷收成時間", variable=self.vauto_rate, command=self.set_auto_rate).pack(side="left")
        RoundBtn(r, text="🔍 立即讀取", command=lambda: threading.Thread(target=self.read_rates, daemon=True).start()).pack(side="right")
        self.rate_lbl = lbl(c, "讀取中…", "Muted.TLabel", wraplength=WRAP(), justify="left")
        self.rate_lbl.pack(anchor="w", pady=(4, 0))

        # ---- 間隔 ----
        c = card(pc, "⏱ 間隔與選項", "開著自動判斷時，這個間隔只在讀不到遊戲時使用。")
        r = row(c)
        lbl(r, "每").pack(side="left")
        self.viv = tk.StringVar(value=str(self.s["interval"]))
        ttk.Entry(r, textvariable=self.viv, width=8).pack(side="left", padx=6)
        self.vun = tk.StringVar(value=self.s["unit"])
        ttk.Combobox(r, textvariable=self.vun, values=list(UNIT_SEC), width=4, state="readonly").pack(side="left")
        lbl(r, "點一次").pack(side="left", padx=6)
        RoundBtn(r, text="📊 依產量算", command=self.calc_interval).pack(side="right")
        r = row(c)
        lbl(r, "隨機誤差 ±").pack(side="left")
        self.vjit = tk.StringVar(value=str(self.s["jitter"]))
        ttk.Entry(r, textvariable=self.vjit, width=6).pack(side="left", padx=6)
        lbl(r, "秒").pack(side="left")
        lbl(r, "次數上限").pack(side="left", padx=(20, 0))
        self.vlim = tk.StringVar(value=str(self.s["limit"]))
        ttk.Entry(r, textvariable=self.vlim, width=6).pack(side="left", padx=6)
        lbl(r, "（0＝無限）", "Muted.TLabel").pack(side="left")
        self.vres = tk.BooleanVar(value=self.s["restore"])
        ttk.Checkbutton(c, text="點完把滑鼠移回原位", variable=self.vres).pack(anchor="w", pady=(4, 0))
        self.vnow = tk.BooleanVar(value=self.s["click_now"])
        ttk.Checkbutton(c, text="按開始時立刻先點一次", variable=self.vnow).pack(anchor="w")

        # ---- 開始 ----
        c = card(pc, "▶ 自動收成")
        self.btn = RoundBtn(c, "▶  開始自動收成  (F9)", self.toggle, kind="accent", big=True)
        self.btn.pack(fill="x")
        self.panic_btn = RoundBtn(c, "🛑  全部停止  (F7)", self.panic)
        self.panic_btn.pack(fill="x", pady=(8, 0))
        self.status = lbl(c, "已停止", "Info.TLabel", wraplength=WRAP(), justify="left")
        self.status.pack(anchor="w", pady=(8, 0))
        lbl(c, "提示：這個模式會移動真的滑鼠，遊戲畫面要露出來。你在用電腦時會等你停一下再點（可以在「⚙ 設定」改）。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w")
        RoundBtn(c, text="🌐 開啟知識領土網站", command=lambda: webbrowser.open(GAME_URL)).pack(fill="x", pady=(8, 0))
        self.build_account(pc)

        # ---- 背景模式 ----
        c = card(pc, "🌙 背景模式", "遊戲不用放在前台：用面板直接點網頁上的按鈕，分頁放背景、被蓋住都會繼續跑。")
        RoundBtn(c, text="🧩 用原本的 Chrome（安裝擴充功能，不用重新登入）", style="Accent.TButton",
                   command=self.install_extension).pack(fill="x")
        lbl(c, "推薦。只要裝一次，之後在平常的 Chrome 打開知識領土就會自動出現面板，Chrome 也不會把遊戲分頁卸載。",
            "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w", pady=(4, 8))
        self.bgbtn = RoundBtn(c, text="開啟專用背景視窗（要另外登入）", command=self.toggle_bg)
        self.bgbtn.pack(fill="x")
        self.bglbl = lbl(c, "未開啟", "Muted.TLabel", wraplength=WRAP())
        self.bglbl.pack(anchor="w", pady=(4, 0))

        # ---- 手機分頁：遠端遙控（任何網路） ----
        c = card(ph, "🌍 遠端遙控（不用同一個 Wi-Fi）",
                 "用手機相機掃描一次就會記住，之後直接打開遙控頁面就好。4G／5G或別的Wi-Fi都能遙控，還看得到電腦的實時畫面（紅圈＝會點的位置）。")
        qbox = tk.Frame(c, bg="#FFFFFF", highlightbackground=P["line"], highlightthickness=1, padx=8, pady=8)
        qbox.pack(pady=6)  # QR Code 保持方形白底，手機比較好掃
        self.rqr = tk.Canvas(qbox, width=240, height=240, bg="white", highlightthickness=0)
        self.rqr.pack()
        self.vremote = tk.BooleanVar(value=self.s.get("remote_on", True))
        r = row(c)
        ttk.Checkbutton(r, text="允許遠端遙控", variable=self.vremote, command=self.set_remote).pack(side="left")
        self.vrclick = tk.BooleanVar(value=self.s.get("remote_click", True))
        ttk.Checkbutton(c, text="允許從手機點擊電腦畫面（手機上開「👆 點擊模式」，點畫面＝電腦點那裡）", variable=self.vrclick,
                        command=lambda: (self.s.__setitem__("remote_click", bool(self.vrclick.get())), save_settings(self.s))
                        ).pack(anchor="w", pady=(2, 0))
        RoundBtn(r, text="🔄 換新連結", command=self.renew_remote).pack(side="right")
        RoundBtn(r, text="🔗 複製連結", command=self.copy_remote).pack(side="right", padx=(0, 6))
        self.remote_lbl = lbl(c, "", "Info.TLabel", wraplength=WRAP())
        self.remote_lbl.pack(anchor="w", pady=(4, 0))
        lbl(c, "🔒指令和畫面經公共中繼伺服器（broker.emqx.io）轉送，但全部用只存在這個QR Code裡的金鑰加密"
               "（AES-256），伺服器看不到內容。畫面只在手機頁面開著時才傳。連結外流的話按「換新連結」，舊的就失效。",
            "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w", pady=(4, 0))

        # ---- 手機分頁：同一個 Wi-Fi（書籤、使用者腳本、區網遙控） ----
        c = card(ph, "📶 同一個 Wi-Fi：書籤／使用者腳本", "手機和電腦連同一個 Wi-Fi，掃描後照頁面說明在手機瀏覽器裝自動收成面板。")
        qbox = tk.Frame(c, bg="#FFFFFF", highlightbackground=P["line"], highlightthickness=1, padx=8, pady=8)
        qbox.pack(pady=6)
        self.qr = tk.Canvas(qbox, width=220, height=220, bg="white", highlightthickness=0)
        self.qr.pack()
        self.url_lbl = ttk.Entry(c, width=44)
        self.url_lbl.pack(fill="x", pady=(4, 0))
        c = card(ph, "📖 手機頁面能做什麼")
        for t in ("•書籤／使用者腳本：在手機瀏覽器的遊戲頁上自動點「收成」，可設間隔、自動找按鈕或自訂位置。",
                  "•遙控：用手機開始／停止電腦這邊的連點、改間隔（不同網路請用上面的遠端遙控）。",
                  "•iPhone 也能用：掃描後照頁面裡的「iPhone 教學」設定。",
                  "第一次啟動時 Windows 防火牆若跳出詢問，請按「允許」。"):
            lbl(c, t, wraplength=WRAP(), justify="left").pack(anchor="w", pady=2)
        c = card(ph, "📁 檔案")
        RoundBtn(c, text="📁 匯出手機用檔案（腳本、書籤、說明）", command=self.export).pack(fill="x")
        RoundBtn(c, text="在電腦瀏覽器開啟手機頁", command=lambda: webbrowser.open(self.url)).pack(fill="x", pady=(6, 0))

    # ----- 👤 設定組 -----
    def build_profiles(self, f):
        c = card(f, "👤 設定組", "不同帳號或遊戲區各存一組：間隔、位置、購買、預算、時段都分開，點名字就切換。")
        self.prof_box = tk.Frame(c, bg=PAL["card"])
        self.prof_box.pack(fill="x")
        for i in range(4):
            self.prof_box.columnconfigure(i, weight=1, uniform="p")
        r = row(c, (8, 0))
        RoundBtn(r, text="＋ 新增", command=self.add_profile, small=True).pack(side="left")
        RoundBtn(r, text="改名", command=self.rename_profile, small=True).pack(side="left", padx=6)
        RoundBtn(r, text="刪除", command=self.del_profile, small=True).pack(side="left")
        RoundBtn(r, text="🪟 選遊戲視窗", command=self.pick_window, small=True).pack(side="right")
        self.win_lbl = lbl(c, "", "Muted.TLabel", wraplength=WRAP(), justify="left")
        self.win_lbl.pack(anchor="w", pady=(4, 0))
        self.refresh_profiles()

    def refresh_profiles(self):
        for w in self.prof_box.winfo_children():
            w.destroy()
        for i, p in enumerate(self.s["profiles"]):
            on = i == self.s["profile"]
            RoundBtn(self.prof_box, text=("✔ " if on else "") + p["name"], command=lambda k=i: self.switch_profile(k),
                     kind="accent" if on else "soft").grid(row=i // 4, column=i % 4, sticky="we", padx=2, pady=2)
        self.win_lbl.config(text="已指定遊戲視窗：同時開好幾個遊戲時只點那一個。" if self.s.get("win") else
                            "同時開好幾個遊戲視窗時，按「選遊戲視窗」指定要點哪一個。")

    def switch_profile(self, i, save=True):
        """一鍵切換：存好目前這組、換成另一組；原本在執行就用新的設定接著執行。"""
        ps = self.s["profiles"]
        if i == self.s["profile"] or not 0 <= i < len(ps):
            return
        if save and not (self.collect() and self.collect_buy()):
            return
        was, wasb = self.clicker.running, self.buyer.running
        self.clicker.stop()
        self.buyer.stop()
        if self.clicker.thread and self.clicker.thread is not threading.current_thread():
            self.clicker.thread.join(2)
        if save:
            ps[self.s["profile"]]["data"] = profile_take(self.s)
        profile_put(self.s, ps[i]["data"])
        self.s["profile"] = i
        self.after_profile()
        save_settings(self.s)
        if was:
            self.start()
        if wasb:
            self.toggle_buy()

    def after_profile(self):
        """設定整組換掉以後：和上一個帳號有關的暫存資料全部重來。"""
        TARGET["win"] = self.s.get("win")
        self.ocr = OcrRateTracker(self.s)
        self.ext_state = self.ext_harvest = self.rate_state = self.money0 = None
        self.rate_ok, self.found_btn, self.last_ok_t, self.last_result = None, False, 0.0, ""
        self.fix_stage, self.fix_n = 0, 0
        self.sync_ui()
        self.refresh_profiles()
        self.refresh_img()
        if self.s.get("auto_rate"):
            threading.Thread(target=self.read_rates, kwargs={"wait_lock": False}, daemon=True).start()  # 馬上讀新帳號的產量

    def ask_name(self, title, old=""):
        from tkinter import simpledialog
        n = simpledialog.askstring(APP_NAME, title, initialvalue=old, parent=self.root)
        return n.strip()[:12] if n and n.strip() else None

    def add_profile(self):
        ps = self.s["profiles"]
        if len(ps) >= MAX_PROFILES:
            messagebox.showinfo(APP_NAME, f"最多 {MAX_PROFILES} 組。")
            return
        n = self.ask_name("新的設定組叫什麼名字？\n（會先複製目前的設定，再慢慢改）", f"設定{len(ps) + 1}")
        if n and self.collect() and self.collect_buy():
            data = profile_take(self.s)
            for k in ("win", "game_caps", "ocr_rates2"):  # 這些是每個帳號自己的
                data.pop(k, None)
            ps.append({"name": n, "data": data})
            self.switch_profile(len(ps) - 1)

    def rename_profile(self):
        p = self.s["profiles"][self.s["profile"]]
        n = self.ask_name("設定組名稱：", p["name"])
        if n:
            p["name"] = n
            save_settings(self.s)
            self.refresh_profiles()

    def del_profile(self):
        ps, i = self.s["profiles"], self.s["profile"]
        if len(ps) < 2:
            messagebox.showinfo(APP_NAME, "只剩一組，不能刪除。")
            return
        if not messagebox.askyesno(APP_NAME, f"要刪除設定組「{ps[i]['name']}」嗎？裡面的購買步驟也會一起刪掉。"):
            return
        self.switch_profile(i - 1 if i else 1, save=False)
        ps.pop(i)
        self.s["profile"] = max(0, i - 1)
        save_settings(self.s)
        self.refresh_profiles()

    def pick_window(self):
        if self.s.get("win") and not messagebox.askyesno(APP_NAME, "要重新選遊戲視窗嗎？\n\n選「否」會取消指定（只有一個遊戲視窗時不用指定）。"):
            self.s.pop("win", None)
            TARGET["win"] = None
            save_settings(self.s)
            self.refresh_profiles()
            return

        def done(x, y):
            def look():  # 等選取用的遮罩消失再看是哪個視窗
                hwnd = point_owner(x, y)[0]
                old, TARGET["win"] = TARGET.get("win"), None
                ok = any(p < 1 and h == hwnd for p, t, h in _chromium_pages())
                if not ok:
                    TARGET["win"] = old
                    messagebox.showinfo(APP_NAME, "那個視窗不是知識領土。請先把遊戲打開並露出來，再選一次。")
                    return
                self.s["win"] = TARGET["win"] = {"hwnd": int(hwnd), "rect": list(window_rect(hwnd))}
                save_settings(self.s)
                self.refresh_profiles()
            self.root.after(250, look)
        self.pick_point("點一下這組設定要用的遊戲視窗（Esc 取消）", done)

    # ----- 🖼 以圖找按鈕 -----
    def refresh_img(self):
        own = bool(self.s.get("btn_img"))
        self.img_lbl.config(text="目前用你自己框的圖片找。" if own else "目前用內建的「收成」圖片找；遊戲換了樣子才需要自己框。")
        self.img_reset.pack(side="left") if own else self.img_reset.pack_forget()

    def reset_image(self):
        self.s["btn_img"] = ""
        self.s.pop("btn_learn", None)
        FINDER.scale.clear()
        save_settings(self.s)
        self.refresh_img()

    def try_find(self):
        """只找不點：讓你看看找不找得到、像不像。"""
        self.img_lbl.config(text="找找看…")

        def work():
            loc = locate_harvest()
            if loc["state"] == "ok":
                how = f"圖片比對，吻合 {loc['score'] * 100:.0f}%" if loc.get("by") == "img" else "文字辨識"
                txt = f"✔ 找到了：({loc['x']}, {loc['y']})，{how}。沒有點下去。"
            else:
                txt = "✖ " + self.REASONS["zero" if loc.get("zero") else loc["state"]]
            self.root.after(0, lambda: self.img_lbl.config(text=txt))
        threading.Thread(target=work, daemon=True).start()

    def pick_image(self):
        """在畫面上拖一個框，把按鈕的樣子記下來。"""
        from PIL import ImageGrab, ImageTk
        self.root.withdraw()
        self.root.update()

        def shoot():
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            try:
                shot = ImageGrab.grab(all_screens=True).convert("RGB")
            except Exception:
                self.root.deiconify()
                messagebox.showerror(APP_NAME, "沒辦法擷取畫面。")
                return
            ov = tk.Toplevel(self.root)
            ov.overrideredirect(True)
            ov.geometry(f"{shot.width}x{shot.height}+{vx}+{vy}")
            ov.attributes("-topmost", True)
            cv = tk.Canvas(ov, highlightthickness=0, cursor="crosshair")
            cv.pack(fill="both", expand=True)
            ov.photo = ImageTk.PhotoImage(shot)
            cv.create_image(0, 0, image=ov.photo, anchor="nw")
            t = cv.create_text(user32.GetSystemMetrics(0) / 2 - vx, 150 * UI_K, fill="white", font=(FONT, 18, "bold"), justify="center",
                               text="拖一個框，只框「收成」兩個字（不要框到會變的數字）\nEsc 取消")
            cv.tag_lower(cv.create_rectangle(*[a + d for a, d in zip(cv.bbox(t), (-20, -12, 20, 12))], fill="#1E2230", outline=""), t)
            st = {}

            def close():
                ov.destroy()
                self.root.deiconify()

            def down(e):
                st["a"] = (e.x, e.y)
                st["r"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#FF4D4F", width=2)

            def move(e):
                if "a" in st:
                    cv.coords(st["r"], *st["a"], e.x, e.y)

            def up(e):
                if "a" not in st:
                    return
                (x0, x1), (y0, y1) = sorted((st["a"][0], e.x)), sorted((st["a"][1], e.y))
                close()
                try:
                    if x1 - x0 < 12 or y1 - y0 < 8:
                        raise ValueError
                    b = img_to_b64(shot.crop((x0, y0, x1, y1)))
                    b64_to_img(b)
                except ValueError:
                    messagebox.showinfo(APP_NAME, "框太小或太大了，再框一次。")
                    return
                self.s["btn_img"] = b
                FINDER.scale.clear()
                save_settings(self.s)
                self.refresh_img()
                self.root.after(400, self.try_find)
            cv.bind("<ButtonPress-1>", down)
            cv.bind("<B1-Motion>", move)
            cv.bind("<ButtonRelease-1>", up)
            ov.bind("<Escape>", lambda e: close())
            ov.focus_force()
        self.root.after(250, shoot)

    # ----- ☁ 帳號 -----
    def build_account(self, f):
        self.acct_sig = None
        if not ACCOUNT_API:
            return
        c = card(f, "☁ 帳號同步", "用 Discord 登入同一個帳號，手機和電腦的收成設定、紀錄、狀態就會同步。")
        self.acct_box = tk.Frame(c, bg=PAL["card"])
        self.acct_box.pack(fill="x")
        self.acct_lbl = lbl(c, "", "Muted.TLabel", wraplength=WRAP(), justify="left")
        self.acct_lbl.pack(anchor="w", pady=(6, 0))
        self.refresh_account()

    def refresh_account(self):
        """每秒看一次：登入狀態或裝置有變才重畫，不然只換文字。"""
        if not ACCOUNT_API:
            return
        a, box = self.acct, self.acct_box
        rows = a.rows() if a.logged_in else []
        sig = (a.logged_in, a.code, self.s.get("acct_name"), tuple((r[0], r[1], r[3], r[4]) for r in rows))
        if sig != self.acct_sig:
            self.acct_sig, self.acct_txt = sig, {}
            for w in box.winfo_children():
                w.destroy()
            if a.code:
                lbl(box, "確認代碼（要和瀏覽器上的一樣）").pack(anchor="w")
                lbl(box, a.code, "Info.TLabel", font=(FONT, 20, "bold")).pack(anchor="w")
                RoundBtn(box, text="取消", command=lambda: (a.cancel_login(), self.refresh_account())).pack(fill="x", pady=(6, 0))
            elif not a.logged_in:
                RoundBtn(box, text="用 Discord 登入", kind="accent", command=lambda: (a.login(), self.refresh_account())).pack(fill="x")
                lbl(box, "只會讀取你的 Discord 名稱和編號，看不到密碼、訊息或伺服器。", "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w", pady=(4, 0))
            else:
                r = row(box)
                lbl(r, f"已登入：{self.s.get('acct_name', '')}", "Bold.TLabel").pack(side="left")
                RoundBtn(r, text="登出", small=True, command=self.acct_logout).pack(side="right")
                for dev, nm, txt, run, ctl in rows:
                    r = row(box)
                    RoundBtn(r, text="✕", small=True, command=lambda d=dev, n=nm: self.acct_remove(d, n)).pack(side="right", padx=(6, 0))
                    if ctl:
                        RoundBtn(r, text="■ 停止" if run else "▶ 開始", small=True, command=lambda d=dev, x=run: self.acct_cmd(d, "stop" if x else "start")).pack(side="right")
                    t = tk.Frame(r, bg=PAL["card"])
                    t.pack(side="left", fill="x", expand=True)
                    lbl(t, nm, "Bold.TLabel").pack(anchor="w")
                    self.acct_txt[dev] = lbl(t, txt, "Muted.TLabel", wraplength=int(270 * UI_K), justify="left")
                    self.acct_txt[dev].pack(anchor="w")
                if not rows:
                    lbl(box, "還沒有其他裝置。在手機 App 用同一個 Discord 帳號登入就會出現在這裡。", "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w")
        for dev, nm, txt, run, ctl in rows:
            if self.acct_txt[dev].cget("text") != txt:
                self.acct_txt[dev].config(text=txt)
        live = "" if not a.logged_in or a.msg else ("● 同步中" if a.online else "連線中…")
        msg = "　".join(x for x in (a.msg, live, a.handed if not self.clicker.running else "") if x)
        if self.acct_lbl.cget("text") != msg:
            self.acct_lbl.config(text=msg)

    def acct_cmd(self, dev, cmd):
        if not self.acct.send({"t": "C", "to": dev, "cmd": cmd}):
            messagebox.showinfo(APP_NAME, "還沒連上，等一下再試。")

    def acct_logout(self):
        if messagebox.askyesno(APP_NAME, "要登出嗎？\n這台自己的設定和收成紀錄會留著，只是不再同步。"):
            self.acct.act("logout", lambda err: messagebox.showerror(APP_NAME, "登出失敗：" + err) if err else self.acct.forget())

    def acct_remove(self, dev, name):
        if messagebox.askyesno(APP_NAME, f"要把「{name}」從帳號移除嗎？\n那台會被登出，它的收成紀錄還是留在帳號裡。"):
            self.acct.act("remove", lambda err: messagebox.showerror(APP_NAME, "移除失敗：" + err) if err else self.acct.kick.set(), {"dev": dev})

    def acct_delete(self):
        if messagebox.askyesno(APP_NAME, "要刪除雲端帳號嗎？\n伺服器上的設定、紀錄和裝置會全部刪掉，不能復原，所有裝置都會登出。\n每台裝置自己的設定和紀錄會留著。", icon="warning", default="no"):
            self.acct.act("delete", lambda err: messagebox.showerror(APP_NAME, "刪除失敗：" + err) if err else self.acct.forget("帳號已刪除"))

    def show_synced(self, d):
        """別台改了設定 → 只更新有變的欄位。"""
        names = {"interval": "viv", "unit": "vun", "jitter": "vjit", "limit": "vlim", "click_now": "vnow", "auto_rate": "vauto_rate",
                 "auto_find": "vfind", "buy_mode": "vbmode", "buy_offset": "vboff", "buy_every": "vbevery", "buy_now": "vbnow",
                 "buy_rotate": "vrot", "budget_on": "vbud", "budget_keep": "vkeep", "budget_max": "vmaxb", "sched_mode": "vsm"}
        for k, v in d.items():
            var = getattr(self, names[k]) if k in names else self.setvars.get(k)
            if var is not None:
                var.set(v)
        if "auto_rate" in d:
            self.refresh_rate_lbl()

    # ----- 🌍 遠端遙控 -----
    def set_remote(self):
        self.s["remote_on"] = bool(self.vremote.get())
        save_settings(self.s)
        if self.s["remote_on"]:
            self.remote.start()
        else:
            self.remote.stop()
        self.draw_remote_qr()

    def draw_remote_qr(self):
        if self.s.get("remote_on", True):
            self.draw_qr(self.remote.url(), self.rqr)
        else:
            self.rqr.delete("all")
            self.rqr.create_text(120, 120, text="遠端遙控已關閉", font=(FONT, 11), fill=PAL["muted"])

    def copy_remote(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.remote.url())
        messagebox.showinfo(APP_NAME, "遠端遙控連結已複製。\n這個連結等於遙控器，只傳給自己的手機。")

    def renew_remote(self):
        if not messagebox.askyesno(APP_NAME, "換新連結後，舊的 QR Code／連結就不能用了，要重新掃描。確定嗎？"):
            return
        self.remote.new_keys()
        self.draw_remote_qr()
        if self.s.get("remote_on", True):
            self.remote.restart()

    # ----- 🤖 自動判斷每小時產量 -----
    def set_auto_rate(self):
        self.s["auto_rate"] = bool(self.vauto_rate.get())
        save_settings(self.s)
        self.refresh_rate_lbl()
        if self.s["auto_rate"]:
            threading.Thread(target=self.read_rates, daemon=True).start()

    def read_rates(self, after_click=False, wait_lock=True):
        """讀每小時產量：先用擴充功能回報的（最準），再讀網頁內容，最後用畫面辨識估算。"""
        if not self.rate_lock.acquire(blocking=wait_lock):
            return self.rate_state if self.rate_ok else None  # 別的執行緒正在讀
        try:
            return self._read_rates(after_click)
        finally:
            self.rate_lock.release()

    def _read_rates(self, after_click):
        st = None
        self.ocr_waiting = False
        ext = getattr(self, "ext_state", None)
        if ext and time.time() - ext["at"] < 90:
            st = dict(ext)
            if after_click or ext["at"] < self.last_click_at:
                st["pending"] = None  # 剛收完：還沒收的當作 0（擴充功能最多 30 秒才回報一次）
        if not st:
            # 讀網頁失敗過 → 5 分鐘內只快速看一下、不再花好幾秒叫醒 Chrome（畫面辨識用不到它）
            quick = time.time() < getattr(self, "acc_fail_until", 0)
            try:
                st = read_game_state(patience=0 if quick else 6)
            except Exception:
                st = None
            if st:
                st["src"] = "acc"
                self.acc_fail_until = 0
            elif not quick:
                self.acc_fail_until = time.time() + 300
        if st and st.get("src") in ("ext", "acc"):  # 記住遊戲實際的上限，畫面辨識也用得到
            caps = {k: st[k]["cap"] for k in ("gold", "mat") if st.get(k)}
            if caps and caps != {k: v for k, v in (self.s.get("game_caps") or {}).items() if k in caps}:
                self.s["game_caps"] = dict(self.s.get("game_caps") or {}, **caps)
                save_settings(self.s)
        if not st:
            st = self.ocr.state(fallback=self.manual_rates())
            self.ocr_waiting = st is None
        if st:
            self.rate_state = st
        self.rate_ok = bool(st)
        self.rate_checked = time.time()
        try:
            self.root.after(0, self.refresh_rate_lbl)
        except Exception:
            pass
        return st

    def manual_rates(self):
        """使用者在「📊 依產量算」填的產量（畫面辨識還沒算出來前先用）。"""
        try:
            g, m = float(self.s.get("rate_gold") or 0), float(self.s.get("rate_mat") or 0)
        except (TypeError, ValueError):
            return None
        r = {k: v for k, v in (("gold", g), ("mat", m)) if v > 0}
        return r or None

    def smart_wait(self, after_click, evt=None):
        """連點每次點完呼叫（收成結果已經由 after_harvest 讀過）：回傳到快滿還有幾秒，讀不到回傳 None。"""
        evt = evt or self.clicker.stop_evt
        st = self.read_rates(after_click=after_click)
        if evt.is_set():
            return None
        sec = smart_wait_seconds(st)
        ocr_mode = not st or st.get("src") in ("manual", "ocr")
        if after_click and ocr_mode and self.ocr.unconfirmed:
            # 不確定有沒有收到 → 在倉庫可能滿之前再試一次（最慢 5 分鐘）
            sec = min(sec or self.clicker.interval_sec(), self.ocr.retry_seconds(default=min(300.0, self.clicker.interval_sec())))
        elif after_click and ocr_mode and self.ocr.needs_measure() and self.ocr.last_t and self.ocr_quick_n < 6:
            # 畫面辨識還沒有估計值：這一輪最多 5 分鐘就再收一次，從「領取產出」算出產量（提早收不會浪費）
            sec = min(sec or self.clicker.interval_sec(), 300.0)
            self.ocr_quick_n += 1
        elif not self.ocr.needs_measure():
            self.ocr_quick_n = 0
        self.smart_used = sec is not None
        return sec

    # ----- 收成：等你停手 → 找按鈕 → 點 → 確認有收到 -----
    def harvest_gate(self, evt):
        """休息時段：在這裡等到開始。被停止回傳 False。"""
        while self.s.get("sched_on") and self.s.get("sched_mode", "pause") == "pause":
            left = sched_wait(self.s)
            if left <= 0:
                break
            self.note = f"🌙 休息時段，{self.s.get('sched_from')} 繼續"
            self.clicker.next_at = time.time() + left
            if evt.wait(min(20.0, left)):
                self.note = ""
                return False
        self.note = ""
        return True

    def idle_budget(self):
        """最多可以等多久：倉庫快滿（98%）之前；不知道產量或上次收成時間時最多等 2 分鐘。"""
        st = self.rate_state if self.rate_ok else None
        if not st or not self.last_ok_t:
            return 120.0
        left = [self.last_ok_t + st[k]["cap"] * 0.98 / st[k]["rate"] * 3600 - time.time()
                for k in ("gold", "mat") if st.get(k) and st[k].get("rate", 0) > 0]
        return max(0.0, min(left)) if left else 120.0

    def wait_idle(self, evt):
        """你正在用滑鼠鍵盤時先不點。被停止回傳 False。"""
        if not self.s.get("idle_on", True):
            return True
        if not self.s.get("auto_rate") and self.clicker.interval_sec() < 10:
            return True  # 故意設很短的間隔：照設定點
        need = max(1.0, float(self.s.get("idle_sec") or 5))
        end = time.time() + self.idle_budget()
        while idle_seconds() < need and time.time() < end:
            self.note = "⏳ 你正在用電腦，等你停一下再收成"
            if evt.wait(0.5):
                self.note = ""
                return False
        self.note = ""
        return True

    def harvest_click(self, evt=None, again=False):
        """點一次收成。evt＝自動連點；None＝手動；again＝沒收到再點一次（找不到按鈕就不點）。
        回傳 "ok"、"stop"、"zero"（倉庫是空的）或沒點成的原因。"""
        gen = HALT[0]
        while evt is not None and self.buyer.busy:  # 自動購買正在點 → 等它做完
            if evt.wait(0.5):
                return "stop"
        if evt is not None and not self.wait_idle(evt):
            return "stop"
        with self.harvest_lock:
            restore = self.s.get("restore", True)
            if not self.s.get("auto_find", True):
                self.money0 = self.quick_money()
                if HALT[0] != gen:
                    return "stop"
                click_at(self.s["x"], self.s["y"], restore)
                return "ok"
            loc = locate_harvest()
            if loc["state"] == "menu":  # 遊戲停在主選單 → 按「繼續遊戲」
                click_through_self(loc["x"], loc["y"], restore)
                if (evt or threading.Event()).wait(3):
                    return "stop"
                loc = locate_harvest()
            if (evt is not None and evt.is_set()) or HALT[0] != gen:
                return "stop"
            st = loc["state"]
            if st != "none":
                self.seen_game = True
            if st == "ok":
                if (loc["x"], loc["y"]) != (self.s["x"], self.s["y"]):
                    self.s["x"], self.s["y"] = loc["x"], loc["y"]
                    self.root.after(0, lambda x=loc["x"], y=loc["y"]: (self.vx.set(x), self.vy.set(y)))
                root, mine = point_owner(loc["x"], loc["y"])
                if root != loc["hwnd"] and not mine:
                    return "covered"
                self.money0 = self.quick_money()
                if (evt is not None and evt.is_set()) or HALT[0] != gen:
                    return "stop"
                click_through_self(loc["x"], loc["y"], restore)
                self.found_btn = True
                return "ok"
            if st == "empty" and (loc.get("zero") or self.nothing_to_harvest(loc["hwnd"])):
                self.found_btn = True
                return "zero"
            if again:
                return st if st != "ok" else "empty"
            if st == "empty" and self.found_btn:
                return "empty"  # 剛收完時按鈕會消失、等級按鈕移到同一個位置 → 盲點會點開「玩家」視窗擋住遊戲
            if st in ("covered", "min") or (st == "none" and self.seen_game):
                return st
            if st in ("menu", "site"):
                return st
            # 沒找到按鈕（辨識不到，或用的不是 Chrome／Edge）→ 點原本設定的位置
            if st == "empty":
                l, t, r, b = window_rect(loc["hwnd"])
                if not (l <= self.s["x"] < r and t <= self.s["y"] < b):
                    return "empty"
            click_through_self(self.s["x"], self.s["y"], restore)
            return "ok"

    REASONS = {"covered": "遊戲視窗被別的視窗擋住了，點不到「收成」。", "min": "遊戲視窗縮到最小了，點不到「收成」。",
               "none": "找不到遊戲視窗，Chrome 可能關掉了。", "menu": "遊戲停在主選單，按「繼續遊戲」沒有反應。",
               "site": "還沒進到遊戲：視窗停在 CR Rank 網站。請點網站上面的「遊戲」進去。",
               "empty": "看得到遊戲，但找不到「收成」按鈕。", "zero": "倉庫是空的（剛收過），現在沒有東西可以收。",
               "miss": "點了「收成」但沒有收到，可能有其他視窗（例如「玩家」「商店」）擋著，或網路斷線了。"}

    def quick_money(self):
        """現在的 (金幣, 建材) 準確數字；讀不到就 None（改看遊戲的提示）。"""
        if self.ext_state and time.time() - self.ext_state["at"] < 90:
            return None  # 有擴充功能：它會直接回報收到多少
        return read_money()

    def nothing_to_harvest(self, hwnd):
        """讀網頁內容確認：遊戲好好的，只是「收成」按鈕不見了（還沒有東西可以收）。"""
        try:
            import comtypes
            comtypes.CoInitialize()
            t = _acc_texts(hwnd, budget=2.0)
            return money_from_texts(t) is not None and not any(_RE_PEND.search(x) for x in t)
        except Exception:
            return False

    def trouble_text(self, why):
        """通知的內容：出了什麼事、自動處理過什麼、最後一次成功是什麼時候。"""
        t = self.REASONS.get(why, "沒點成")
        if self.fix_n:
            t += f"\n已經自動重新整理 {self.fix_n} 次，還是不行。"
        t += "\n最後一次收到：" + (time.strftime("%m/%d %H:%M", time.localtime(self.last_ok_t)) if self.last_ok_t else "這次開程式後還沒有")
        ps = self.s.get("profiles") or []
        return t + (f"\n設定組：{ps[self.s.get('profile', 0)]['name']}" if len(ps) > 1 else "")

    def harvest_retry(self, why):
        """沒點成：先試著自己處理；不行就記一次問題（連續幾次會通知），回傳多久後再試。"""
        evt = self.clicker.stop_evt
        if why == "stop":
            return 0.1
        if why == "zero":  # 別的裝置（或你自己）剛收過 → 不是問題，等一下再看
            self.note = ""
            self.last_result = "倉庫是空的，等一下再收"
            self.got_it()
            st = self.rate_state if self.rate_ok else None
            sec = smart_wait_seconds(dict(st, pending=None)) if st and self.s.get("auto_rate") else None
            return max(60.0, min(sec or self.clicker.interval_sec(), 600.0))
        self.note = "⚠️ " + self.REASONS.get(why, "沒點成")
        if self.recover(why, evt):
            return 0.5
        if evt.is_set():
            return 0.1
        self.note = "⚠️ " + self.REASONS.get(why, "沒點成")
        self.alerts.problem(why, self.trouble_text(why))
        return min(60.0 if self.alerts.fail <= 3 else 300.0, max(1.0, self.clicker.interval_sec()))

    def got_it(self):
        """收成正常：把「卡住」的紀錄歸零。"""
        self.fix_stage, self.fix_n = 0, 0
        self.alerts.ok()

    # ----- 🛠 卡住自動恢復 -----
    def recover(self, why, evt):
        """點了沒收到、或找不到按鈕：先按 Esc 關掉彈出的視窗，還是不行就重新整理遊戲。
        回傳 True＝處理好了，可以再點一次。只在你停手時做；正在答題就完全不動。"""
        if why not in ("miss", "empty") or not self.s.get("fix_on", True) or evt.is_set() or self.buyer.busy:
            return False
        wins = _visible_game_windows(True)
        if not wins:
            return False
        h = wins[0][1]
        kind = page_trouble(h, why == "miss")
        if kind == "quiz":
            self.note = "✏️ 正在答題，先不動畫面"
            return False
        if kind != "offline" and self.fix_stage == 0:
            if not self.wait_idle(evt):
                return False
            self.fix_stage = 1
            self.note = "🛠 關掉擋住的視窗…"
            if send_key(h, VK_ESCAPE):
                if evt.wait(1.2):
                    return False
                if locate_harvest()["state"] == "ok":
                    return True
        return self.reload_game(h, evt)

    def reload_game(self, h, evt):
        """重新整理遊戲（F5），等它載入、按「繼續遊戲」。最快 10 分鐘一次，連續 3 次沒用就不再試。"""
        if not self.s.get("fix_reload", True) or self.fix_n >= 3 or time.time() - self.fix_last < 600:
            return False
        end = time.time() + 60
        while self.s.get("idle_on", True) and user_idle() < 20:  # 你還在用（例如在聊天）→ 不重新整理
            self.note = "⏳ 要重新整理遊戲，等你停手"
            if time.time() > end or evt.wait(1):
                return False
        if not net_ok():
            self.note = "📡 網路斷了，等恢復再重新整理"
            return False
        self.fixing = True
        try:
            self.fix_last = time.time()
            self.fix_n += 1
            self.note = "🔄 遊戲卡住了，重新整理中…"
            if not send_key(h, VK_F5) or evt.wait(4):
                return False
            end = time.time() + 75
            while time.time() < end:
                loc = locate_harvest()
                if evt.is_set():
                    return False
                if loc["state"] == "ok" or loc.get("zero"):
                    self.alerts.note("reload", "已自動重新整理遊戲 🔄", "遊戲剛才卡住了，重新整理後恢復正常，會繼續收成。")
                    return True
                if loc["state"] == "menu":
                    click_through_self(loc["x"], loc["y"], self.s.get("restore", True))
                if evt.wait(3):
                    return False
            return False
        finally:
            self.fixing = False

    # ----- ✅ 確認有沒有收到 -----
    def check_harvest(self, t_click, evt):
        """點完後看金幣、建材有沒有增加。回傳 (收到的 (金幣, 建材) 或 None, 倉庫是不是空了, 看不看得到遊戲)；被停止回傳 None。
        依序看：擴充功能回報 → 金幣增加多少（準確數字）→「領取產出」提示 →「收成 +x/y」有沒有歸零。"""
        money0, diff = self.money0, None
        amounts, emptied, seen = None, False, False
        if evt.wait(1.2):
            return None
        try:
            for i in range(2):
                eh = self.ext_harvest
                if eh and eh[0] >= t_click - 2:
                    return (eh[1], eh[2]), False, True
                now = self.quick_money() if money0 else None
                if now and (now[0] > money0[0] or now[1] > money0[1]):
                    for _ in range(4):  # 數字可能還在跳動 → 等它停下來
                        if evt.wait(0.5):
                            return None
                        last, now = now, self.quick_money() or now
                        if last == now:
                            break
                    diff = (max(0.0, now[0] - money0[0]), max(0.0, now[1] - money0[1]))
                    cg, cm = self.ocr.caps()
                    if diff[0] <= cg * 1.05 and diff[1] <= cm * 1.05:
                        return diff, False, True
                t = ocr_harvest_toast()
                if t:
                    amounts = tuple(exact_amount(v, diff and diff[k]) for k, v in enumerate(t))
                if amounts or evt.wait(1.0):
                    break  # 提示晚一點出來 → 再試一次
            if evt.is_set():
                return None
            if amounts is None:
                p = ocr_pending()
                seen = p is not None
                cg, cm = self.ocr.caps()
                emptied = diff is not None or (bool(p) and p[0] <= cg * 0.05 and p[1] <= cm * 0.05)
        except Exception:
            pass
        return amounts, emptied, seen

    def after_harvest(self, t_click, evt, manual=False):
        """點完收成：確認金幣有沒有增加；沒收到就再點、再不行就自動處理。最後記錄、估算產量。
        回傳 "got"、"empty"（收到了但不知道多少）、"miss" 或 None（沒檢查）。"""
        self.last_click_at = t_click
        if not manual and not self.s.get("auto_rate") and self.clicker.interval_sec() < 20:
            return None  # 間隔很短：不花時間讀
        try:
            tries = max(0, min(5, int(self.s.get("retry_n", 2)))) if self.s.get("retry_on", True) else 0
        except (TypeError, ValueError):
            tries = 2
        clicks, k = 1, 0
        while True:
            r = self.check_harvest(t_click, evt)
            if r is None:
                return None
            amounts, emptied, seen = r
            if amounts or emptied:
                break
            if k < tries:
                k += 1
                self.note = f"🔁 沒收到，再點一次（第 {k} 次重試）"
            elif manual or not self.recover("miss", evt):
                break
            if evt.is_set():
                return None
            res = self.harvest_click(evt, again=True)
            if res == "stop":
                return None
            if res == "zero":
                emptied = True  # 按鈕不見了＝其實收到了
                break
            if res != "ok":
                break
            clicks += 1
            t_click = self.last_click_at = time.time()
        if evt.is_set():
            return None
        self.ocr.harvested(t_click, amounts, emptied)
        self.last_harvest_read = amounts
        if amounts:
            self.record(t_click, *amounts)
        hm, more = time.strftime("%H:%M", time.localtime(t_click)), f"（點了 {clicks} 次）" if clicks > 1 else ""
        self.note = ""
        if amounts or emptied:
            self.last_ok_t = t_click
            self.last_result = f"✅ {hm} 收到 " + (f"金幣 {int(amounts[0]):,}、建材 {int(amounts[1]):,}" if amounts else "了，但沒讀到數量") + more
            if manual:
                self.fix_stage, self.fix_n = 0, 0
            else:
                self.got_it()
            return "got" if amounts else "empty"
        self.last_result = f"⚠️ {hm} 點了 {clicks} 次都沒收到"
        if not manual and (seen or self.seen_game):
            self.alerts.problem("miss", self.trouble_text("miss"))
        return "miss"

    def record(self, t, g, m):
        if (g or m) and self.log.add(t, g, m):
            self.log_changed()

    def log_changed(self):
        try:
            self.root.after(0, self.refresh_log)
        except RuntimeError:
            pass  # 程式剛打開、視窗還沒準備好：打開後本來就會重新整理

    def on_ext_harvest(self, t, g, m):
        """擴充功能看到一次「領取產出」（面板、手動或這個程式點的）。"""
        self.ext_harvest = (t, g, m)
        self.last_ok_t = max(self.last_ok_t, t)
        self.record(t, g, m)

    def read_gold(self):
        """目前的金幣（保守值）：擴充功能回報的優先，否則畫面辨識；讀不到回傳 None。"""
        ext = self.ext_state
        if ext and ext.get("have") is not None and time.time() - ext["at"] < 60:
            return ext["have"]
        try:
            return ocr_gold()
        except Exception:
            return None

    def rate_watch(self):
        last = last_keep = 0.0
        while True:
            now = time.time()
            if self.s.get("auto_rate"):
                if now - last >= (40 if self.clicker.running else 60):
                    last = now
                    self.read_rates(wait_lock=False)
                elif now - last_keep >= 20:
                    last_keep = now
                    chrome_keepalive()  # 讓 Chrome 保持打開網頁的輔助功能，收成時讀取才會立即成功
            try:
                self.goal_read()
            except Exception:
                pass
            time.sleep(5)

    def refresh_rate_lbl(self):
        if not self.s.get("auto_rate"):
            self.rate_lbl.config(text="已關閉：用下面的固定間隔。", style="Muted.TLabel")
            return
        if self.rate_ok is None:
            self.rate_lbl.config(text="讀取中…", style="Muted.TLabel")
            return
        st = self.rate_state
        when = time.strftime("%H:%M:%S", time.localtime(self.rate_checked))
        if self.rate_ok and st:
            sec = smart_wait_seconds(st)
            mins = max(1, int(round(sec / 60))) if sec else 0
            n = st.get("rounds", 0)
            src = {"ext": "擴充功能", "acc": "讀網頁", "ocr": f"從最近 {n} 次「領取產出」算的",
                   "manual": "先用你填的產量，收成後會自動算"}.get(st.get("src"), "")
            self.rate_lbl.config(style="Ok.TLabel", text=(
                f"✔ {describe_state(st)}\n→ 約 {mins} 分鐘後快滿，到時自動收成（{when} {src}）"))
        elif getattr(self, "ocr_waiting", False):
            self.rate_lbl.config(style="Muted.TLabel", text=(
                f"估算中（{when}）：開始自動收成後，程式會讀每次收成跳出的「領取產出 +金幣、+建材」，"
                "第一輪最多 5 分鐘就再收一次，之後就知道每小時產量（遊戲畫面要露出來）。"
                "也可以按「📊 依產量算」先填一次產量，或裝擴充功能（最準）。"))
        else:
            self.rate_lbl.config(style="Muted.TLabel", text=(
                f"找不到遊戲（{when}）：在 Chrome／Edge 打開知識領土（分頁或應用程式視窗都可以），視窗不要縮到最小。"
                "讀不到時會用下面的間隔。裝了擴充功能的話，到 chrome://extensions 按它的「重新載入」換成新版會更準。"))

    def show_tab(self, k):
        self.cur_tab = k
        for i, (pg, b) in enumerate(zip(self.pages, self.tab_btns)):
            if i == k:
                pg.pack(fill="both", expand=True)
                b.set_colors(PAL["accent"], PAL["accent_h"], PAL["ink"])
            else:
                pg.pack_forget()
                b.set_colors("#2D3346", "#3A4158", "#C9CEDC")
        if self.s.get("tab") != k:
            self.s["tab"] = k
            save_settings(self.s)

    def draw_qr(self, text, cv=None):
        cv = cv or self.qr
        W = int(cv.cget("width"))
        cv.delete("all")
        try:
            import qrcode
            q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
            q.add_data(text)
            q.make(fit=True)
            m = q.get_matrix()
            n = len(m)
            size = max(2, W // n)
            off = (W - size * n) // 2
            for y, row in enumerate(m):
                for x, v in enumerate(row):
                    if v:
                        cv.create_rectangle(off + x * size, off + y * size, off + (x + 1) * size,
                                            off + (y + 1) * size, fill="black", outline="black")
        except Exception as e:
            cv.create_text(W // 2, W // 2, text=f"QR 失敗\n{e}")

    # ----- 動作 -----
    def collect(self):
        try:
            self.s["x"], self.s["y"] = int(self.vx.get()), int(self.vy.get())
            self.s["interval"] = float(self.viv.get())
            if self.s["interval"] <= 0:
                raise ValueError
            self.s["unit"] = self.vun.get()
            self.s["jitter"] = float(self.vjit.get() or 0)
            self.s["limit"] = int(float(self.vlim.get() or 0))
        except (ValueError, tk.TclError):
            messagebox.showerror(APP_NAME, "請輸入正確的數字（間隔要大於 0）")
            return False
        self.s["restore"] = self.vres.get()
        self.s["click_now"] = self.vnow.get()
        if self.s["interval"] == int(self.s["interval"]):
            self.s["interval"] = int(self.s["interval"])
        save_settings(self.s)
        return True

    def start(self, resume=False):
        if self.collect():
            if not self.clicker.running and not (resume and self.s.get("acct_started")):
                self.s["acct_started"] = int(time.time() * 1000)  # 兩台都在收時，後來開始的那台繼續
            self.acct.handed = ""
            self.halted, self.last_result = "", ""
            self.fix_stage, self.fix_n = 0, 0
            self.clicker.count = 0
            self.alerts.fail = 0
            self.clicker.start()
            self.remember("was_running", True)

    def stop(self):
        self.clicker.stop()
        self.note = ""
        self.remember("was_running", False)

    def panic(self):
        """🛑 緊急停止：收成、購買、正在點的動作全部停下來。從熱鍵執行緒直接呼叫，畫面卡住也有用。"""
        HALT[0] += 1
        self.clicker.stop()
        self.buyer.stop()
        self.note = ""
        self.halted = time.strftime("%H:%M:%S")
        self.s["was_running"] = self.s["was_buying"] = False
        save_settings(self.s)
        if self.bg.running():
            threading.Thread(target=self.bg.stop_panels, daemon=True).start()
        try:
            self.local_notify("已緊急停止 🛑", "收成和購買都停了。要再開始請按「開始」。")
        except Exception:
            pass

    def remember(self, key, v):
        if self.s.get(key) != v:
            self.s[key] = v
            save_settings(self.s)

    def resume_jobs(self, autostart=False):
        """開機自動啟動、或更新後重開：接著做關掉前正在做的事。"""
        if autostart and self.s.get("auto_open", True) and not any(p < 1 for p, t, h in _chromium_pages()):
            webbrowser.open(GAME_URL)
        delay = 25000 if autostart else 500  # 剛開機：等瀏覽器和遊戲載入
        gen = HALT[0]  # 等的時候按了緊急停止 → 就不開始了
        if self.s.get("was_running"):
            self.root.after(delay, lambda: self.clicker.running or HALT[0] != gen or self.start(resume=True))
        if self.s.get("was_buying"):
            self.root.after(delay + 5000, lambda: self.buyer.running or HALT[0] != gen or self.toggle_buy())

    def toggle(self):
        self.stop() if self.clicker.running else self.start()

    def set_interval(self, v, unit):
        self.viv.set(str(int(v) if v == int(v) else v))
        if unit in UNIT_SEC:
            self.vun.set(unit)
        was = self.clicker.running
        if was:
            self.clicker.stop()
            if self.clicker.thread:
                self.clicker.thread.join(1)
        if self.collect() and was:
            self.clicker.start()

    def test_click(self):
        if self.collect():
            def work():
                res = self.clicker.once()
                txt = self.REASONS.get(res, "沒點成")
                if res == "ok":
                    self.note = ""
                    got = self.after_harvest(time.time(), threading.Event(), manual=True)
                    txt = self.last_result if got != "miss" else self.last_result + "\n\n" + self.REASONS["miss"]
                if res != "stop":
                    self.root.after(0, lambda: messagebox.showinfo(APP_NAME, txt))
            threading.Thread(target=work, daemon=True).start()

    def pick(self):
        def done(x, y):
            self.vx.set(x)
            self.vy.set(y)
            self.collect()
        self.pick_point("點一下「收成」按鈕的位置（Esc 取消）", done)

    def pick_point(self, prompt, on_pick, on_cancel=None):
        vx = user32.GetSystemMetrics(76)
        vy = user32.GetSystemMetrics(77)
        vw = user32.GetSystemMetrics(78)
        vh = user32.GetSystemMetrics(79)
        self.root.withdraw()  # 把主視窗藏起來，才不會擋住要選的按鈕
        ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.geometry(f"{vw}x{vh}+{vx}+{vy}")
        ov.attributes("-alpha", 0.3)
        ov.attributes("-topmost", True)
        ov.configure(bg="black", cursor="crosshair")
        tk.Label(ov, text=prompt, fg="white", bg="black",
                 font=("Microsoft JhengHei UI", 20, "bold")).place(relx=0.5, rely=0.08, anchor="n")

        def done(e):
            x, y = get_cursor()
            ov.destroy()
            self.root.deiconify()
            on_pick(x, y)

        def cancel(e):
            ov.destroy()
            self.root.deiconify()
            if on_cancel:
                on_cancel()

        ov.bind("<Button-1>", done)
        ov.bind("<Escape>", cancel)
        ov.focus_force()

    def put(self, key, v):
        self.s[key] = v
        save_settings(self.s)

    # ----- 🏁 目標 -----
    def build_goal(self, f):
        c = card(f, "🏁 目標", "算出多久會存到；想更快的話要升到多少產量、花多少、幾天回本。")
        self.vg = {k: tk.StringVar() for k in ("res", "target", "date", "have", "spend")}
        r = row(c)
        cb = ttk.Combobox(r, textvariable=self.vg["res"], values=("金幣", "建材"), width=5, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda ev: self.draw_opts())
        lbl(r, " 存到 ").pack(side="left")
        e = ttk.Entry(r, textvariable=self.vg["target"], width=11)
        e.pack(side="left")
        lbl(r, "　期限 ").pack(side="left")
        e2 = ttk.Entry(r, textvariable=self.vg["date"], width=16)
        e2.pack(side="left")
        RoundBtn(r, text="📅", command=self.pick_date, small=True).pack(side="left", padx=4)
        r = row(c)
        lbl(r, "現在有 ").pack(side="left")
        ttk.Entry(r, textvariable=self.vg["have"], width=11).pack(side="left")
        lbl(r, "　其他花費 每小時 ").pack(side="left")
        ttk.Entry(r, textvariable=self.vg["spend"], width=9).pack(side="left")
        lbl(c, "數字可以打 1000000、1M、50萬；+100k＝現在再多 100k。「現在有」留空會自動讀。\n"
               "期限可以按 📅 選，或直接打 2026/12/31 18:00、12/31、明天、3天；留空＝不設期限。", "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w")
        r = row(c, (6, 2))
        RoundBtn(r, text="🏁 設定目標", command=self.set_goal, kind="accent").pack(side="left")
        RoundBtn(r, text="清除", command=self.drop_goal).pack(side="left", padx=6)
        self.goal_bar = tk.Canvas(c, height=int(8 * UI_K), bg=PAL["soft"], highlightthickness=0, bd=0)
        self.goal_lbl = lbl(c, "", wraplength=WRAP(), justify="left")
        self.goal_lbl.pack(anchor="w", pady=(6, 0))
        for x in (e, e2):
            x.bind("<Return>", lambda ev: self.set_goal())
        self.opts_btn = RoundBtn(c, text="🛠 升級清單 ▾", command=self.toggle_opts, small=True)
        self.opts_btn.pack(anchor="w", pady=(8, 0))
        self.opts_box = ttk.Frame(c, style="Row.TFrame")
        self.goal_bar.bind("<Configure>", lambda ev: self.show_goal())
        self.load_goal()

    def load_goal(self):
        s, v = self.s, self.vg
        t, dl, hv = float(s.get("goal_target") or 0), float(s.get("goal_deadline") or 0), s.get("goal_have")
        v["res"].set("建材" if s.get("goal_res") == "mat" else "金幣")
        v["target"].set(goal_fmt(t) if t else "")
        v["spend"].set(goal_fmt(s["goal_spend"]) if s.get("goal_spend") else "")
        v["have"].set(goal_fmt(hv[0]) if hv else "")
        v["date"].set(time.strftime("%Y/%m/%d %H:%M", time.localtime(dl)) if dl else "")
        self.draw_opts()
        self.show_goal()

    def set_goal(self):
        v = {k: x.get().strip() for k, x in self.vg.items()}
        res = "mat" if v["res"] == "建材" else "gold"
        n, sp, hv = goal_num(v["target"]), goal_num(v["spend"] or "0"), goal_num(v["have"]) if v["have"] else None
        dl = goal_date(v["date"]) if v["date"] else 0
        if dl is None:
            return self.goal_lbl.config(text="看不懂期限：請按 📅 選，或打 2026/12/31 18:00、12/31、明天、3天。")
        if dl and not time.time() < dl < time.time() + 87600 * 3600:
            return self.goal_lbl.config(text="期限要在現在之後、10 年以內。")
        if not n or not 0 < n[0] <= 1e12 or not sp or (v["have"] and not hv):
            return self.goal_lbl.config(text="請填數字，例如 1000000、1M、50萬。")
        s, now = self.s, time.time()
        old = s.get("goal_have")
        if not hv:
            s["goal_have"] = None
        elif not (old and s.get("goal_res") == res and goal_fmt(old[0]) == v["have"]):  # 沒改過就照原本填的時間繼續算
            s["goal_have"] = [hv[0], now]
        s["goal_res"], s["goal_spend"] = res, sp[0]
        t = n[0]
        if n[1]:
            have = self.goal_now(res)
            if have is None:
                return self.goal_lbl.config(text="還讀不到現在有多少：請填「現在有」，或直接填要存到多少。")
            t += have
        s.update(goal_target=t, goal_deadline=dl, goal_done=False)
        save_settings(s)
        self.goal_read_at = 0
        self.load_goal()

    def drop_goal(self):
        self.s.update(goal_target=0, goal_deadline=0, goal_spend=0, goal_have=None, goal_done=False)
        save_settings(self.s)
        self.load_goal()

    def goal_spend(self, res):
        """每小時花費：擴充功能回報的自動購買平均＋自己填的。"""
        ext = self.ext_state
        auto = ext.get("spend", 0) if ext and res == "gold" and time.time() - ext["at"] < 90 else 0
        return auto + float(self.s.get("goal_spend") or 0)

    def goal_now(self, res):
        """現在有多少：自己填的或上次讀到的，加上之後收成的、扣掉花費；都沒有回傳 None。"""
        ext, now, hv = self.ext_state, time.time(), self.s.get("goal_have")
        if not hv:
            v = ext.get("have" if res == "gold" else "have_mat") if ext and now - ext["at"] < 90 else None
            if v is not None:
                self.s["goal_auto"] = [v, ext["at"], res]
                return v
            hv = self.s.get("goal_auto")
            if not hv or hv[2] != res:
                return None
        got = self.log.total(hv[1])[0 if res == "gold" else 1]
        return max(0.0, hv[0] + got - self.goal_spend(res) * max(0.0, now - hv[1]) / 3600)

    def goal_read(self):
        """沒有擴充功能時，每 5 分鐘自己讀一次目前有多少（背景執行緒）。"""
        s, now = self.s, time.time()
        if not s.get("goal_target") or s.get("goal_have") or now - getattr(self, "goal_read_at", 0) < 300 \
                or (self.ext_state and now - self.ext_state["at"] < 90):
            return
        self.goal_read_at, res = now, s.get("goal_res", "gold")
        m = read_money()
        v = m[0 if res == "gold" else 1] if m else self.read_gold() if res == "gold" else None
        if v is not None:
            s["goal_auto"] = [v, now, res]
            save_settings(s)

    def goal_text(self):
        """回傳 (要顯示的文字, 進度 0～1 或 None)。"""
        s, now = self.s, time.time()
        t, res = float(s.get("goal_target") or 0), s.get("goal_res", "gold")
        if not t:
            return "還沒設定目標。", None
        nm, ext = "建材" if res == "mat" else "金幣", self.ext_state
        have = self.goal_now(res)
        if have is None:
            return f"讀不到現在有多少{nm}：請在「現在有」填數字" + ("，或把遊戲畫面露出來等 5 分鐘。" if res == "gold" else "（或裝擴充功能）。"), None
        st = (ext if ext and now - ext["at"] < 90 else None) or self.rate_state or {}
        cap = float((s.get("game_caps") or {}).get(res) or (2000 if res == "gold" else 1500))
        r = st.get(res) or {"rate": (self.ocr.rates() or self.manual_rates() or {}).get(res, 0), "cap": cap}
        if not r["rate"]:
            return f"還不知道每小時產多少{nm}：打開遊戲等它讀到，或在「🖱 連點」按「📊 依產量算」先填。", min(1.0, have / t)
        every = self.clicker.interval_sec() if self.clicker.running and not s.get("auto_rate") else None  # 沒在跑時看紀錄就好
        up = goal_uptime([x[0] for x in self.log.all_rows() if x[0] > now - 86400], r["rate"], r["cap"], every, now)
        dl = float(s.get("goal_deadline") or 0)
        if have >= t and not s.get("goal_done"):
            s["goal_done"] = True
            save_settings(s)
            self.alerts.send("目標達成 🎉", f"{nm}已經存到 {goal_fmt(t)} 了！")
        other = ext.get("have" if res == "mat" else "have_mat") if ext and now - ext["at"] < 90 else None  # 不知道另一種資源有多少就不限制
        return "\n".join(goal_lines(nm, have, t, r["rate"], r["cap"], up, every, self.goal_spend(res), (dl - now) / 3600 if dl else None, now,
                                    "金幣" if res == "mat" else "建材", other, self.opt_rows(res))).replace("聰明間隔", "自動判斷"), min(1.0, have / t)

    # ----- 升級清單 -----
    def opts(self):
        """升級清單；擴充功能有連線時換成它讀到的最新價格，自己在這裡填的數量保留。"""
        o = self.s.get("goal_opts")
        if not isinstance(o, dict):
            o = self.s["goal_opts"] = {k: list(v) for k, v in GOAL_OPTS.items()}
        new = (self.ext_state or {}).get("ups")
        if new and new is not getattr(self, "opts_seen", None):
            self.opts_seen, old = new, json.dumps(o)
            for k, v in new.items():
                mine = o.get(k, [])
                o[k] = list(v[:6]) + (list(mine[6:]) or list(v[6:]))
            if json.dumps(o) != old:
                save_settings(self.s)
        return o

    def opt_rows(self, res, every=False):
        i = 1 if res == "mat" else 0
        a = [{"n": k, "c": o[i], "o": o[1 - i], "d": o[2 + i], "q": o[6] if len(o) > 6 else o[4], "my": o[5] == "my"} for k, o in self.opts().items() if o[2 + i] > 0]
        return sorted([x for x in a if every or x["q"] > 0], key=goal_sort)

    def toggle_opts(self):
        self.opts_open = not getattr(self, "opts_open", False)
        self.opts_btn.config(text="🛠 升級清單 " + ("▴" if self.opts_open else "▾"))
        if self.opts_open:
            self.opts_box.pack(fill="x", pady=(4, 0))
        else:
            self.opts_box.pack_forget()
        self.draw_opts()

    def draw_opts(self):
        if not getattr(self, "opts_open", False):
            return
        res, f = "mat" if self.vg["res"].get() == "建材" else "gold", self.opts_box
        nm, rows = "建材" if res == "mat" else "金幣", self.opt_rows(res, True)
        self.opts_sig = json.dumps([res, self.opts()])
        for w in f.winfo_children():
            w.destroy()
        lbl(f, "填你可以做幾個（0＝不做），會從回本最快的開始算。裝了擴充功能的話，打開商店、點一下自己的建築就會自動更新價格；沒裝可以在最下面自己加。"
               "土地等級不夠的要先強化。", "Muted.TLabel", wraplength=WRAP(), justify="left").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        f.columnconfigure(1, weight=1)
        for i, o in enumerate(rows, 1):
            lbl(f, o["n"]).grid(row=i, column=0, sticky="w", pady=1)
            lbl(f, f"{goal_fmt(o['c']) if o['c'] else '免費'} → +{goal_fmt(o['d'])}／時" + (f"，{goal_dur(o['c'] / o['d'])}回本" if o["c"] else ""),
                "Muted.TLabel").grid(row=i, column=1, sticky="w", padx=8)
            v = tk.StringVar(value=str(o["q"]))
            e = ttk.Entry(f, textvariable=v, width=6)
            e.grid(row=i, column=2, sticky="e")
            for ev in ("<FocusOut>", "<Return>"):
                e.bind(ev, lambda _, k=o["n"], v=v: self.set_opt(k, v))
            if o["my"]:
                RoundBtn(f, text="✕", command=lambda k=o["n"]: self.del_opt(k), small=True).grid(row=i, column=3, padx=(4, 0))
        r = ttk.Frame(f, style="Row.TFrame")
        r.grid(row=len(rows) + 1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.vo = [tk.StringVar() for _ in range(4)]
        for t, v, w in zip(("自己加：", f" 花多少{nm} ", " 每小時多 ", " 幾個 "), self.vo, (11, 7, 6, 4)):
            lbl(r, t).pack(side="left")
            ttk.Entry(r, textvariable=v, width=w).pack(side="left")
        RoundBtn(r, text="＋", command=lambda: self.add_opt(res), small=True).pack(side="left", padx=4)

    def set_opt(self, k, v):
        o = self.opts().get(k)
        n = goal_num(v.get() or "0")
        if not o or not n:
            return
        q = int(min(2000, n[0]))
        if q != (o[6] if len(o) > 6 else o[4]):
            o[6:] = [q]
            save_settings(self.s)
            self.show_goal()

    def add_opt(self, res):
        name, c, d, q = (x.get().strip() for x in self.vo)
        c, d, q = goal_num(c or "0"), goal_num(d), goal_num(q or "1")
        if not name or not c or not d or not q or not d[0] > 0:
            return messagebox.showinfo(APP_NAME, "請填名稱、花多少、每小時多多少（要大於 0）。")
        i = 1 if res == "mat" else 0
        o = [0, 0, 0, 0, 0, "my", int(min(2000, q[0]))]
        o[i], o[2 + i] = c[0], d[0]
        self.opts()[name[:40]] = o
        save_settings(self.s)
        self.draw_opts()
        self.show_goal()

    def del_opt(self, k):
        self.opts().pop(k, None)
        save_settings(self.s)
        self.draw_opts()
        self.show_goal()

    def pick_date(self):
        """📅 小日曆：選日期和時間，填進期限。"""
        import calendar
        import datetime as D
        now = D.datetime.now()
        cur = D.datetime.fromtimestamp((goal_date(self.vg["date"].get()) if self.vg["date"].get().strip() else None) or time.time() + 86400)
        w = tk.Toplevel(self.root, bg=PAL["card"])
        w.title("選期限")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        w.transient(self.root)
        self.cal_win = w
        ym, sel = [cur.year, cur.month], [cur.date()]
        head = ttk.Frame(w, style="Row.TFrame", padding=(12, 10, 12, 0))
        head.pack(fill="x")
        title = lbl(head, "", font=(FONT, 11, "bold"))
        grid = tk.Frame(w, bg=PAL["card"])
        grid.pack(padx=12, pady=6)
        foot = ttk.Frame(w, style="Row.TFrame", padding=(12, 0, 12, 12))
        foot.pack(fill="x")
        hh, mm = tk.StringVar(value=f"{cur.hour:02d}"), tk.StringVar(value=f"{cur.minute:02d}")

        def move(n):
            k = ym[0] * 12 + ym[1] - 1 + n
            if k >= now.year * 12 + now.month - 1:
                ym[:] = [k // 12, k % 12 + 1]
                draw()

        def draw():
            title.config(text=f"{ym[0]} 年 {ym[1]} 月")
            for x in grid.winfo_children():
                x.destroy()
            for i, t in enumerate("一二三四五六日"):
                tk.Label(grid, text=t, bg=PAL["card"], fg=PAL["muted"], font=(FONT, 9), width=4).grid(row=0, column=i)
            for r, week in enumerate(calendar.monthcalendar(*ym), 1):
                for i, d in enumerate(week):
                    if not d:
                        continue
                    day = D.date(ym[0], ym[1], d)
                    old, on = day < now.date(), day == sel[0]
                    b = tk.Label(grid, text=str(d), width=4, pady=4, font=(FONT, 10, "bold" if on else "normal"), bg=PAL["accent"] if on else PAL["card"],
                                 fg="#C4C0B5" if old else PAL["ink"], cursor="" if old else "hand2")
                    b.grid(row=r, column=i, padx=1, pady=1)
                    if not old:
                        b.bind("<Button-1>", lambda e, day=day: (sel.__setitem__(0, day), draw()))
                        b.bind("<Double-Button-1>", lambda e: done())

        def done():
            try:
                c = D.time(int(hh.get()), int(mm.get()))
            except ValueError:
                return
            self.vg["date"].set(D.datetime.combine(sel[0], c).strftime("%Y/%m/%d %H:%M"))
            w.destroy()
        self.cal = {"move": move, "sel": sel, "done": done, "draw": draw, "hh": hh, "mm": mm}
        RoundBtn(head, text="‹", command=lambda: move(-1), small=True).pack(side="left")
        title.pack(side="left", expand=True)
        RoundBtn(head, text="›", command=lambda: move(1), small=True).pack(side="right")
        lbl(foot, "時間 ").pack(side="left")
        ttk.Combobox(foot, textvariable=hh, values=[f"{i:02d}" for i in range(24)], width=3).pack(side="left")
        lbl(foot, " : ").pack(side="left")
        ttk.Combobox(foot, textvariable=mm, values=[f"{i:02d}" for i in range(0, 60, 5)] + ["59"], width=3).pack(side="left")
        RoundBtn(foot, text="確定", command=done, kind="accent", small=True).pack(side="right")
        draw()
        w.update_idletasks()
        x, y = self.root.winfo_pointerxy()
        w.geometry(f"+{max(0, min(x - 120, w.winfo_screenwidth() - w.winfo_reqwidth() - 10))}+{max(0, min(y + 12, w.winfo_screenheight() - w.winfo_reqheight() - 80))}")
        w.bind("<Escape>", lambda e: w.destroy())
        w.focus_set()

    def show_goal(self):
        if getattr(self, "opts_open", False) and self.opts_sig != json.dumps(["mat" if self.vg["res"].get() == "建材" else "gold", self.opts()]) \
                and not str(self.root.focus_get() or "").startswith(str(self.opts_box)):
            self.draw_opts()
        try:
            text, k = self.goal_text()
        except Exception as e:
            text, k = f"目標算不出來：{e}", None
        if self.goal_lbl.cget("text") != text:
            self.goal_lbl.config(text=text)
        b = self.goal_bar
        if k is None:
            b.pack_forget()
            return
        if not b.winfo_manager():
            b.pack(fill="x", pady=(6, 0), before=self.goal_lbl)
        b.delete("all")
        b.create_rectangle(0, 0, b.winfo_width() * k, int(8 * UI_K), fill=PAL["accent"], outline="")

    # ----- 📊 收成紀錄 -----
    GOLD_C, MAT_C = "#B97A00", "#2F6FDE"

    def build_log_tab(self, f):
        self.build_goal(f)
        c = card(f, "📊 收成紀錄", "每次收成收到多少都會記下來，擴充功能面板收的也會同步過來。")
        self.ext_lbl = lbl(c, "", "Muted.TLabel", justify="left")
        self.ext_lbl.pack(anchor="w")
        self.ext_tick()
        r = row(c)
        self.stat = {}
        for i, (k, t) in enumerate((("hour", "今天平均每小時"), ("today", "今天"), ("week", "最近 7 天"), ("all", "全部（180 天內）"))):
            b = RoundBox(r, PAL["soft"], None, 14, (12, 8, 12, 8))
            b.grid(row=i // 2, column=i % 2, sticky="we", padx=(6 * (i % 2), 0), pady=(6 * (i // 2), 0))
            r.columnconfigure(i % 2, weight=1, uniform="stat")
            tk.Label(b.inner, text=t, bg=PAL["soft"], fg=PAL["muted"], font=(FONT, 9)).pack(anchor="w")
            v = [tk.Label(b.inner, bg=PAL["soft"], fg=PAL["ink"], font=(FONT, 11, "bold")) for _ in range(2)]
            n = tk.Label(b.inner, bg=PAL["soft"], fg=PAL["muted"], font=(FONT, 9))
            for w in v + [n]:
                w.pack(anchor="w")
            self.stat[k] = v + [n]
        c = card(f, "📈 收入圖表")
        r = row(c, (0, 6))
        self.chart_mode = "hours" if self.s.get("chart_hours", True) else "days"
        self.mode_btns = {}
        for k, t in (("hours", "每小時（24 小時）"), ("days", "每天（14 天）")):
            self.mode_btns[k] = RoundBtn(r, t, command=lambda k=k: self.set_chart(k), small=True)
            self.mode_btns[k].pack(side="left", padx=(0, 6))
        self.chart = tk.Canvas(c, height=int(210 * UI_K), bg=PAL["card"], highlightthickness=0, bd=0)
        self.chart.pack(fill="x")
        self.chart.bind("<Configure>", lambda e: self.draw_chart())
        self.chart.bind("<Motion>", self.chart_hover)
        self.chart.bind("<Leave>", lambda e: self.chart_hover(None))
        self.chart_lbl = lbl(c, "", "Muted.TLabel")
        self.chart_lbl.pack(anchor="w")
        c = card(f, "🕘 最近收成")
        tv = ttk.Treeview(c, columns=("t", "g", "m", "d"), show="headings", height=8, selectmode="none")
        for col, t, w in (("t", "時間", 150), ("g", "金幣", 90), ("m", "建材", 90), ("d", "裝置", 110)):
            tv.heading(col, text=t)
            tv.column(col, width=int(w * UI_K), anchor="e" if col in "gm" else "w", stretch=True)
        tv.pack(fill="x")
        self.log_tv = tv
        r = row(c, (8, 0))
        RoundBtn(r, text="📄 匯出 CSV", command=self.export_log).pack(side="left")
        RoundBtn(r, text="🗑 清除紀錄", command=self.clear_log).pack(side="right")
        self.refresh_log()

    def ext_sync_text(self, now=None):
        """擴充功能的收成紀錄有沒有在同步。Chrome 會一直跑舊的背景程式，那時只會送產量、不會同步紀錄。"""
        now, (first, rate, sync) = now or time.time(), self.ext_seen
        if now - sync < 150:
            return "🔄 擴充功能：已同步（" + time.strftime("%H:%M", time.localtime(sync)) + "）"
        if now - rate < 90 and now - first > 150:
            return "⚠️ 擴充功能還在跑舊版，紀錄沒辦法同步。\n　　請到 chrome://extensions 按「重新載入」(↻)，再重新整理遊戲"
        return "⚪ 擴充功能：沒有連線。要開著遊戲分頁；還是沒有的話，按一下瀏覽器右上角的\n　　「CR Rank 自動收成」圖示，再按「允許」" if os.path.isdir(extension_dir()) else ""

    def ext_tick(self):
        t = self.ext_sync_text()
        if self.ext_lbl.cget("text") != t:
            self.ext_lbl.config(text=t)
        self.root.after(5000, self.ext_tick)

    def set_chart(self, mode):
        self.chart_mode = mode
        self.put("chart_hours", mode == "hours")
        self.draw_chart()

    def refresh_log(self):
        now = time.time()
        ph, v = self.log.per_hour(self.log.day_start(now)), self.stat["hour"]
        v[0].config(text=f"🪙 {ph[0]:,.0f}／時" if ph else "🪙 —")
        v[1].config(text=f"📦 {ph[1]:,.0f}／時" if ph else "📦 —")
        v[2].config(text="實際收到的，第一次到最後一次收成" if ph else "收成兩次以上才算得出來")
        for k, since in (("today", self.log.day_start(now)), ("week", self.log.day_start(now, 6)), ("all", 0)):
            g, m, n = self.log.total(since)
            a, b, c = self.stat[k]
            a.config(text=f"🪙 {int(g):,}")
            b.config(text=f"📦 {int(m):,}")
            c.config(text=f"收成 {n} 次")
        self.log_tv.delete(*self.log_tv.get_children())
        names = {d.get("id"): str(d.get("name"))[:24] for d in self.acct.devices}
        for t, g, m, dev in self.log.all_rows()[-50:][::-1]:
            self.log_tv.insert("", "end", values=(time.strftime("%m/%d %H:%M:%S", time.localtime(t)), f"+{int(g):,}", f"+{int(m):,}",
                                                  names.get(dev, "其他裝置") if dev else "這台"))
        self.log_day = time.strftime("%Y%m%d%H")
        self.draw_chart()

    def draw_chart(self):
        cv, K = self.chart, UI_K
        cv.delete("all")
        W, H = cv.winfo_width(), int(210 * K)
        if W < 100:
            return
        hourly = self.chart_mode == "hours"
        for k, b in self.mode_btns.items():
            b.set_colors(*((PAL["accent"], PAL["accent_h"]) if k == self.chart_mode else (PAL["soft"], "#E9E3D5")))
        days = self.log.hours(24) if hourly else self.log.days(14)
        top = max([max(d[1], d[2]) for d in days] + [1])
        if not any(d[3] for d in days):
            cv.create_text(W / 2, H / 2, text="還沒有紀錄，收成一次就會出現", font=(FONT, 10), fill=PAL["muted"])
            self.bars = []
            return
        mag = 10 ** (len(str(int(top))) - 1)
        step = next(x * mag / 2 for x in (0.5, 1, 2, 4, 10, 20) if top / (x * mag / 2) <= 4.001)
        ymax = step * -(-top // step)
        L, R, T, B = int(48 * K), int(4 * K), int(28 * K), int(24 * K)
        for i in range(int(round(ymax / step)) + 1):
            y = H - B - (H - T - B) * i * step / ymax
            cv.create_line(L, y, W - R, y, fill=PAL["line"])
            v = i * step
            cv.create_text(L - 6 * K, y, text=(f"{v / 1000:g}k" if v >= 1000 else f"{v:g}"), anchor="e", font=(FONT, 8), fill=PAL["muted"])
        x = L
        for name, col in (("金幣", self.GOLD_C), ("建材", self.MAT_C)):
            cv.create_rectangle(x, 6 * K, x + 10 * K, 16 * K, fill=col, outline="")
            t = cv.create_text(x + 15 * K, 11 * K, text=name, anchor="w", font=(FONT, 9), fill=PAL["ink"])
            x = cv.bbox(t)[2] + 14 * K
        slot = (W - L - R) / len(days)
        bw = min(12 * K, (slot - (3 if hourly else 6) * K) / 2)
        self.bars = []
        for i, (d, g, m, n) in enumerate(days):
            cx = L + slot * (i + 0.5)
            self.bars.append((L + slot * i, L + slot * (i + 1), d, g, m, n))
            for v, x0, col in ((g, cx - bw - K, self.GOLD_C), (m, cx + K, self.MAT_C)):
                if v > 0:
                    y = min(H - B - 2, H - B - (H - T - B) * v / ymax)
                    r = min(4 * K, bw / 2, H - B - y)
                    cv.create_rectangle(x0, y + r, x0 + bw, H - B, fill=col, outline="")
                    cv.create_rectangle(x0 + r, y, x0 + bw - r, y + r + 1, fill=col, outline="")
                    cv.create_arc(x0, y, x0 + 2 * r, y + 2 * r, start=90, extent=90, fill=col, outline="")
                    cv.create_arc(x0 + bw - 2 * r, y, x0 + bw, y + 2 * r, start=0, extent=90, fill=col, outline="")
            if (int(d[:2]) % 3 == 0) if hourly else (i % 2 == len(days) % 2 - 1 or slot > 46 * K):
                cv.create_text(cx, H - B + 11 * K, text=d[:2] + "時" if hourly else d, font=(FONT, 8), fill=PAL["muted"])
        self.chart_hover(None)

    def chart_hover(self, e):
        self.chart.delete("hover")
        if not getattr(self, "bars", None):
            self.chart_lbl.config(text="")
            return
        hit = next((b for b in self.bars if e is not None and b[0] <= e.x < b[1]), None)
        if hit:
            self.chart.create_rectangle(hit[0], int(24 * UI_K), hit[1], int(186 * UI_K), fill=PAL["soft"], outline="", tags="hover")
            self.chart.tag_lower("hover")
        _, _, d, g, m, n = hit or self.bars[-1]
        hourly = self.chart_mode == "hours"
        self.chart_lbl.config(text=f"{d}{'' if hit else '（這個小時）' if hourly else '（今天）'}：金幣 {int(g):,}、建材 {int(m):,}，收成 {n} 次" + ("" if hit else f"　把滑鼠移到長條上看每{'小時' if hourly else '一天'}"))

    def export_log(self):
        path = filedialog.asksaveasfilename(title="匯出收成紀錄", defaultextension=".csv", initialfile="CR收成紀錄.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write("時間,金幣,建材\r\n")
            rows = self.log.all_rows()
            for t, g, m, _ in rows:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))},{int(g)},{int(m)}\r\n")
        messagebox.showinfo(APP_NAME, f"已匯出 {len(rows)} 筆紀錄。")

    def clear_log(self):
        n, cloud = len(self.log.all_rows()), self.acct.logged_in
        if not n or not messagebox.askyesno(APP_NAME, f"確定要清除全部 {n} 筆收成紀錄嗎？這個動作不能復原。"
                                            + ("\n\n擴充功能面板上的紀錄也會一起清掉。" + ("\n已登入帳號：雲端和所有裝置上的紀錄都會一起清掉。" if cloud else ""))):
            return

        def done(err=""):
            if err:
                return messagebox.showerror(APP_NAME, "沒有清除：" + err)
            self.log.clear()
            self.refresh_log()
            self.acct.kick.set()
        self.acct.act("clear", done) if cloud else done()

    # ----- ⚙ 設定 -----
    def build_set_tab(self, f):
        s = self.s

        def flag(parent, key, text, default=True, after=None):
            v = tk.BooleanVar(value=bool(s.get(key, default)))
            ttk.Checkbutton(parent, text=text, variable=v,
                            command=lambda: (self.put(key, bool(v.get())), after and after())).pack(anchor="w")
            self.setvars[key] = v

        def entry(parent, key, width, check):
            v = tk.StringVar(value=str(s.get(key, "")))
            e = ttk.Entry(parent, textvariable=v, width=width)

            def save(_=None):
                try:
                    val = check(v.get().strip())
                except (ValueError, TypeError):
                    v.set(str(s.get(key, "")))
                    self.set_msg.config(text="格式不對，已還原成原本的設定", fg=PAL["red_h"])
                    return
                if s.get(key) != val:
                    self.put(key, val)
                    self.set_msg.config(text="✔ 已儲存", fg=PAL["green"])
                v.set(str(val))
            e.bind("<Return>", save)
            e.bind("<FocusOut>", save)
            self.setvars[key] = v
            return e
        self.setvars = {}

        c = card(f, "🖱 你在用電腦時先不點")
        flag(c, "idle_on", "等滑鼠鍵盤停下來再收成")
        r = row(c)
        lbl(r, "停").pack(side="left")
        entry(r, "idle_sec", 5, _num(1, 600)).pack(side="left", padx=4)
        lbl(r, "秒才點。倉庫快滿（98%）時就不等了。").pack(side="left")

        c = card(f, "🛠 沒收到就自動處理")
        flag(c, "retry_on", "點完確認金幣有沒有增加，沒收到就再點")
        r = row(c)
        lbl(r, "最多再點").pack(side="left")
        entry(r, "retry_n", 4, _num(1, 5, True)).pack(side="left", padx=4)
        lbl(r, "次").pack(side="left")
        flag(c, "fix_on", "還是沒收到：按 Esc 關掉擋住的視窗")
        flag(c, "fix_reload", "斷線或沒反應：重新整理遊戲，再按「繼續遊戲」")
        lbl(c, "你停手時才會做，正在答題就不動；重新整理最快10分鐘一次，連續3次沒用就停下來通知你。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w")

        c = card(f, "🛑 緊急停止", "收成、購買、正在點的動作全部馬上停下來，要再按「開始」才會繼續。")
        r = row(c)
        lbl(r, "熱鍵").pack(side="left")
        self.vpanic = tk.StringVar(value=s.get("panic_key", "F7"))
        cb = ttk.Combobox(r, textvariable=self.vpanic, values=list(PanicKey.KEYS), width=11, state="readonly")
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.put("panic_key", self.vpanic.get()))
        lbl(c, "在收成或購買時，不管你在哪個視窗按都有用。沒在執行時不會佔用這個鍵。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w")

        c = card(f, "🕒 收成時段")
        flag(c, "sched_on", "只在這段時間正常收成", False)
        r = row(c)
        entry(r, "sched_from", 6, _hm).pack(side="left")
        lbl(r, "到").pack(side="left", padx=6)
        entry(r, "sched_to", 6, _hm).pack(side="left")
        lbl(r, "（24 小時制，可以跨過半夜）", "Muted.TLabel").pack(side="left", padx=6)
        self.vsm = tk.StringVar(value=s.get("sched_mode", "pause"))
        ttk.Radiobutton(c, text="其他時間暫停（自動購買也暫停）", variable=self.vsm, value="pause",
                        command=lambda: self.put("sched_mode", "pause")).pack(anchor="w")
        r = row(c, 0)
        ttk.Radiobutton(r, text="其他時間改成每", variable=self.vsm, value="slow",
                        command=lambda: self.put("sched_mode", "slow")).pack(side="left")
        entry(r, "sched_slow", 5, _num(1, 1440)).pack(side="left", padx=4)
        lbl(r, "分鐘收一次").pack(side="left")

        c = card(f, "🔔 出問題就通知", "沒收到、遊戲被擋住、縮小或瀏覽器關掉時通知；同一個問題每小時最多一次，恢復後會說一聲。")
        flag(c, "alert_on", "開啟通知")
        r = row(c)
        lbl(r, "連續失敗").pack(side="left")
        entry(r, "alert_after", 4, _num(1, 50, True)).pack(side="left", padx=4)
        lbl(r, "輪就通知").pack(side="left")
        flag(c, "alert_local", "電腦右下角跳通知")
        r = row(c)
        lbl(r, "Discord Webhook").pack(side="left")
        entry(r, "alert_webhook", 30, _webhook).pack(side="left", padx=6, fill="x", expand=True)
        lbl(c, "Discord 頻道 → 編輯頻道 → 整合 → Webhook → 複製網址貼上來。手機有裝 Discord 就會收到。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w")
        r = row(c)
        lbl(r, "手機通知代碼（ntfy）").pack(side="left")
        entry(r, "alert_ntfy", 20, _ntfy).pack(side="left", padx=6, fill="x", expand=True)
        RoundBtn(r, text="產生", command=self.new_ntfy).pack(side="right")
        lbl(c, "不用Discord也可以：手機裝免費的「ntfy」App，按＋訂閱這個代碼。通知文字會經過ntfy.sh，知道代碼的人都看得到，"
               "所以不要告訴別人。", "Muted.TLabel", wraplength=WRAP(), justify="left").pack(anchor="w")
        RoundBtn(c, text="📨 傳一則測試通知", command=self.test_alert).pack(fill="x", pady=(8, 0))

        c = card(f, "📌 右下角與開機")
        flag(c, "tray_close", "縮小或按 ✕ 時收到右下角，繼續執行", False)
        lbl(c, "收起來後，點右下角的圖示打開，在圖示上按右鍵可以開始、停止或結束程式。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w")
        self.vauto = tk.BooleanVar(value=bool(autostart_get()))
        ttk.Checkbutton(c, text="開機時自動啟動，並接著做關掉前正在做的事", variable=self.vauto, command=self.set_autostart).pack(anchor="w", pady=(6, 0))
        flag(c, "auto_open", "自動啟動時，沒開遊戲就順便打開知識領土")
        RoundBtn(c, text="⬇ 現在收到右下角", command=self.hide).pack(fill="x", pady=(8, 0))

        if ACCOUNT_API:
            c = card(f, "☁ 帳號同步", "在「🖱 連點」分頁登入。座標、購買步驟和通知網址每台不一樣，不會同步。")
            flag(c, "acct_single", "手機和電腦同時在收時，只留後來開始的那台")
            flag(c, "acct_ctl", "允許同帳號的其他裝置開始／停止這台的收成")
            RoundBtn(c, text="🗑 刪除雲端帳號和資料", command=lambda: self.acct_delete() if self.acct.logged_in else messagebox.showinfo(APP_NAME, "還沒登入。")).pack(fill="x", pady=(8, 0))

        c = card(f, "💾 設定備份", "包含座標、間隔、購買步驟和存檔、預算、時段。不包含遙控連結和收成紀錄。")
        r = row(c)
        RoundBtn(r, text="📤 匯出設定", command=self.export_settings).pack(side="left", fill="x", expand=True)
        RoundBtn(r, text="📥 匯入設定", command=self.import_settings).pack(side="left", fill="x", expand=True, padx=(8, 0))

        c = card(f, "🔄 版本與更新")
        r = row(c)
        lbl(r, f"目前版本 v{APP_VERSION}", "Bold.TLabel").pack(side="left")
        RoundBtn(r, text="檢查更新", command=lambda: self.check_update(manual=True)).pack(side="right")
        flag(c, "auto_update", "自動檢查更新（開啟時和每 6 小時），有新版就提醒")
        self.set_msg = tk.Label(f, text="", bg=PAL["bg"], fg=PAL["muted"], font=(FONT, 9))
        self.set_msg.pack(anchor="w")

    def set_autostart(self):
        on = bool(self.vauto.get())
        if on and not getattr(sys, "frozen", False):
            messagebox.showinfo(APP_NAME, "開機自動啟動要用 exe 版才能設定。")
            self.vauto.set(False)
            return
        try:
            autostart_set(on)
        except OSError as ex:
            messagebox.showerror(APP_NAME, f"設定失敗：{ex}")
        self.vauto.set(bool(autostart_get()))

    def new_ntfy(self):
        code = "crrank-" + secrets.token_hex(8)
        self.setvars["alert_ntfy"].set(code)
        self.put("alert_ntfy", code)
        self.root.clipboard_clear()
        self.root.clipboard_append(code)
        messagebox.showinfo(APP_NAME, f"代碼已經產生並複製：\n{code}\n\n在手機的 ntfy App 按 ＋，貼上這個代碼訂閱，再按「傳一則測試通知」。")

    def test_alert(self):
        if not self.s.get("alert_on", True):
            messagebox.showinfo(APP_NAME, "先勾選「開啟通知」。")
            return

        def work():
            res = self.alerts.send("測試通知 ✅", "看到這則就代表通知可以用了。", wait=True) or {}
            txt = "\n".join(f"{'✅' if ok else '❌'} {k}" for k, ok in res.items()) or "沒有可以用的通知方式"
            self.root.after(0, lambda: messagebox.showinfo(APP_NAME, "測試結果：\n" + txt))
        threading.Thread(target=work, daemon=True).start()

    def export_settings(self):
        self.collect()
        self.collect_buy()
        private = False
        if self.s.get("alert_webhook") or self.s.get("alert_ntfy"):
            private = messagebox.askyesno(APP_NAME, "要包含通知用的 Discord 網址和手機代碼嗎？\n\n自己換電腦用選「是」；要分享給別人請選「否」。", default="no")
        path = filedialog.asksaveasfilename(title="匯出設定", defaultextension=".json", initialfile="CR自動收成設定.json",
                                            filetypes=[("設定備份", "*.json")])
        if not path:
            return
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(backup_dump(self.s, private), fh, ensure_ascii=False, indent=2)
        messagebox.showinfo(APP_NAME, "設定已匯出。")

    def import_settings(self):
        path = filedialog.askopenfilename(title="匯入設定", filetypes=[("設定備份", "*.json"), ("全部檔案", "*.*")])
        if not path:
            return
        try:
            if os.path.getsize(path) > 2_000_000:
                raise ValueError("檔案太大，不是設定備份")
            with open(path, encoding="utf-8-sig") as fh:
                good, bad = backup_load(json.load(fh))
        except (OSError, ValueError) as ex:
            messagebox.showerror(APP_NAME, f"沒辦法匯入：{ex}")
            return
        if not messagebox.askyesno(APP_NAME, f"要匯入 {len(good)} 項設定嗎？\n會取代目前的設定和購買存檔，並停止正在執行的收成和購買。"):
            return
        self.stop()
        if self.buyer.running:
            self.toggle_buy()
        self.s.update(good)
        self.after_profile()
        save_settings(self.s)
        messagebox.showinfo(APP_NAME, "匯入完成。" + (f"\n略過 {len(bad)} 項不認得或格式不對的：{'、'.join(bad[:6])}" if bad else "")
                            + "\n\n如果是別台電腦的設定，購買步驟的位置可能要重新選。")

    def sync_ui(self):
        """把設定重新顯示到畫面上（匯入後用）。"""
        s = self.s
        for v, k in ((self.vx, "x"), (self.vy, "y"), (self.viv, "interval"), (self.vun, "unit"), (self.vjit, "jitter"),
                     (self.vlim, "limit"), (self.vres, "restore"), (self.vnow, "click_now"), (self.vauto_rate, "auto_rate"),
                     (self.vfind, "auto_find"), (self.vbmode, "buy_mode"), (self.vboff, "buy_offset"), (self.vbevery, "buy_every"),
                     (self.vbnow, "buy_now"), (self.vrot, "buy_rotate"), (self.vbud, "budget_on"), (self.vkeep, "budget_keep"),
                     (self.vmaxb, "budget_max"), (self.vsm, "sched_mode"), (self.vrclick, "remote_click"),
                     (self.vimg, "img_find"), (self.vpanic, "panic_key")):
            v.set(s.get(k, DEFAULTS.get(k)))
        for k, v in self.setvars.items():
            v.set(s.get(k, DEFAULTS.get(k, "")))
        self.refresh_slots()
        self.refresh_steps(0 if self.steps() else None)
        self.refresh_rate_lbl()
        self.load_goal()

    # ----- 📌 右下角圖示 -----
    def start_tray(self):
        try:
            import pystray
            I = pystray.MenuItem

            def ui(fn):
                return lambda *a: self.root.after(0, fn)
            menu = pystray.Menu(
                I("打開", ui(self.show), default=True),
                I(lambda i: "停止自動收成" if self.clicker.running else "開始自動收成", ui(self.toggle)),
                I(lambda i: "停止自動購買" if self.buyer.running else "開始自動購買", ui(self.toggle_buy)),
                I("🛑 全部停止", lambda *a: self.panic()),
                pystray.Menu.SEPARATOR, I("結束程式", ui(self.quit)))
            self.tray = pystray.Icon("crrank", tray_image(), APP_NAME, menu)
            self.tray_on = False
            self.tray.run_detached()
        except Exception:
            self.tray = None  # 沒有圖示就不會把視窗收起來

    def local_notify(self, title, text):
        if not self.tray:
            raise RuntimeError("no tray")
        self.tray.notify(text[:250], title[:60])

    def show(self):
        self.root.deiconify()
        self.root.lift()

    def hide(self):
        if not self.tray:
            messagebox.showinfo(APP_NAME, "右下角圖示沒辦法使用，先用一般的縮小。")
            return
        self.root.withdraw()
        if not self.s.get("tray_told"):
            self.put("tray_told", True)
            try:
                self.local_notify("還在這裡執行 🌾", "點右下角的圖示就可以打開。")
            except Exception:
                pass

    def on_close(self):
        if self.s.get("tray_close") and self.tray:
            self.hide()
        else:
            self.quit()

    def on_unmap(self, e):
        if e.widget is self.root and self.s.get("tray_close") and self.tray and self.root.state() == "iconic":
            self.root.after(10, self.hide)

    # ----- 自動購買分頁 -----
    def build_buy_tab(self, f):
        P = PAL
        # ---- 存檔 ----
        c = card(f, "💾 存檔", "步驟有任何變動都會自動存到目前的存檔。")
        r = row(c)
        self.vslot = tk.StringVar()
        self.slot_cb = ttk.Combobox(r, textvariable=self.vslot, state="readonly", width=16)
        self.slot_cb.pack(side="left")
        self.slot_cb.bind("<<ComboboxSelected>>", lambda e: self.switch_slot(self.slot_cb.current()))
        RoundBtn(r, text="改名", command=self.rename_slot).pack(side="left", padx=(8, 0))
        RoundBtn(r, text="清空", command=self.clear_slot).pack(side="left", padx=(6, 0))
        self.vrot = tk.BooleanVar(value=self.s.get("buy_rotate", False))
        ttk.Checkbutton(c, text="自動輪播（做完一個存檔接下一個）", variable=self.vrot, command=self.set_rotate).pack(anchor="w", pady=(4, 0))
        self.saved_lbl = lbl(c, "", "Ok.TLabel")
        self.saved_lbl.pack(anchor="w")

        # ---- 步驟 ----
        c = card(f, "📋 購買步驟", "照順序模擬點擊：打開物品 → 商店 → 分類 → 購買 → 關閉商店。")
        cols = ("n", "name", "act", "x", "y", "times", "wait", "price")
        tv = ttk.Treeview(c, columns=cols, show="headings", height=6, selectmode="browse")
        for col, t, w in zip(cols, ("#", "步驟", "動作", "X", "Y", "次數", "等待", "單價"), (28, 130, 72, 46, 46, 42, 42, 54)):
            tv.heading(col, text=t)
            tv.column(col, width=int(w * UI_K), anchor="w" if col == "name" else "center", stretch=(col == "name"))
        tv.pack(fill="x")
        tv.bind("<<TreeviewSelect>>", lambda e: self.load_step())
        self.tv = tv

        edbox = RoundBox(c, P["soft"], None, 14, (12, 10, 12, 10))
        edbox.pack(fill="x", pady=(8, 0))
        ed = edbox.inner
        self.st_name = tk.StringVar()
        self.st_times = tk.StringVar(value="1")
        self.st_wait = tk.StringVar(value="1")
        self.st_type = tk.StringVar(value="點擊")
        self.st_dir = tk.StringVar(value="往下")
        self.st_amount = tk.StringVar(value="3")

        def L(parent, text):
            return tk.Label(parent, text=text, bg=P["soft"], fg=P["ink"], font=(FONT, 10))

        r1 = tk.Frame(ed, bg=P["soft"])
        r1.pack(fill="x")
        L(r1, "選中的步驟：名稱").pack(side="left")
        e1 = ttk.Entry(r1, textvariable=self.st_name, width=14)
        e1.pack(side="left", padx=(4, 8))
        L(r1, "重複").pack(side="left")
        e2 = ttk.Entry(r1, textvariable=self.st_times, width=3)
        e2.pack(side="left", padx=4)
        L(r1, "次，做完等").pack(side="left")
        e3 = ttk.Entry(r1, textvariable=self.st_wait, width=4)
        e3.pack(side="left", padx=4)
        L(r1, "秒").pack(side="left")
        r2 = tk.Frame(ed, bg=P["soft"])
        r2.pack(fill="x", pady=(6, 0))
        L(r2, "動作").pack(side="left")
        c1 = ttk.Combobox(r2, textvariable=self.st_type, values=("點擊", "滾動"), state="readonly", width=5)
        c1.pack(side="left", padx=(4, 10))
        L(r2, "滾動").pack(side="left")
        c2 = ttk.Combobox(r2, textvariable=self.st_dir, values=("往下", "往上"), state="readonly", width=5)
        c2.pack(side="left", padx=4)
        e4 = ttk.Entry(r2, textvariable=self.st_amount, width=3)
        e4.pack(side="left")
        L(r2, "格").pack(side="left", padx=(4, 0))
        RoundBtn(r2, text="套用", command=self.apply_step, kind="white").pack(side="right")
        r3 = tk.Frame(ed, bg=P["soft"])
        r3.pack(fill="x", pady=(6, 0))
        self.st_price = tk.StringVar()
        L(r3, "單價").pack(side="left")
        e5 = ttk.Entry(r3, textvariable=self.st_price, width=8)
        e5.pack(side="left", padx=4)
        L(r3, "金幣（「購買」步驟填商品價格，設定預算時用）").pack(side="left")
        for w in (e1, e2, e3, e4, e5):  # 改完自動套用＋自動存檔
            w.bind("<Return>", lambda e: self.apply_step())
            w.bind("<FocusOut>", lambda e: self.apply_step(quiet=True))
        for w in (c1, c2):
            w.bind("<<ComboboxSelected>>", lambda e: self.apply_step())

        b1 = row(c, (8, 2))
        for i, (t, cmd) in enumerate((("📋 建立購買範本", self.buy_template), ("➕ 點擊步驟", self.add_step),
                                      ("➕ 滾動步驟", self.add_scroll), ("🗑 刪除", self.del_step))):
            RoundBtn(b1, text=t, command=cmd, style="Accent.TButton" if i == 0 else None).grid(row=0, column=i, sticky="we", padx=2)
            b1.columnconfigure(i, weight=1)
        b2 = row(c, 2)
        for i, (t, cmd) in enumerate((("🎯 選位置", self.pick_step), ("🎯 依序選全部", self.pick_all),
                                      ("↑ 上移", lambda: self.move_step(-1)), ("↓ 下移", lambda: self.move_step(1)))):
            RoundBtn(b2, text=t, command=cmd).grid(row=0, column=i, sticky="we", padx=2)
            b2.columnconfigure(i, weight=1)
        lbl(c, "選中步驟後，把滑鼠移到目標上按 F8 也能記錄位置；滾動步驟的位置＝要捲的清單上。", "Muted.TLabel",
            wraplength=WRAP(), justify="left").pack(anchor="w", pady=(6, 0))

        # ---- 執行 ----
        c = card(f, "⏰ 什麼時候買")
        self.vbmode = tk.StringVar(value=self.s.get("buy_mode", "restock"))
        self.vboff = tk.StringVar(value=str(self.s.get("buy_offset", 10)))
        self.vbevery = tk.StringVar(value=str(self.s.get("buy_every", 30)))
        r = row(c)
        ttk.Radiobutton(r, text="每次補貨後（每 5 分鐘）過", variable=self.vbmode, value="restock").pack(side="left")
        ttk.Entry(r, textvariable=self.vboff, width=5).pack(side="left", padx=4)
        lbl(r, "秒").pack(side="left")
        r = row(c)
        ttk.Radiobutton(r, text="每", variable=self.vbmode, value="interval").pack(side="left")
        ttk.Entry(r, textvariable=self.vbevery, width=6).pack(side="left", padx=4)
        lbl(r, "分鐘").pack(side="left")
        self.vbnow = tk.BooleanVar(value=self.s.get("buy_now", True))
        ttk.Checkbutton(c, text="按開始時立刻先買一次", variable=self.vbnow).pack(anchor="w", pady=(2, 8))
        self.vbud = tk.BooleanVar(value=self.s.get("budget_on", False))
        self.vkeep = tk.StringVar(value=str(self.s.get("budget_keep", 0)))
        self.vmaxb = tk.StringVar(value=str(self.s.get("budget_max", 0)))
        c = card(f, "💰 購買預算", "照每一步填的單價計算，超過就不買，後面的步驟（例如關閉商店）照做。讀不到金幣時也不買。0＝不限制。")
        ttk.Checkbutton(c, text="開啟預算", variable=self.vbud, command=self.collect_buy).pack(anchor="w")
        r = row(c)
        lbl(r, "至少留").pack(side="left")
        ttk.Entry(r, textvariable=self.vkeep, width=9).pack(side="left", padx=4)
        lbl(r, "金幣").pack(side="left")
        lbl(r, "每輪最多花").pack(side="left", padx=(16, 0))
        ttk.Entry(r, textvariable=self.vmaxb, width=9).pack(side="left", padx=4)
        lbl(r, "金幣").pack(side="left")
        c = card(f, "▶ 自動購買")
        self.bbtn = RoundBtn(c, "▶  開始自動購買  (F10)", self.toggle_buy, kind="sky", big=True)
        self.bbtn.pack(fill="x")
        RoundBtn(c, text="立即買一次（測試）", command=self.buy_once).pack(fill="x", pady=(8, 0))
        self.bstatus = lbl(c, "已停止", "Info.TLabel", wraplength=WRAP())
        self.bstatus.pack(anchor="w", pady=(8, 0))
        lbl(c, "開始前「物品」視窗要先關著，遊戲畫面不要被擋住。", "Muted.TLabel").pack(anchor="w")
        self.refresh_slots()
        self.refresh_steps()

    # ----- 存檔 -----
    def slots(self):
        return self.s["buy_slots"]

    def cur_slot(self):
        return self.slots()[int(self.s.get("buy_slot", 0))]

    def autosave(self):
        save_settings(self.s)
        if hasattr(self, "saved_lbl"):
            self.saved_lbl.config(text=f"✔ 已自動存檔到「{self.cur_slot()['name']}」 {time.strftime('%H:%M:%S')}")

    def refresh_slots(self):
        names = [f"{sl['name']}（{len(sl.get('steps', []))} 步）" for sl in self.slots()]
        self.slot_cb.config(values=names)
        self.slot_cb.current(int(self.s.get("buy_slot", 0)))

    def switch_slot(self, i):
        if i < 0:
            return
        self.s["buy_slot"] = i
        self.autosave()
        self.refresh_slots()
        self.refresh_steps(0 if self.steps() else None)

    def rename_slot(self):
        from tkinter import simpledialog
        sl = self.cur_slot()
        n = simpledialog.askstring(APP_NAME, "存檔名稱：", initialvalue=sl["name"], parent=self.root)
        if n and n.strip():
            sl["name"] = n.strip()
            self.autosave()
            self.refresh_slots()

    def clear_slot(self):
        sl = self.cur_slot()
        if sl.get("steps") and messagebox.askyesno(APP_NAME, f"確定要清空「{sl['name']}」的所有步驟嗎？"):
            sl["steps"] = []
            self.autosave()
            self.refresh_slots()
            self.refresh_steps()

    def set_rotate(self):
        self.s["buy_rotate"] = bool(self.vrot.get())
        self.autosave()

    def steps(self):
        return self.cur_slot().setdefault("steps", [])

    def refresh_steps(self, select=None):
        self.tv.delete(*self.tv.get_children())
        for i, st in enumerate(self.steps()):
            x = "—" if st.get("x") is None else st["x"]
            y = "—" if st.get("y") is None else st["y"]
            self.tv.insert("", "end", iid=str(i), values=(i + 1, st["name"], step_action(st), x, y,
                                                          st.get("times", 1), st.get("wait", 1),
                                                          "？" if step_price(st) is None else (st.get("price") or "")))
        if select is not None and 0 <= select < len(self.steps()):
            self.tv.selection_set(str(select))
            self.tv.see(str(select))
        if hasattr(self, "slot_cb"):
            self.refresh_slots()

    def sel_index(self):
        sel = self.tv.selection()
        return int(sel[0]) if sel else None

    def load_step(self):
        i = self.sel_index()
        if i is None:
            return
        st = self.steps()[i]
        self.st_name.set(st["name"])
        self.st_times.set(str(st.get("times", 1)))
        self.st_wait.set(str(st.get("wait", 1)))
        self.st_type.set("滾動" if st.get("type") == "scroll" else "點擊")
        self.st_dir.set("往上" if st.get("dir") == "up" else "往下")
        self.st_amount.set(str(st.get("amount", 3)))
        self.st_price.set("" if st.get("price") in (None, "") else str(st["price"]))

    def apply_step(self, quiet=False):
        i = self.sel_index()
        if i is None:
            return
        try:
            times = max(1, int(float(self.st_times.get())))
            wait = max(0.1, float(self.st_wait.get()))
            amount = max(1, int(float(self.st_amount.get() or 3)))
            price = self.st_price.get().replace(",", "").strip()
            price = None if price == "" else max(0.0, float(price))
            if price is not None and price == int(price):
                price = int(price)
        except ValueError:
            if not quiet:
                messagebox.showerror(APP_NAME, "次數、秒數、格數、單價要是數字")
            return
        st = self.steps()[i]
        new = dict(name=self.st_name.get().strip() or st["name"], times=times, wait=wait,
                   type="scroll" if self.st_type.get() == "滾動" else "click",
                   dir="up" if self.st_dir.get() == "往上" else "down", amount=amount, price=price)
        if all(st.get(k) == v for k, v in new.items()):
            return
        st.update(new)
        self.autosave()
        self.refresh_steps(i)

    def add_step(self):
        self.steps().append({"name": "點「購買」", "type": "click", "x": None, "y": None, "times": 3, "wait": 1.0})
        self.autosave()
        self.refresh_steps(len(self.steps()) - 1)

    def add_scroll(self):
        i = self.sel_index()
        st = {"name": "滾動商品清單", "type": "scroll", "dir": "down", "amount": 3,
              "x": None, "y": None, "times": 1, "wait": 0.8}
        pos = len(self.steps()) if i is None else i + 1  # 插在選中步驟後面
        self.steps().insert(pos, st)
        self.autosave()
        self.refresh_steps(pos)

    def del_step(self):
        i = self.sel_index()
        if i is None:
            return
        del self.steps()[i]
        self.autosave()
        self.refresh_steps(min(i, len(self.steps()) - 1))

    def move_step(self, d):
        i = self.sel_index()
        st = self.steps()
        if i is None or not (0 <= i + d < len(st)):
            return
        st[i], st[i + d] = st[i + d], st[i]
        self.autosave()
        self.refresh_steps(i + d)

    def buy_template(self):
        if self.steps() and not messagebox.askyesno(APP_NAME, f"要用範本取代「{self.cur_slot()['name']}」目前的步驟嗎？"):
            return
        self.cur_slot()["steps"] = [{"name": n, "type": "click", "x": None, "y": None, "times": t, "wait": w}
                                    for n, t, w in BUY_TEMPLATE]
        self.autosave()
        self.refresh_steps(0)
        if messagebox.askyesno(APP_NAME, "範本建立好了。\n\n請先在瀏覽器打開遊戲，把「物品 → 商店」打開到要買的商品那一頁，"
                                         "然後按「是」開始依序選位置。\n（第一步「打開物品」請點左邊欄的「物品」按鈕）"):
            self.pick_all()

    def set_step_pos(self, i, x, y):
        st = self.steps()[i]
        st["x"], st["y"] = int(x), int(y)
        self.autosave()
        self.refresh_steps(i)

    def pick_step(self):
        i = self.sel_index()
        if i is None:
            messagebox.showinfo(APP_NAME, "先在列表選一個步驟")
            return
        self.pick_point(f"第 {i + 1} 步：點一下「{self.steps()[i]['name']}」的位置（Esc 取消）",
                        lambda x, y: self.set_step_pos(i, x, y))

    def pick_all(self, i=0):
        if i >= len(self.steps()):
            messagebox.showinfo(APP_NAME, "全部位置都選好了！可以按「立即買一次」測試。")
            return
        self.refresh_steps(i)
        self.pick_point(f"第 {i + 1}/{len(self.steps())} 步：點「{self.steps()[i]['name']}」的位置（Esc 結束）",
                        lambda x, y: (self.set_step_pos(i, x, y), self.root.after(250, lambda: self.pick_all(i + 1))))

    def collect_buy(self):
        try:
            off = float(self.vboff.get() or 0)
            every = float(self.vbevery.get() or 30)
            if every <= 0 or off < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_NAME, "請輸入正確的秒數／分鐘數")
            return False
        try:
            keep, mx = float(self.vkeep.get() or 0), float(self.vmaxb.get() or 0)
            if keep < 0 or mx < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_NAME, "預算請輸入 0 以上的數字")
            return False
        self.s.update(buy_mode=self.vbmode.get(), buy_offset=off, buy_every=every, buy_now=self.vbnow.get(),
                      budget_on=bool(self.vbud.get()), budget_keep=keep, budget_max=mx)
        save_settings(self.s)
        return True

    def toggle_buy(self):
        if self.buyer.running:
            self.buyer.stop()
            self.remember("was_buying", False)
            return
        if not self.collect_buy():
            return
        pool = [st for sl in self.slots() for st in sl.get("steps", [])] if self.s.get("buy_rotate") else self.steps()
        if not any(st.get("x") is not None for st in pool):
            messagebox.showinfo(APP_NAME, "還沒有設定步驟位置。先按「建立購買範本」。")
            return
        if not self.check_prices(pool):
            return
        self.buyer.start()
        self.remember("was_buying", True)

    def check_prices(self, pool):
        """開了預算就要知道每個「購買」步驟的單價，不然沒辦法算。"""
        if not self.s.get("budget_on"):
            return True
        miss = [st["name"] for st in pool if st.get("x") is not None and step_price(st) is None]
        if miss:
            messagebox.showinfo(APP_NAME, "有設定預算，但這些步驟還沒填單價，會先跳過不買：\n• " + "\n• ".join(miss[:8])
                                + "\n\n在步驟下面的「單價」填這個商品賣多少金幣就好。")
        return len(miss) < sum(1 for st in pool if step_price(st) != 0)

    def buy_once(self):
        if self.collect_buy() and self.check_prices(self.steps()):
            threading.Thread(target=self.buyer.run_once, daemon=True).start()

    def refresh_buy(self):
        if self.buyer.running:
            self.bbtn.config(text="■  停止自動購買  (F10)")
            self.bbtn.set_colors(PAL["red"], PAL["red_h"])
        else:
            self.bbtn.config(text="▶  開始自動購買  (F10)")
            self.bbtn.set_colors(PAL["sky"], PAL["sky_h"])

    def export(self):
        d = filedialog.askdirectory(title="選擇匯出資料夾", initialdir=app_dir())
        if not d:
            return
        out = os.path.join(d, "crrank_手機檔案")
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "crrank-auto-harvest.user.js"), "w", encoding="utf-8") as f:
            f.write(userscript())
        with open(os.path.join(out, "書籤碼.txt"), "w", encoding="utf-8") as f:
            f.write(bookmarklet())
        html = PHONE_HTML.replace("__BM__", bookmarklet().replace("&", "&amp;").replace("<", "&lt;")).replace("__TOKEN__", "")
        html = html.replace('href="/crrank.user.js"', 'href="crrank-auto-harvest.user.js"')
        with open(os.path.join(out, "手機使用說明.html"), "w", encoding="utf-8") as f:
            f.write(html)
        messagebox.showinfo(APP_NAME, f"已匯出到：\n{out}\n\n可把這個資料夾傳到手機使用（遙控功能需連到電腦程式）。")
        os.startfile(out)

    def start_server(self):
        port = int(self.s.get("port", 8765))
        for p in range(port, port + 20):
            try:
                self.server = ExclusiveHTTPServer(("0.0.0.0", p), make_handler(self))
                break
            except OSError:
                continue
        if not self.server:
            self.url = "（伺服器啟動失敗）"
        else:
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            self.url = f"http://{lan_ip()}:{self.server.server_address[1]}/?t={self.token}"
        self.url_lbl.insert(0, self.url)
        self.draw_qr(self.url)

    def refresh_btn(self):
        if self.clicker.running:
            self.btn.config(text="■  停止自動收成  (F9)")
            self.btn.set_colors(PAL["red"], PAL["red_h"])
        else:
            self.btn.config(text="▶  開始自動收成  (F9)")
            self.btn.set_colors(PAL["accent"], PAL["accent_h"])

    def poll(self):
        st = self.clicker.status()
        nxt = st["next_in"]
        nxt_s = f"{nxt // 60} 分 {nxt % 60:02d} 秒" if nxt >= 120 else f"{nxt} 秒"
        auto = " · 🤖 自動判斷" if (self.s.get("auto_rate") and self.smart_used) else ""
        note = self.note if st["running"] else ""
        self.status.config(text=(note or (f"執行中 · 下次 {nxt_s}{auto}" if st["running"] else f"🛑 {self.halted} 已緊急停止" if self.halted else "已停止"))
                           + f" · 已點 {st['count']} 次" + (f"\n{self.last_result}" if self.last_result else ""))
        pk = f"🛑  全部停止  ({self.s.get('panic_key', 'F7')})"
        if self.panic_btn._text != pk:
            self.panic_btn.config(text=pk)
        if self.single and self.single.called():  # 又開了一次程式 → 把這個視窗叫出來
            self.show()
        if self.tray and self.tray_on != (st["running"] or self.buyer.running):
            self.tray_on = not self.tray_on
            try:
                self.tray.icon = tray_image(self.tray_on)
                self.tray.update_menu()
            except Exception:
                pass
        if getattr(self, "log_day", "") != time.strftime("%Y%m%d%H"):  # 過了整點／半夜 → 圖表和「今天」重新算
            self.refresh_log()
        self.bstatus.config(text=self.buyer.status())
        if int(time.time()) != getattr(self, "acct_tick", 0):
            self.acct_tick = int(time.time())
            if self.acct_tick % 5 == 0 and (self.s.get("goal_target") and (self.cur_tab == 3 or self.acct_tick % 60 == 0)):
                self.show_goal()
            self.refresh_account()
        if hasattr(self, "remote"):
            watching = time.time() < self.remote.watch_until
            rt = ("● " + self.remote.state + ("　📺 手機正在看畫面" if watching else "")) if self.s.get("remote_on", True) else "已關閉"
            if self.remote_lbl.cget("text") != rt:
                self.remote_lbl.config(text=rt)
        for chip, name, on in ((self.chip_h, "收成", st["running"]), (self.chip_b, "購買", self.buyer.running)):
            chip.config(text=f"{name} ● {'執行中' if on else '停止'}", bg="#1F5134" if on else "#2D3346",
                        fg="#7CF0A6" if on else "#C9CEDC")
        self.bglbl.config(text=self.bg.state if self.bg.running() or self.bg.state != "啟動中…" else "未開啟")
        self.bgbtn.config(text="關閉專用背景視窗" if self.bg.running() else "開啟專用背景視窗（要另外登入）")
        on_buy_tab = self.cur_tab == 1
        for vk in (VK_F8, VK_F9, VK_F10):
            ks = user32.GetAsyncKeyState(vk)
            down = bool(ks & 0x8000)
            if (down or ks & 1) and not self._keys[vk]:  # &1＝上次看完之後按過：輕輕點一下也不會漏掉
                if vk == VK_F8:
                    x, y = get_cursor()
                    if on_buy_tab:
                        i = self.sel_index()
                        if i is not None:
                            self.set_step_pos(i, x, y)
                    else:
                        self.vx.set(x)
                        self.vy.set(y)
                        self.collect()
                elif vk == VK_F9:
                    self.toggle()
                else:
                    self.toggle_buy()
            self._keys[vk] = down
        self.root.after(100, self.poll)

    def quit(self, silent=False):
        self.panic_key.quit()
        if hasattr(self, "remote"):
            self.remote.stop()
        self.acct.stop()
        self.clicker.stop()
        self.buyer.stop()
        if not silent and self.bg.running() and messagebox.askyesno(APP_NAME, "要一起關掉背景遊戲視窗嗎？\n（選「否」視窗會留著，面板繼續跑，但重新整理後就不會自動放回面板）"):
            self.bg.stop()
        self.bg.stop_evt.set()
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if silent:
            save_settings(self.s)
        else:
            try:
                self.collect()
            except Exception:
                pass
        if self.server:
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    finish_update_if_requested()
    if len(sys.argv) >= 3 and sys.argv[1] == "--read-game":  # 自我檢查：把讀到的遊戲數字寫到檔案
        _st = read_game_state()
        with open(sys.argv[2], "w", encoding="utf-8") as _f:
            json.dump({"state": _st, "text": describe_state(_st), "wait": smart_wait_seconds(_st)}, _f, ensure_ascii=False)
        sys.exit(0)
    if len(sys.argv) >= 3 and sys.argv[1] == "--ocr-game":  # 自我檢查：畫面辨識讀「收成 +x/y」
        with open(sys.argv[2], "w", encoding="utf-8") as _f:
            json.dump({"pending": ocr_pending(), "toast": ocr_harvest_toast(), "find": locate_harvest(), "gold": ocr_gold()},
                      _f, ensure_ascii=False)
        sys.exit(0)
    _auto = "--autostart" in sys.argv
    _one = SingleInstance()
    if not _one.acquire(10 if _auto or "--cleanup" in sys.argv else 1):  # 已經開著 → 叫它出來就好
        if not _auto:
            _one.call_first()
        sys.exit(0)
    App(autostart=_auto, resume="--resume" in sys.argv, single=_one).run()
