-- 帳號同步用的資料表（Cloudflare D1）
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,             -- Discord 使用者編號
  name TEXT NOT NULL,
  epoch INTEGER NOT NULL DEFAULT 1, -- 換一次號碼，即時狀態的頻道和金鑰就跟著換
  rev INTEGER NOT NULL DEFAULT 1,   -- 有任何改變就加 1
  cleared INTEGER NOT NULL DEFAULT 0,
  settings TEXT NOT NULL DEFAULT '{}',
  created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS devs (
  user TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
  token TEXT NOT NULL UNIQUE,      -- 只存雜湊
  seen INTEGER NOT NULL,
  PRIMARY KEY (user, id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS days (
  user TEXT NOT NULL, dev TEXT NOT NULL, day INTEGER NOT NULL,
  data TEXT NOT NULL,              -- [[時間, 金幣, 建材], …]
  rev INTEGER NOT NULL,
  PRIMARY KEY (user, dev, day)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS logins (
  ch TEXT PRIMARY KEY, user TEXT NOT NULL, uname TEXT NOT NULL,
  dev TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, created INTEGER NOT NULL
) WITHOUT ROWID;
