"""ウッドスライドの自動テスト。Playwright でページを開き、window.__ws フックで盤面を組んで検証する。
行は 0 が一番上、9 が一番下。"""
import sys, traceback
import pathlib
HERE=str(pathlib.Path(__file__).resolve().parent)
SRC_URI=(pathlib.Path(HERE).parent/"src"/"index.html").as_uri()
from playwright.sync_api import sync_playwright

PAGE = 'http://127.0.0.1:8765/index.html'
NEXT = [{'col': 0, 'w': 2}, {'col': 4, 'w': 2}]  # 押し上げ行（隙間あり・揃わない）
results = []


def test(fn):
    results.append(fn)
    return fn


def setup(pg, bars, nxt=NEXT, lines=0, streak=(0, 0), seed=7):
    pg.evaluate("""([bars,nxt,lines,st,seed])=>{
      if(__ws.fever().mode!=='classic')__ws.setMode('classic');__ws.clearSave('classic');__ws.clearSave('fever');
      __ws.setMinRows(2);__ws.freeze();__ws.seed(seed);__ws.reset();__ws.run();
      __ws.setLines(lines);__ws.setScore(0);__ws.setStreak(st[0],st[1]);
      __ws.setBars(bars);__ws.setNext(nxt);}""", [bars, nxt, lines, list(streak), seed])


def move(pg, row, col, d):
    ok = pg.evaluate("([r,c,d])=>__ws.move(r,c,d)", [row, col, d])
    pg.evaluate("__ws.run()")
    return ok


def get(pg):
    return pg.evaluate("__ws.get()")


def bars_at(s, row):
    return [(b['col'], b['w']) for b in s['bars'] if b['row'] == row]


# ---------- ルール ----------
@test
def t_gravity_and_push_every_move(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 2}, {'row': 9, 'col': 3, 'w': 2}, {'row': 8, 'col': 5, 'w': 1}])
    assert move(pg, 8, 5, -3)
    s = get(pg)
    assert s['state'] == 'idle'
    # 板は隙間(col2)へ落ち、押し上げ後、新しい最下段の隙間(col2)へさらに落ちる
    assert bars_at(s, 8) == [(0, 2), (3, 2)], bars_at(s, 8)
    assert bars_at(s, 9) == [(0, 2), (2, 1), (4, 2)], bars_at(s, 9)
    assert s['score'] == 0 and s['streak'] == 0


@test
def t_single_clear_score(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 4}, {'row': 9, 'col': 5, 'w': 3},
               {'row': 8, 'col': 6, 'w': 1}, {'row': 8, 'col': 0, 'w': 1}])
    assert move(pg, 8, 6, -2)
    s = get(pg)
    assert s['score'] == 100, s['score']
    assert s['lines'] == 1 and s['streak'] == 1 and s['graceLeft'] == 4   # Lv1 の猶予は4手
    # 残った板は落下→押し上げで row8、最下段は予告行
    assert bars_at(s, 8) == [(0, 1)] and bars_at(s, 9) == [(0, 2), (4, 2)]


@test
def t_chain_combo_perfect_and_autopush(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 6},
               {'row': 8, 'col': 0, 'w': 2}, {'row': 8, 'col': 3, 'w': 2}, {'row': 8, 'col': 5, 'w': 3},
               {'row': 7, 'col': 6, 'w': 2}, {'row': 7, 'col': 0, 'w': 1}])
    assert move(pg, 7, 0, 2)
    s = get(pg)
    # 1連鎖目 100、2連鎖目 200(×2)、全消し +3000
    assert s['score'] == 3300, s['score']
    assert s['maxChain'] == 2 and s['lines'] == 2
    # 全消し後: 手番の押し上げ + 1行しかないので自動押し上げ → 2行
    assert sorted({b['row'] for b in s['bars']}) == [8, 9], s['bars']


@test
def t_lock_needs_two_clears(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 4, 'lock': True}, {'row': 9, 'col': 5, 'w': 3},
               {'row': 8, 'col': 7, 'w': 1}])
    assert move(pg, 8, 7, -3)
    s = get(pg)
    locked_bar = [b for b in s['bars'] if b['col'] == 0 and b['w'] == 4]
    assert len(locked_bar) == 1 and locked_bar[0]['lock'] is False, s['bars']
    # 2回目: 鍵の外れた板の行をもう一度そろえると消える
    setup(pg, [{'row': 9, 'col': 0, 'w': 4}, {'row': 9, 'col': 5, 'w': 3}, {'row': 8, 'col': 7, 'w': 1},
               {'row': 8, 'col': 0, 'w': 1}])
    assert move(pg, 8, 7, -3)
    assert not any(b['w'] == 4 for b in get(pg)['bars'])


@test
def t_tnt_blasts_neighbours(pg):
    # Lv1 の生成行は幅2までなので、幅3の板は自分で置いたものだけ → 乱数に左右されず追跡できる
    setup(pg, [{'row': 9, 'col': 0, 'w': 1, 'tnt': True}, {'row': 9, 'col': 1, 'w': 3}, {'row': 9, 'col': 5, 'w': 3},
               {'row': 8, 'col': 0, 'w': 3, 'lock': True},   # TNTの真上 → 鍵付きでも爆破される
               {'row': 8, 'col': 5, 'w': 3},                 # 離れている → 残る
               {'row': 8, 'col': 3, 'w': 1}])                # これを動かす
    assert move(pg, 8, 3, 1)
    s = get(pg)
    assert s['score'] == 150, s['score']   # 100 + 爆破1本×50
    w3 = [b for b in s['bars'] if b['w'] == 3]
    assert len(w3) == 1 and w3[0]['col'] == 5 and not w3[0]['lock'], s['bars']


