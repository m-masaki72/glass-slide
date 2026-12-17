"""COMBOのつながりやすさを計測する。レベル固定、COMBO狙いのAI（割れる手を優先、なければ安全な手）。"""
import sys, json, time
from playwright.sync_api import sync_playwright
JS = r"""(cfg)=>{
  if(cfg.tune&&cfg.tune.minRows)__ws.setMinRows(cfg.tune.minRows);const TR0=__ws.TIERS.map(t=>t.rate);if(cfg.tune&&cfg.tune.rates)cfg.tune.rates.forEach((r,i)=>__ws.TIERS[i].rate=r);const L=__ws.LEVELS,li=cfg.lv-1,orig=JSON.stringify(L[li]);Object.assign(L[li],cfg.over||{});
  const at=L[li].at;let turns=0,clearTurns=0,optTurns=0,deaths=0,moves=0;const breaks=[];let maxS=0;const chains=[];
  for(let g=0;g<cfg.games;g++){
    __ws.freeze();__ws.seed(1000+g);__ws.reset();__ws.run();__ws.setLines(at);
    let prevS=0;
    for(let m=0;m<cfg.moves;m++){
      const s0=__ws.get();if(s0.state==='over'){deaths++;break}
      const snap=__ws.snapshot();let best=null,bv=-1e9,anyClear=false;
      for(const b of s0.bars){if(b.nail)continue;for(let d=-4;d<=4;d++){if(!d)continue;
        if(!__ws.move(b.row,b.col,d))continue;__ws.run();const r=__ws.get();
        const cl=r.lines-s0.lines,over=r.state==='over';
        const top=r.bars.length?Math.min(...r.bars.map(x=>x.row)):10;
        if(cl>0&&!over)anyClear=true;
        const v=(over?-1e6:0)+(cl>0?1000+cl*50+r.maxChain*30:0)+top*10-r.bars.length;
        if(v>bv){bv=v;best=[b.row,b.col,d]}
        __ws.restore(snap);}}
      if(!best){deaths++;break}
      turns++;if(anyClear)optTurns++;
      const L0=__ws.get().lines;__ws.move(...best);__ws.run();const r=__ws.get();
      if(r.lines>L0)clearTurns++;
      if(r.streak===0&&prevS>0)breaks.push(prevS);
      maxS=Math.max(maxS,r.streak);prevS=r.streak;
      __ws.setLines(at);moves++;
      if(r.state==='over'){deaths++;break}
    }
    if(prevS>0)breaks.push(prevS);
  }
  L[li]=JSON.parse(orig);TR0.forEach((r,i)=>__ws.TIERS[i].rate=r);
  const avg=breaks.length?breaks.reduce((a,b)=>a+b,0)/breaks.length:0;
  const p=k=>breaks.filter(x=>x>=k).length/Math.max(1,breaks.length);
  return {turns,opt:optTurns/turns,clear:clearTurns/turns,avgStreak:avg,p5:p(5),p10:p(10),maxS,deaths,games:cfg.games,movesPerGame:moves/cfg.games};
}"""
def main():
    cfgs = json.loads(sys.argv[1]); games = int(sys.argv[2]); mv = int(sys.argv[3])
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(); pg.goto('http://127.0.0.1:8765/index.html'); pg.wait_for_timeout(400)
        for c in cfgs:
            name, lv, over = c[:3]; tune = c[3] if len(c) > 3 else {}
            t = time.time()
            r = pg.evaluate(JS, {'lv': lv, 'over': over, 'games': games, 'moves': mv, 'tune': tune})
            print(f"{name:22s} 割れる手がある {r['opt']*100:4.0f}% | 実際に割った {r['clear']*100:4.0f}% | COMBO平均 {r['avgStreak']:4.1f} 5以上 {r['p5']*100:3.0f}% 10以上 {r['p10']*100:3.0f}% 最大 {r['maxS']:2d} | 死亡 {r['deaths']}/{r['games']} 生存 {r['movesPerGame']:5.1f}手 ({time.time()-t:.0f}s)", flush=True)
        b.close()
main()
