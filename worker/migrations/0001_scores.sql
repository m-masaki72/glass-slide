-- 1人1モードにつき自己ベスト1件。player は匿名IDのハッシュ
CREATE TABLE scores (
  mode TEXT NOT NULL,
  player TEXT NOT NULL,
  name TEXT NOT NULL,
  score INTEGER NOT NULL,
  level INTEGER NOT NULL,
  lines INTEGER NOT NULL,
  seed INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY (mode, player)
);
CREATE INDEX scores_rank ON scores (mode, score DESC, created_at);
-- 同じ記録を別の名前で何度も登録させない
CREATE UNIQUE INDEX scores_seed ON scores (mode, seed);