@test
def t_double_rise_is_sequential(pg):
    # 全消し → 手番の押し上げで1行 → 1行しかないのでもう1行。2回のせり上がりが別々に起きること
    setup(pg, [{'row': 9, 'col': 0, 'w': 4}, {'row': 9, 'col': 5, 'w': 3}, {'row': 8, 'col': 6, 'w': 1}])
    pg.evaluate("__ws.move(8,6,-2)")
    tr = pg.evaluate("__ws.trace()")
    rises = [x for x in tr if x.startswith('rise')]
    assert len(rises) == 2, tr
    i1, i2 = tr.index(rises[0]), tr.index(rises[1])
    assert 'fall' in tr[i1:i2], tr          # 1段目が終わってから落下判定 → 2段目
    assert tr[-1] == 'idle', tr
    s = get(pg)
    assert sorted({b['row'] for b in s['bars']}) == [8, 9]


NOCLEAR = [{'row': 9, 'col': 0, 'w': 2}, {'row': 9, 'col': 4, 'w': 2}]
CLEAR = [{'row': 9, 'col': 0, 'w': 4}, {'row': 9, 'col': 5, 'w': 3}, {'row': 8, 'col': 6, 'w': 1}, {'row': 8, 'col': 0, 'w': 1}]


@test
def t_streak_grace(pg):
    seq = []
    st = (1, 2)
    for _ in range(3):
        setup(pg, NOCLEAR, streak=st)
        assert move(pg, 9, 0, 1)
        s = get(pg)
        st = (s['streak'], s['graceLeft'])
        seq.append(st)
    assert seq == [(1, 1), (1, 0), (0, 0)], seq


@test
def t_streak_multiplier(pg):
    setup(pg, CLEAR, streak=(2, 1))
    assert move(pg, 8, 6, -2)
    s = get(pg)
    assert s['score'] == 200, s['score']   # COMBO倍率 ×(1+0.5×2)
    assert (s['streak'], s['graceLeft']) == (3, 4)          # Lv1 の猶予は4手


@test
def t_grace_shrinks_with_level(pg):
    setup(pg, CLEAR, lines=21)     # Lv5: 猶予1
    move(pg, 8, 6, -2)
    s = get(pg)
    assert s['level'] == 5 and s['graceLeft'] == 3, s
    setup(pg, NOCLEAR, lines=60, streak=(1, 0))   # 猶予を使い切った状態で外すと途切れる
    move(pg, 9, 0, 1)
    assert get(pg)['streak'] == 0


@test
def t_level_score_multiplier(pg):
    setup(pg, CLEAR, lines=8)      # Lv3
    move(pg, 8, 6, -2)
    assert get(pg)['score'] == 300


@test
def t_nail_cannot_slide(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 2, 'nail': True}, {'row': 9, 'col': 4, 'w': 2}])
    assert pg.evaluate("__ws.move(9,0,1)") is False
    assert pg.evaluate("__ws.hasMove()") is True
    setup(pg, [{'row': 9, 'col': 0, 'w': 2, 'nail': True}, {'row': 9, 'col': 4, 'w': 2, 'nail': True}])
    assert pg.evaluate("__ws.hasMove()") is False


@test
def t_cannot_pass_through(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 1}, {'row': 9, 'col': 2, 'w': 1}])
    assert pg.evaluate("__ws.move(9,0,3)") is False
    assert pg.evaluate("__ws.move(9,0,-1)") is False
    assert pg.evaluate("__ws.move(9,0,1)") is True


@test
def t_game_over(pg):
    col = [{'row': r, 'col': 0, 'w': 1} for r in range(10)]
    setup(pg, col + [{'row': 9, 'col': 2, 'w': 1}])
    assert move(pg, 9, 2, 1)
    assert get(pg)['state'] == 'over'
    # すぐには結果を出さない（余韻）→ 盤面がグレーに沈んでから結果カード
    assert pg.evaluate("getComputedStyle(document.getElementById('overlay')).display") == 'none'
    pg.evaluate("__ws.step(2500)")
    assert pg.evaluate("getComputedStyle(document.getElementById('overlay')).display") == 'flex'


# ---------- レベル設計 ----------
@test
def t_level_table_monotonic(pg):
    L = pg.evaluate("__ws.LEVELS")
    for a, b in zip(L, L[1:]):
        assert b['at'] > a['at']
        # 隙間は少ないほど難しい → 後半ほど減る。板は長いほど難しい → 後半ほど増える
        assert b['gaps'][0] <= a['gaps'][0] and b['gaps'][1] <= a['gaps'][1]
        assert b['maxW'] >= a['maxW'] and b['w4'] >= a['w4']
        assert b['lock'] >= a['lock'] and b['nail'] >= a['nail']
        assert b['grace'] <= a['grace']
    assert L[0]['tnt'] == 0 and L[0]['lock'] == 0 and L[0]['nail'] == 0, '序盤は特殊ブロックなし'


@test
def t_level_thresholds(pg):
    f = lambda n: pg.evaluate("n=>__ws.levelFor(n)", n)
    assert [f(0), f(2), f(3), f(60), f(74), f(75)] == [1, 1, 2, 9, 9, 10]
    for lv in range(2, 16):
        start = pg.evaluate("l=>__ws.levelStart(l)", lv)
        assert f(start) == lv and f(start - 1) == lv - 1, lv


