#!/usr/bin/env python3
"""GLASS SLIDE の BGM と効果音を合成して MP3 に書き出し、数値で検証する。

  python3 make_audio.py           # 生成＋検証
  python3 make_audio.py verify    # 検証だけ（art_out の MP3 を読む）

方針
- 音程のある成分はすべてハ長調ペンタトニック（C D E G A）。倍音は整数倍（×1,2,3,4 と小さな ×6）だけ。
  BGM のコードはベース音に F を含む（Fmaj9）が、上声はすべてペンタトニック。
- 破壊の手触りは「音程のないノイズ（ヒビ・破砕）」で、きれいさは「ペンタトニックのガラス鈴」で出す。
- 8kHz 以上は最終段のローパスで抑える。音量は 100ms 窓の最大 RMS でそろえる。
- BGM は 84BPM・16小節・4本ともサンプル数が同じ。イベントは円環上に置き、残響も円環畳み込みで
  かけるので、ループの継ぎ目で残響が先頭に回り込む（layers.py の wrap と同じ考えを厳密にしたもの）。
"""
import os, sys, subprocess
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve, welch, find_peaks
from scipy.ndimage import median_filter

SR = 44100
OUT = os.path.dirname(os.path.abspath(__file__))
rng = np.random.default_rng(20261213)

# ---------------------------------------------------------------- 基本部品
NAMES = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
def note(n):
    m = NAMES[n[0]] + (1 if '#' in n else 0) + 12 * (int(n[-1]) + 1)
    return 440. * 2 ** ((m - 69) / 12)

