// Chapter 2 radio, location and card strings. Lines follow docs/story/lines.csv (C21–C23, K1-A01); the
// generator keeps the four locale files in step with that table. Presentation only.
import {localize} from '../i18n/index.js';

export const STRINGS = localize('story.chapter2_copy', {
  site: '折帆灣',
  netSub: '三號圈入口',
  mortSub: '三號圈網底',
  escapeSub: '三號圈外緣',
  stamp: '青灣箱網',
  sep: '：',
  speakers: {
    weng: '翁慈',
    lin: '林岑',
    zhou: '周楷',
    fang: '方晴',
    ma: '馬力'
  },
  hints: {
    move: '前進',
    photo: '拍照',
    clearance: '留距離',
    slow: '慢近',
    grip: '輕夾',
    hold: '監看',
    report: '回報方位與深度',
    surface: '上浮回收',
    basket: '放入籃'
  },
  readout: {
    window: '補網窗口 {t}',
    lap: '繞網 {n}%',
    basket: '籃內 {n} / 3'
  },
  c21Open: '網台－翁。三號圈，例行網衣。',
  c21Crew: '燈別太亮，魚會瘋。',
  c21Task: 'R-1，貼網但不吸網。',
  c21Billow: 'R-1，這段網往外鼓。留點距離。',
  c21Snag: '張力。可能掛繩。',
  c21Report: '方位報出來。',
  c21Logged: '指揮代記。繼續找。',
  c21Second: '第二個。深度也報。',
  c21Lap: '線別掛沉子環。',
  c21Home: '座標收到。安排補網。',
  c21Idle: 'R-1，白浮框算十二點。',
  c21Timeout: '未查網段留白，我註明範圍。',
  c21Done: '回收。破洞兩處已記。',
  c21Gold: '洞找全。魚也沒被嚇飛。',
  c21Silver: '能交。有一段貼太近。',
  c21Bronze: '洞有了。方位差一點。',
  c21Abort: '回來對。洞改期補查。',
  c21Fast: '慢點！魚在撞網。',
  c22Open: '底層有死魚。夾上來。',
  c22Crew: '夾穩再抬。配平會變。',
  c22Task: '線跟你走。別拖地。',
  c22Silt: '等清。用輪廓找。',
  c22Lift: '離底。送到籃。',
  c22Basket: '一尾進。',
  c22Third: '別貪快。掉了重夾。',
  c22Enough: '數量夠。謝謝。',
  c22Idle: 'R-1，從籃口看回最後那一尾。',
  c22Timeout: '收籃。剩下的數量交場方。',
  c22Done: '回收夾爪。洗手。',
  c22Gold: '隻數齊。幾乎沒碰網。',
  c22Silver: '收完。掉過一次。',
  c22Bronze: '達標。揚沙多了點。',
  c22Abort: '回來。剩餘場方自行。',
  c22Lamps: '燈再暗。等魚散。',
  c23Open: '密度掉了！快！',
  c23Hold: '先停。聽我說。',
  c23Standby: 'R-2 備著。你主搜。',
  c23Crew: '流在升。十二分窗口。',
  c23Task: 'R-1，先找洞，別追魚。',
  c23Fish: '魚在往外擠。',
  c23Found: '方位報。深度報。',
  c23Watch: '補網組出動。你盯著。',
  c23Circle: '周圍還有沒有裂。',
  c23Second: '小裂。也拍。',
  c23Eight: '八分。流更大。',
  c23Home: '補網到位。你們可收。',
  c23Idle: 'R-1，先看網線在哪裡斷。',
  c23Timeout: '窗口關了。已查範圍交網台。',
  c23Lamps: '燈別太亮！',
  c23Chase: '別追魚！找洞！',
  c23Relief: '補網到位。你們可收。',
  c23Nice: '回收。漂亮。',
  c23Right: '這趟你做得對。',
  c23Abort1: '中止。座標已交。',
  c23Abort2: '回收！現在！',
  c23Back: '回來的人，才有下一趟。',
  c23Coffee: '先喝。報告後補。',
  c23Anchor: '漁班說看見歪掉的錨。沒拍到。',
  c23Sign: '主駕那欄留給你。我簽備援。',
  c23Gold: '洞位準。監看到位。',
  c23Silver: '主洞有了。窗口判斷得當。',
  c23Bronze: '座標勉強。嚇到魚群。',
  c23AbortVerdict: '對。人機網都還在。',
  c23Schedule: '八月二十八日 · 風場試單 · C 腿｜平潮還剩二十分鐘',
  endNumber: '第二章 · 終',
  endTitle: '養殖場',
  endClient: '青灣箱網 · 折帆灣',
  endSub: 'NET PENS · CHAPTER END',
  c23Continue: '待續',
  continueClient: 'YX 海事服務 · 排班簿',
  continueSub: 'TO BE CONTINUED',
});