@test
def t_generated_rows_match_level(pg):
    stats = pg.evaluate("""()=>{
      __ws.seed(12345);
      const L=__ws.LEVELS,out=[];
      for(let lv=1;lv<=11;lv++){
        const p=L[Math.min(lv,L.length)-1];
        let bars=0,lock=0,nail=0,tntRows=0,sand=0,bad=[];
        const N=4000;
        for(let i=0;i<N;i++){
          const r=__ws.genRowAt(lv);const cells=Array(8).fill(0);
          let t=0;
          for(const b of r){
            bars++;if(b.lock)lock++;if(b.nail)nail++;if(b.tnt)t++;
            if(b.w<1||b.w>(p.w4>0?4:p.maxW))bad.push('width '+b.w);
            if([b.lock,b.nail,b.tnt,b.prism,b.sand].filter(Boolean).length>1)bad.push('multi');if(b.sand)sand++;
            for(let c=b.col;c<b.col+b.w;c++){if(c<0||c>7)bad.push('oob');cells[c]++}
          }
          if(t>1)bad.push('tnt>1');tntRows+=t;
          const empty=cells.filter(x=>x===0).length;
          if(cells.some(x=>x>1))bad.push('overlap');
          if(empty<p.gaps[0]||empty>p.gaps[1])bad.push('gaps '+empty);
        }
        out.push({lv,lock:lock/bars,nail:nail/bars,tnt:tntRows/N,sand:sand/N,p,bad:bad.slice(0,3)});
      }
      return out;}""")
    for s in stats:
        p = s['p']
        assert not s['bad'], (s['lv'], s['bad'])
        assert abs(s['lock'] - p['lock']) < .02, (s['lv'], 'lock', s['lock'])
        assert abs(s['nail'] - p['nail']) < .02, (s['lv'], 'nail', s['nail'])
        assert abs(s['tnt'] - p['tnt']) < .03, (s['lv'], 'tnt', s['tnt'])
        if p['lock'] == 0: assert s['lock'] == 0
        if p['nail'] == 0: assert s['nail'] == 0
        if p['tnt'] == 0: assert s['tnt'] == 0
        assert s['sand'] <= p['sand'] + .02 and (p['sand'] == 0) == (s['sand'] == 0), (s['lv'], 'sand', s['sand'])


# ---------- 長時間ランダムプレイの不変条件 ----------
@test
def t_fuzz_invariants(pg):
    r = pg.evaluate("""()=>{
      const errs=[];let games=0,moves=0,maxLv=1;
      __ws.setMinRows(4);
      for(let seed=1;seed<=40;seed++){
        __ws.freeze();__ws.seed(seed);__ws.reset();__ws.run();
        // 終盤まで届くよう、ゲームごとに開始レベルをずらす
        __ws.setLines([0,3,8,14,21,29,38,48,60,75][seed%10]);
        let prevScore=0;games++;
        for(let m=0;m<400;m++){
          const s=__ws.get();
          if(s.state==='over')break;
          if(s.state!=='idle'){errs.push('not idle '+s.state);break}
          const cand=[];
          for(const b of s.bars){if(b.nail)continue;for(const d of [-3,-2,-1,1,2,3])cand.push([b.row,b.col,d])}
          // 合法手をランダムな順に全部試す
          for(let i=cand.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[cand[i],cand[j]]=[cand[j],cand[i]]}
          let done=false;
          for(const c of cand)if(__ws.move(...c)){done=true;break}
          if(!done){errs.push('idle with no legal move (hasMove='+__ws.hasMove()+')');break}
          moves++;
          const st=__ws.run();
          const g=__ws.get();
          if(!['idle','over'].includes(st))errs.push('stuck '+st);
          if(g.score<prevScore)errs.push('score decreased');prevScore=g.score;
          if(g.level!==__ws.levelFor(g.lines))errs.push('level mismatch');
          maxLv=Math.max(maxLv,g.level);
          const grid=Array.from({length:10},()=>Array(8).fill(0));
          for(const b of g.bars){
            if(b.row<0||b.row>9||b.col<0||b.col+b.w>8)errs.push('oob');
            for(let c=b.col;c<b.col+b.w;c++)grid[b.row][c]++;
          }
          if(grid.some(r=>r.some(x=>x>1)))errs.push('overlap');
          if(g.state==='idle'){
            if(grid.some(r=>r.every(x=>x>0)))errs.push('full row left');
            for(const b of g.bars){
              if(b.row===9)continue;
              let sup=false;for(let c=b.col;c<b.col+b.w;c++)if(grid[b.row+1][c])sup=true;
              if(!sup)errs.push('floating bar');
            }
            if(new Set(g.bars.map(b=>b.row)).size<4)errs.push('<4 rows while idle');
          }
          if(errs.length)break;
        }
        if(errs.length)break;
      }
      return {errs:[...new Set(errs)],games,moves,maxLv};}""")
    assert not r['errs'], r
    print(f"    fuzz: {r['games']} games, {r['moves']} moves, max level {r['maxLv']}")


