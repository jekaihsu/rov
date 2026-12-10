// Between-job fragments (docs/story/between-missions.md): which beat follows which work order,
// how long it runs, which deck camera each shot uses, and the four-language copy. Pure data. between_board.js
// turns a beat into a K2 storyboard (3D work-boat deck with the Y7 crew); between_player.js plays it.
// The cable-crisis beats follow the K1 storyboard placements that already have a job; the chapter-five
// bulletin stays gated until that job exists. Seen fragments are kept per career save (saveStamp).
import { localize } from '../i18n/core.js';

const STRINGS = localize('story.between_model', {
  skip: '跳過',
  logTab: '日誌',
  logEmpty: '結算後的片段會留在這裡，可以再看一次。',
  replay: '再看一次',
  placeDeck: '向潮號 · 甲板',
  placePhone: '向潮號 · 簡訊',
  placeLog: '向潮號 · 工作日誌',
  placeAis: '向潮號 · 值班紙',
  placeNews: '汐頁台',
  placeCard: '向潮號 · 排班簿',
  toBeContinued: '待續',
  station: '汐頁台',
  newsKicker: '快訊',
  aisLabel: '識別',
  aisBlank: '（空白）',
  aisSeen: '目視船影',
  speakerZhou: '周楷',
  speakerFang: '方晴',
  speakerYeh: '葉理',
  speakerWeng: '翁慈',
  speakerMa: '馬力',
  speakerCard: '字卡',
  speakerBulletin: '播報',
  notePhoto: '池壁照。餘纜從右側進來。',
  noteMug: '排班簿上的茶杯印。',
  noteFold: '樁號朝外。',
  noteForward: '轉自翁慈。',
  noteAis: '船名欄沒有填。',
  noteScale: '舊照的尺點被兩指遮住。',
  noteLoto: '隔離單。確認時間還沒填。',
  notePlot: '已掃範圍。次日起掃點留在邊上。',
  noteTide: '左欄預報。右欄才是下水時間。',
  noteOutage: '港區線路時斷時通。夜班改用複寫紙。',
  noteCorner: '交班圖的白框還缺一角。',
  noteHole: '三號圈。洞位先留給補網班。',
  noteRoster: '季末排班。主駕欄空著。',
  noteAnchor: '漁班說看見歪掉的錨。沒有照片。',
  noteMap: '礫環海峽。只有示意，沒有旗幟。',
  titleP1: '池壁的另一面',
  titleP2: '杯底的圈',
  titleP3: '樁號朝外',
  titleC11: '尺上的兩點',
  titleC12: '幾點回的話',
  titleC13: '搜尋圖',
  titleC14: '兩欄潮時',
  titleC21: '白框的一角',
  titleC22: '洞位先留',
  titleC23: '八月二十八日',
  titleNews: '早間快訊',
  lineP1103: '線從右邊進來。這面也留著。',
  lineP2103: '杯底這個圈，正好圈到你的班。',
  lineP3103: '我把樁號朝外摺。夜班一翻就找到。',
  lineP3106: '葉姐，樁號這樣印，船上也看得清。',
  lineC11103: '少這兩點，誰還敢報厚度？',
  lineC12103: '下班的人也得知道，是幾點回的話。',
  lineC13103: '這張圖我收。明早不用從頭找。',
  lineC14103: '左欄是預報。右欄才是我們下水的時間。',
  lineC14106: '葉姐說你們會留未查範圍。我的網也要。',
  lineC21103: '藍筆借我。這面紙還缺個水深。',
  lineC21106: '翁姐，白框那一角我替夜班印大了。',
  lineC22103: '先留洞位給補網班。籃子我來數。',
  lineC23103: '主駕那欄留給你。我簽備援。',
  lineC23104: '八月二十八日 · 風場試單 · C 腿｜平潮還剩二十分鐘',
  lineK1P01: '我看得見船，識別欄是空的。',
  lineK1H01: '港裡又斷線了。底聯我送過去。',
  lineK1A01: '漁班說看見歪掉的錨。沒拍到。',
  lineK1N01: '序岬國入侵霧汀邦，攻擊海底通訊電纜。',
});

export { STRINGS };

// filter: deck uses the boat subtitle (music may duck). dry is a message with no radio colour.
// broadcast is the station lower-third, also dry.
function shot(seconds, scene, extra) {
  return { seconds, scene, overlay: scene, filter: 'deck', ...extra };
}

