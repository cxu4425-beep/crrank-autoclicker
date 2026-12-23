package com.crrank.autoharvest;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.EOFException;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/**
 * ☁ 帳號同步，和電腦版 Account 同一套：設定和收成紀錄經帳號伺服器；
 * 「誰在收、開始／停止」經加密的 MQTT。這個檔案不碰 Android，方便在電腦上測試。
 */
public final class Cloud {
    /** 帳號伺服器網址（server/worker.js 部署後填上）；空的就不顯示登入 */
    public static String API = "https://crrank-account.cxu4425.workers.dev";
    static final String HOST = "broker.emqx.io";
    static final int PORT = 8883;
    static final long PEER_MS = 75000, PULL_MS = 600000;
    private static final byte[] AAD = "crrank-a1".getBytes(StandardCharsets.UTF_8);

    /** App 這邊要提供的東西 */
    public interface Host {
        String get(String key);

        void put(String key, String val);

        /** 要同步的設定（電腦版的名稱和格式） */
        Map<String, Object> settings();

        /** 把別台改的設定放進來；格式不對的不要收，回傳真的收下的名稱。只會在主執行緒呼叫。 */
        Set<String> apply(Map<String, Object> m);

        Rules.Log log();

        File cache();

        String name();

        String ver();

        boolean running();

        long nextAt();

        int count();

        String note();

        String alert();

        void start();

        void stop();

        void ui(Runnable r);

        void changed();
    }

    public static final class Dev {
        public String id, name, text;
        public boolean running, ctl;
    }

    private static final class Known {
        Object v;
        long ts;

        Known(Object v, long ts) {
            this.v = v;
            this.ts = ts;
        }
    }

    private final Host a;
    public final String dev;
    private final SecureRandom rnd = new SecureRandom();
    private final Object kick = new Object(), mkick = new Object();
    private boolean kicked, mkicked;
    private volatile boolean quit, ask;
    public volatile String msg = "", code = "", handed = "";
    public volatile boolean online;
    private volatile Object loginId;
    private boolean started;
    private volatile String[] chan;   // {頻道, 金鑰}
    private volatile Mq mq;
    private final Map<String, JSONObject> peers = new HashMap<>();
    private final Map<String, Long> seen = new HashMap<>();
    private List<String[]> devices = new ArrayList<>();   // {編號, 名稱, 種類}
    // 下面這些用 this 鎖住
    private long since, cleared;      // cleared < 0 = 還沒同步過
    private Map<Long, Integer> up = new HashMap<>();
    private Map<String, Known> known = new HashMap<>();
    private final Set<String> pending = new HashSet<>();

    public Cloud(Host h) {
        a = h;
        String d = h.get("acct_dev");
        if (!d.matches("[0-9a-f]{16}")) {
            d = hex(rand(8));
            h.put("acct_dev", d);
        }
        dev = d;
        reset();
        if (loggedIn()) loadCache();
    }

    public boolean available() {
        return !API.isEmpty();
    }

    public boolean loggedIn() {
        return available() && !a.get("acct_token").isEmpty();
    }