@test
def t_difficulty_curve(pg):
    bot = open(HERE+'/knobs.py').read().split('BOT = open')[0]  # noqa
    js = open(HERE+'/curve.py').read().split('JS = """')[1].split('"""')[0]
    js = js.replace("let moves=0;","let moves=0,cleared=0;").replace(
        "if(!best)break;__ws.move(...best);__ws.run();",
        "if(!best)break;__ws.move(...best);__ws.run();__ws.setLines(startLines);")
    pg.evaluate("__ws.setMinRows(4)")
    L = pg.evaluate("__ws.LEVELS")
    surv = {}
    for i in (0, len(L) - 1):
        rs = [pg.evaluate(js, [L[i]['at'], 900 + k, 150]) for k in range(12)]
        surv[i + 1] = sum(r['moves'] for r in rs) / len(rs)
    print(f"    curve: Lv1 {surv[1]:.0f}手 / Lv{len(L)} {surv[len(L)]:.0f}手 (上限150)")
    assert surv[1] >= 140, surv
    assert surv[1] - surv[len(L)] >= 30, surv


# ---------- 新要素 ----------
@test
def t_prism_clears_same_color(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 1, 'prism': True, 'color': 2}, {'row': 9, 'col': 1, 'w': 3, 'color': 0}, {'row': 9, 'col': 5, 'w': 3, 'color': 1},
               {'row': 8, 'col': 0, 'w': 2, 'color': 2}, {'row': 8, 'col': 5, 'w': 3, 'color': 4},
               {'row': 7, 'col': 6, 'w': 1, 'color': 2, 'lock': True},      # 同色は鍵付きでも割れる
               {'row': 8, 'col': 3, 'w': 1, 'color': 5}])
    assert move(pg, 8, 3, 1)
    s = get(pg)
    assert not any(b['color'] == 2 and b['w'] in (1, 2) and b['row'] < 9 for b in s['bars'] if b['row'] <= 8 and b['col'] in (0, 6) and b['w'] != 3), s['bars']
    w3 = [b for b in s['bars'] if b['w'] == 3]
    assert len(w3) == 1 and w3[0]['color'] == 4, s['bars']   # 違う色(4)の板は残る
    assert s['score'] == 100 + 2 * 50, s['score']           # 列100 + 同色2枚×50


@test
def t_gauge_and_break(pg):
    setup(pg, CLEAR)
    move(pg, 8, 6, -2)
    assert get(pg)['gauge'] == 10
    setup(pg, [{'row': r, 'col': 0, 'w': 1} for r in range(5, 10)] + [{'row': 9, 'col': 3, 'w': 2}])
    assert pg.evaluate("__ws.tool('break',7,3)") is False      # ゲージ不足
    pg.evaluate("__ws.setGauge(100)")
    assert pg.evaluate("__ws.tool('break',7,3)") is True
    pg.evaluate("__ws.run()")
    s = get(pg)
    assert s['gauge'] == 0 and s['score'] == 60, s           # 行6〜8の3枚 ×20
    rows = sorted(b['row'] for b in s['bars'] if b['col'] == 0)
    assert rows == [8, 9], rows                               # 行5の板が落ちてくる（押し上げなし）


@test
def t_rank_and_skins(pg):
    f = lambda x: pg.evaluate("x=>__ws.rankFor(x)", x)
    assert [f(0), f(2999), f(3000), f(10000), f(200000), f(10**7)] == [0, 0, 1, 2, 6, 6]
    pg.evaluate("__ws.setXp(0)")
    pg.click('#brank')
    btns = pg.locator('#skinlist button')
    assert btns.count() == 7
    assert btns.nth(0).is_enabled() and not btns.nth(1).is_enabled()
    pg.evaluate("__ws.setXp(10000)")
    assert pg.locator('#skinlist button').nth(2).is_enabled()
    pg.locator('#skinlist button').nth(2).click()
    assert get(pg)['skin'] == 'sakura'
    pg.click('#bskclose')
    # ゲームオーバーで経験値（＝スコア）が加算される
    pg.evaluate("__ws.setXp(0)")
    col = [{'row': r, 'col': 0, 'w': 1} for r in range(10)]
    setup(pg, col + [{'row': 9, 'col': 2, 'w': 1}])
    pg.evaluate("__ws.setScore(500)")
    move(pg, 9, 2, 1)
    assert get(pg)['state'] == 'over' and get(pg)['xp'] == 500, get(pg)['xp']
    pg.evaluate("__ws.setSkin('crystal');__ws.setXp(0)")


@test
def t_tap_tolerance(pg):
    setup(pg, [{'row': 9, 'col': 2, 'w': 1}, {'row': 9, 'col': 5, 'w': 1}])
    pg.evaluate("__ws.freeze(false)")
    bb = pg.locator('#board').bounding_box(); cell = bb['width'] / 8
    x, y = bb['x'] + cell * 3.2, bb['y'] + cell * 9.5          # 板の右隣の空きマスを指でタップ
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + cell * 1.1, y, steps=5); pg.mouse.up()
    pg.wait_for_timeout(1500)
    s = get(pg)
    # つかめていれば col3 に移動し、押し上げ後に最下段の隙間へ落ちる
    assert any(b['col'] == 3 and b['w'] == 1 for b in s['bars']) and not any(b['col'] == 2 and b['w'] == 1 for b in s['bars']), s['bars']


