package com.crrank.autoharvest;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** v2.6 的規則（和電腦版相同）：收成提示、時段、預算、通知頻率、收成紀錄。不依賴 Android，可以在電腦上測。 */
public final class Rules {
    private Rules() {
    }

    // ---------- 讀文字 ----------
    private static final String N = "(\\d[\\d,]*(?:\\.\\d+)?[kKmM萬]?)";
    private static final Pattern T_GOLD = Pattern.compile(N + "\\s*金幣"), T_MAT = Pattern.compile(N + "\\s*建材");
    private static final Pattern AMOUNT = Pattern.compile("\\d[\\d,]*(?:\\.\\d+)?[kKmM萬]?");
    private static final Pattern RATE = Pattern.compile("\\+\\s*[\\d,.]+[kKmM萬]?\\s*/\\s*時");
    private static final Pattern AMOUNT_RATE = Pattern.compile("^(\\d[\\d,]*(?:\\.\\d+)?[kKmM萬]?)\\s*\\+\\s*[\\d,.]+[kKmM萬]?\\s*/\\s*時");

    /** 「領取產出 +443 金幣、+322 建材」→ {金幣, 建材}；沒有「領取產出」回傳 null。 */
    public static double[] parseToast(String text) {
        if (text == null) return null;
        text = text.replace("\n", "");
        int i = text.indexOf("領取產出");
        if (i < 0) return null;
        String seg = text.substring(i, Math.min(text.length(), i + 50));
        Matcher g = T_GOLD.matcher(seg), m = T_MAT.matcher(seg);
        boolean hg = g.find(), hm = m.find();
        if (!hg && !hm) return null;
        return new double[]{hg ? plain(g.group(1)) : 0, hm ? plain(m.group(1)) : 0};
    }

    /** 「443」「1,200」「1.83k」（遊戲把 1000 以上縮寫）→ 數字。 */
    private static double plain(String s) {
        s = s.replace(",", "");
        char u = s.charAt(s.length() - 1);
        double k = u == 'k' || u == 'K' ? 1e3 : u == 'm' || u == 'M' ? 1e6 : u == '萬' ? 1e4 : 1;
        return Math.round(Double.parseDouble(k > 1 ? s.substring(0, s.length() - 1) : s) * k * 100) / 100.0;
    }

    /** 「333k」是四捨五入過的，回傳實際最少是多少（保守估計，買東西才不會超過）。 */
    public static double floor(String t) {
        t = t.replace(",", "").trim();
        char c = Character.toLowerCase(t.charAt(t.length() - 1));
        double unit = c == 'k' ? 1e3 : c == 'm' ? 1e6 : c == '萬' ? 1e4 : 1;
        String d = unit == 1 ? t : t.substring(0, t.length() - 1);
        int dot = d.indexOf('.');
        double step = unit / Math.pow(10, dot < 0 ? 0 : d.length() - dot - 1);
        return Double.parseDouble(d) * unit - (unit == 1 ? 0 : step / 2);
    }

    /** 從畫面文字（照順序）讀金幣：第一個「+產量/時」前面的數字。要同時看到金幣、建材兩個產量才算；讀不到回傳 -1。 */
    public static double gold(List<String> texts) {
        int rates = 0, first = -1;
        for (int i = 0; i < texts.size(); i++) {
            String t = texts.get(i).trim();
            if (t.length() < 40 && !t.contains("每小時") && RATE.matcher(t).find()) {
                if (first < 0) first = i;
                rates++;
            }
        }
        if (rates < 2) return -1;
        Matcher m = AMOUNT_RATE.matcher(texts.get(first).trim());
        if (m.find()) return floor(m.group(1));
        for (int i = first - 1; i >= 0 && i >= first - 2; i--) {
            String t = texts.get(i).trim();
            if (AMOUNT.matcher(t).matches()) return floor(t);
        }
        return -1;
    }

    // ---------- 時段 ----------
    private static final Pattern HM = Pattern.compile("\\s*(\\d{1,2})\\s*[:：]\\s*(\\d{2})\\s*");