export const BEATS = [
  {
    id: 'p1',
    after: 'p1_pool_checkout',
    before: 'p2_open_water',
    titleKey: 'titleP1',
    shots: [
      shot(4, 'deck', { camera: 'wide', noteKey: 'notePhoto' }),
      shot(8, 'deck', {
        camera: 'mid', speakerKey: 'speakerZhou', lineKey: 'lineP1103', voiceId: 'P1-103', noteKey: 'notePhoto',
      }),
    ],
  },
  {
    id: 'p2',
    after: 'p2_open_water',
    before: 'c1_pier_level1',
    titleKey: 'titleP2',
    shots: [
      shot(12, 'deck', {
        camera: 'mid', speakerKey: 'speakerFang', lineKey: 'lineP2103', voiceId: 'P2-103', noteKey: 'noteMug',
      }),
    ],
  },
  {
    id: 'p3',
    after: 'c1_pier_level1',
    before: 'c1_pier_level2',
    titleKey: 'titleP3',
    anomaly: 'vessel',
    shots: [
      shot(8, 'phone', {
        camera: 'phone', filter: 'dry', speakerKey: 'speakerYeh', lineKey: 'lineP3103', voiceId: 'P3-103',
        noteKey: 'noteFold', clock: '07:12',
      }),
      shot(7, 'phone', {
        camera: 'phone', filter: 'dry', speakerKey: 'speakerWeng', lineKey: 'lineP3106', voiceId: 'P3-106',
        noteKey: 'noteForward', clock: '07:15',
      }),
      shot(9, 'ais', {
        camera: 'vessel', speakerKey: 'speakerFang', lineKey: 'lineK1P01', voiceId: 'K1-P01', noteKey: 'noteAis',
      }),
    ],
  },
  {
    id: 'c11',
    after: 'c1_pier_level2',
    before: 'c1_hull_fouling',
    titleKey: 'titleC11',
    shots: [
      shot(12, 'deck', {
        camera: 'mid', speakerKey: 'speakerMa', lineKey: 'lineC11103', voiceId: 'C11-103', noteKey: 'noteScale',
      }),
    ],
  },
  {
    id: 'c12',
    after: 'c1_hull_fouling',
    before: 'c1_dropped_object',
    titleKey: 'titleC12',
    shots: [
      shot(14, 'log', {
        camera: 'mid', speakerKey: 'speakerFang', lineKey: 'lineC12103', voiceId: 'C12-103', noteKey: 'noteLoto',
      }),
    ],
  },
  {
    id: 'c13',
    after: 'c1_dropped_object',
    before: 'c1_signoff_exam',
    titleKey: 'titleC13',
    shots: [
      shot(12, 'phone', {
        camera: 'mid', filter: 'dry', speakerKey: 'speakerYeh', lineKey: 'lineC13103', voiceId: 'C13-103',
        noteKey: 'notePlot', clock: '05:48',
      }),
    ],
  },
  {
    id: 'c14',
    after: 'c1_signoff_exam',
    before: 'c2_net_inspection',
    titleKey: 'titleC14',
    anomaly: 'outage',
    shots: [
      shot(8, 'log', {
        camera: 'mid', speakerKey: 'speakerFang', lineKey: 'lineC14103', voiceId: 'C14-103', noteKey: 'noteTide',
      }),
      shot(8, 'phone', {
        camera: 'mid', filter: 'dry', speakerKey: 'speakerWeng', lineKey: 'lineC14106', voiceId: 'C14-106',
        noteKey: 'noteTide', clock: '16:20',
      }),
      shot(10, 'news', {
        camera: 'wide', filter: 'broadcast', speakerKey: 'speakerYeh', lineKey: 'lineK1H01', voiceId: 'K1-H01',
        noteKey: 'noteOutage',
      }),
    ],
  },
  {
    id: 'c21',
    after: 'c2_net_inspection',
    before: 'c2_mort_recovery',
    titleKey: 'titleC21',
    shots: [
      shot(10, 'deck', {
        camera: 'mid', speakerKey: 'speakerWeng', lineKey: 'lineC21103', voiceId: 'C21-103', noteKey: 'noteCorner',
      }),
      shot(10, 'phone', {
        camera: 'phone', filter: 'dry', speakerKey: 'speakerYeh', lineKey: 'lineC21106', voiceId: 'C21-106',
        noteKey: 'noteCorner', clock: '11:05',
      }),
    ],
  },
  {
    id: 'c22',
    after: 'c2_mort_recovery',
    before: 'c2_mooring_exam',
    titleKey: 'titleC22',
    shots: [
      shot(12, 'deck', {
        camera: 'mid', speakerKey: 'speakerZhou', lineKey: 'lineC22103', voiceId: 'C22-103', noteKey: 'noteHole',
      }),
    ],
  },
  {
    id: 'c23',
    after: 'c2_mooring_exam',
    before: '',
    titleKey: 'titleC23',
    anomaly: 'anchor',
    shots: [
      shot(8, 'deck', {
        camera: 'mid', speakerKey: 'speakerMa', lineKey: 'lineC23103', voiceId: 'C23-103', noteKey: 'noteRoster',
      }),
      shot(8, 'deck', {
        camera: 'mid', speakerKey: 'speakerWeng', lineKey: 'lineK1A01', voiceId: 'K1-A01', noteKey: 'noteAnchor',
      }),
      shot(8, 'card', {
        camera: 'wide', filter: 'dry', speakerKey: 'speakerCard', lineKey: 'lineC23104', noteKey: 'noteRoster',
      }),
      shot(4, 'card', { camera: 'wide', filter: 'dry', lineKey: 'toBeContinued', noteKey: 'noteMap' }),
    ],
  },
  {
    id: 'k1-news',
    after: 'c5_shore_bulletin',
    before: '',
    titleKey: 'titleNews',
    anomaly: 'news',
    shots: [
      shot(6, 'news', { camera: 'wide', filter: 'broadcast', noteKey: 'noteMap' }),
      shot(10, 'news', {
        camera: 'wide', filter: 'broadcast', speakerKey: 'speakerBulletin', lineKey: 'lineK1N01', voiceId: 'K1-N01',
        noteKey: 'noteMap',
      }),
    ],
  },
];