@test
def t_combo_ui_and_milestone(pg):
    setup(pg, CLEAR, streak=(4, 1))
    move(pg, 8, 6, -2)
    s = get(pg)
    assert s['streak'] == 5 and s['score'] == 300, s          # ×(1+0.5×4)
    assert s['gauge'] == 10 + 8 + 10, s['gauge']              # 1列10 + COMBO×2 + 節目(5)ボーナス10
    txt = pg.inner_text('#streak')
    assert 'COMBO' in txt and '5' in txt and '×3.5' in txt, txt
    assert pg.locator('#streak .gr i').count() == 4           # Lv1の猶予は4手分の●
    setup(pg, NOCLEAR, streak=(1, 0)); move(pg, 9, 0, 1)
    assert get(pg)['streak'] == 0 and 'on' not in pg.get_attribute('#streak', 'class')


@test
def t_sand_extends_grace(pg):
    # Lv5（猶予3）で砂時計を含む列を割ると、猶予が3+1=4になる
    bars = [{'row': 9, 'col': 0, 'w': 1, 'sand': True}, {'row': 9, 'col': 1, 'w': 3}, {'row': 9, 'col': 5, 'w': 3},
            {'row': 8, 'col': 2, 'w': 1}, {'row': 8, 'col': 0, 'w': 1}]
    setup(pg, bars, lines=21, streak=(2, 0))
    assert move(pg, 8, 2, 2)                     # 隙間(col4)の上へ → 落ちて最下段がそろう
    s = get(pg)
    assert s['streak'] == 3 and s['graceLeft'] == 4, (s['streak'], s['graceLeft'])
    # 上限は5
    setup(pg, bars, lines=21, streak=(2, 5))
    move(pg, 8, 2, 2)
    assert get(pg)['graceLeft'] == 5


@test
def t_combo_end_and_layers_logic(pg):
    setup(pg, NOCLEAR, streak=(5, 0))
    move(pg, 9, 0, 1)
    s = get(pg)
    assert s['streak'] == 0


@test
def t_heat_extra_push(pg):
    # GREAT（5手に1回）で、あと少しで溜まる状態 → 割る手のあと2行せり上がる。予告も出る
    setup(pg, CLEAR, streak=(6, 1))
    pg.evaluate("__ws.setHeat(0.9)")
    pg.evaluate("__ws.setStreak(6,1)")
    assert '2行' in pg.inner_text('#nextwarn'), pg.inner_text('#nextwarn')
    pg.evaluate("__ws.move(8,6,-2)")
    tr = pg.evaluate("__ws.trace()")
    s = get(pg)
    assert s['streak'] == 7 and abs(s['heat'] - 0.1) < 1e-6, s
    assert len([x for x in tr if x.startswith('rise')]) == 2, tr
    assert s['score'] == round(100 * (1 + .5 * 6) * 1.5), s['score']     # GREAT の倍率×1.5


@test
def t_heat_resets_on_break(pg):
    setup(pg, NOCLEAR, streak=(6, 0))
    pg.evaluate("__ws.setHeat(0.6)")
    move(pg, 9, 0, 1)
    s = get(pg)
    assert s['streak'] == 0 and s['heat'] == 0 and s['tier'] == 0, s


@test
def t_pressure_after_final_level(pg):
    # Lv16（最終段階+7）は基本のせり上がりが毎手+1行
    setup(pg, NOCLEAR, lines=60 + 15 * 7)
    assert get(pg)['level'] == 16
    pg.evaluate("__ws.move(9,0,1)")
    tr = pg.evaluate("__ws.trace()")
    assert len([x for x in tr if x.startswith('rise')]) >= 2, tr


@test
def t_auto_rise_to_min_rows(pg):
    # 最低4行：割って盤面が減ったら、手番なしで4行までせり上がる。COMBOの猶予は減らない
    setup(pg, CLEAR, streak=(2, 1))
    pg.evaluate("__ws.setMinRows(4)")
    pg.evaluate("__ws.move(8,6,-2)")
    tr = pg.evaluate("__ws.trace()")
    s = get(pg)
    assert len({b['row'] for b in s['bars']}) >= 4, s['bars']
    assert len([x for x in tr if x.startswith('rise')]) >= 3, tr      # 手番の1行＋自動で2行以上
    assert s['streak'] == 3 and s['graceLeft'] == 4, s                # 割った手のぶんだけ。猶予は満タンのまま
    # 割れない手：自動せり上がりがあっても猶予は1しか減らない
    setup(pg, NOCLEAR, streak=(3, 4))
    pg.evaluate("__ws.setMinRows(4)")
    pg.evaluate("__ws.move(9,0,1)"); pg.evaluate("__ws.run()")
    s = get(pg)
    assert s['streak'] == 3 and s['graceLeft'] == 3, s
    pg.evaluate("__ws.setMinRows(2)")


@test
def t_start_rows(pg):
    pg.evaluate("__ws.setMinRows(4);__ws.freeze();__ws.reset();__ws.run()")
    assert len({b['row'] for b in get(pg)['bars']}) >= 4
    pg.evaluate("__ws.setMinRows(2)")


# ---------- フィーバーモード ----------
def fsetup(pg, bars, nxt=NEXT):
    pg.evaluate("""([bars,nxt])=>{__ws.setMinRows(2);__ws.freeze();__ws.setMode('fever');__ws.seed(7);__ws.reset();__ws.run();
      __ws.setBars(bars);__ws.setNext(nxt);}""", [bars, nxt])