    /** 「8:00」「24:00」→ 從 0 點起算的分鐘數，格式不對回傳 -1。 */
    public static int hm(String t) {
        Matcher m = HM.matcher(t == null ? "" : t);
        if (!m.matches()) return -1;
        int mi = Integer.parseInt(m.group(2)), v = Integer.parseInt(m.group(1)) * 60 + mi;
        return mi < 60 && v <= 1440 ? v : -1;
    }

    /** 現在在收成時段內回傳 0；時段外回傳離下一次開始還有幾秒。 */
    public static double schedWait(boolean on, String from, String to, long now) {
        int a = hm(from), b = hm(to);
        if (!on || a < 0 || b < 0 || a % 1440 == b % 1440) return 0;
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(now);
        int x = c.get(Calendar.HOUR_OF_DAY) * 3600 + c.get(Calendar.MINUTE) * 60 + c.get(Calendar.SECOND);
        int s = a % 1440 * 60, e = b * 60;
        boolean in = s < e ? x >= s && x < e : x >= s || x < e;
        return in ? 0 : ((s - x) % 86400 + 86400) % 86400;
    }

    /** 依時段調整「多久後再收成」（秒）：暫停就等到開始；改用較長間隔就拉長，但不會睡過頭。 */
    public static double schedAdjust(boolean on, String from, String to, boolean pause, double slowMin, double wait, long now) {
        if (!on) return wait;
        if (pause) return wait + schedWait(true, from, to, now + (long) (wait * 1000));
        double left = schedWait(true, from, to, now);
        return left <= 0 ? wait : Math.min(Math.max(wait, Math.max(60, slowMin * 60)), left);
    }

    // ---------- 購買預算 ----------
    /** 步驟的單價：沒填時，名稱有「購買」的點擊步驟當作不知道價格（null），其他步驟不花錢（0）。 */
    public static Double price(Double filled, boolean scroll, String name) {
        if (filled != null) return Math.max(0, filled);
        return !scroll && name != null && name.contains("購買") ? null : Double.valueOf(0);
    }

    /** 一輪購買的預算：算不出來就不買。gold＝-1 代表讀不到。 */
    public static final class Budget {
        private final boolean on;
        private final double keep, max, gold;
        public double spent;
        public int skipped;
        public String why = "";

        public Budget(boolean on, double keep, double max, double gold) {
            this.on = on;
            this.keep = Math.max(0, keep);
            this.max = Math.max(0, max);
            this.gold = gold;
        }

        /** 整輪都不能買的原因（沒有就是空字串） */
        public String blocked() {
            if (!on || keep <= 0) return "";
            if (gold < 0) return "讀不到目前的金幣，為了不超過預算先不買";
            if (gold <= keep) return "金幣約 " + n(gold) + "，不超過要保留的 " + n(keep) + "，先不買";
            return "";
        }

        public boolean allow(Double price) {
            if (!on || (price != null && price == 0)) return true;
            if (price == null) why = "有購買步驟沒填單價";
            else if (max > 0 && spent + price > max) why = "這一輪已花約 " + n(spent) + "，再買會超過上限 " + n(max);
            else if (keep > 0 && (gold < 0 || gold - spent - price < keep)) why = "再買會低於要保留的 " + n(keep) + " 金幣";
            else {
                spent += price;
                return true;
            }
            skipped++;
            return false;
        }
    }

    public static String n(double v) {
        return String.format(Locale.US, "%,d", (long) v);
    }

    // ---------- 通知頻率 ----------
    /** 連續 3 次出問題才通知；同一個問題每小時最多一次；恢復後說一聲。 */
    public abstract static class Alerts {
        private static final long REPEAT = 3600_000L;
        public int fail;
        public String active, text = "";
        private long last;
        private final Map<String, Long> once = new HashMap<>();

        protected abstract void send(String title, String text);

        public void ok() {
            fail = 0;
            if (active == null) return;
            active = null;
            text = "";
            send("恢復正常了 ✅", "又收成成功了。");
        }