PENTA = ['C', 'D', 'E', 'G', 'A']
def pn(i, oct0=5):
    """ペンタトニックの i 番目（C5 から上へ）"""
    return note(PENTA[i % 5] + str(oct0 + i // 5))

def t(d): return np.arange(int(SR * d)) / SR
NOISE = 1.0   # 0 にすると音程のない成分（ノイズ）だけを消して描画できる（検証用。乱数列は同じに保つ）
def noise(d): return rng.standard_normal(int(SR * d)) * NOISE
def _sos(kind, f, o): return butter(o, f, kind, fs=SR, output='sos')
def lp(x, f, o=2): return sosfilt(_sos('low', f, o), x, axis=-1)
def hp(x, f, o=2): return sosfilt(_sos('high', f, o), x, axis=-1)
def bp(x, lo, hi, o=2): return sosfilt(_sos('band', [lo, hi], o), x, axis=-1)

def st(x, p=0.):
    """モノ→ステレオ（等パワーパン, p=-1..1）"""
    a = (p + 1) * np.pi / 4
    return np.vstack([x * np.cos(a), x * np.sin(a)]) * np.sqrt(2)

class Buf:
    """ステレオのタイムライン。loop=True なら円環（BGM 用）。"""
    def __init__(self, d, loop=False):
        self.n = int(round(SR * d)); self.y = np.zeros((2, self.n)); self.loop = loop
    def add(self, x, sec, p=0., g=1.):
        x = st(x, p) * g if x.ndim == 1 else x * g
        i = int(round(sec * SR))
        if self.loop:
            assert x.shape[1] <= self.n
            j = i % self.n; k = min(x.shape[1], self.n - j)
            self.y[:, j:j + k] += x[:, :k]; self.y[:, :x.shape[1] - k] += x[:, k:]
        else:
            k = max(0, min(x.shape[1], self.n - i))
            self.y[:, i:i + k] += x[:, :k]
        return self

def ramp_in(y, sec=.002):
    n = max(1, int(SR * sec)); y[:n] *= np.linspace(0, 1, n); return y

def tone(f, d, parts, attack=.002, vib=0., vib_rate=5.2, vib_delay=.15):
    """整数倍音だけの音。parts=[(倍数, 振幅, 減衰秒)]"""
    tt = t(d)
    ph = 2 * np.pi * f * tt
    if vib:
        depth = vib * np.clip((tt - vib_delay) / .25, 0, 1)           # 半音比の揺れ（cents/1200）
        ph = 2 * np.pi * np.cumsum(f * 2 ** (depth * np.sin(2 * np.pi * vib_rate * tt))) / SR
    y = np.zeros_like(tt)
    for m, a, dec in parts:
        y += a * np.sin(m * ph + rng.uniform(0, .3)) * np.exp(-tt / dec)
    return ramp_in(y, attack)

def glass(f, d=1., dec=.6, bright=.6, amp=1.):
    """澄んだガラス鈴：×1,2,3,4 の整数倍音。高い倍音ほど早く減衰。"""
    return tone(f, d, [(1, 1., dec), (2, .42 * bright, dec * .45),
                       (3, .16 * bright, dec * .28), (4, .08 * bright, dec * .16)]) * amp

def tink(f, amp=1., dec=.12):
    """ガラス片の粒：短いガラス鈴（×1,2 中心）"""
    return tone(f, dec * 6, [(1, 1., dec), (2, .35, dec * .5), (3, .08, dec * .3)], .001) * amp

def tick(d=.004, lo=1800, hi=6500):
    """音程のないクリック（ヒビ・接触）"""
    n = int(SR * d); return bp(noise(d) * np.hanning(n), lo, hi)

def thump(f, d=.3, dec=.09, sweep=2.5, amp=1.):
    """音程つきの低い衝撃。f に向かって指数で落ちるので主ピークは f（コード音）。"""
    tt = t(d)
    fr = f * (1 + (sweep - 1) * np.exp(-tt / .018))
    ph = 2 * np.pi * np.cumsum(fr) / SR
    return ramp_in((np.sin(ph) + .25 * np.sin(2 * ph)) * np.exp(-tt / dec), .001) * amp

def grains(d, n, lo, hi, gdur=(.004, .014), shape=1.8):
    """破砕のザラつき：短いノイズ粒を前に寄せて散らす（ステレオ）"""
    b = Buf(d)
    for _ in range(n):
        g = rng.uniform(*gdur); s = bp(noise(g) * np.hanning(int(SR * g)), lo, hi)
        b.add(s, rng.uniform(0, 1) ** shape * d * .8, rng.uniform(-.9, .9), rng.uniform(.3, 1.))
    return b.y

# ---------------------------------------------------------------- 残響
def make_ir(sec=2.0, rt=1.6, dark=4500, seed=1):
    r = np.random.default_rng(seed); tt = t(sec)
    ir = np.zeros((2, len(tt)))
    for c in range(2):
        n = r.standard_normal(len(tt))
        ir[c] = lp(n, dark, 2) * np.exp(-tt * 6.91 / rt) + .5 * lp(n, dark / 3, 2) * np.exp(-tt * 6.91 / (rt * 1.3))
        ir[c, :int(SR * .018)] = 0                                    # プリディレイ
        ir[c, int(SR * .018):int(SR * .040)] *= np.linspace(0, 1, int(SR * .040) - int(SR * .018))   # なめらかに立ち上げる（離散的な初期反射は櫛形の色づけになるので入れない）
        ir[c] /= np.sqrt((ir[c] ** 2).sum())
    return ir

IR_S = make_ir(1.6, 1.1, 5000, 2)     # 効果音：小さめのガラスの部屋
IR_L = make_ir(3.0, 2.4, 4000, 3)     # BGM・大きな効果音：夜の広い空間

def verb(y, wet=.3, ir=IR_S, extra=1.):
    """直線畳み込み（効果音）。尾を足して長さを延ばす。"""
    n = y.shape[1] + int(SR * extra)
    out = np.zeros((2, n)); out[:, :y.shape[1]] += y
    for c in range(2):
        w = fftconvolve(y[c], ir[c])[:n]; out[c, :len(w)] += wet * w
    return out

def verb_loop(y, wet=.35, ir=IR_L):
    """円環畳み込み：ループ末尾の残響がそのまま先頭に回り込む"""
    n = y.shape[1]; out = y.copy()
    for c in range(2):
        h = np.zeros(n); h[:ir.shape[1]] = ir[c]
        out[c] += wet * np.fft.irfft(np.fft.rfft(y[c]) * np.fft.rfft(h), n)
    return out

def tame(y, f=7200):
    """耳に刺さる高域を抑える最終段"""
    return lp(y, f, 4)

def tame_loop(y, f=7000):
    """ループ用：末尾を前に付けてからフィルタし、フィルタの立ち上がりを継ぎ目に残さない"""
    k = int(SR * .5)
    return lp(np.concatenate([y[:, -k:], y], axis=1), f, 4)[:, k:]

# ---------------------------------------------------------------- 効果音
def crack(v):
    """列が割れる：①衝撃点のコツッ ②ヒビが走るパチパチ ③砕けるザッ ④光るガラス片の粒 ⑤上昇するガラス鈴の和音"""
    d = 1.5; b = Buf(d)
    starts = [0, 1, 2][v]                         # 和音の出だしを変えて、重なっても協和
    # ① 衝撃点：鋭いクリック＋ガラス板の芯の「コッ」（C3/G3）＋低い重み（C2）
    b.add(tick(.003, 2000, 7000) * 1.0, 0)
    b.add(tone(note('C3'), .25, [(1, 1, .045), (2, .5, .03), (3, .2, .02)], .001) * .55, 0)
    b.add(thump(note('C2'), .35, .1, 2.2, .7), 0)
    # ② ヒビが走る：加速しながら細かいクリックが左右へ走る
    tc = 0.; side = rng.choice([-1, 1])
    for k in range(9):
        tc += .011 * (.82 ** k) + .002
        b.add(tick(.0015, 2500, 7000) * (.6 - k * .045), tc, side * k / 9 * .8)
    # ③ 砕ける：帯域ノイズの破裂＋ザラザラの粒
    tt = t(.5)
    burst = bp(noise(.5), 1100, 6000) * (np.minimum(1, tt / .002) * np.exp(-tt / .075))
    b.add(np.vstack([burst, bp(noise(.5), 1100, 6000) * np.minimum(1, tt / .002) * np.exp(-tt / .075)]) * .55, .03)
    b.add(grains(.6, 70, 1500, 6500) * .5, .03)
    b.add(lp(noise(.3), 900) * np.exp(-t(.3) / .05) * .5, .03)
    # ④ 光りながら飛び散るガラス片：ペンタトニック C6〜E7 の粒（前に寄せる）
    for k in range(24):
        w = .035 + rng.uniform(0, 1) ** 2.2 * .85
        f = pn(rng.integers(5, 13), 5)                # C6..E7
        b.add(tink(f, rng.uniform(.10, .22) * (1 - w * .6), rng.uniform(.08, .16)), w, rng.uniform(-1, 1))
    # ⑤ 爽快感：ガラス鈴の上昇アルペジオ（5音・速い）
    for k in range(5):
        i = starts + k * 2 if k < 4 else starts + 8
        b.add(glass(pn(i, 5), 1.2, .5 - k * .05, .55, .26 - k * .025), .05 + k * .042, (k - 2) * .3)
    return tame(verb(b.y, .32, IR_S, 1.0))

def slide(v):
    """板を滑らせて離す：やわらかいガラスの擦れ（音程なし）＋離した瞬間の小さなガラスの響き"""
    d = [.20, .23, .26][v]; b = Buf(d + .6)
    tt = t(d); env = np.sin(np.pi * tt / d) ** 1.4
    b.add(bp(noise(d), 700, 3200) * env * .35, 0, -.3)
    b.add(bp(noise(d), 2500, 5500) * env * .10, 0, .3)
    b.add(tick(.002, 1500, 5000) * .15, d - .01)
    b.add(glass(note(['G5', 'A5', 'E5'][v]), .5, .14, .3, .10), d - .01)
    return tame(verb(b.y, .2, IR_S, .4), 6500)

def land(v):
    """着地：ごく短い「トッ」（C3/G3 の低い芯）＋小さなガラスの点"""
    b = Buf(.35)
    b.add(tone(note(['C3', 'G3', 'E3'][v]), .3, [(1, 1, .06), (2, .35, .035)], .001) * .7, 0)
    b.add(lp(tick(.002, 600, 3000), 3500) * .6, 0)
    b.add(tink(note(['C6', 'G5', 'E6'][v]), .06, .05), .002)
    return tame(verb(b.y, .15, IR_S, .3), 6000)

def push():
    """行がせり上がる：低いうねり（ノイズ）＋C2/G2 の柔らかい重み。音程成分は低域だけ"""
    d = .55; b = Buf(d + .3); tt = t(d)
    env = np.minimum(1, tt / .22) ** 2 * np.exp(-np.maximum(0, tt - .22) / .1)
    b.add(lp(noise(d), 500) * env * .8, 0, -.2)
    b.add(bp(noise(d), 300, 1200) * env * .15, 0, .2)
    b.add(grains(.35, 14, 250, 1200, (.006, .02)) * .35, .05)
    b.add(thump(note('C2'), .4, .12, 1.6, .6), .2)
    b.add(tone(note('G2'), .4, [(1, .3, .12)], .01), .2)
    return tame(verb(b.y, .12, IR_S, .3), 4000)

def unlock():
    """鍵が外れる：金属の「カチャッ」（短い整数倍音＋クリック）→ G5→C6 の解放のチャイム"""
    b = Buf(1.4)
    for k, (f, p) in enumerate([('G6', -.3), ('C7', .3)]):
        b.add(tick(.0025, 2500, 7500) * .7, k * .065, p)
        b.add(tone(note(f), .2, [(1, .5, .025), (2, .6, .018), (3, .4, .012), (4, .25, .008)], .0005) * .45, k * .065, p)
    b.add(glass(note('G5'), 1.0, .4, .6, .35), .14, -.2)
    b.add(glass(note('C6'), 1.1, .5, .6, .35), .23, .2)
    return tame(verb(b.y, .3, IR_S, .6))

def nail():
    """短いタップ"""
    b = Buf(.4)
    b.add(tick(.002, 1500, 6000) * .8, 0)
    b.add(tink(note('E6'), .35, .07), 0)
    return tame(verb(b.y, .15, IR_S, .3), 6500)

def shards_dense(b, t0, n, lo_i, hi_i, amp, spread=1.):
    for k in range(n):
        w = t0 + rng.uniform(0, 1) ** 2 * spread
        b.add(tink(pn(rng.integers(lo_i, hi_i), 5), rng.uniform(.4, 1) * amp * (1 - (w - t0) / (spread + .4)), rng.uniform(.05, .15)),
              w, rng.uniform(-1, 1))

def boom():
    """爆弾ガラス／ブレイク：重い衝撃（C1/C2）＋大きな破砕＋大量のガラス片＋C の和音のふくらみ"""
    d = 2.8; b = Buf(d); tt = t(d)
    b.add(thump(note('C2'), 1.0, .32, 3., 1.3), 0)
    b.add(tone(note('C1'), 1.2, [(1, .9, .4), (2, .6, .3), (3, .2, .15)], .002), 0)
    b.add(lp(noise(d), 700, 2) * np.exp(-tt / .28) * 1.1, 0)
    b.add(tick(.004, 1500, 6500) * 2.5, 0)
    nb = .6; tb = t(nb)
    b.add(np.vstack([bp(noise(nb), 900, 6000), bp(noise(nb), 900, 6000)]) * np.exp(-tb / .12) * .6, .015)
    b.add(grains(1.0, 140, 1200, 6500) * .55, .02)
    shards_dense(b, .03, 45, 5, 14, .18, 1.1)
    for k, nm in enumerate(['C4', 'G4', 'C5', 'E5', 'G5', 'C6']):   # 衝撃の後に開く和音
        b.add(glass(note(nm), 2.0, .9, .5, .13), .06 + k * .03, (k - 2.5) * .25)
    return tame(verb(b.y, .38, IR_L, 1.5), 6800)

def prism():
    """プリズム：虹の分散＝左右に走るペンタトニックの速い上昇＋きらめく和音＋同色が一斉に砕ける粒"""
    d = 2.6; b = Buf(d)
    b.add(tick(.003, 2000, 7000) * 1.5, 0)
    seq = list(range(0, 14))                       # C5..E7
    for k, i in enumerate(seq):
        b.add(glass(pn(i, 5), 1.2, .45, .45, .17), .02 + k * .028, -1 + 2 * k / (len(seq) - 1))
    tt = t(2.2); trem = 1 + .35 * np.sin(2 * np.pi * 6 * tt)
    for k, nm in enumerate(['C5', 'E5', 'G5', 'A5', 'D6']):          # C6/9 のきらめく持続音
        sw = np.minimum(1, tt / .25) * np.exp(-tt / .9)
        b.add(np.sin(2 * np.pi * note(nm) * tt + k) * sw * trem * .06, .12, (k - 2) * .4)
    b.add(grains(.6, 50, 1500, 6000) * .35, .02)
    shards_dense(b, .1, 30, 8, 15, .12, 1.0)
    return tame(verb(b.y, .4, IR_L, 1.2), 7000)

def charge():
    """ゲージ満タン／猶予+1：上へ向かう風（ノイズの上昇）＋加速するアルペジオ→明るい C の「キン」"""
    d = 2.2; b = Buf(d)
    rd = .55; tt = t(rd)
    n = noise(rd); y = np.zeros(len(n))
    for j, c in enumerate(np.linspace(600, 3500, 8)):            # 中心周波数が上がる帯域ノイズ
        seg = slice(j * len(n) // 8, (j + 1) * len(n) // 8)
        y[seg] = bp(n, c * .7, c * 1.4)[seg]
    y = lp(y, 5000) * (tt / rd) ** 2 * .35
    b.add(y, 0)
    ts = [0, .12, .22, .30, .37, .43, .48]
    for k, (w, i) in enumerate(zip(ts, [0, 2, 4, 5, 7, 9, 10])):
        b.add(glass(pn(i, 5), .9, .3, .5, .13 + k * .01), w, -.6 + k * .2)
    for k, nm in enumerate(['C6', 'G6', 'C7', 'E7']):
        b.add(glass(note(nm), 1.6, .8, .45, .16), .55 + k * .01, (k - 1.5) * .4)
    shards_dense(b, .56, 12, 10, 15, .06, .8)
    return tame(verb(b.y, .35, IR_L, 1.0), 7000)

def pluck():
    """コンボ音：C5 の単音のガラス鈴。ゲーム側で最大 ×4 に速めるので高域を早めに落とす"""
    b = Buf(1.6)
    b.add(tone(note('C5'), 1.6, [(1, 1., .7), (2, .35, .3), (3, .1, .15), (4, .04, .08)], .002), 0)
    return lp(b.y, 2400, 4)                       # 残響なし：音程を濁さず、速めても素直に上がる

def levelup():
    """段階アップのファンファーレ「ジャッ・ジャーン」：
    t=0 短い C の和音スタブ（バナー＆閃光と同時）→ t=0.3 大きな C の和音が開き、ガラスのきらめきが上へ駆け上がる"""
    d = 3.0; b = Buf(d)
    def brass(f, dd, a):                        # やわらかい金管風（×1,2,3,4,6 だけ）
        tt = t(dd); env = np.minimum(1, tt / .015) * np.exp(-tt / (dd * .6))
        sw = np.minimum(1, tt / .08)            # 高次倍音が遅れて開く
        y = (np.sin(2 * np.pi * f * tt) + .5 * np.sin(4 * np.pi * f * tt) * sw + .25 * np.sin(6 * np.pi * f * tt) * sw
             + .12 * np.sin(8 * np.pi * f * tt) * sw + .04 * np.sin(12 * np.pi * f * tt) * sw)
        return lp(y * env, 3500) * a
    b.add(tick(.003, 2000, 7000) * 1.2, 0)
    b.add(thump(note('C2'), .4, .12, 2., .6), 0)
    for k, nm in enumerate(['G4', 'C5', 'E5']):                    # ジャッ
        b.add(brass(note(nm), .22, .16), 0, (k - 1) * .4)
        b.add(glass(note(nm) * 2, .4, .15, .4, .08), 0, (k - 1) * .4)
    T = .30                                                        # ジャーン（84BPM の8分≒0.357 より少し前）
    b.add(thump(note('C2'), .6, .2, 2.5, .9), T)
    for k, nm in enumerate(['C4', 'G4', 'C5', 'E5', 'G5']):
        b.add(brass(note(nm), 1.6, .17), T, (k - 2) * .3)
    for k, nm in enumerate(['C6', 'E6', 'G6']):
        b.add(glass(note(nm), 2.2, .9, .5, .12), T, (k - 1) * .5)
    for k in range(10):                                            # 駆け上がるきらめき C6→E8 手前
        b.add(glass(pn(5 + k, 5), 1.0, .4, .4, .09 - k * .004), T + .05 + k * .035, -.8 + k * .17)
    tt = t(1.2)
    b.add(bp(noise(1.2), 2000, 6000) * np.minimum(1, tt / .05) * np.exp(-tt / .3) * .05, T)  # 閃光のシャッ
    return tame(verb(b.y, .35, IR_L, 1.0), 7000)

def gameover():
    """ゲームオーバー：静かに崩れるガラス→ A5 G5 E5 D5 C5 と降りて Am7（A C E G）で消える"""
    d = 4.5; b = Buf(d)
    b.add(grains(.8, 30, 1200, 5000) * .25, 0)
    shards_dense(b, 0, 10, 3, 9, .05, .7)
    for k, nm in enumerate(['A5', 'G5', 'E5', 'D5', 'C5']):
        b.add(glass(note(nm), 2.2, .9, .45, .22), .15 + k * .3, (2 - k) * .2)
    tt = t(3.2); env = np.minimum(1, tt / .5) * np.exp(-tt / 1.1)
    for k, nm in enumerate(['A2', 'A3', 'C4', 'E4', 'G4']):
        y = np.sin(2 * np.pi * note(nm) * tt + k) + .2 * np.sin(4 * np.pi * note(nm) * tt)
        b.add(lp(y, 2000) * env * .07, 1.3, (k - 2) * .3)
    return tame(verb(b.y, .4, IR_L, 1.0), 6500)

# ---------------------------------------------------------------- BGM（84BPM・16小節）
BPM = 84; E8 = 60 / BPM / 2; BARS = 16; LOOP = BARS * 8 * E8; NLOOP = int(round(SR * LOOP))
# コード：ベース / 上声（パッド） / アルペジオ用の音。上声はすべてペンタトニック。
PROG = [
    ('C2', ['G3', 'D4', 'E4'],       ['C5', 'D5', 'E5', 'G5']),   # Cadd9
    ('A1', ['E3', 'G3', 'C4'],       ['A4', 'C5', 'E5', 'G5']),   # Am7
    ('F1', ['A3', 'C4', 'E4', 'G4'], ['C5', 'E5', 'G5', 'A5']),   # Fmaj9
    ('G1', ['A3', 'C4', 'D4'],       ['D5', 'E5', 'G5', 'A5']),   # G6sus
    ('E2', ['G3', 'A3', 'D4'],       ['E5', 'G5', 'A5', 'D5']),   # Em7(11)（B を省く）
    ('A1', ['E3', 'G3', 'C4'],       ['A4', 'C5', 'E5', 'G5']),   # Am7
    ('F1', ['A3', 'E4', 'G4'],       ['C5', 'E5', 'G5', 'A5']),   # Fmaj9
    ('G1', ['C4', 'D4', 'G4'],       ['D5', 'G5', 'A5', 'C6']),   # Gsus
]
def chord(b): return PROG[b % 8]
def bar_t(b, pos=0.): return b * 8 * E8 + pos * E8

def pad_voice(f, d):
    tt = t(d); y = np.zeros_like(tt)
    for det in (-.0018, 0, .0021):                                 # ±3〜4セントの揺らぎ（うなりで柔らかく）
        y += np.sin(2 * np.pi * f * (1 + det) * tt + rng.uniform(0, 6.28)) + .22 * np.sin(4 * np.pi * f * (1 + det) * tt)
    env = np.minimum(1, tt / .6) * np.minimum(1, (d - tt) / .6)
    return lp(y * env, 1600)

def bgm_base():
    """本体：夜の空気＝やわらかいパッド＋低いベース＋8分のガラスのアルペジオ（控えめ）"""
    bf = Buf(LOOP, loop=True)
    arp = [0, 1, 2, 3, 2, 1, 2, 3]
    for b in range(BARS):
        bass, up, ar = chord(b)
        for f in up:                                                # パッド：前の小節から 0.3 秒重ねてつなぐ
            bf.add(pad_voice(note(f), 8 * E8 + .6), bar_t(b) - .3, rng.uniform(-.5, .5), .045)
        bl = tone(note(bass) * 2, 8 * E8, [(1, 1., 1.6), (2, .3, .6), (3, .06, .3)], .01)
        bf.add(lp(bl, 600), bar_t(b), 0, .30)
        bf.add(lp(tone(note(bass) * 2, 4 * E8, [(1, .5, .8), (2, .15, .4)], .01), 600), bar_t(b, 4), 0, .30)
        for k in range(8):
            if b % 8 == 0 and k % 2: continue                       # 頭の小節は間引いて息をつく
            f = note(ar[arp[k]])
            acc = .13 if k in (0, 4) else .085
            bf.add(glass(f, 1.4, .55, .45, acc * rng.uniform(.9, 1.1)),
                   bar_t(b, k) + rng.uniform(-.004, .004), (-.35 if k % 2 else .35))
    return tame_loop(verb_loop(bf.y, .45), 6500)

def kick(f):
    return thump(f, .45, .14, 3.0, 1.)

def bgm_l1():
    """NICE：リズム層。拍頭のキック（コードの根音に調律）・裏拍のガラスのハット・2,4拍のスナップ・8分のベース"""
    bf = Buf(LOOP, loop=True)
    for b in range(BARS):
        bass = chord(b)[0]
        for beat in range(4):
            tb = bar_t(b, beat * 2)
            if beat in (0, 2): bf.add(kick(note(bass) * 2 if note(bass) < 50 else note(bass)), tb, 0, .85)
            if beat in (1, 3):
                sn = bp(noise(.15), 1200, 4500) * np.exp(-t(.15) / .035)
                bf.add(np.vstack([sn, bp(noise(.15), 1200, 4500) * np.exp(-t(.15) / .035)]) * .22, tb)
            hh = bp(noise(.06), 4000, 7500) * np.exp(-t(.06) / .012)
            bf.add(hh, tb + E8, .35, .22)                              # 裏拍
            bf.add(bp(noise(.04), 4000, 7500) * np.exp(-t(.04) / .006), tb + E8 * 1.5, -.35, .08)  # 16分のゴースト
        if b % 4 == 3: bf.add(kick(note(bass) * 2 if note(bass) < 50 else note(bass)), bar_t(b, 7), 0, .45)
        f = note(bass) * 2
        for k in range(8):                                             # 8分で脈打つベース
            y = tone(f, E8 * .95, [(1, 1., .16), (2, .35, .08), (3, .1, .05)], .004)
            bf.add(lp(y, 900), bar_t(b, k), 0, .26 if k % 2 == 0 else .17)
    return tame_loop(verb_loop(bf.y, .18), 7000)

def bgm_l2():
    """GREAT：きらめき層。16分の高いガラス粒（コード音を2オクターブ上）＋小節頭のシマー"""
    bf = Buf(LOOP, loop=True)
    pat = [0, 2, 1, 3, 2, 1, 3, 2, 0, 3, 1, 2, 3, 1, 2, 3]
    for b in range(BARS):
        ar = chord(b)[2]
        for k in range(16):
            f = note(ar[pat[k]]) * 2                                   # C6〜C7 付近
            a = .09 if k % 4 == 0 else .05
            bf.add(tink(f, a * rng.uniform(.85, 1.15), .16), bar_t(b, k / 2) + rng.uniform(-.003, .003),
                   np.sin(k * .8 + b) * .8)
        tt = t(8 * E8); env = np.minimum(1, tt / .4) * np.exp(-tt / 1.2)
        for j, nm in enumerate(ar[:3]):
            fx = note(nm) * 4
            bf.add(np.sin(2 * np.pi * fx * tt) * env * (1 + .4 * np.sin(2 * np.pi * 5.6 * tt + j)) * .012, bar_t(b), (j - 1) * .7)
    return tame_loop(verb_loop(bf.y, .5), 7000)

MEL = [  # 小節ごと [(8分位置, 音, 長さ8分)]。すべてペンタトニック
    [(0, 'E5', 2), (2, 'G5', 2), (4, 'A5', 3), (7, 'G5', 1)],
    [(0, 'E5', 3), (3, 'D5', 1), (4, 'C5', 4)],
    [(0, 'C5', 2), (2, 'E5', 2), (4, 'G5', 2), (6, 'A5', 2)],
    [(0, 'A5', 2), (2, 'G5', 2), (4, 'D5', 4)],
    [(0, 'G5', 2), (2, 'A5', 2), (4, 'D6', 3), (7, 'E6', 1)],
    [(0, 'E6', 3), (3, 'D6', 1), (4, 'C6', 2), (6, 'A5', 2)],
    [(0, 'C6', 2), (2, 'A5', 2), (4, 'G5', 2), (6, 'E5', 2)],
    [(0, 'D5', 3), (3, 'E5', 1), (4, 'G5', 4)],
    [(0, 'G5', 1), (1, 'A5', 1), (2, 'C6', 3), (5, 'A5', 1), (6, 'G5', 2)],
    [(0, 'E5', 2), (2, 'G5', 2), (4, 'A5', 2), (6, 'C6', 2)],
    [(0, 'E6', 3), (3, 'D6', 1), (4, 'C6', 2), (6, 'A5', 2)],
    [(0, 'G5', 2), (2, 'A5', 2), (4, 'D6', 4)],
    [(0, 'E6', 2), (2, 'D6', 2), (4, 'A5', 2), (6, 'G5', 2)],
    [(0, 'A5', 2), (2, 'C6', 2), (4, 'E6', 3), (7, 'D6', 1)],
    [(0, 'C6', 2), (2, 'A5', 2), (4, 'G5', 2), (6, 'A5', 2)],
    [(0, 'G5', 4), (4, 'D5', 2), (6, 'E5', 2)],
]

def bgm_l3():
    """FEVER：メロディ層。クリスタルのリード（×1〜4倍音＋遅れて入るビブラート）＋1オクターブ上のガラス鈴"""
    bf = Buf(LOOP, loop=True)
    for b in range(BARS):
        for pos, nm, ln in MEL[b]:
            f = note(nm); d = ln * E8
            dd = d + .5; tt = t(dd)
            env = np.minimum(1, tt / .012) * np.where(tt < d, np.exp(-tt / (d * 1.6 + .2)), np.exp(-d / (d * 1.6 + .2)) * np.exp(-(tt - d) / .12))
            y = tone(f, dd, [(1, 1., 99), (2, .35, 99), (3, .12, 99), (4, .05, 99)], .01, vib=.006, vib_delay=.18) * env
            bf.add(lp(y, 3000), bar_t(b, pos), -.1, .20)
            bf.add(glass(f * 2, 1.0, .35, .4, .07), bar_t(b, pos), .25)
    return tame_loop(verb_loop(bf.y, .4), 7000)

# ---------------------------------------------------------------- 書き出し
def write_mp3(name, y, br='128k'):
    y = np.asarray(y, dtype=np.float32)
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                    '-c:a', 'libmp3lame', '-b:a', br, os.path.join(OUT, name + '.mp3')],
                   input=y.T.copy().tobytes(), check=True)

def st_rms_max(y, win=.1):
    m = (y ** 2).mean(0); n = int(SR * win)
    c = np.convolve(m, np.ones(n) / n, 'valid'); return np.sqrt(c.max())

def db(x): return 20 * np.log10(max(x, 1e-12))

def limit(y, thr_db, look=.002, rel=.04):
    """先読みピークリミッタ（立ち上がりの数ミリ秒のクリックだけを抑える）"""
    from scipy.ndimage import minimum_filter1d
    thr = 10 ** (thr_db / 20); a = np.abs(y).max(0)
    g = np.minimum(1, thr / np.maximum(a, 1e-9))
    w = int(SR * look); g = minimum_filter1d(g, 2 * w + 1)
    k = np.exp(-1 / (SR * rel)); out = np.empty_like(g); cur = 1.
    for i in range(len(g)):                       # 下げるのは即時、戻すのはゆっくり
        cur = g[i] if g[i] < cur else g[i] + (cur - g[i]) * k
        out[i] = cur
    return np.clip(y * out, -thr, thr)

def finish_se(y, target_db, peak_cap_db=-10., max_red=4., rel=.04):
    """100ms 最大 RMS を target に → ピークを -10dBFS に制限（3つ完全に重なっても 0dBFS を超えない）。
    末尾の無音を切ってフェード。"""
    g = 10 ** ((target_db - db(st_rms_max(y))) / 20); y = y * g
    pk = np.abs(y).max()
    if db(pk) > peak_cap_db + max_red: y *= 10 ** ((peak_cap_db + max_red - db(pk)) / 20)   # リミッタで削るのは最大 max_red dB まで
    y = limit(y, peak_cap_db, rel=rel)
    env = np.abs(y).max(0); last = np.nonzero(env > 10 ** (-66 / 20))[0]
    n = int(SR * .03); end = min(y.shape[1], (last[-1] if len(last) else 0) + n)
    y = y[:, :end].copy(); y[:, -n:] *= np.linspace(1, 0, n) ** 2
    return y

# 100ms 最大 RMS の目標（dBFS）。割れる音・爆発・ファンファーレを主役に、毎手鳴る音は控えめ。
SE_TARGET = {
    'crack': -16.5, 'boom': -13, 'prism': -15, 'levelup': -14.5, 'charge': -17, 'unlock': -18,
    'pluck': -17, 'gameover': -17, 'slide': -25, 'land': -29, 'push': -25, 'nail': -22,
}

SE_FUNCS = {}
for v in range(3):
    SE_FUNCS[f'crack{v}'] = ('crack', lambda v=v: crack(v))
    SE_FUNCS[f'slide{v}'] = ('slide', lambda v=v: slide(v))
    SE_FUNCS[f'land{v}'] = ('land', lambda v=v: land(v))
for fn in (push, unlock, nail, boom, prism, charge, pluck, levelup, gameover):
    SE_FUNCS[fn.__name__] = (fn.__name__, fn)
BGM_FUNCS = {'bgm': bgm_base, 'bgm_l1': bgm_l1, 'bgm_l2': bgm_l2, 'bgm_l3': bgm_l3}

def render(name, noise_on=True):
    """名前ごとに乱数を固定して描画（noise_on=False なら同じ音からノイズ成分だけを除いたもの）"""
    global rng, NOISE
    rng = np.random.default_rng(sum((i + 1) * ord(ch) for i, ch in enumerate(name)) * 7919)
    NOISE = 1.0 if noise_on else 0.0
    try:
        return SE_FUNCS[name][1]() if name in SE_FUNCS else BGM_FUNCS[name]()
    finally:
        NOISE = 1.0

def build():
    for name, (kind, _) in SE_FUNCS.items():
        lim = {'crack': (6.5, .025), 'boom': (6., .03)}.get(kind, (4., .04))   # 主役の割れる音は衝撃の山を多めに削って音圧を稼ぐ
        write_mp3(name, finish_se(render(name), SE_TARGET[kind], -10., *lim), '128k')
    # BGM：4本を同じ長さで作り、層の相対音量を決めてから、全部重ねてもクリップしないよう共通で縮める
    layers = {k: render(k) for k in BGM_FUNCS}
    target = {'bgm': -24.5, 'bgm_l1': -28., 'bgm_l2': -30.5, 'bgm_l3': -26.5}
    for k in layers:
        assert layers[k].shape[1] == NLOOP
        r = np.sqrt((layers[k] ** 2).mean()); layers[k] *= 10 ** ((target[k] - db(r)) / 20)
    tot = np.abs(sum(layers.values())).max()
    if tot > .89:
        for k in layers: layers[k] *= .89 / tot
    for k, y in layers.items(): write_mp3(k, y, '128k')

# ---------------------------------------------------------------- 検証
SE_NAMES = ['slide0', 'slide1', 'slide2', 'land0', 'land1', 'land2', 'crack0', 'crack1', 'crack2', 'push',
            'unlock', 'nail', 'boom', 'prism', 'charge', 'pluck', 'levelup', 'gameover']
BGM_NAMES = ['bgm', 'bgm_l1', 'bgm_l2', 'bgm_l3']

def read_mp3(name):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(OUT, name + '.mp3'), '-f', 'f32le', '-ac', '2',
                        '-ar', str(SR), '-'], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).T.astype(np.float64)

