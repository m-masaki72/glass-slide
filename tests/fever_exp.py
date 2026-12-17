"""フィーバーモードの計測：AIが1手ごとに think ms 考える（その間も時間が進む）として、生存時間などを測る。"""
import sys, json, statistics as st
from playwright.sync_api import sync_playwright
JS = r"""(cfg)=>{
  const out=[];const F0=JSON.stringify(__ws.FEVER);Object.assign(__ws.FEVER,cfg.tune||{});
  for(let g=0;g<cfg.games;g++){
    __ws.freeze();__ws.setMinRows(4);__ws.setMode('fever');__ws.seed(5000+g);__ws.freeze();__ws.reset();__ws.run();
    let moves=0,fevers=0,maxS=0,wasF=false,fMs=0,lastE=0;
    while(moves<cfg.cap){
      __ws.step(cfg.think);__ws.run();
      let s0=__ws.get();if(s0.state==='over')break;
      const f=__ws.fever();if(f.feverOn&&!wasF)fevers++;if(f.feverOn||wasF)fMs+=f.elapsed-lastE;lastE=f.elapsed;wasF=f.feverOn;
      if(f.elapsed>cfg.maxMs)break;
      const snap=__ws.snapshot();let best=null,bv=-1e9;
      for(const b of s0.bars){if(b.nail)continue;for(let d=-4;d<=4;d++){if(!d||!__ws.move(b.row,b.col,d))continue;__ws.run();const r=__ws.get();
        const cl=r.lines-s0.lines,top=r.bars.length?Math.min(...r.bars.map(x=>x.row)):10;
        const v=(r.state==='over'?-1e6:0)+(cl>0?1000+cl*80:0)+top*25-r.bars.length;
        if(v>bv){bv=v;best=[b.row,b.col,d]}__ws.restore(snap)}}
      if(!best)continue;
      __ws.move(...best);__ws.run();moves++;maxS=Math.max(maxS,__ws.get().streak);
      if(__ws.get().state==='over')break;
    }
    const f=__ws.fever();const g2=__ws.get();
    out.push({fr:fMs/Math.max(1,f.elapsed),sec:f.elapsed/1000,level:f.level,score:g2.score,fevers,maxS,moves,over:g2.state==='over'});
  }
  Object.assign(__ws.FEVER,JSON.parse(F0));return out;}"""
cfgs = json.loads(sys.argv[1]); games = int(sys.argv[2])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto('http://127.0.0.1:8765/index.html'); pg.wait_for_timeout(400)
    for c in cfgs:
        name, think = c[:2]; tune = c[2] if len(c) > 2 else {}
        r = pg.evaluate(JS, {'games': games, 'cap': 2000, 'think': think, 'maxMs': 900000, 'tune': tune})
        t = sorted(x['sec'] for x in r); q = lambda f: t[min(len(t)-1, int(f*len(t)))]
        print(f"{name:16s} 生存 中央{q(.5)/60:4.1f}分 90%{q(.9)/60:4.1f}分 最長{t[-1]/60:4.1f}分 | 到達Lv中央 {st.median(x['level'] for x in r):.0f} | フィーバー回数 中央{st.median(x['fevers'] for x in r):.0f} | 最大COMBO中央 {st.median(x['maxS'] for x in r):.0f} | フィーバー中の時間 {st.median(x['fr'] for x in r)*100:.0f}%", flush=True)
    b.close()
