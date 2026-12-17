"""各レベルに固定して、簡易AI（1手先読み）を40戦ずつ遊ばせ、生存手数を測る。"""
import pathlib
HERE=str(pathlib.Path(__file__).resolve().parent)
SRC_URI=(pathlib.Path(HERE).parent/"src"/"index.html").as_uri()
import sys
from playwright.sync_api import sync_playwright
BOT = open(HERE+'/knobs.py').read()
exec(BOT.split('SET =')[0].split('import sys, json, time')[1])  # BOT を取り出す
games, cap = int(sys.argv[1]), int(sys.argv[2])
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.goto(SRC_URI); pg.wait_for_timeout(300)
    L = pg.evaluate("__ws.LEVELS")
    for i, lv in enumerate(L):
        rs = [pg.evaluate(BOT, [lv['at'], 500+s, cap]) for s in range(games)]
        surv = sum(r['moves'] for r in rs)/games; died = sum(r['over'] for r in rs)
        print(f"Lv{i+1}: 生存 {surv:6.1f}/{cap}  ゲームオーバー {died:2d}/{games}", flush=True)
    b.close()
