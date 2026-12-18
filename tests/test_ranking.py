"""ランキングの通しテスト。ブラウザで実際に遊んだ記録をローカルのサーバーに送り、同じ点数が再現されることを確かめる。
必要なもの: src の開発サーバー（8765番）と、worker の `npm run dev`（8787番）。本番には送らない。"""
import copy, hashlib, hmac, json, secrets, sys, time, urllib.request, urllib.error
from playwright.sync_api import sync_playwright

PAGE = 'http://127.0.0.1:8765/index.html'
API = 'http://127.0.0.1:8787'

# 1手先読みのAI。フィーバーは1手ごとに think ms 進める。途中で一度セーブして読み直す
BOT = r"""([think,cap])=>{
  const pick=()=>{const s0=__ws.get();let best=null,bv=-1e9;
    for(const b of s0.bars)for(let d=-4;d<=4;d++){
      if(!d)continue;const cells=new Set();for(const o of s0.bars)if(o!==b&&o.row===b.row)for(let c=o.col;c<o.col+o.w;c++)cells.add(c);
      const lo=Math.min(b.col,b.col+d),hi=Math.max(b.col,b.col+d)+b.w-1;let ok=lo>=0&&hi<8;for(let c=lo;c<=hi;c++)if(cells.has(c))ok=false;
      if(!ok)continue;
      // 下の行の隙間に落ちる手を好む簡単な評価
      const under=s0.bars.some(o=>o.row===b.row+1&&o.col<b.col+d+b.w&&o.col+o.w>b.col+d);
      const v=(under?0:100)+b.row+((b.col*7+d*3+b.row)%5);if(v>bv){bv=v;best=[b.row,b.col,d]}}
    return best};
  for(let m=0;m<cap;m++){
    if(think)__ws.step(think);
    __ws.run();if(__ws.get().state==='over')break;
    if(!think&&__ws.get().gauge>=100&&__ws.tool('break',8,0)){__ws.run();continue}
    const b=pick();if(!b)break;__ws.move(...b);__ws.run();
  }
  return __ws.get().state;}"""


