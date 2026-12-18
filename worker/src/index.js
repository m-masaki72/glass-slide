// グラススライドのランキングAPI（Cloudflare Workers＋D1）
//   GET  /v1/ranking?mode=classic|fever  上位50件
//   POST /v1/ticket  1ゲーム券（署名つきの種と発行時刻）を配る
//   POST /v1/score  {v,mode,seed,t,sig,ev,name,player}  記録を再現し、サーバーで計算した点数を登録する
import { createGame, RULES, TICK_MS } from './engine.gen.js';

const MODES = ['classic', 'fever'];
const MAX_BODY = 512 * 1024, MAX_EVENTS = 20000, MAX_TICKS = 60 * 60 * 1000 / TICK_MS;
const CORS = {
  'access-control-allow-origin': '*', 'access-control-allow-methods': 'GET, POST, OPTIONS',
  'access-control-allow-headers': 'content-type', 'access-control-max-age': '86400',
};
const json = (o, status = 200) => Response.json(o, { status, headers: { ...CORS, 'cache-control': 'no-store' } });
const fail = (status, error, error_en) => json({ error, error_en }, status);

const cleanName = (s) => [...s.normalize('NFKC').replace(/\p{C}/gu, '').replace(/\s+/g, ' ').trim()].slice(0, 12).join('').trim();
async function hash(s) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, '0')).join('');
}
// 券は保存しない。署名で本物と分かり、使い回しは scores の (mode,seed) の一意制約で防ぐ
const TICKET_TTL = 30 * 864e5, MIN_MOVE_MS = 250; // クラシックの1手は、せり上がりの演出だけで260msかかる
async function hmacKey(env) {
  if (!env.TICKET_KEY) throw new Error('TICKET_KEY が未設定');
  return crypto.subtle.importKey('raw', new TextEncoder().encode(env.TICKET_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
}
const ticketText = (seed, t) => new TextEncoder().encode(`v1.${seed}.${t}`);
async function ticket(req, env) {
  const ip = req.headers.get('cf-connecting-ip') || 'local';
  if (!(await env.TICKETS.limit({ key: ip })).success) return fail(429, '少し時間をおいてからお試しください', 'Too many requests. Please wait a moment and try again');
  const seed = crypto.getRandomValues(new Uint32Array(1))[0] || 1, t = Date.now();
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', await hmacKey(env), ticketText(seed, t)));
  return json({ seed, t, sig: Array.from(sig, (b) => b.toString(16).padStart(2, '0')).join('') });
}
async function validTicket(b, env) {
  if (!Number.isInteger(b.t) || typeof b.sig !== 'string' || !/^[0-9a-f]{64}$/.test(b.sig)) return false;
  const sig = Uint8Array.from(b.sig.match(/../g), (h) => parseInt(h, 16));
  return crypto.subtle.verify('HMAC', await hmacKey(env), sig, ticketText(b.seed, b.t));
}
// 記録どおりに遊ぶのに最低限かかる時間。券の発行からこれより早く届いたら、プログラムで解いたもの
function minPlayMs(b) {
  if (b.mode === 'classic') return b.ev.filter((e) => e[1] === 0).length * MIN_MOVE_MS;
  return b.ev.reduce((m, e) => Math.max(m, e[0]), 0) * TICK_MS;
}
const validEvent = (e) => Array.isArray(e) && e.length === 5 && e.every(Number.isInteger);

async function ranking(url, env) {
  const mode = url.searchParams.get('mode');
  if (!MODES.includes(mode)) return fail(400, 'モードの指定が正しくありません', 'Invalid mode');
  const { results } = await env.DB.prepare(
    'SELECT substr(player,1,12) AS id, name, score, level FROM scores WHERE mode=? ORDER BY score DESC, created_at LIMIT 50').bind(mode).all();
  return json({ items: results.map((r, i) => ({ rank: i + 1, ...r })) });
}

// 本文を上限つきで読む（Content-Length は信用しない）
async function readBody(req) {
  if (!req.body) return null;
  const dec = new TextDecoder();
  let size = 0, text = '';
  for await (const c of req.body) {
    size += c.byteLength;
    if (size > MAX_BODY) return null;
    text += dec.decode(c, { stream: true });
  }
  try { return JSON.parse(text + dec.decode()); } catch { return null; }
}

async function submit(req, env) {
  const ip = req.headers.get('cf-connecting-ip') || 'local'; // 回数制限にだけ使い、保存しない
  if (!(await env.LIMIT.limit({ key: ip })).success) return fail(429, '少し時間をおいてからお試しください', 'Too many requests. Please wait a moment and try again');
  const b = await readBody(req);
  if (!b || typeof b !== 'object') return fail(400, '記録を読み取れませんでした', 'Couldn’t read the game record');
  if (b.v !== RULES) return fail(409, 'ゲームが更新されています。ページを読み込み直してください', 'The game has been updated. Please reload the page');
  const name = typeof b.name === 'string' ? cleanName(b.name) : '';
  if (!name) return fail(400, 'なまえを入れてください', 'Please enter a name');
  if (!MODES.includes(b.mode) || typeof b.player !== 'string' || !/^[0-9a-f]{32}$/.test(b.player)
    || !Number.isInteger(b.seed) || b.seed < 1 || b.seed > 0xffffffff
    || !Array.isArray(b.ev) || b.ev.length > MAX_EVENTS || !b.ev.every(validEvent)) return fail(400, '記録の形式が正しくありません', 'Invalid game record');

  // 重い再現計算の前に、券・時間・使い回しを確かめる
  if (!(await validTicket(b, env))) return fail(403, 'この記録はランキングに登録できません', 'This game can’t be submitted to the ranking');
  const age = Date.now() - b.t;
  if (age > TICKET_TTL) return fail(403, '始めてから時間がたちすぎたため、登録できません', 'This game was started too long ago to submit');
  if (age + 1000 < minPlayMs(b)) return fail(403, '記録を確認できませんでした', 'Couldn’t verify this game');
  const player = await hash(b.player);
  const used = await env.DB.prepare('SELECT player FROM scores WHERE mode=? AND seed=?').bind(b.mode, b.seed).first();
  if (used && used.player !== player) return fail(409, 'この記録はすでに登録されています', 'This game has already been submitted');

  const r = createGame()({ mode: b.mode, seed: b.seed, ev: b.ev }, MAX_TICKS);
  if (!r || r.score <= 0) return fail(422, '記録を確認できませんでした', 'Couldn’t verify this game');

  const old = await env.DB.prepare('SELECT score FROM scores WHERE mode=? AND player=?').bind(b.mode, player).first();
  const improved = !old || r.score > old.score;
  // 自己ベストを超えたときだけ点数を更新する。名前はいつでも変えられる
  const save = [env.DB.prepare('UPDATE scores SET name=? WHERE mode=? AND player=?').bind(name, b.mode, player)];
  if (improved) {
    save.unshift(env.DB.prepare(`INSERT INTO scores (mode,player,name,score,level,lines,seed,created_at) VALUES (?1,?2,?3,?4,?5,?6,?7,?8)
      ON CONFLICT(mode,player) DO UPDATE SET score=excluded.score,level=excluded.level,lines=excluded.lines,seed=excluded.seed,created_at=excluded.created_at
      WHERE excluded.score>scores.score`).bind(b.mode, player, name, r.score, r.level, r.lines, b.seed, Date.now()));
  }
  await env.DB.batch(save);
  const me = await env.DB.prepare(`SELECT score, (SELECT COUNT(*) FROM scores o WHERE o.mode=s.mode
      AND (o.score>s.score OR (o.score=s.score AND o.created_at<s.created_at)))+1 AS rank
    FROM scores s WHERE mode=? AND player=?`).bind(b.mode, player).first();
  return json({ id: player.slice(0, 12), score: r.score, best: me.score, rank: me.rank, improved });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    try {
      if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
      if (req.method === 'GET' && url.pathname === '/v1/ranking') return await ranking(url, env);
      if (req.method === 'POST' && url.pathname === '/v1/ticket') return await ticket(req, env);
      if (req.method === 'POST' && url.pathname === '/v1/score') return await submit(req, env);
      return fail(404, '見つかりません', 'Not found');
    } catch (e) {
      console.error(e);
      return fail(500, 'サーバーで問題が起きました。時間をおいてお試しください', 'Server error. Please try again later');
    }
  },
};