def allowed_freqs(extra_pc=()):
    fs = []
    for pc in [0, 2, 4, 7, 9] + list(extra_pc):
        for o in range(0, 9):
            f0 = 440 * 2 ** ((pc + 12 * (o + 1) - 69) / 12)
            for h in (1, 2, 3, 4, 6, 8):
                fs.append((f0 * h, pc, h))
    return fs

PCN = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

def _peaks(x, nper, fmin, fmax, prom_db):
    nper = min(len(x), nper)
    f, P = welch(x, SR, 'blackmanharris', nperseg=nper, noverlap=nper * 3 // 4, nfft=4 * (1 << int(np.ceil(np.log2(nper)))))
    L = 10 * np.log10(P + 1e-20)
    lf = np.log2(np.maximum(f, 1)); grid = np.arange(np.log2(20), np.log2(SR / 2), 1 / 96)
    base = np.interp(lf, grid, median_filter(np.interp(grid, lf, L), size=32))   # 1/3 オクターブの中央値
    band = (f >= fmin) & (f < fmax)
    pk, _ = find_peaks(np.where(band, L, -400))
    out = []
    for p in pk:
        if L[p] - base[p] < prom_db: continue
        a, b_, c = L[p - 1], L[p], L[p + 1]; d = .5 * (a - c) / (a - 2 * b_ + c)   # 放物線補間
        out.append((f[p] + d * (f[1] - f[0]), L[p]))
    return out

def tonal_peaks(y, prom_db=12, floor_db=36):
    """音程のある主要ピーク。Welch 平均（Blackman-Harris 窓で窓の副ローブを除く。高域 16384 点・低域 32768 点）で残響の細かい櫛を均したスペクトル上で、
    周辺 1/3 オクターブの中央値より prom_db 以上突き出し、最大ピークから floor_db 以内のもの（40Hz〜8kHz）。
    ただし 10dB 以上強いピークの ±70 cents 以内の小山（その音の裾）は除く。"""
    x = y.mean(0)
    pk = _peaks(x, 32768, 40, 250, prom_db) + _peaks(x, 16384, 250, 8000, prom_db)
    if not pk: return []
    top = max(l for _, l in pk)
    # 10dB 以上強いピークの ±70 cents 以内にある小山は、その音の裾（残響による細かい揺れ）なので数えない
    keep = [(f, l) for f, l in pk
            if not any(l2 - l >= 10 and abs(1200 * np.log2(f / f2)) < 70 for f2, l2 in pk)]
    return [(f, l - top) for f, l in keep if l >= top - floor_db]

def classify(fr, extra_pc=()):
    best = None
    for fa, pc, h in allowed_freqs(extra_pc):
        c = 1200 * np.log2(fr / fa)
        if best is None or abs(c) < abs(best[0]): best = (c, pc, h)
    return best

def verify():
    rows = []; allpk = {}
    data = {n: read_mp3(n) for n in BGM_NAMES + SE_NAMES}
    print('\n== BGM: サンプル数とループの継ぎ目 ==')
    lens = {n: data[n].shape[1] for n in BGM_NAMES}
    print('  samples:', lens, ' 期待値', NLOOP, '(84BPM×16小節 =', f'{LOOP:.4f}s)')
    for n in BGM_NAMES:
        y = data[n]; d = np.abs(np.diff(y, axis=1))
        seam = np.abs(y[:, 0] - y[:, -1]).max()
        w10 = int(SR * .01); near = np.concatenate([d[:, -w10:], d[:, :w10]], axis=1).max()   # 継ぎ目の前後10msの最大の1サンプル差
        p999 = np.percentile(d.max(0), 99.9)
        # 継ぎ目の前後 5ms の RMS 差
        w = int(SR * .005); r1 = np.sqrt((y[:, -w:] ** 2).mean()); r2 = np.sqrt((y[:, :w] ** 2).mean())
        print(f'  {n:7s} 継ぎ目の段差 {seam:.4f}  (前後10msの最大差 {near:.4f} / 全体の1サンプル差 99.9%点 {p999:.4f})  末尾/先頭5ms RMS {db(r1):.1f}/{db(r2):.1f} dB')
        rows.append((n, y))
    # 拍頭：l1（キック）の包絡が 84BPM の拍の位置で立ち上がっているか
    env = np.abs(data['bgm_l1']).max(0); beat = 60 / BPM
    on = [env[int(k * beat * SR):int(k * beat * SR) + int(SR * .02)].max() for k in range(int(LOOP / beat))]
    off = [env[int((k + .5) * beat * SR) - int(SR * .01):int((k + .5) * beat * SR) + int(SR * .01)].max() for k in range(int(LOOP / beat))]
    print(f'  拍頭チェック（bgm_l1）: 拍の位置 0〜20ms の平均ピーク {db(np.mean(on)):.1f} dB / 拍の中間 {db(np.mean(off)):.1f} dB、'
          f'先頭 0〜20ms {db(env[:int(SR * .02)].max()):.1f} dB')
    mixb = sum(data[n] for n in BGM_NAMES)
    print(f'  4本を等倍で重ねたピーク {db(np.abs(mixb).max()):.1f} dBFS')
    for n in SE_NAMES: rows.append((n, data[n]))

    print('\n== 音程（A: ノイズを除いた音程成分だけを描画して判定 / B: 完成MP3そのもの。許容 ±25 cents） ==')
    print('   許容音 = C D E G A（BGM はコードのベース音 F も）の ×1,2,3,4,6,8 倍音')
    tbl = []
    for n, y in rows:
        extra = (5,) if n.startswith('bgm') else ()
        res = []
        for label, yy, prom in (('A', render(n, noise_on=False), 12), ('B', y, 15)):
            pks = tonal_peaks(yy, prom)
            bad = []; cls = {}
            for fr, rel in pks:
                c, pc, h = classify(fr, extra)
                if abs(c) > 25: bad.append((round(fr, 1), round(rel, 1), round(c)))
                key = PCN[(pc + {1: 0, 2: 0, 3: 7, 4: 0, 6: 7, 8: 0}[h]) % 12]
                cls[key] = cls.get(key, 0) + 1
            dev = max([abs(classify(fr, extra)[0]) for fr, _ in pks], default=0)
            res.append((len(pks), len(pks) - len(bad), dev, ' '.join(f'{k}{v}' for k, v in sorted(cls.items())), bad))
        tbl.append((n, res))
    print(f'  {"file":9s} | A:peaks ok  max|c|  音名:個数                 | B:peaks ok  max|c|  外れ(Hz, 相対dB, cents)')
    for n, (a_, b_) in tbl:
        print(f'  {n:9s} | {a_[0]:7d} {a_[1]:3d} {a_[2]:6.1f}  {a_[3]:26s} | {b_[0]:7d} {b_[1]:3d} {b_[2]:6.1f}  {b_[4] if b_[4] else ""}')
        if a_[4]: print('     A 外れ:', a_[4])

    print('\n== 音量（ピーク / 全体RMS / 100ms最大RMS / 8kHz以上のエネルギー比 / 長さ） ==')
    print(f'  {"file":9s} {"peak":>7s} {"RMS":>7s} {"ST-max":>7s} {">8k%":>6s} {"len s":>6s}')
    for n, y in rows:
        x = y.mean(0); X = np.abs(np.fft.rfft(x)) ** 2; fr = np.fft.rfftfreq(len(x), 1 / SR)
        hi = X[fr >= 8000].sum() / X.sum() * 100
        act = y[:, np.abs(y).max(0) > 10 ** (-60 / 20)] if not n.startswith('bgm') else y
        print(f'  {n:9s} {db(np.abs(y).max()):7.1f} {db(np.sqrt((act ** 2).mean())):7.1f} {db(st_rms_max(y)):7.1f} {hi:6.2f} {y.shape[1] / SR:6.2f}')

    print('\n== 重なり試験 ==')
    def place(items, d=3.5):
        b = np.zeros((2, int(SR * d)))
        for nm, sec, g in items:
            y = data[nm]; i = int(SR * sec); k = min(y.shape[1], b.shape[1] - i); b[:, i:i + k] += y[:, :k] * g
        return b
    s = place([('crack0', 0, 1), ('crack1', .09, 1), ('crack2', .18, 1)])
    print(f'  crack0+1+2 を等倍・0/90/180ms ずらし: ピーク {db(np.abs(s).max()):.1f} dBFS')
    s = place([('crack0', 0, 1), ('crack0', 0, 1), ('crack0', 0, 1)])
    print(f'  最悪ケース：同じ crack を3つ完全同時・等倍: ピーク {db(np.abs(s).max()):.1f} dBFS')
    loud = ['crack0', 'crack1', 'crack2', 'boom', 'prism', 'levelup', 'charge', 'unlock', 'pluck', 'gameover']
    from itertools import combinations_with_replacement as cwr
    worst = max((db(np.abs(place([(a, 0, 1), (b, 0, 1), (c, 0, 1)])).max()), (a, b, c)) for a, b, c in cwr(loud, 3) if len({a, b, c}) > 1)
    print(f'  大きい音から異なる3つを等倍・完全同時に重ねた最悪: {worst[0]:.1f} dBFS {worst[1]}')
    s = place([('boom', 0, 1), ('crack1', .05, 1), ('levelup', .25, 1)])
    print(f'  boom+crack+levelup 等倍: ピーク {db(np.abs(s).max()):.1f} dBFS')
    # ゲームの実際の音量（seGain .6、crack .85/.65/.45、pluck .6、levelup .9、BGM .36×層 .9/.8/.75）
    se_bus = place([('crack0', 0, .85), ('crack1', .09, .65), ('crack2', .18, .45), ('pluck', .08, .6),
                    ('unlock', .05, .8), ('levelup', .25, .9), ('boom', 0, 1)]) * .6
    bg = (data['bgm'] + .9 * data['bgm_l1'] + .8 * data['bgm_l2'] + .75 * data['bgm_l3'])[:, :se_bus.shape[1]] * .36
    print(f'  ゲーム内の最悪想定（3列+pluck+unlock+levelup+boom＋BGM全層）: ピーク {db(np.abs(se_bus + bg).max()):.1f} dBFS')
    bgfull = (data['bgm'] + .9 * data['bgm_l1'] + .8 * data['bgm_l2'] + .75 * data['bgm_l3']) * .36
    print(f'  BGM（ゲームの音量で全層）: RMS {db(np.sqrt((bgfull ** 2).mean())):.1f} dBFS, 本体だけ RMS {db(np.sqrt(((data["bgm"] * .36) ** 2).mean())):.1f} dBFS')
    bst = st_rms_max(data['bgm'] * .36); bst_all = st_rms_max(bgfull)
    print(f'  BGM（ゲームの音量）100ms最大RMS 本体 {db(bst):.1f} / 全層 {db(bst_all):.1f} dBFS')
    cr = data['crack0'] * .85 * .6
    print(f'  crack（ゲームの音量）100ms最大RMS {db(st_rms_max(cr)):.1f} dBFS / slide {db(st_rms_max(data["slide0"] * .85 * .6)):.1f} / land {db(st_rms_max(data["land0"] * .6 * .6)):.1f} / push {db(st_rms_max(data["push"] * .7 * .6)):.1f}')

    print('\n== pluck の基音 ==')
    x = data['pluck'].mean(0)[:int(SR * .5)]; X = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 18)); fr = np.fft.rfftfreq(1 << 18, 1 / SR)
    m = (fr > 100) & (fr < 4000); f0 = fr[m][np.argmax(X[m])]
    print(f'  最大ピーク {f0:.2f} Hz（C5 = {note("C5"):.2f} Hz, {1200 * np.log2(f0 / note("C5")):+.1f} cents）')

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] != 'verify':
        build()
    verify()