def post(body, path='/v1/score'):
    req = urllib.request.Request(API + path, json.dumps(body).encode(), {'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def ticket(ago_s):
    """手元のサーバー用の鍵で、ago_s 秒前に発行したことにした券を作る（AIは一瞬で遊び終わるため）"""
    seed, t = secrets.randbelow(2**32 - 1) + 1, int((time.time() - ago_s) * 1000)
    return {'seed': seed, 't': t, 'sig': hmac.new(b'local-dev-only', f'v1.{seed}.{t}'.encode(), hashlib.sha256).hexdigest()}


def board(mode):
    with urllib.request.urlopen(f'{API}/v1/ranking?mode={mode}') as r:
        return json.load(r)['items']


def play(pg, mode, tk, think):
    """券 tk で最後まで遊び、(記録, 画面の点数) を返す"""
    pg.evaluate("([m,t])=>{__ws.freeze();__ws.clearSave(m);__ws.setMode(m);__ws.putTicket(t);__ws.reset();__ws.run()}", [mode, tk])
    pg.evaluate(BOT, [think, 8])
    if pg.evaluate("__ws.get().state") != 'over':
        pg.evaluate("m=>{__ws.saveGame();localStorage.setItem('glassslide-mode',m)}", mode)
        pg.reload(); pg.wait_for_timeout(300)
        pg.evaluate("__ws.freeze()")
        if pg.is_visible('#pause'):
            pg.click('#pause')
    assert pg.evaluate(BOT, [think, 5000]) == 'over'
    return pg.evaluate("__ws.run0()"), pg.evaluate("__ws.get().score")


def main():
    with sync_playwright() as p:
        br = p.chromium.launch()
        pg = br.new_page(viewport={'width': 400, 'height': 860}, locale='ja-JP')
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.add_init_script(f"localStorage.setItem('glassslide-api','{API}')")
        pg.goto(PAGE); pg.wait_for_timeout(400)

        # 1. 記録を送ると、サーバーの計算した点数が画面と一致する
        runs = []
        for mode, think in (('classic', 0), ('fever', 700)):
            for _ in range(3):
                run, score = play(pg, mode, ticket(7200), think)
                body = {**run, 'name': 'テスト', 'player': secrets.token_hex(16)}
                st, o = post(body)
                assert st == 200 and o['score'] == score, (mode, score, st, o)
                assert any(i['id'] == o['id'] and i['score'] == score for i in board(mode)) or o['rank'] > 50
                runs.append(body)
                print(f'PASS 再現 {mode} score={score} 操作={len(run["ev"])}')

        # 2. 改ざん・使い回し・壊れた記録は通らない
        b = runs[0]
        cut = copy.deepcopy(b); cut['ev'] = cut['ev'][:len(cut['ev']) // 2]
        assert post(cut)[0] == 422
        assert post({**b, 'player': secrets.token_hex(16)})[0] == 409
        assert post({**b, 'v': 999})[0] == 409
        print('PASS 途中で切った記録・他人の記録の使い回し・古い版を拒否')
        print('PASS 回数制限' if post({**b, 'name': ' ​'})[0] in (400, 429) else 'FAIL')
        codes = [post({'v': 1})[0] for _ in range(12)]
        assert 429 in codes, codes
        print('PASS 連続送信は 429')

        # 券の偽造・種の差し替え・期限切れ・速すぎる記録
        pg.wait_for_timeout(61000)     # 回数制限が明けるのを待つ
        fast = play(pg, 'fever', ticket(0), 700)[0]
        who = {'name': 'テスト', 'player': secrets.token_hex(16)}
        for bad in ({**b, **who, 'sig': '0' * 64}, {**b, **who, 'seed': b['seed'] ^ 1}, {**b, **who, 't': b['t'] + 1},
                    {**b, **who, 'sig': None}, {**b, **who, **ticket(31 * 86400)}, {**fast, **who}):
            st, o = post(bad)
            assert st == 403, (st, o)
        print('PASS 偽の券・種の差し替え・期限切れ・速すぎる記録を拒否')

        # 3. 実際の画面: マウスで遊んだフィーバー → 登録ボタン → 一覧に自分が出る
        pg.evaluate("__ws.noSave();localStorage.clear();localStorage.setItem('glassslide-mode','fever')")
        pg.reload(); pg.wait_for_function('!!__ws.run0().sig')   # 初回は券が届いたら差し替わる
        bb = pg.locator('#board').bounding_box(); cell = bb['width'] / 8
        for i in range(400):
            s = pg.evaluate("__ws.get()")
            if s['state'] == 'over':
                break
            if s['state'] == 'idle' and s['bars']:
                f = pg.evaluate("__ws.fever()")
                iv = pg.evaluate("l=>__ws.FEVER.riseEvery(l)", f['level'])
                b0 = s['bars'][(i * 5) % len(s['bars'])]
                x = bb['x'] + (b0['col'] + .5) * cell
                y = bb['y'] + (b0['row'] + .5) * cell - cell * min(1, f['riseClock'] / iv)
                pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + cell * (i % 5 - 2), y, steps=2); pg.mouse.up()
            pg.wait_for_timeout(120)
        pg.wait_for_selector('#overlay.show', timeout=60000)
        kinds = {e[1] for e in pg.evaluate("__ws.run0().ev")}
        score = pg.evaluate("__ws.get().score")
        assert {0, 2, 3} <= kinds, kinds
        assert score > 0, '得点0のため画面テストが成立しない（再実行する）'
        pg.fill('#rkname', '<b>ちな</b>'); pg.click('#rksend')
        pg.wait_for_function("/位$/.test(document.getElementById('rkmsg').textContent)", timeout=15000)
        pg.click('#ob'); pg.click('#brk')
        pg.wait_for_selector('#rklist li.me')
        me = pg.inner_text('#rklist li.me')
        assert f'{score:,}' in me and '<b>ちな</b>' in me, (score, me)
        t0 = pg.evaluate("__ws.fever().elapsed"); pg.wait_for_timeout(500)
        assert pg.evaluate("__ws.fever().elapsed") == t0     # 一覧を見ている間は止まる
        if len(sys.argv) > 1:
            pg.screenshot(path=sys.argv[1])
        pg.click('#rkclose')
        print('PASS 画面から登録・一覧表示')
        assert not errors, errors
        br.close()
        print('\nすべて合格')


if __name__ == '__main__':
    main()