@test
def t_fever_rise_by_time_not_by_move(pg):
    fsetup(pg, NOCLEAR + [{'row': 8, 'col': 0, 'w': 1}])
    assert move(pg, 9, 0, 1) is not None
    s = get(pg)
    assert not any(b['row'] == 7 for b in s['bars']), s['bars']          # 手番では上がらない
    iv = pg.evaluate("__ws.FEVER.riseEvery(1)")
    pg.evaluate(f"__ws.step({iv + 100})"); pg.evaluate("__ws.run()")
    assert any(b['row'] == 7 for b in get(pg)['bars']), get(pg)['bars']  # 時間で上がる
    pg.evaluate("__ws.setMode('classic')")


@test
def t_fever_has_no_combo(pg):
    # フィーバーモードにはCOMBOがない：割っても増えず、表示も出ない
    fsetup(pg, CLEAR)
    move(pg, 8, 6, -2)
    s = get(pg)
    assert s['lines'] == 1 and s['streak'] == 0 and s['tier'] == 0, s
    assert 'on' not in (pg.get_attribute('#streak', 'class') or '')
    assert s['score'] == 100, s['score']
    pg.evaluate("__ws.setMode('classic')")


@test
def t_fever_mode_fever(pg):
    # ゲージ満タンでフィーバー：せり上がりがゆっくり、得点×3、割ると上下の行も砕ける、割ると延長
    fsetup(pg, [{'row': 9, 'col': 0, 'w': 4}, {'row': 9, 'col': 5, 'w': 3}, {'row': 8, 'col': 6, 'w': 1},
                {'row': 8, 'col': 0, 'w': 1}, {'row': 7, 'col': 0, 'w': 2}])
    pg.evaluate("__ws.startFever()")
    f = pg.evaluate("__ws.fever()"); assert f['feverOn']
    rc = f['riseClock']; pg.evaluate("__ws.step(2400)")
    d = pg.evaluate("__ws.fever()")['riseClock'] - rc
    assert 900 < d < 1100, d                                              # 2.4倍ゆっくり
    t0 = pg.evaluate("__ws.fever()")['feverT']
    move(pg, 8, 6, -2)
    s = get(pg)
    assert s['score'] == (100 + 50) * 3, s['score']                        # (列100＋上の行の板1枚50) ×3
    assert pg.evaluate("__ws.fever()")['feverT'] > t0, '割ると延長'
    pg.evaluate("__ws.step(20000)")
    assert not pg.evaluate("__ws.fever()")['feverOn']
    pg.evaluate("__ws.setMode('classic')")


@test
def t_fever_gauge_triggers(pg):
    fsetup(pg, CLEAR)
    pg.evaluate("__ws.setGauge(95)")
    move(pg, 8, 6, -2)
    assert pg.evaluate("__ws.fever()")['feverOn']
    pg.evaluate("__ws.setMode('classic')")


@test
def t_fever_bomb_from_double(pg):
    # 2列同時に割ると、次の行に爆弾ガラスが入る
    fsetup(pg, [{'row': 9, 'col': 0, 'w': 3}, {'row': 9, 'col': 4, 'w': 4}, {'row': 8, 'col': 0, 'w': 3}, {'row': 8, 'col': 4, 'w': 4},
                {'row': 7, 'col': 3, 'w': 1}, {'row': 6, 'col': 3, 'w': 1}, {'row': 7, 'col': 0, 'w': 1}])
    pg.evaluate("__ws.setGauge(0)")
    pg.evaluate("__ws.move(7,0,1)"); pg.evaluate("__ws.run()")
    assert pg.evaluate("__ws.fever()")['bombQueue'] >= 1 or any(r['tnt'] for r in get(pg)['next'])
    pg.evaluate("__ws.setMode('classic')")


@test
def t_fever_sand_delays_rise(pg):
    fsetup(pg, [{'row': 9, 'col': 0, 'w': 1, 'sand': True}, {'row': 9, 'col': 1, 'w': 3}, {'row': 9, 'col': 5, 'w': 3},
                {'row': 8, 'col': 2, 'w': 1}, {'row': 8, 'col': 0, 'w': 1}])
    rc = pg.evaluate("__ws.fever()")['riseClock']
    move(pg, 8, 2, 2)
    assert pg.evaluate("__ws.fever()")['riseClock'] < rc - 1500           # 3秒戻る（割る演出の間に少し進む）
    pg.evaluate("__ws.setMode('classic')")


@test
def t_mode_button_and_best_per_mode(pg):
    pg.evaluate("__ws.clearSave('classic');__ws.clearSave('fever');__ws.setMode('classic')")
    pg.evaluate("localStorage.setItem('woodslide-best','111');localStorage.setItem('glassslide-best-fever','222')")
    if pg.is_visible('#ob'): pg.click('#ob')
    pg.click('#bmode')
    assert pg.evaluate("__ws.fever()")['mode'] == 'fever' and pg.inner_text('#best') == '222'
    assert pg.is_visible('#fevergauge') and not pg.is_visible('#bbreak') and pg.is_visible('#risetxt')
    pg.click('#bmode')
    assert pg.evaluate("__ws.fever()")['mode'] == 'classic' and pg.inner_text('#best') == '111'
    assert pg.is_visible('#bbreak') and not pg.is_visible('#fevergauge')
    pg.evaluate("localStorage.removeItem('woodslide-best');localStorage.removeItem('glassslide-best-fever');localStorage.removeItem('glassslide-mode')")