        /** 使用者按停止：清掉問題，不發通知 */
        public void reset() {
            fail = 0;
            active = null;
            text = "";
        }

        public void problem(String kind, String msg, long now) {
            if (++fail < 3) return;
            text = msg;
            if (kind.equals(active) && now - last < REPEAT) return;
            if (active != null && !kind.equals(active) && now - last < 300_000L) return;
            active = kind;
            last = now;
            send("自動收成出問題了 ⚠️", msg);
        }

        public void note(String key, String title, String msg, long now) {
            Long t = once.get(key);
            if (t != null && now - t < REPEAT) return;
            once.put(key, now);
            send(title, msg);
        }
    }

    public static final Pattern WEBHOOK = Pattern.compile("https://(?:canary\\.|ptb\\.)?(?:discord|discordapp)\\.com/api/webhooks/\\d+/[\\w-]+/?");
    public static final Pattern NTFY = Pattern.compile("[A-Za-z0-9_-]{6,64}");

    // ---------- 收成紀錄 ----------
    /** 每次收成一行 {"t":秒,"g":金幣,"m":建材}，保留 180 天。 */
    public static final class Log {
        private static final Pattern ROW = Pattern.compile("^\\{\"t\": ?(\\d+), ?\"g\": ?(\\d+), ?\"m\": ?(\\d+)\\}$");
        private final File file;
        public final List<long[]> rows = new ArrayList<>();

