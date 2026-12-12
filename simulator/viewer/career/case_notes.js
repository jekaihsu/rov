// Optional paper trail on the work orders. The stationery belongs to the story, but only the pilot's
// own filed wind-farm report can supply a photograph, its depth or its pay. Reading earns nothing.
import { localize } from '../i18n/index.js';

const STRINGS = localize('career.case_notes', {
  lin: '林岑',
  receipt: '簽收聯',
  august: '八月 · 風場維運班',
  scope: 'W-0828　B 腿陽極外觀　收件人＿＿＿＿',
  ask: '這格怎麼又空著？筆借我一下。你只簽拍過的那一欄。',
  index: '附件簿',
  september: '九月 · 電信班來件',
  entry: '電信海纜修復單　附件三　W-0828　缺頁',
  puzzle: '八二八？那是風場的單號。兩個地方，兩家業主。先別裝訂，我打回去問。',
  envelope: '林岑的信封',
  october: '十月 · 余禾補傳的第三頁',
  copy: 'W-0828　島際電信海纜已停用　現場確認單位　YX 海事服務',
  voice: '「這條線停用了？昨天診所還用它回傳病歷。」',
  compare: '拆開信封，對照原件',
  original: '八月 · 風場原件',
  paid: '班簿　B 腿陽極照已交　實領 {pay} 元',
  depth: '拍攝深度 {depth} m',
  missing: '班簿裡找不到可核對的交件紀錄。',
  kept: '八月我就覺得這張單有問題。原件我偷偷留下來了。我連你都瞞著。',
  realize: '我們只接了風場的活。剛才聽見余禾說診所……我才明白，可能有人拿我們的簽收聯，把還在用的海纜報成了廢纜。',
});

const CABLE_ORDERS = new Set(['c4_negative', 'c4_perimeter', 'c5_suspend', 'c5_callback']);

// The log runs oldest first. A later replay cannot replace the receipt that preceded the telecom job.
function originalReport(save) {
  const log = save.logbook || [];
  // The bounded log may have lost both the first receipt and the first telecom job. In that case even
  // a valid-looking wind report could be a recent repeat. Never silently attribute it to the earlier shift.
  const filed = log.filter(line => line.contract === 'c3_handoff' && line.outcome === 'complete');
  if (save.contracts?.c3_handoff?.completed > filed.length) return STRINGS.missing;
  for (const line of log) {
    if (CABLE_ORDERS.has(line.contract) && line.outcome !== 'aborted') break;
    if (line.contract !== 'c3_handoff' || line.site !== 'wind_shadow' || line.legacy || line.incident) continue;
    if (line.outcome !== 'complete' || !(line.pay > 0)) continue;
    const photo = line.deliverables?.find(item => item.id === 'brace' && item.done);
    if (!photo) return STRINGS.missing;
    const paid = STRINGS.paid.replace('{pay}', line.pay.toLocaleString('en-US'));
    const depth = photo.capturePose?.[0];
    if (!Number.isFinite(depth)) return paid;
    return [paid, STRINGS.depth.replace('{depth}', depth.toFixed(1))].join(' · ');
  }
  return STRINGS.missing;
}

/** Only the selected, available contract supplies a page. The sealed section stays out of the DOM until opened. */
export function caseNotesFor(id, save, available) {
  if (!available) return null;
  if (id === 'c3_handoff') {
    return {
      title: STRINGS.receipt,
      pages: [[STRINGS.august, STRINGS.scope], [STRINGS.lin, STRINGS.ask]],
    };
  }
  if (id === 'c4_negative') {
    return {
      title: STRINGS.index,
      pages: [[STRINGS.september, STRINGS.entry], [STRINGS.lin, STRINGS.puzzle]],
    };
  }
  if (id !== 'c5_suspend' && id !== 'c5_callback') return null;
  return {
    title: STRINGS.envelope,
    pages: [[STRINGS.october, STRINGS.copy, STRINGS.voice]],
    action: STRINGS.compare,
    sealed: [
      [STRINGS.original, STRINGS.scope, originalReport(save)],
      [STRINGS.lin, STRINGS.kept, STRINGS.realize],
    ],
  };
}
