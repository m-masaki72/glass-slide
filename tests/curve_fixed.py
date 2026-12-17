"""先読み1手の簡易AIで、開始レベル別の生存手数と消去列数を測る（難易度曲線の確認）。"""
import pathlib
HERE=str(pathlib.Path(__file__).resolve().parent)
SRC_URI=(pathlib.Path(HERE).parent/"src"/"index.html").as_uri()
from playwright.sync_api import sync_playwright
JS = """([startLines,seed,cap])=>{
  __ws.freeze();__ws.seed(seed);__ws.reset();__ws.run();__ws.setLines(startLines);
  let moves=0,cleared=0;
  for(;moves<cap;moves++){
    const g=__ws.get();if(g.state==='over')break;
    const snap=__ws.snapshot();let best=null,bs=-1e9;
    for(const b of g.bars){if(b.nail)continue;for(const d of [-4,-3,-2,-1,1,2,3,4]){
      if(!__ws.move(b.row,b.col,d))continue;__ws.run();const r=__ws.get();
      const top=r.bars.length?Math.min(...r.bars.map(x=>x.row)):10;
      const v=(r.state==='over'?-1e6:0)+(r.lines-g.lines)*1000+top*10-r.bars.length;
      if(v>bs){bs=v;best=[b.row,b.col,d]}
      __ws.restore(snap);}}
    if(!best)break;const L0=__ws.get().lines;__ws.move(...best);__ws.run();cleared+=__ws.get().lines-L0;__ws.setLines(startLines);
  }
  const g=__ws.get();return {moves,lines:cleared,level:g.level,over:g.state==='over'};}"""
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto(SRC_URI); pg.wait_for_timeout(300)
    for lv, start in [(1,0),(2,3),(3,8),(4,14),(5,21),(6,29),(7,38),(8,48),(9,60)]:
        rs = [pg.evaluate(JS, [start, seed, 200]) for seed in range(1,7)]
        surv = sum(r['moves'] for r in rs)/len(rs); died = sum(r['over'] for r in rs)
        rate = sum(r['lines'] for r in rs)/max(1,sum(r['moves'] for r in rs))
        print(f"開始Lv{lv}: 平均生存 {surv:5.1f}手 (上限200), 6戦中{died}回ゲームオーバー, 1手あたり消去 {rate:.2f}列")
    b.close()