        public Log(File f, long now) {
            file = f;
            long cut = now / 1000 - 180L * 86400;
            boolean old = false;
            try (BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8))) {
                String s;
                while ((s = r.readLine()) != null) {
                    Matcher m = ROW.matcher(s.trim());
                    if (!m.matches()) continue;   // 壞掉的行就略過
                    try {
                        long[] v = {Long.parseLong(m.group(1)), Long.parseLong(m.group(2)), Long.parseLong(m.group(3))};
                        if (v[0] >= cut) rows.add(v);
                        else old = true;
                    } catch (NumberFormatException ignored) {
                    }
                }
            } catch (java.io.IOException ignored) {
            }
            if (old) write(false, rows);
        }

        private void write(boolean append, List<long[]> list) {
            try (Writer w = new OutputStreamWriter(new FileOutputStream(file, append), StandardCharsets.UTF_8)) {
                for (long[] v : list) w.write("{\"t\": " + v[0] + ", \"g\": " + v[1] + ", \"m\": " + v[2] + "}\n");
            } catch (java.io.IOException ignored) {
            }
        }

        /** 同一次收成可能讀到兩次：20 秒內一樣的數量只記一次。 */
        public synchronized boolean add(long nowMs, double g, double m) {
            if (g < 0 || m < 0 || g > 1e9 || m > 1e9 || g + m <= 0) return false;
            long[] v = {nowMs / 1000, Math.round(g), Math.round(m)};
            for (int i = Math.max(0, rows.size() - 5); i < rows.size(); i++) {
                long[] o = rows.get(i);
                if (Math.abs(o[0] - v[0]) <= 20 && o[1] == v[1] && o[2] == v[2]) return false;
            }
            rows.add(v);
            List<long[]> one = new ArrayList<>();
            one.add(v);
            write(true, one);
            return true;
        }

        public synchronized void clear() {
            rows.clear();
            write(false, rows);
        }

        // ----- 登入帳號後，其他裝置的紀錄 {裝置: {天: [[時間, 金幣, 建材]…]}} -----
        private java.util.Map<String, java.util.Map<Long, List<long[]>>> cloud = new java.util.HashMap<>();
        private int cloudVer;
        private String allVer = "";
        private List<Row> all = new ArrayList<>();

        /** 一次收成；dev 空字串＝這台 */
        public static final class Row {
            public final long[] v;
            public final String dev;

            Row(long[] v, String dev) {
                this.v = v;
                this.dev = dev;
            }
        }

        public synchronized List<long[]> own() {
            return new ArrayList<>(rows);
        }

        public synchronized java.util.Map<String, java.util.Map<Long, List<long[]>>> cloud() {
            return cloud;
        }

        public synchronized void setCloud(java.util.Map<String, java.util.Map<Long, List<long[]>>> c) {
            cloud = c;
            cloudVer++;
        }

        /** 刪掉 t（含）以前的紀錄：在別的裝置按了「清除紀錄」 */
        public synchronized void dropUntil(long t) {
            List<long[]> keep = new ArrayList<>();
            for (long[] v : rows) if (v[0] > t) keep.add(v);
            if (keep.size() == rows.size()) return;
            rows.clear();
            rows.addAll(keep);
            write(false, rows);
        }

        public synchronized String ver() {
            return rows.size() + "/" + cloudVer;
        }

        /** 面板要的 JSON：{"id","ver","all","app","rows":[[秒, 金幣, 建材]…]} */
        public synchronized String forPanel(String ver, long nowMs) {
            StringBuilder b = new StringBuilder();
            long since = nowMs / 1000 - 8L * 86400, last = 0, sum = 0;
            int n = 0;
            for (Row r : allRows()) {
                if (r.v[0] <= since) continue;
                b.append(n++ > 0 ? ",[" : "[").append(r.v[0]).append(',').append(r.v[1]).append(',').append(r.v[2]).append(']');
                last = r.v[0];
                sum += r.v[1] + r.v[2];
            }
            String v = n + ":" + last + ":" + sum;
            return "{\"id\":\"app\",\"ver\":\"" + v + "\",\"all\":1,\"app\":\"App \"" + (v.equals(ver) ? "" : ",\"rows\":[" + b + "]") + "}";
        }

        /** 這台＋其他裝置，照時間排；同一次收成兩台都記到只算一次 */
        public synchronized List<Row> allRows() {
            if (allVer.equals(ver())) return all;
            List<Row> l = new ArrayList<>(), out = new ArrayList<>();
            for (long[] v : rows) l.add(new Row(v, ""));
            long cut = System.currentTimeMillis() / 1000 - 180L * 86400;
            for (java.util.Map.Entry<String, java.util.Map<Long, List<long[]>>> d : cloud.entrySet())
                for (List<long[]> day : d.getValue().values())
                    for (long[] v : day) if (v[0] >= cut) l.add(new Row(v, d.getKey()));
            java.util.Collections.sort(l, (p, q) -> Long.compare(p.v[0], q.v[0]));
            for (Row r : l) {
                boolean dup = false;
                for (int i = Math.max(0, out.size() - 4); i < out.size(); i++) {
                    Row o = out.get(i);
                    dup |= !o.dev.equals(r.dev) && r.v[0] - o.v[0] <= 20 && o.v[1] == r.v[1] && o.v[2] == r.v[2];
                }
                if (!dup) out.add(r);
            }
            all = out;
            allVer = ver();
            return out;
        }

        public static long dayStart(long now, int back) {
            Calendar c = Calendar.getInstance();
            c.setTimeInMillis(now);
            c.set(Calendar.HOUR_OF_DAY, 0);
            c.set(Calendar.MINUTE, 0);
            c.set(Calendar.SECOND, 0);
            c.set(Calendar.MILLISECOND, 0);
            c.add(Calendar.DAY_OF_MONTH, -back);
            return c.getTimeInMillis() / 1000;
        }

        /** {金幣, 建材, 次數} */
        public synchronized long[] total(long since, long until) {
            long[] r = new long[3];
            for (Row x : allRows())
                if (x.v[0] >= since && x.v[0] < until) {
                    r[0] += x.v[1];
                    r[1] += x.v[2];
                    r[2]++;
                }
            return r;
        }

        /** 最近 n 天，每天 {金幣, 建材, 次數}，舊的在前 */
        public long[][] days(int n, long now) {
            long[][] r = new long[n][];
            for (int i = 0; i < n; i++) r[i] = total(dayStart(now, n - 1 - i), dayStart(now, n - 2 - i));
            return r;
        }

        public static String dayName(int back, long now) {
            return new SimpleDateFormat("MM/dd", Locale.US).format(new Date(dayStart(now, back) * 1000));
        }
    }
}