export const BETWEEN_KEY = 'rov.between.v1';
const MIN_SECONDS = 10;
const MAX_SECONDS = 30;

export function beatById(id) {
  return BEATS.find(function match(beat) {
    return beat.id === id;
  }) || null;
}

export function beatAfter(contractId) {
  return BEATS.find(function match(beat) {
    return beat.after === contractId;
  }) || null;
}

export function beatBefore(contractId) {
  return BEATS.find(function match(beat) {
    return beat.before === contractId;
  }) || null;
}

export function beatSeconds(beat) {
  return beat.shots.reduce(function add(total, entry) {
    return total + entry.seconds;
  }, 0);
}

export function shotAt(beat, elapsed) {
  let cursor = 0;
  for (const entry of beat.shots) {
    cursor += entry.seconds;
    if (elapsed < cursor) return entry;
  }
  return beat.shots[beat.shots.length - 1];
}

export function inRange(beat) {
  const seconds = beatSeconds(beat);
  return seconds >= MIN_SECONDS && seconds <= MAX_SECONDS;
}

// The career save a seen-list belongs to: its creation stamp. A new, reset or imported career has another stamp,
// so its fragments play again once; within one save each plays once.
export const CAREER_RECORD = 'rov.career.v1';

export function saveStamp(storage = browserStorage()) {
  try {
    const career = JSON.parse(storage?.getItem(CAREER_RECORD) || '');
    return typeof career?.createdAt === 'string' ? career.createdAt : '';
  } catch {
    return '';
  }
}

function readStore(storage) {
  const save = saveStamp(storage);
  try {
    const parsed = JSON.parse(storage.getItem(BETWEEN_KEY) || '');
    const owner = typeof parsed?.save === 'string' ? parsed.save : '';
    const list = Array.isArray(parsed?.seen) && owner === save ? parsed.seen : [];
    const seen = list.filter(function text(id) {
      return typeof id === 'string' && beatById(id);
    });
    return { version: 2, save, seen };
  } catch {
    return { version: 2, save, seen: [] };
  }
}

function browserStorage() {
  try {
    if (globalThis.localStorage) return globalThis.localStorage;
  } catch {
    // Private windows can throw on access.
  }
  return null;
}

export function loadSeen(storage = browserStorage()) {
  if (!storage) return [];
  return readStore(storage).seen;
}

export function hasSeen(id, storage = browserStorage()) {
  if (!storage) return false;
  return readStore(storage).seen.includes(id);
}

export function markSeen(id, storage = browserStorage()) {
  if (!storage || !beatById(id)) return [];
  const record = readStore(storage);
  if (!record.seen.includes(id)) record.seen.push(id);
  try {
    storage.setItem(BETWEEN_KEY, JSON.stringify(record));
  } catch {
    // Storage full or refused: the fragment may play again next time.
  }
  return record.seen;
}

// A full report increments completed. A partial report still writes a best score or a logbook line.
export function reportFiled(save, contractId) {
  const record = save?.contracts?.[contractId];
  if ((record?.completed || 0) > 0) return true;
  if ((record?.best || 0) > 0) return true;
  if (record?.medal && record.medal !== 'none') return true;
  const book = save?.logbook;
  if (!Array.isArray(book)) return false;
  return book.some(function filed(line) {
    return line?.contract === contractId && (line.outcome === 'complete' || line.outcome === 'partial');
  });
}

export function pendingBefore(contractId, save, storage = browserStorage()) {
  const beat = beatBefore(contractId);
  if (!beat || hasSeen(beat.id, storage)) return null;
  if (!reportFiled(save, beat.after)) return null;
  return beat;
}

export function shouldPlayAfter(contractId, outcome, storage = browserStorage()) {
  if (outcome !== 'complete' && outcome !== 'partial') return null;
  const beat = beatAfter(contractId);
  if (!beat || hasSeen(beat.id, storage)) return null;
  return beat;
}
