// src/index.html のゲーム処理から、画面のない再現エンジン（src/engine.gen.js）を作る。
// ルールを二重に書かないため。wrangler dev / deploy のたびに自動で実行される。
import { readFileSync, writeFileSync } from 'node:fs';

const html = readFileSync(new URL('../src/index.html', import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const cut = (s, from, to) => {
  const i = s.indexOf(from), j = s.indexOf(to, i + from.length);
  if (i < 0 || j < 0) throw new Error(`目印が見つかりません: ${from} / ${to}`);
  return s.slice(i + from.length, j);
};
let js = cut(html, "<script>\n(function(){\n'use strict';", '// ---- テスト用フック');

// 表示と音だけの関数は空にする（再現を速くするため。ゲームの状態を変えない関数に限る）
const NOOP = ['drawNext', 'drawBg', 'drawEnv', 'resize', 'hud', 'feverUI', 'powersUI', 'rankUI', 'updateStreak', 'toast',
  'shatter', 'makeCracks', 'popText', 'play', 'bgmUpdate', 'layersUpdate', 'showResult', 'audioButtons', 'modeUI', 'saveGame', 'fetchTicket', 'takeTicket'];
for (const f of NOOP) {
  const re = new RegExp(`\\nfunction ${f}\\([^)]*\\)\\{`, 'g');
  if ((js.match(re) || []).length !== 1) throw new Error(`関数が見つかりません: ${f}`);
  js = js.replace(re, (m) => `${m}return;`);
}

// update() のうち飾りだけの部分を抜く（粒子・光・揺れ）。前後の目印が1か所ずつでなければ止める
const strip = (from, to) => {
  if (js.split(from).length !== 2 || js.split(to).length !== 2) throw new Error(`飾りの目印が見つかりません: ${from}`);
  js = js.replace(from + cut(js, from, to), () => '');
};
strip('  { // COMBOの段階に応じた立ちのぼる光の粒', "  if(state==='over'&&!endShown)");
strip('  if(shake>0)shake=Math.max(', "  if(state==='rise'){");

writeFileSync(new URL('./src/engine.gen.js', import.meta.url), `// 自動生成（build-engine.mjs）。直接編集しない。
const stub=new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>0:stub,set:()=>true,apply:()=>stub,construct:()=>stub});
export function createGame(){
const document=stub,matchMedia=()=>({matches:true}),window={matchMedia,addEventListener(){}},requestAnimationFrame=()=>0,location={hostname:'localhost'};
const localStorage={getItem:()=>null,setItem(){},removeItem(){}};
${js}
const BUSY=new Set(['rise','fall','anim','check','flash']);
// 操作待ちの間は時計しか進まない。レベル上昇・せり上がり・フィーバー終了の直前まで、update() と同じ足し算だけで早送りする
function skipIdle(until){
  if(state!=='idle'||riseOff>0)return;
  const iv=FEVER.riseEvery(level),step=feverOn?STEP/FEVER.feverRiseMul:STEP;
  while(tick<until&&1+Math.floor((elapsed+STEP)/FEVER.levelEvery)<=level&&(drag||riseClock+step<iv)&&(!feverOn||feverT-STEP>0)){
    tick++;elapsed+=STEP;riseClock+=step;if(feverOn)feverT-=STEP;
  }
}
// 記録どおりに遊び直す。おかしな操作があれば null
return function replay(run,maxTicks){
  mode=run.mode;seedNext=run.seed;reset(true);rec=null;
  const settle=()=>{let i=0;while(BUSY.has(state)&&i++<20000)update(100)};
  if(mode==='classic')settle();
  for(const [t,k,row,col,d] of run.ev){
    if(mode==='fever'){
      if(t<tick||t>maxTicks)return null;
      while(tick<t&&state!=='over'){skipIdle(t);if(tick<t)update(STEP)}
    }
    if(k===EV.cancel&&mode==='fever'){drag=null;continue}
    if(state!=='idle')return null;
    if(k===EV.tool){
      if(mode!=='classic'||!useTool('break',row,col))return null;
    }else{
      const b=row>=0&&row<ROWS?occ()[row][col]:null;
      if(!b||b.nail||b.col!==col)return null;
      if(k===EV.grab){if(mode!=='fever')return null;drag={bar:b,shift:0};continue}
      const s=slideRange(b);
      if(k!==EV.move||d===0||d<-s.left||d>s.right)return null;
      drag=null;beginMove(b,d);
    }
    if(mode==='classic')settle();
  }
  if(mode==='fever')while(state!=='over'&&tick<maxTicks&&!drag){skipIdle(maxTicks);update(STEP)}
  return state==='over'?{score,level,lines}:null;
};
}
export const RULES=${js.match(/RULES_VER=(\d+)/)[1]};
export const TICK_MS=${js.match(/STEP=(\d+)/)[1]};
`);
console.log('engine.gen.js を生成しました');
