"""難易度パラメータを1つずつ変えて、レベル1固定で簡易AIの生存手数を測る。"""
import pathlib
HERE=str(pathlib.Path(__file__).resolve().parent)
SRC_URI=(pathlib.Path(HERE).parent/"src"/"index.html").as_uri()
import sys, json, time
from playwright.sync_api import sync_playwright
BOT = open(HERE+'/curve.py').read().split('JS = """')[1].split('"""')[0]
BOT = BOT.replace("let moves=0;","let moves=0,cleared=0;").replace(
 "if(!best)break;__ws.move(...best);__ws.run();",
 "if(!best)break;const L0=__ws.get().lines;__ws.move(...best);__ws.run();cleared+=__ws.get().lines-L0;__ws.setLines(startLines);").replace(
 "return {moves,lines:g.lines-startLines,","return {moves,lines:cleared,")
SET = "p=>{Object.assign(__ws.LEVELS[0],p)}"
BASE = dict(at=0,gaps=[2,2],maxW=2,tnt=0,lock=0,nail=0,grace=2)
exps = json.loads(sys.argv[1])
games, cap = int(sys.argv[2]), int(sys.argv[3])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto(SRC_URI); pg.wait_for_timeout(300)
    for name, over in exps:
        t=time.time(); pg.evaluate(SET, {**BASE, **over})
        rs = [pg.evaluate(BOT, [0, 100+s, cap]) for s in range(games)]
        surv = sum(r['moves'] for r in rs)/games; died = sum(r['over'] for r in rs)
        print(f"{name:28s} 生存 {surv:6.1f}/{cap}  死亡 {died}/{games}  ({time.time()-t:.0f}s)", flush=True)
    b.close()
