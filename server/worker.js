// CR Rank 自動收成：帳號（Discord 登入）與同步。跑在 Cloudflare Workers + D1。
// 需要的設定：DB（D1）、DISCORD_CLIENT_ID、DISCORD_CLIENT_SECRET（secret）、KEY_SECRET（secret，隨機長字串）
const te = new TextEncoder();
const KINDS = ['pc', 'android', 'web'];
const LOGIN_SEC = 600, KEEP_DAYS = 185, MAX_BODY = 300000, MAX_DAYS = 40, MAX_DEVS = 20;
const now = () => Math.floor(Date.now() / 1000);

const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
const rnd = (n) => b64u(crypto.getRandomValues(new Uint8Array(n)));
const sha = async (s) => hex(await crypto.subtle.digest('SHA-256', te.encode(s)));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const hkey = (env, use) => crypto.subtle.importKey('raw', te.encode(env.KEY_SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, use);
const mac = async (env, s) => crypto.subtle.sign('HMAC', await hkey(env, ['sign']), te.encode(s));

/** 簽過名的小包資料（登入途中放在瀏覽器，不用寫資料庫） */
async function sign(env, label, obj) {
  const body = b64u(te.encode(JSON.stringify(obj)));
  return body + '.' + b64u(await mac(env, label + '|' + body));
}
async function unsign(env, label, s) {
  try {
    const [body, sig] = String(s || '').split('.');
    if (!await crypto.subtle.verify('HMAC', await hkey(env, ['verify']), unb64u(sig), te.encode(label + '|' + body))) return null;
    const o = JSON.parse(new TextDecoder().decode(unb64u(body)));
    return o.exp > now() ? o : null;
  } catch (e) {
    return null;
  }
}

class Err extends Error {
  constructor(status, msg) { super(msg); this.status = status; }
}

function page(title, inner, status = 200, headers = {}) {
  return new Response(`<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>${esc(title)}</title><style>
body{margin:0;background:#F4F1EA;color:#1E2230;font:16px/1.6 -apple-system,"PingFang TC","Microsoft JhengHei",system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}
main{background:#fff;border:1px solid #E4DFD3;border-radius:18px;padding:22px 24px;max-width:420px;margin:16px}h1{font-size:20px;margin:0 0 8px}
.code{font-size:32px;font-weight:800;letter-spacing:.12em;text-align:center;background:#F1EDE3;border-radius:12px;padding:8px;margin:12px 0}
button{font:inherit;font-weight:800;border:0;border-radius:14px;min-height:50px;width:100%;background:#FFC93C;cursor:pointer}.muted{color:#6B7080;font-size:14px}
</style><main><h1>${esc(title)}</h1>${inner}</main></html>`, {
    status,
    headers: {
      'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", ...headers,
    },
  });
}

const COOKIE = 'cr_login';
function cookie(req) {
  const m = new RegExp('(?:^|;\\s*)' + COOKIE + '=([\\w.-]+)').exec(req.headers.get('Cookie') || '');
  return m ? m[1] : '';
}
const setCookie = (url, v, age) => `${COOKIE}=${v}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${age}${url.protocol === 'https:' ? '; Secure' : ''}`;
const codeOf = (ch) => String(parseInt(ch.slice(0, 12), 16) % 1000000).padStart(6, '0');
const discord = (env) => env.DISCORD_BASE || 'https://discord.com';

// ---------- 登入：程式開瀏覽器 → Discord → 確認 → 程式拿到自己的通行碼 ----------
async function login(req, env, url) {
  const q = url.searchParams, ch = q.get('c') || '', dev = q.get('d') || '', kind = q.get('k') || '';
  const name = (q.get('n') || '').replace(/[\u0000-\u001f]/g, '').trim().slice(0, 40) || '裝置';
  if (!/^[0-9a-f]{64}$/.test(ch) || !/^[0-9a-f]{16}$/.test(dev) || !KINDS.includes(kind)) throw new Err(400, '連結不完整，請回到程式重新按「登入」。');
  const state = rnd(18);
  const u = new URL(discord(env) + '/oauth2/authorize');
  u.search = new URLSearchParams({ client_id: env.DISCORD_CLIENT_ID, response_type: 'code', scope: 'identify', state, redirect_uri: url.origin + '/callback' });
  const c = await sign(env, 'start', { ch, dev, kind, name, state, exp: now() + LOGIN_SEC });
  return new Response(null, { status: 302, headers: { Location: u.href, 'Set-Cookie': setCookie(url, c, LOGIN_SEC), 'Cache-Control': 'no-store' } });
}

async function callback(req, env, url) {
  const s = await unsign(env, 'start', cookie(req)), q = url.searchParams;
  if (!s || !q.get('state') || q.get('state') !== s.state) throw new Err(400, '登入逾時，或不是從這個瀏覽器開始的。請回到程式重新按「登入」。');
  if (!q.get('code')) return page('沒有登入', '<p>你取消了 Discord 授權。要登入的話，回到程式再按一次。</p>');
  const auth = 'Basic ' + btoa(env.DISCORD_CLIENT_ID + ':' + env.DISCORD_CLIENT_SECRET), ua = 'DiscordBot (https://github.com/cxu4425-beep/crrank-autoclicker, 1.0)';
  const form = (path, body) => fetch(discord(env) + '/api/v10' + path, {
    method: 'POST', body: new URLSearchParams(body), headers: { Authorization: auth, 'Content-Type': 'application/x-www-form-urlencoded', 'User-Agent': ua },
  });
  const r = await form('/oauth2/token', { grant_type: 'authorization_code', code: q.get('code'), redirect_uri: url.origin + '/callback' });
  if (!r.ok) {
    const why = (await r.json().catch(() => ({}))).error; // invalid_client＝伺服器的密鑰不對；invalid_grant＝這次的登入碼過期
    console.error('discord token', r.status, why);
    throw new Err(502, why === 'invalid_client' ? '伺服器的 Discord 設定不對，請通知作者。' : 'Discord 沒有接受這次登入，請再試一次。');
  }
  const tok = (await r.json()).access_token;
  const me = await fetch(discord(env) + '/api/v10/users/@me', { headers: { Authorization: 'Bearer ' + tok, 'User-Agent': ua } });
  if (!me.ok) throw new Err(502, '讀不到你的 Discord 名稱，請再試一次。');
  const u = await me.json();
  await form('/oauth2/token/revoke', { token: tok, token_type_hint: 'access_token' }).catch(() => {}); // 只用來確認身分，用完就作廢
  if (!/^\d{5,25}$/.test(u.id || '')) throw new Err(502, 'Discord 回傳的資料不完整。');
  const uname = String(u.global_name || u.username || 'Discord').slice(0, 40);
  const t = await sign(env, 'ok', { ch: s.ch, dev: s.dev, kind: s.kind, name: s.name, state: s.state, user: u.id, uname, exp: now() + LOGIN_SEC });
  return page('要讓這台裝置登入嗎？', `<p>Discord：<b>${esc(uname)}</b><br>裝置：<b>${esc(s.name)}</b></p><p>確認代碼要和程式上顯示的一樣：</p>
<div class="code">${codeOf(s.ch)}</div><form method="post" action="/approve"><input type="hidden" name="t" value="${t}"><button>一樣，讓它登入</button></form>
<p class="muted">如果不是你自己剛剛在程式按「登入」，或代碼不一樣，請直接關掉這一頁。</p>`);
}

async function approve(req, env, url) {
  const t = await unsign(env, 'ok', (await req.formData()).get('t')), s = await unsign(env, 'start', cookie(req));
  if (!t || !s || s.state !== t.state) throw new Err(400, '登入逾時，請回到程式重新按「登入」。');
  await env.DB.batch([
    env.DB.prepare('DELETE FROM logins WHERE created < ?').bind(now() - LOGIN_SEC),
    env.DB.prepare('INSERT OR REPLACE INTO logins (ch, user, uname, dev, name, kind, created) VALUES (?,?,?,?,?,?,?)').bind(t.ch, t.user, t.uname, t.dev, t.name, t.kind, now()),
  ]);
  return page('登入完成 ✅', '<p>可以關掉這一頁，回到程式了。</p>', 200, { 'Set-Cookie': setCookie(url, 'x', 0) });
}

async function poll(b, env) {
  if (!/^[A-Za-z0-9_-]{43}$/.test(b.v || '')) throw new Err(400, 'bad');
  const l = await env.DB.prepare('DELETE FROM logins WHERE ch = ? AND created >= ? RETURNING *').bind(await sha(b.v), now() - LOGIN_SEC).first();
  if (!l) return { pending: true };
  const token = rnd(32), t = now();
  await env.DB.batch([
    env.DB.prepare('INSERT INTO users (id, name, created) VALUES (?,?,?) ON CONFLICT (id) DO UPDATE SET name = excluded.name').bind(l.user, l.uname, t),
    env.DB.prepare('INSERT OR REPLACE INTO devs (user, id, name, kind, token, seen) VALUES (?,?,?,?,?,?)').bind(l.user, l.dev, l.name, l.kind, await sha(token), t),
    env.DB.prepare('DELETE FROM devs WHERE user = ? AND id NOT IN (SELECT id FROM devs WHERE user = ? ORDER BY seen DESC, id = ? DESC LIMIT ?)').bind(l.user, l.user, l.dev, MAX_DEVS),
  ]);
  return { token, name: l.uname };
}

// ---------- 同步 ----------
async function auth(req, env) {
  const m = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(req.headers.get('Authorization') || '');
  const d = m && await env.DB.prepare('SELECT d.id AS dev, d.seen, u.* FROM devs d JOIN users u ON u.id = d.user WHERE d.token = ?').bind(await sha(m[1])).first();
  if (!d) throw new Err(401, '已登出');
  return d;
}

/** 即時狀態用的頻道和金鑰：由 KEY_SECRET 算出來，不存在資料庫 */
async function channel(env, u) {
  return { topic: hex(await mac(env, `topic|${u.id}|${u.epoch}`)).slice(0, 32), key: b64u(await mac(env, `key|${u.id}|${u.epoch}`)) };
}

function cleanSettings(v) {
  const out = {}, t = Date.now();
  if (v && typeof v === 'object') for (const [k, x] of Object.entries(v).slice(0, 60)) {
    if (!/^[a-z_]{1,24}$/.test(k) || !Array.isArray(x) || !Number.isFinite(x[1])) continue;
    const a = x[0];
    if (typeof a === 'boolean' || (typeof a === 'number' && Number.isFinite(a)) || (typeof a === 'string' && a.length <= 40)) out[k] = [a, Math.min(t, Math.max(1, Math.floor(x[1])))];
  }
  return out;
}

function cleanDays(v, cleared) {
  const out = [], today = Math.floor(now() / 86400);
  if (Array.isArray(v)) for (const x of v.slice(0, MAX_DAYS)) {
    const [day, rows] = Array.isArray(x) ? x : [];
    if (!Number.isInteger(day) || day < today - KEEP_DAYS || day > today + 1 || !Array.isArray(rows) || rows.length > 3000) throw new Err(400, 'days');
    const ok = rows.filter((r) => Array.isArray(r) && r.length === 3 && r.every((n) => Number.isInteger(n) && n >= 0 && n <= 1e10) && Math.floor(r[0] / 86400) === day && r[0] > cleared);
    out.push([day, JSON.stringify(ok)]);
  }
  return out;
}

async function sync(d, b, env) {
  const db = env.DB, mine = cleanSettings(b.settings), days = cleanDays(b.days, d.cleared);
  let u = d;
  for (let i = 0; Object.keys(mine).length; i++) { // 每一項設定各自比時間，新的贏
    const cur = JSON.parse(u.settings);
    let ch = false;
    for (const [k, x] of Object.entries(mine)) if (!cur[k] || x[1] > cur[k][1]) { cur[k] = x; ch = true; }
    if (!ch) break;
    const r = await db.prepare('UPDATE users SET settings = ?, rev = rev + 1 WHERE id = ? AND rev = ?').bind(JSON.stringify(cur), u.id, u.rev).run();
    if (r.meta.changes) break;
    if (i >= 4) throw new Err(409, 'busy');
    u = await db.prepare('SELECT * FROM users WHERE id = ?').bind(d.id).first(); // 另一台剛好也在改 → 重讀再合併
    if (!u) throw new Err(401, '已登出');
  }
  const q = [];
  if (days.length) {
    q.push(db.prepare('UPDATE users SET rev = rev + 1 WHERE id = ?').bind(d.id));
    q.push(db.prepare(`INSERT INTO days (user, dev, day, data, rev) SELECT ?1, ?2, json_extract(value, '$[0]'), json_extract(value, '$[1]'), (SELECT rev FROM users WHERE id = ?1)
      FROM json_each(?3) WHERE true ON CONFLICT (user, dev, day) DO UPDATE SET data = excluded.data, rev = excluded.rev`).bind(d.id, d.dev, JSON.stringify(days)));
    if (Math.random() < 0.05) q.push(db.prepare('DELETE FROM days WHERE user = ? AND day < ?').bind(d.id, Math.floor(now() / 86400) - KEEP_DAYS));
  }
  if (now() - d.seen > 1800) q.push(db.prepare('UPDATE devs SET seen = ? WHERE user = ? AND id = ?').bind(now(), d.id, d.dev));
  if (q.length) await db.batch(q);
  u = await db.prepare('SELECT * FROM users WHERE id = ?').bind(d.id).first();
  if (!u) throw new Err(401, '已登出');
  let since = Number.isInteger(b.since) ? b.since : 0;
  if (since > u.rev || since < 0) since = 0;
  const [dv, dy] = await db.batch([
    db.prepare('SELECT id, name, kind, seen FROM devs WHERE user = ? ORDER BY seen DESC').bind(d.id),
    since < u.rev ? db.prepare('SELECT dev, day, data FROM days WHERE user = ? AND rev > ? AND rev <= ? AND dev <> ?').bind(d.id, since, u.rev, d.dev) : db.prepare('SELECT 1 WHERE 0'),
  ]);
  return {
    rev: u.rev, full: since === 0, cleared: u.cleared, name: u.name, ...await channel(env, u), devices: dv.results,
    settings: since < u.rev ? JSON.parse(u.settings) : {}, days: dy.results.map((r) => [r.dev, r.day, JSON.parse(r.data)]),
  };
}

const API = {
  '/api/sync': sync,
  '/api/logout': async (d, b, env) => { await env.DB.prepare('DELETE FROM devs WHERE user = ? AND id = ?').bind(d.id, d.dev).run(); return { ok: true }; },
  // 移除別台裝置：順便換掉即時狀態的金鑰，被移除的那台就看不到、也不能控制
  '/api/remove': async (d, b, env) => {
    if (!/^[0-9a-f]{16}$/.test(b.dev || '')) throw new Err(400, 'dev');
    await env.DB.batch([env.DB.prepare('DELETE FROM devs WHERE user = ? AND id = ?').bind(d.id, b.dev),
      env.DB.prepare('UPDATE users SET epoch = epoch + 1, rev = rev + 1 WHERE id = ?').bind(d.id)]);
    return { ok: true };
  },
  '/api/clear': async (d, b, env) => {
    await env.DB.batch([env.DB.prepare('UPDATE users SET cleared = ?, rev = rev + 1 WHERE id = ?').bind(now(), d.id), env.DB.prepare('DELETE FROM days WHERE user = ?').bind(d.id)]);
    return { ok: true };
  },
  '/api/delete': async (d, b, env) => {
    await env.DB.batch(['DELETE FROM days WHERE user = ?', 'DELETE FROM devs WHERE user = ?', 'DELETE FROM logins WHERE user = ?', 'DELETE FROM users WHERE id = ?'].map((s) => env.DB.prepare(s).bind(d.id)));
    return { ok: true };
  },
};

async function body(req) {
  const t = await req.text();
  if (t.length > MAX_BODY) throw new Err(413, '資料太大');
  try {
    const o = JSON.parse(t || '{}');
    if (o && typeof o === 'object' && !Array.isArray(o)) return o;
  } catch (e) { /* 下面一起處理 */ }
  throw new Err(400, 'json');
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url), p = url.pathname, api = p.startsWith('/api/');
    const origin = req.headers.get('Origin') || '', cors = { Vary: 'Origin' };
    if ((env.SITE_ORIGIN || 'https://cxu4425-beep.github.io').split(',').includes(origin)) {
      Object.assign(cors, { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'POST', 'Access-Control-Max-Age': '86400' });
    }
    const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...cors } });
    try {
      if (api) {
        if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
        if (req.method !== 'POST') throw new Err(405, 'POST');
        if (p === '/api/poll') return json(await poll(await body(req), env));
        if (!Object.hasOwn(API, p)) throw new Err(404, 'not found');
        const d = await auth(req, env);
        return json(await API[p](d, await body(req), env));
      }
      if (p === '/login' && req.method === 'GET') return await login(req, env, url);
      if (p === '/callback' && req.method === 'GET') return await callback(req, env, url);
      if (p === '/approve' && req.method === 'POST') return await approve(req, env, url);
      if (p === '/') return page('CR Rank 自動收成 · 帳號同步', '<p class="muted">這是玩家自製的非官方工具。請從程式裡按「用 Discord 登入」。</p>');
      throw new Err(404, '找不到這一頁。');
    } catch (e) {
      const status = e instanceof Err ? e.status : 500, msg = e instanceof Err ? e.message : '伺服器出了點問題，請稍後再試。';
      if (status === 500) console.error(e);
      return api ? json({ error: msg }, status) : page('沒辦法登入', `<p>${esc(msg)}</p>`, status);
    }
  },
};