// Who speaks each line (lines.csv 角色 column).
const SPEAKER_BY_LINE = Object.freeze({
  c21Open: 'weng',
  c21Crew: 'weng',
  c21Task: 'lin',
  c21Billow: 'weng',
  c21Snag: 'zhou',
  c21Report: 'weng',
  c21Logged: 'lin',
  c21Second: 'zhou',
  c21Lap: 'zhou',
  c21Home: 'weng',
  c21Idle: 'lin',
  c21Timeout: 'lin',
  c21Done: 'lin',
  c21Gold: 'lin',
  c21Silver: 'lin',
  c21Bronze: 'lin',
  c21Abort: 'lin',
  c21Fast: 'weng',
  c22Open: 'weng',
  c22Crew: 'lin',
  c22Task: 'zhou',
  c22Silt: 'lin',
  c22Lift: 'zhou',
  c22Basket: 'fang',
  c22Third: 'ma',
  c22Enough: 'weng',
  c22Idle: 'lin',
  c22Timeout: 'lin',
  c22Done: 'lin',
  c22Gold: 'lin',
  c22Silver: 'lin',
  c22Bronze: 'lin',
  c22Abort: 'lin',
  c22Lamps: 'weng',
  c23Open: 'weng',
  c23Hold: 'lin',
  c23Standby: 'ma',
  c23Crew: 'fang',
  c23Task: 'lin',
  c23Fish: 'zhou',
  c23Found: 'lin',
  c23Watch: 'weng',
  c23Circle: 'lin',
  c23Second: 'zhou',
  c23Eight: 'fang',
  c23Home: 'weng',
  c23Idle: 'lin',
  c23Timeout: 'lin',
  c23Lamps: 'weng',
  c23Chase: 'weng',
  c23Relief: 'weng',
  c23Nice: 'lin',
  c23Right: 'ma',
  c23Abort1: 'lin',
  c23Abort2: 'fang',
  c23Back: 'ma',
  c23Coffee: 'weng',
  c23Anchor: 'weng',
  c23Sign: 'ma',
  c23Gold: 'lin',
  c23Silver: 'lin',
  c23Bronze: 'lin',
  c23AbortVerdict: 'lin',
});

export function speakerFor(lineId) {
  const key = SPEAKER_BY_LINE[lineId] || 'lin';
  return STRINGS.speakers[key] || STRINGS.speakers.lin;
}

export function locationFor(contractId) {
  if (contractId === 'c2_mort_recovery') return [STRINGS.site, STRINGS.mortSub];
  if (contractId === 'c2_escape_event') return [STRINGS.site, STRINGS.escapeSub];
  return [STRINGS.site, STRINGS.netSub];
}

/** Readout text for the lower-right gauge: the escape window, net-circuit coverage or the basket count. */
export function readoutText(readout) {
  if (!readout) return '';
  if (readout.kind === 'window') {
    const total = Math.ceil(Number(readout.value) || 0);
    const clock = `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
    return STRINGS.readout.window.replace('{t}', clock);
  }
  if (readout.kind === 'lap') return STRINGS.readout.lap.replace('{n}', String(Math.round(readout.value * 100)));
  return STRINGS.readout.basket.replace('{n}', String(readout.value));
}
