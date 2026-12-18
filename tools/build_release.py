"""src/ から公開用ビルドを作る。

  python tools/build_release.py v2

出力（dist/）:
  glass-slide/          両モード版（モード切替ボタンあり）
  glass-slide-classic/  クラシック固定版
  glass-slide-fever/    フィーバー固定版
  glass-slide-<name>-<ver>.zip  それぞれの zip（index.html が zip 直下）
"""
import os, re, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC, DIST = ROOT / 'src', ROOT / 'dist'
VER = sys.argv[1] if len(sys.argv) > 1 else 'dev'

VARIANTS = {
    'classic': dict(title='グラススライド クラシック', tag='CLASSIC'),
    'fever':   dict(title='グラススライド フィーバー', tag='FEVER'),
}


def sub1(pat, rep, s, flags=0):
    s2, n = re.subn(pat, rep, s, count=1, flags=flags)
    if n != 1:
        sys.exit(f'pattern not found: {pat}')
    return s2


def strip_dev(s):
    """テスト用フック（window.__ws）と claude.ai 用 meta を外す。"""
    i = s.index('// ---- テスト用フック（ゲームには影響しない） ----')
    j = s.index('resize();rankUI();reset(true);tryResume();', i)
    s = s[:i] + s[j:]
    s = re.sub(r'\n<meta name="claude:search"[^>]*>', '', s)
    assert '__ws' not in s
    return s


def lock_mode(s, m, v):
    s = sub1(r'<title>.*?</title>', f'<title>{v["title"]}</title>', s)
    s = sub1(r'<h1><b>GLASS</b> SLIDE</h1>',
             f'<h1><b>GLASS</b> SLIDE<small class="mtag">{v["tag"]}</small></h1>', s)
    s = sub1(r'(h1 b\{font-weight:700\})',
             r'\1\n.mtag{display:block;font-size:9.5px;letter-spacing:.5em;margin-top:2px;color:rgba(255,255,255,.55);font-weight:600}', s)
    s = sub1(r'\n\s*<button id="bmode"[^>]*></button>', '', s)
    s = sub1(r"mode=localStorage\.getItem\('glassslide-mode'\)==='fever'\?'fever':'classic';", f"mode='{m}';", s)
    s = sub1(r"function modeUI\(\)\{.*?\n\$\('bmode'\)\.onclick=.*?\nmodeUI\(\);",
             'function modeUI(){document.body.dataset.mode=mode}\\nmodeUI();', s, re.S)
    tip = re.search(r'<div class="tip">(.*?)</div>', s, re.S)
    ps = re.findall(r'<p>.*?</p>', tip.group(1), re.S)
    assert len(ps) == 4, len(ps)
    if m == 'classic':
        keep = [ps[0], ps[1], ps[3].replace('（クラシック）', '').replace(' (Classic)', '')]
    else:
        keep = [ps[2].replace('⏱ フィーバーモード：', '').replace('⏱ Fever mode: ', ''),
                '<p><span lang="ja">遊ぶほどランクが上がり、新しいガラスの色（スキン）が解放されます。</span>'
                '<span lang="en">The more you play, the higher your rank, and each rank unlocks a new set of glass colors (skins).</span></p>']
    s = s[:tip.start(1)] + '\n  ' + '\n  '.join(keep) + '\n' + s[tip.end(1):]
    assert 'bmode' not in s
    return s


def emit(name, html):
    d = DIST / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    (d / 'index.html').write_text(html, encoding='utf-8')
    shutil.copytree(SRC / 'audio', d / 'audio')
    z = DIST / f'{name}-{VER}.zip'
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(d.rglob('*')):
            if p.is_file():
                zf.write(p, p.relative_to(d).as_posix())
    print('built', d.relative_to(ROOT), '->', z.name)


base = strip_dev((SRC / 'index.html').read_text(encoding='utf-8'))
emit('glass-slide', base)
for m, v in VARIANTS.items():
    emit(f'glass-slide-{m}', lock_mode(base, m, v))