    // ---------- 小工具 ----------
    private byte[] rand(int n) {
        byte[] b = new byte[n];
        rnd.nextBytes(b);
        return b;
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format(Locale.US, "%02x", x & 255));
        return s.toString();
    }

    private static final String B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";

    static String b64(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (int i = 0; i < b.length; i += 3) {
            int n = Math.min(3, b.length - i), v = 0;
            for (int k = 0; k < 3; k++) v = v << 8 | (k < n ? b[i + k] & 255 : 0);
            for (int k = 0; k <= n; k++) s.append(B64.charAt(v >> (18 - 6 * k) & 63));
        }
        return s.toString();
    }

    static byte[] unb64(String s) {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        int v = 0, bits = 0;
        for (int i = 0; i < s.length(); i++) {
            v = v << 6 | B64.indexOf(s.charAt(i));
            bits += 6;
            if (bits >= 8) {
                bits -= 8;
                o.write(v >> bits & 255);
            }
        }
        return o.toByteArray();
    }

    /** 比較用：60 和 60.0 算一樣 */
    static boolean same(Object x, Object y) {
        if (x instanceof Number && y instanceof Number) return ((Number) x).doubleValue() == ((Number) y).doubleValue();
        return x != null && x.equals(y);
    }

    public void kick() {
        synchronized (kick) {
            kicked = true;
            kick.notifyAll();
        }
    }

    private void mkick() {
        synchronized (mkick) {
            mkicked = true;
            mkick.notifyAll();
        }
    }

    private boolean waitKick(boolean live, long ms) {
        Object o = live ? mkick : kick;
        synchronized (o) {
            try {
                if (!(live ? mkicked : kicked)) o.wait(ms);
            } catch (InterruptedException ignored) {
            }
            boolean r = live ? mkicked : kicked;
            if (live) mkicked = false;
            else kicked = false;
            return r;
        }
    }

    // ---------- 存檔 ----------
    private void reset() {
        since = 0;
        cleared = -1;
        up = new HashMap<>();
        known = new HashMap<>();
        pending.clear();
    }

    private static List<long[]> rows(JSONArray r) throws org.json.JSONException {
        List<long[]> out = new ArrayList<>();
        for (int i = 0; i < r.length(); i++) {
            JSONArray x = r.getJSONArray(i);
            out.add(new long[]{(long) x.getDouble(0), Math.round(x.getDouble(1)), Math.round(x.getDouble(2))});
        }
        return out;
    }

    private static JSONArray json(List<long[]> rows) {
        JSONArray r = new JSONArray();
        for (long[] v : rows) r.put(new JSONArray().put(v[0]).put(v[1]).put(v[2]));
        return r;
    }

    private void readDevices(JSONArray d) throws org.json.JSONException {
        List<String[]> l = new ArrayList<>();
        for (int i = 0; i < d.length(); i++) {
            JSONObject o = d.getJSONObject(i);
            l.add(new String[]{o.getString("id"), o.optString("name", "裝置"), o.optString("kind")});
        }
        devices = l;
    }

    private static JSONObject parse(InputStream in) throws Exception {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[16384];
        int n;
        while ((n = in.read(b)) > 0) o.write(b, 0, n);
        return new JSONObject(new String(o.toByteArray(), StandardCharsets.UTF_8));
    }

    private synchronized void loadCache() {
        try (InputStream in = new FileInputStream(a.cache())) {
            JSONObject d = parse(in);
            Map<String, Map<Long, List<long[]>>> cloud = new HashMap<>();
            JSONObject c = d.getJSONObject("cloud"), u = d.getJSONObject("up"), k = d.getJSONObject("known");
            for (Iterator<String> i = c.keys(); i.hasNext(); ) {
                String id = i.next();
                Map<Long, List<long[]>> days = new HashMap<>();
                for (Iterator<String> j = c.getJSONObject(id).keys(); j.hasNext(); ) {
                    String day = j.next();
                    days.put(Long.parseLong(day), rows(c.getJSONObject(id).getJSONArray(day)));
                }
                cloud.put(id, days);
            }
            for (Iterator<String> i = u.keys(); i.hasNext(); ) {
                String day = i.next();
                up.put(Long.parseLong(day), u.getInt(day));
            }
            for (Iterator<String> i = k.keys(); i.hasNext(); ) {
                String n = i.next();
                known.put(n, new Known(k.getJSONArray(n).get(0), k.getJSONArray(n).getLong(1)));
            }
            readDevices(d.getJSONArray("devices"));
            since = d.getLong("since");
            cleared = d.getLong("cleared");
            a.log().setCloud(cloud);
        } catch (Exception ex) {
            reset();   // 壞掉或沒有 → 全部重新下載
        }
    }

    private synchronized void saveCache() {
        try {
            JSONObject c = new JSONObject(), u = new JSONObject(), k = new JSONObject();
            for (Map.Entry<String, Map<Long, List<long[]>>> x : a.log().cloud().entrySet()) {
                JSONObject days = new JSONObject();
                for (Map.Entry<Long, List<long[]>> y : x.getValue().entrySet()) days.put(String.valueOf(y.getKey()), json(y.getValue()));
                c.put(x.getKey(), days);
            }
            for (Map.Entry<Long, Integer> x : up.entrySet()) u.put(String.valueOf(x.getKey()), x.getValue());
            for (Map.Entry<String, Known> x : known.entrySet())
                if (!pending.contains(x.getKey())) k.put(x.getKey(), new JSONArray().put(x.getValue().v).put(x.getValue().ts));
            JSONArray ds = new JSONArray();
            for (String[] d : devices) ds.put(new JSONObject().put("id", d[0]).put("name", d[1]).put("kind", d[2]));
            byte[] b = new JSONObject().put("cloud", c).put("up", u).put("known", k).put("devices", ds).put("since", since)
                    .put("cleared", Math.max(0, cleared)).toString().getBytes(StandardCharsets.UTF_8);
            File f = a.cache(), t = new File(f.getPath() + ".tmp");
            try (OutputStream o = new FileOutputStream(t)) {
                o.write(b);
            }
            if (!t.renameTo(f)) {
                f.delete();
                t.renameTo(f);
            }
        } catch (Exception ignored) {
        }
    }

    // ---------- 連線 ----------
    static final class ApiError extends Exception {
        final int status;

        ApiError(int s, String m) {
            super(m);
            status = s;
        }
    }

    private JSONObject call(String path, JSONObject body, String token) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(API + "/api/" + path).openConnection();
        try {
            c.setConnectTimeout(15000);
            c.setReadTimeout(20000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("User-Agent", "CRRank-AutoHarvest");
            if (token != null) c.setRequestProperty("Authorization", "Bearer " + token);
            try (OutputStream o = c.getOutputStream()) {
                o.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int s = c.getResponseCode();
            if (s >= 200 && s < 300) return parse(c.getInputStream());
            String m = "伺服器回應 " + s;
            try {
                m = parse(c.getErrorStream()).getString("error");
            } catch (Exception ignored) {
            }
            throw new ApiError(s, m);
        } finally {
            c.disconnect();
        }
    }

    // ---------- 登入、登出 ----------
    /** 開始登入；回傳要用瀏覽器打開的網址 */
    public String login() throws Exception {
        cancelLogin();
        final String v = b64(rand(32));
        String ch = hex(MessageDigest.getInstance("SHA-256").digest(v.getBytes(StandardCharsets.UTF_8)));
        code = String.format(Locale.US, "%06d", Long.parseLong(ch.substring(0, 12), 16) % 1000000);
        msg = "在瀏覽器登入 Discord，代碼一樣就按確認";
        final Object id = loginId = new Object();
        Thread t = new Thread(() -> waitLogin(v, id), "crrank-login");
        t.setDaemon(true);
        t.start();
        return API + "/login?c=" + ch + "&d=" + dev + "&k=android&n=" + URLEncoder.encode(a.name(), "UTF-8");
    }

    public void cancelLogin() {
        loginId = null;
        code = msg = "";
    }

    private void waitLogin(String v, Object id) {
        long end = System.currentTimeMillis() + 600000;
        while (System.currentTimeMillis() < end && loginId == id && !quit) {
            try {
                Thread.sleep(2500);
                if (loginId != id) return;
                JSONObject r = call("poll", new JSONObject().put("v", v), null);
                String tok = r.optString("token", "");
                if (tok.isEmpty() || loginId != id) continue;
                synchronized (this) {
                    reset();
                    a.log().setCloud(new HashMap<>());
                    a.put("acct_name", r.optString("name", ""));
                    a.put("acct_token", tok);
                }
                cancelLogin();
                start();
                kick();
                a.changed();
                return;
            } catch (Exception ignored) {   // 網路斷一下 → 再問
            }
        }
        if (loginId == id) {
            cancelLogin();
            msg = "登入逾時，請再按一次";
            a.changed();
        }
    }

    /** 這台登出：雲端的紀錄從畫面上拿掉，這台自己的紀錄留著 */
    public void forget(String why) {
        synchronized (this) {
            a.put("acct_token", "");
            reset();
            devices = new ArrayList<>();
            a.log().setCloud(new HashMap<>());
            a.cache().delete();
        }
        synchronized (peers) {
            peers.clear();
        }
        chan = null;
        msg = why;
        mkick();
        a.changed();
    }

    public interface Done {
        void done(String err);
    }

    /** 在背景呼叫一個 API；done 在主執行緒收到錯誤文字（成功是空字串） */
    public void act(String path, JSONObject body, Done done) {
        final String tok = a.get("acct_token");
        new Thread(() -> {
            String err = "";
            try {
                call(path, body == null ? new JSONObject() : body, tok);
                send(msg("N"));
            } catch (ApiError ex) {
                err = ex.status == 401 && "logout".equals(path) ? "" : ex.getMessage();
            } catch (Exception ex) {
                err = "連不上帳號伺服器，請檢查網路。";
            }
            final String r = err;
            a.ui(() -> done.done(r));
        }).start();
    }

    // ---------- 設定和紀錄 ----------
    public synchronized void start() {
        if (started || !loggedIn()) return;
        started = true;
        for (Runnable r : new Runnable[]{this::run, this::runLive}) {
            Thread t = new Thread(r, "crrank-cloud");
            t.setDaemon(true);
            t.start();
        }
    }

    public void shutdown() {
        quit = true;
        kick();
        mkick();
        if (mq != null) mq.close();
    }

    /** 這台有沒有還沒上傳的改變 */
    private synchronized TreeMap<Long, List<long[]>> diff() {
        for (Map.Entry<String, Object> x : a.settings().entrySet()) {
            Known k = known.get(x.getKey());
            if (k != null && same(k.v, x.getValue())) continue;
            // 第一次登入：帳號裡已經有的設定優先，沒有的才用這台的
            long ts = cleared < 0 ? 1 : Math.max(System.currentTimeMillis(), k == null ? 0 : k.ts + 1);
            known.put(x.getKey(), new Known(x.getValue(), ts));
            pending.add(x.getKey());
        }
        TreeMap<Long, List<long[]>> days = new TreeMap<>(java.util.Collections.reverseOrder());
        for (long[] v : a.log().own()) {
            List<long[]> l = days.get(v[0] / 86400);
            if (l == null) days.put(v[0] / 86400, l = new ArrayList<>());
            l.add(v);
        }
        long oldest = System.currentTimeMillis() / 86400000 - 180;
        for (Iterator<Map.Entry<Long, List<long[]>>> i = days.entrySet().iterator(); i.hasNext(); ) {
            Map.Entry<Long, List<long[]>> x = i.next();
            Integer n = up.get(x.getKey());
            if (x.getKey() < oldest || n != null && n == x.getValue().size()) i.remove();
        }
        return days;
    }

    private void run() {
        long last = 0;
        int fail = 0;
        while (!quit) {
            boolean k = waitKick(false, 3000);
            if (!loggedIn()) {
                last = 0;
                continue;
            }
            try {
                TreeMap<Long, List<long[]>> days = diff();
                boolean dirty;
                synchronized (this) {
                    dirty = !days.isEmpty() || !pending.isEmpty();
                }
                long wait = fail > 0 ? Math.min(600000, 15000L << fail) : dirty ? 5000 : PULL_MS;
                if (System.currentTimeMillis() - last < wait && !(k && fail == 0)) continue;
                last = System.currentTimeMillis();
                boolean more = days.size() > 40;
                while (days.size() > 40) days.remove(days.lastKey());
                sync(days);
                fail = 0;
                msg = "";
                if (more) kick();
            } catch (ApiError ex) {
                fail = Math.min(fail + 1, 6);
                if (ex.status == 401) forget("這台已經登出了，要同步請再登入一次");
                else msg = "同步失敗：" + ex.getMessage();
            } catch (Exception ex) {
                fail = Math.min(fail + 1, 6);
                msg = "連不上帳號伺服器，等一下會自己再試";
            }
        }
    }

    private void sync(Map<Long, List<long[]>> days) throws Exception {
        String tok = a.get("acct_token");
        Map<String, Known> sent = new HashMap<>();
        JSONObject set = new JSONObject(), body = new JSONObject();
        JSONArray ds = new JSONArray();
        for (Map.Entry<Long, List<long[]>> x : days.entrySet()) ds.put(new JSONArray().put(x.getKey()).put(json(x.getValue())));
        synchronized (this) {
            for (String k : pending) sent.put(k, known.get(k));
            body.put("since", since);
        }
        for (Map.Entry<String, Known> x : sent.entrySet()) set.put(x.getKey(), new JSONArray().put(x.getValue().v).put(x.getValue().ts));
        final JSONObject r = call("sync", body.put("settings", set).put("days", ds), tok);
        boolean changed;
        synchronized (this) {
            if (!tok.equals(a.get("acct_token"))) return;   // 同步到一半登出了
            boolean first = cleared < 0, full = r.getBoolean("full");
            long clr = r.getLong("cleared");
            JSONArray rd = r.getJSONArray("days");
            Map<String, Map<Long, List<long[]>>> cloud = new HashMap<>();
            if (!full) for (Map.Entry<String, Map<Long, List<long[]>>> x : a.log().cloud().entrySet()) cloud.put(x.getKey(), new HashMap<>(x.getValue()));
            changed = full || rd.length() > 0;
            for (int i = 0; i < rd.length(); i++) {
                JSONArray x = rd.getJSONArray(i);
                Map<Long, List<long[]>> m = cloud.get(x.getString(0));
                if (m == null) cloud.put(x.getString(0), m = new HashMap<>());
                m.put(x.getLong(1), rows(x.getJSONArray(2)));
            }
            if (!first && clr > cleared) {   // 別台按了清除紀錄
                a.log().dropUntil(clr);
                for (Map<Long, List<long[]>> m : cloud.values())
                    for (Map.Entry<Long, List<long[]>> x : m.entrySet()) {
                        List<long[]> keep = new ArrayList<>();
                        for (long[] v : x.getValue()) if (v[0] > clr) keep.add(v);
                        x.setValue(keep);
                    }
                up.clear();
                changed = true;
            } else for (Map.Entry<Long, List<long[]>> x : days.entrySet()) up.put(x.getKey(), x.getValue().size());
            for (Map.Entry<String, Known> x : sent.entrySet()) if (known.get(x.getKey()) == x.getValue()) pending.remove(x.getKey());
            since = r.getLong("rev");
            cleared = clr;
            readDevices(r.getJSONArray("devices"));
            a.put("acct_name", r.optString("name", ""));
            if (changed) a.log().setCloud(cloud);
            String[] c = {r.getString("topic"), r.getString("key")}, old = chan;
            if (old == null || !old[0].equals(c[0]) || !old[1].equals(c[1])) {
                synchronized (peers) {
                    peers.clear();
                }
                chan = c;
                mkick();
            }
        }
        if (!sent.isEmpty() || !days.isEmpty()) send(msg("N"));   // 叫其他裝置來拿
        final boolean ch = changed;
        a.ui(() -> applyRemote(r.optJSONObject("settings"), ch));
    }

    /** （主執行緒）把別台改的設定放進來；這台剛改、還沒上傳的不動 */
    private void applyRemote(JSONObject remote, boolean logChanged) {
        synchronized (this) {
            Map<String, Object> mine = a.settings(), in = new HashMap<>();
            if (remote != null) for (Iterator<String> i = remote.keys(); i.hasNext(); ) {
                String k = i.next();
                Known kn = known.get(k);
                if (!mine.containsKey(k) || pending.contains(k) || kn != null && !same(kn.v, mine.get(k))) continue;
                Object v = remote.optJSONArray(k) == null ? null : remote.optJSONArray(k).opt(0);
                if (v != null) in.put(k, v);
            }
            for (String k : a.apply(in)) known.put(k, new Known(in.get(k), remote.optJSONArray(k).optLong(1)));
            if (remote != null && remote.length() > 0 || logChanged) saveCache();
        }
        a.changed();
    }

    // ---------- 即時狀態、開始／停止 ----------
    private static JSONObject msg(String t) {
        try {
            return new JSONObject().put("t", t);
        } catch (org.json.JSONException ex) {
            return new JSONObject();
        }
    }

    private static byte[] crypt(int mode, String key, byte[] iv, byte[] data, int off, int len) throws Exception {
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(mode, new SecretKeySpec(unb64(key), "AES"), new GCMParameterSpec(128, iv));
        c.updateAAD(AAD);
        return c.doFinal(data, off, len);
    }

    private boolean send(JSONObject o) {
        Mq m = mq;
        String[] c = chan;
        if (m == null || c == null || !m.alive()) return false;
        try {
            o.put("ts", System.currentTimeMillis()).put("n", hex(rand(8))).put("from", dev);
            byte[] iv = rand(12), d = o.toString().getBytes(StandardCharsets.UTF_8);
            byte[] ct = crypt(Cipher.ENCRYPT_MODE, c[1], iv, d, 0, d.length), p = new byte[12 + ct.length];
            System.arraycopy(iv, 0, p, 0, 12);
            System.arraycopy(ct, 0, p, 12, ct.length);
            m.publish("crrank/a1/" + c[0], p);
            return true;
        } catch (Exception ex) {
            m.close();
            return false;
        }
    }

    /** 叫別台開始／停止（在背景送出） */
    public void command(String to, String cmd, Done done) {
        new Thread(() -> {
            boolean ok = false;
            try {
                ok = send(msg("C").put("to", to).put("cmd", cmd));
            } catch (org.json.JSONException ignored) {
            }
            final String r = ok ? "" : "還沒連上，等一下再試。";
            a.ui(() -> done.done(r));
        }).start();
    }

    private boolean on(String key) {
        return !"0".equals(a.get(key));
    }

    private long startedAt() {
        try {
            return Long.parseLong(a.get("acct_started"));
        } catch (NumberFormatException ex) {
            return 0;
        }
    }

    /** App 按下開始時呼叫；重新開機後接著做不算重新開始 */
    public void markStart(boolean resume) {
        handed = "";
        if (!resume || startedAt() == 0) a.put("acct_started", String.valueOf(System.currentTimeMillis()));
    }

    private JSONObject status() throws org.json.JSONException {
        boolean run = a.running();
        return msg("S").put("name", a.name()).put("kind", "android").put("ver", a.ver()).put("running", run).put("next", run ? a.nextAt() : 0)
                .put("count", a.count()).put("note", run ? a.note() : "").put("alert", run ? a.alert() : "")
                .put("started", run ? startedAt() : 0).put("ctl", on("acct_ctl"));
    }

    private void runLive() {
        long wait = 3000;
        while (!quit) {
            String[] c = chan;
            if (!loggedIn() || c == null) {
                waitKick(true, 5000);
                continue;
            }
            Mq m = null;
            try {
                m = new Mq(this::onMsg);
                m.connect("crrank/a1/" + c[0], "crrank-acc-" + b64(rand(6)));
                mq = m;
                online = true;
                wait = 3000;
                send(msg("Q"));   // 問大家現在的狀態
                kick();           // 斷線時可能漏了改變
                long last = 0;
                String sig = "";
                while (m.alive() && chan == c && !quit) {
                    JSONObject st = status();
                    String cur = st.toString();
                    long now = System.currentTimeMillis();
                    if (!cur.equals(sig) && now - last > 1000 || now - last > 30000 || ask) {
                        ask = false;
                        last = now;
                        sig = cur;
                        send(st);
                    }
                    m.ping();
                    waitKick(true, 500);
                }
            } catch (Exception ignored) {
            }
            online = false;
            if (m != null) m.close();
            if (chan == c && !quit) {
                try {
                    Thread.sleep(wait);
                } catch (InterruptedException ignored) {
                }
                wait = Math.min(60000, wait * 2);
            }
        }
    }

    private void onMsg(byte[] p) {
        String[] c = chan;
        if (c == null || p.length < 29) return;
        final JSONObject o;
        final String src, t;
        long now = System.currentTimeMillis();
        try {
            byte[] iv = new byte[12];
            System.arraycopy(p, 0, iv, 0, 12);
            o = new JSONObject(new String(crypt(Cipher.DECRYPT_MODE, c[1], iv, p, 12, p.length - 12), StandardCharsets.UTF_8));
            src = o.getString("from");
            t = o.optString("t");
            String n = o.getString("n");
            if (src.equals(dev) || Math.abs(now - o.getLong("ts")) > 300000 || seen.containsKey(n)) return;
            for (Iterator<Long> i = seen.values().iterator(); i.hasNext(); ) if (now - i.next() > 600000) i.remove();
            seen.put(n, now);
            o.put("rx", now);
        } catch (Exception ex) {
            return;   // 不是這個帳號的金鑰 → 忽略
        }
        if ("S".equals(t)) {
            synchronized (peers) {
                JSONObject old = peers.get(src);
                if (old != null && old.optLong("ts") > o.optLong("ts")) return;
                peers.put(src, o);
            }
            oneOnly(src, o);
        } else if ("Q".equals(t)) {   // 有裝置剛連上：告訴它這台的狀態，也看看它帶來什麼新東西
            ask = true;
            mkick();
            kick();
        } else if ("N".equals(t)) kick();
        else if ("C".equals(t) && dev.equals(o.optString("to")) && on("acct_ctl")) {
            if ("start".equals(o.optString("cmd"))) a.ui(a::start);
            else if ("stop".equals(o.optString("cmd"))) a.ui(a::stop);
        }
    }

    /** 兩台同時在收 → 後來開始的那台繼續，先開始的停下來 */
    private void oneOnly(String src, JSONObject o) {
        if (!on("acct_single") || !o.optBoolean("running") || !a.running()) return;
        if (!later(o.optLong("started"), src)) {
            ask = true;   // 讓對方知道這台比較晚開始
            mkick();
            return;
        }
        a.ui(() -> {
            if (!a.running() || !later(o.optLong("started"), src)) return;
            a.stop();
            handed = "已交給「" + o.optString("name", "另一台") + "」收成";
            a.changed();
        });
    }

    private boolean later(long his, String src) {
        long mine = startedAt();
        return his != mine ? his > mine : src.compareTo(dev) > 0;
    }

    private static String cut(String s, int n) {
        return s.length() > n ? s.substring(0, n) : s;
    }

    public synchronized String deviceName(String id) {
        for (String[] d : devices) if (d[0].equals(id)) return cut(d[1], 24);
        return "其他裝置";
    }

    /** 其他裝置和它們現在的狀態。只看網頁的不列。 */
    public List<Dev> list() {
        List<String[]> ds;
        synchronized (this) {
            ds = devices;
        }
        List<Dev> out = new ArrayList<>();
        long now = System.currentTimeMillis();
        for (String[] d : ds) {
            if (d[0].equals(dev) || "web".equals(d[2])) continue;
            JSONObject p;
            synchronized (peers) {
                p = peers.get(d[0]);
            }
            Dev x = new Dev();
            x.id = d[0];
            x.name = ("pc".equals(d[2]) ? "💻 " : "📱 ") + cut(d[1], 24);
            if (p == null || now - p.optLong("rx") > PEER_MS) x.text = "離線";
            else {
                x.running = p.optBoolean("running");
                x.ctl = p.optBoolean("ctl", true);
                long left = Math.max(0, (p.optLong("next") - now) / 1000);
                String al = p.optString("alert"), nt = p.optString("note");
                x.text = !x.running ? "已停止" : !al.isEmpty() ? "⚠️ " + cut(al, 60) : !nt.isEmpty() ? cut(nt, 60)
                        : "執行中 · 下次 " + (left >= 120 ? left / 60 + " 分 " + left % 60 + " 秒" : left + " 秒");
            }
            out.add(x);
        }
        return out;
    }

    // ---------- MQTT（最小、QoS 0） ----------
    private interface OnMsg {
        void got(byte[] payload);
    }

    private static final class Mq {
        private final OnMsg cb;
        private volatile SSLSocket s;
        private OutputStream out;
        private long lastPing;

        Mq(OnMsg cb) {
            this.cb = cb;
        }

        boolean alive() {
            return s != null && !s.isClosed();
        }

        void close() {
            try {
                if (s != null) s.close();
            } catch (Exception ignored) {
            }
        }

        private static byte[] str(String v) {
            byte[] b = v.getBytes(StandardCharsets.UTF_8), r = new byte[b.length + 2];
            r[0] = (byte) (b.length >> 8);
            r[1] = (byte) b.length;
            System.arraycopy(b, 0, r, 2, b.length);
            return r;
        }

        private synchronized void packet(int h, byte[]... parts) throws Exception {
            ByteArrayOutputStream pk = new ByteArrayOutputStream();
            int n = 0;
            for (byte[] p : parts) n += p.length;
            pk.write(h);
            do {
                int b = n % 128;
                n /= 128;
                pk.write(n > 0 ? b | 128 : b);
            } while (n > 0);
            for (byte[] p : parts) pk.write(p);
            out.write(pk.toByteArray());
            out.flush();
        }

        void connect(String topic, String cid) throws Exception {
            SSLSocket k = (SSLSocket) SSLSocketFactory.getDefault().createSocket();
            k.connect(new java.net.InetSocketAddress(HOST, PORT), 15000);
            s = k;
            k.setSoTimeout(15000);
            // 檢查憑證是不是這個網域的
            javax.net.ssl.SSLParameters sp = k.getSSLParameters();
            sp.setEndpointIdentificationAlgorithm("HTTPS");
            k.setSSLParameters(sp);
            k.startHandshake();
            out = k.getOutputStream();
            final InputStream in = k.getInputStream();
            packet(0x10, str("MQTT"), new byte[]{4, 2, 0, 30}, str(cid));
            int h = in.read();
            byte[] ack = readN(in, in.read());
            if (h >> 4 != 2 || ack.length < 2 || ack[1] != 0) throw new Exception("中繼伺服器拒絕連線");
            k.setSoTimeout(60000);
            packet(0x82, new byte[]{0, 1}, str(topic), new byte[]{0});
            lastPing = System.currentTimeMillis();
            Thread t = new Thread(() -> read(in), "crrank-cloud-rx");
            t.setDaemon(true);
            t.start();
        }

        void publish(String topic, byte[] p) throws Exception {
            packet(0x30, str(topic), p);
        }

        void ping() throws Exception {
            if (System.currentTimeMillis() - lastPing < 18000) return;
            lastPing = System.currentTimeMillis();
            packet(0xC0);
        }

        private static byte[] readN(InputStream in, int n) throws Exception {
            byte[] b = new byte[Math.max(0, n)];
            int off = 0;
            while (off < n) {
                int r = in.read(b, off, n - off);
                if (r < 0) throw new EOFException();
                off += r;
            }
            return b;
        }

        private void read(InputStream in) {
            try {
                while (alive()) {
                    int h = in.read();
                    if (h < 0) break;
                    int mul = 1, n = 0, b;
                    do {
                        b = in.read();
                        if (b < 0) throw new EOFException();
                        n += (b & 127) * mul;
                        mul *= 128;
                    } while ((b & 128) != 0);
                    if (n > 1_000_000) break;
                    byte[] d = readN(in, n);
                    if (h >> 4 != 3) continue;
                    int off = 2 + ((d[0] & 255) << 8 | d[1] & 255) + ((h >> 1 & 3) != 0 ? 2 : 0);
                    byte[] p = new byte[d.length - off];
                    System.arraycopy(d, off, p, 0, p.length);
                    cb.got(p);
                }
            } catch (Exception ignored) {
            }
            close();
        }
    }
}
