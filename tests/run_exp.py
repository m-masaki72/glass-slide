"""Lv1から通しで遊ばせ、ゲームの長さ（手数・到達レベル）を測る。AIはCOMBO狙い（割れる手を優先、危険な手は避ける）。"""
import sys, json, statistics as st
from playwright.sync_api import sync_playwright
JS = r"""(cfg)=>{
  if(cfg.pressure!==undefined)__ws.setPressure(cfg.pressure);if(cfg.minRows)__ws.setMinRows(cfg.minRows);
  const out=[];
  for(let g=0;g<cfg.games;g++){
    __ws.freeze();__ws.seed(3000+g);__ws.reset();__ws.run();
    let m=0,maxS=0;
    for(;m<cfg.cap;m++){
      const s0=__ws.get();if(s0.state==='over')break;
      const snap=__ws.snapshot();let best=null,bv=-1e9;
      for(const b of s0.bars){if(b.nail)continue;for(let d=-4;d<=4;d++){if(!d||!__ws.move(b.row,b.col,d))continue;__ws.run();const r=__ws.get();
        const cl=r.lines-s0.lines,over=r.state==='over',top=r.bars.length?Math.min(...r.bars.map(x=>x.row)):10;
        const v=(over?-1e6:0)+(cl>0?1000+cl*50:0)+top*25-r.bars.length;
        if(v>bv){bv=v;best=[b.row,b.col,d]}__ws.restore(snap)}}
      if(!best)break;__ws.move(...best);__ws.run();maxS=Math.max(maxS,__ws.get().streak);
    }
    const g2=__ws.get();out.push({moves:m,level:g2.level,lines:g2.lines,score:g2.score,over:g2.state==='over',maxS});
  }
  return out;}"""
cfgs = json.loads(sys.argv[1]); games = int(sys.argv[2]); cap = int(sys.argv[3]); sec = float(sys.argv[4]) if len(sys.argv) > 4 else 3.5
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto('http://127.0.0.1:8765/index.html'); pg.wait_for_timeout(400)
    for c in cfgs:
        name, pr = c[:2]; mr = c[2] if len(c) > 2 else 2
        r = pg.evaluate(JS, {'games': games, 'cap': cap, 'pressure': pr, 'minRows': mr})
        mv = sorted(x['moves'] for x in r); q = lambda f: mv[min(len(mv)-1, int(f*len(mv)))]
        print(f"{name:14s} 手数 中央{q(.5):4d} 90%{q(.9):4d} 最長{mv[-1]:4d}（約{q(.5)*sec/60:.1f}分 / {q(.9)*sec/60:.1f}分 / {mv[-1]*sec/60:.1f}分） 到達Lv中央 {st.median(x['level'] for x in r):.0f} 最高 {max(x['level'] for x in r)}  上限到達 {sum(not x['over'] for x in r)}/{len(r)}  最大COMBO中央 {st.median(x['maxS'] for x in r):.0f}", flush=True)
    b.close()