@test
def t_ending_sequence(pg):
    pg.evaluate("localStorage.removeItem('woodslide-best')")
    col = [{'row': r, 'col': 0, 'w': 1} for r in range(10)]
    setup(pg, col + [{'row': 9, 'col': 2, 'w': 1}])
    pg.evaluate("__ws.setScore(12345)")
    pg.evaluate("__ws.freeze(false)")
    pg.evaluate("__ws.move(9,2,1)")
    pg.wait_for_timeout(1200)
    assert get(pg)['state'] == 'over' and not pg.is_visible('#oscore')
    pg.wait_for_timeout(4200)
    assert pg.inner_text('#oscore') == '12,345', pg.inner_text('#oscore')
    assert 'on' in pg.get_attribute('#onb', 'class')                    # ベスト更新
    pg.click('#ob')
    assert get(pg)['state'] != 'over'


# ---------- 自動セーブ・誤操作対策 ----------
@test
def t_autosave_resume_classic(pg):
    pg.evaluate("localStorage.removeItem('glassslide-mode')")
    setup(pg, NOCLEAR + [{'row': 8, 'col': 0, 'w': 1}], streak=(2, 3))
    pg.evaluate("__ws.setScore(777)")
    move(pg, 9, 4, 1)
    before = get(pg)
    pg.evaluate("__ws.saveGame()")
    pg.reload(); pg.wait_for_timeout(600)
    after = get(pg)
    assert after['bars'] == before['bars'] and after['score'] == 777 and after['streak'] == before['streak'], (before, after)
    assert after['state'] == 'idle'
    pg.evaluate("__ws.clearSave('classic')")


@test
def t_autosave_resume_fever(pg):
    pg.evaluate("__ws.freeze();__ws.setMinRows(4);__ws.setMode('fever');__ws.run()")
    pg.evaluate("__ws.step(7000)"); pg.evaluate("__ws.run()")
    el = pg.evaluate("__ws.fever()")['elapsed']
    pg.evaluate("__ws.saveGame()")
    pg.evaluate("localStorage.setItem('glassslide-mode','fever')")
    pg.reload(); pg.wait_for_timeout(800)
    f = pg.evaluate("__ws.fever()")
    assert f['mode'] == 'fever' and abs(f['elapsed'] - el) < 50, (f, el)
    assert pg.evaluate("__ws.isPaused()") and pg.is_visible('#pause')
    pg.wait_for_timeout(600)
    assert abs(pg.evaluate("__ws.fever()")['elapsed'] - el) < 50          # 一時停止中は時間が進まない
    pg.click('#pause')
    assert not pg.evaluate("__ws.isPaused()")
    pg.evaluate("localStorage.removeItem('glassslide-mode');__ws.clearSave('fever');__ws.setMode('classic')")


@test
def t_restart_confirm_dialog(pg):
    setup(pg, NOCLEAR)
    if pg.is_visible('#ob'): pg.click('#ob')
    pg.evaluate("__ws.setScore(500)")
    pg.click('#brs')
    assert pg.is_visible('#confirm') and get(pg)['score'] == 500
    pg.click('#cfno')
    assert not pg.is_visible('#confirm') and get(pg)['score'] == 500     # キャンセルでそのまま
    pg.click('#brs'); pg.click('#cfyes')
    assert not pg.is_visible('#confirm') and get(pg)['score'] == 0       # 確定でリセット
    pg.click('#brs')
    assert not pg.is_visible('#confirm')                                  # スコア0ならダイアログなしで即リセット


@test
def t_removed_items(pg):
    for sel in ['#bham', '#bbolt', '#bundo', '#bcont', '#coins']:
        assert pg.locator(sel).count() == 0, sel
    assert pg.locator('#bbreak').count() == 1


# ---------- 音 ----------
@test
def t_audio(pg):
    pg.evaluate("__ws.freeze(false)"); pg.click('#ob' if pg.is_visible('#ob') else '#brs')   # 最初のタップで音を有効化（ゲーム開始状態）
    pg.wait_for_timeout(2500)
    a = pg.evaluate("__ws.audio()")
    need = sorted(['bgm', 'bgm_l1', 'bgm_l2', 'bgm_l3', 'boom', 'crack0', 'crack1', 'crack2', 'gameover', 'land0', 'land1', 'land2', 'levelup',
            'nail', 'pluck', 'push', 'slide0', 'slide1', 'slide2', 'unlock', 'charge', 'prism'])
    assert a['loaded'] == need, a['loaded']
    assert a['ctx'] == 'running' and a['bgmOn'] and a['bgmGain'] > .1, a
    assert a['layers'] == [0, 0, 0], a
    setup(pg, CLEAR, streak=(2, 1)); pg.evaluate("__ws.freeze(false)")
    pg.evaluate("__ws.move(8,6,-2)"); pg.wait_for_timeout(1800)
    l = pg.evaluate("__ws.audio()")['layers']
    assert l[0] > .5 and l[1] == 0 and l[2] == 0, l          # COMBO 3（NICE）で1層目だけ重なる
    pg.evaluate("__ws.clearAudioLog()")
    # TNT・鍵・連鎖・レベルアップ・着地・押し上げを1手で起こす
    setup(pg, [{'row': 9, 'col': 0, 'w': 1, 'tnt': True}, {'row': 9, 'col': 1, 'w': 3}, {'row': 9, 'col': 5, 'w': 3},
               {'row': 8, 'col': 0, 'w': 2, 'lock': True}, {'row': 8, 'col': 2, 'w': 1}, {'row': 8, 'col': 6, 'w': 1}],
          lines=2)
    pg.evaluate("__ws.freeze(false)")
    bb = pg.locator('#board').bounding_box(); cell = bb['width'] / 8
    x, y = bb['x'] + cell * 2.5, bb['y'] + cell * 8.5
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + cell * 2.1, y, steps=5); pg.mouse.up()
    pg.wait_for_timeout(3000)
    log = pg.evaluate("__ws.audio()")['log']
    for k in ['slide', 'crack', 'boom', 'pluck', 'levelup', 'land', 'push']:
        assert log.get(k), (k, log)
    # 釘付け板を触る
    setup(pg, [{'row': 9, 'col': 0, 'w': 2, 'nail': True}, {'row': 9, 'col': 4, 'w': 2}])
    pg.evaluate("__ws.freeze(false)")
    pg.mouse.click(bb['x'] + cell * .5, bb['y'] + cell * 9.5)
    assert pg.evaluate("__ws.audio()")['log'].get('nail')
    # 鍵が外れる音
    pg.evaluate("__ws.clearAudioLog()")
    setup(pg, [{'row': 9, 'col': 0, 'w': 4, 'lock': True}, {'row': 9, 'col': 5, 'w': 3}, {'row': 8, 'col': 7, 'w': 1}])
    pg.evaluate("__ws.move(8,7,-3)"); pg.evaluate("__ws.run()")
    assert pg.evaluate("__ws.audio()")['log'].get('unlock')
    # BGM / 効果音ボタン
    pg.click('#bbgm'); pg.wait_for_timeout(1200)
    assert pg.evaluate("__ws.audio()")['bgmGain'] < .02
    pg.click('#bbgm'); pg.click('#bse')
    assert pg.inner_text('#bse') == '🔇'
    pg.click('#bse')


# ---------- 実際の操作（ドラッグ） ----------
@test
def t_ui_drag(pg):
    setup(pg, [{'row': 9, 'col': 0, 'w': 1}, {'row': 9, 'col': 2, 'w': 1}, {'row': 9, 'col': 6, 'w': 2}])
    pg.evaluate("__ws.freeze(false)")
    bb = pg.locator('#board').bounding_box()
    cell = bb['width'] / 8
    x, y = bb['x'] + cell * .5, bb['y'] + cell * 9.5
    pg.mouse.move(x, y); pg.mouse.down()
    pg.mouse.move(x + cell * 5, y, steps=6); pg.mouse.up()   # 5マス右へ → 隣の板で止まる
    pg.wait_for_timeout(1500)
    s = get(pg)
    assert s['state'] == 'idle', s['state']
    # 1マス右で止まる。押し上げ後、他の2本は新しい最下段の隙間へ落ちる
    assert bars_at(s, 8) == [(1, 1)], s['bars']
    assert bars_at(s, 9) == [(0, 2), (2, 1), (4, 2), (6, 2)], s['bars']


@test
def t_english(pg):
    """英語にすると、画面のどこにも日本語が残らない（言語ボタンの「日本語」を除く）"""
    ja = r"""()=>{const J=/[ぁ-んァ-ヶ一-龠、。（）「」]/,out=[];
      const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      while(w.nextNode()){const e=w.currentNode.parentElement;if(J.test(w.currentNode.data)&&e.checkVisibility({opacityProperty:true,visibilityProperty:true})&&!e.closest('[lang=ja],script,style,#blang,#rklist'))out.push(w.currentNode.data)}
      for(const e of document.querySelectorAll('[aria-label],[placeholder],[title]'))for(const a of ['aria-label','placeholder','title'])if(e.id!=='blang'&&J.test(e.getAttribute(a)||''))out.push(e.getAttribute(a));
      return out}"""
    vis = "()=>document.getElementById('brs').innerText.trim()"
    assert pg.evaluate(vis) == '最初から'
    pg.click('#blang')
    try:
        assert pg.evaluate(vis) == 'Restart' and pg.evaluate("document.documentElement.lang") == 'en'
        assert pg.evaluate("[...__ws.LEVELS.filter(l=>l.intro),...__ws.RANKS,...__ws.SKINS].every(o=>o.en)")
        for m in ('classic', 'fever'):
            (setup if m == 'classic' else fsetup)(pg, [{'row': r, 'col': 0, 'w': 1} for r in range(10)] + [{'row': 9, 'col': 2, 'w': 1}])
            assert pg.evaluate(ja) == [], (m, pg.evaluate(ja))
        setup(pg, [{'row': r, 'col': 0, 'w': 1} for r in range(10)] + [{'row': 9, 'col': 2, 'w': 1}])
        pg.evaluate("__ws.setStreak(12,2)")
        pg.evaluate("__ws.freeze(false)")
        pg.evaluate("__ws.move(9,2,1)")
        pg.wait_for_timeout(5500)
        assert get(pg)['state'] == 'over' and pg.is_visible('#oscore')
        assert pg.evaluate(ja) == [], pg.evaluate(ja)
    finally:
        pg.evaluate("document.getElementById('blang').click()")
    assert pg.evaluate(vis) == '最初から'


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={'width': 400, 'height': 860}, locale='ja-JP')
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
        pg.goto(PAGE)
        pg.wait_for_timeout(500)
        failed = 0
        for fn in results:
            try:
                fn(pg)
                print(f'PASS {fn.__name__}')
            except Exception:
                failed += 1
                print(f'FAIL {fn.__name__}')
                traceback.print_exc(limit=1)
        if errors:
            failed += 1
            print('CONSOLE ERRORS:', errors)
        print(f'\n{len(results) - failed}/{len(results)} passed')
        browser.close()
        sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
