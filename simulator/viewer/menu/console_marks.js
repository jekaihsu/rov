// Original menu glyphs on a 24-unit grid. Only the adjacent translated labels are announced.
const PATHS = {
  resume: 'M6.5 4.5v15L19 12Z',
  restart: 'M4 4v6h6M4 10a8.5 8.5 0 1 1 .8 7',
  report: 'M4 4h16v13H9l-5 4ZM12 7v4m0 3v.1',
  folder: 'M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Zm0 4h18',
  story: 'M5 4h13.5v16H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm2 0v16m4-11h4m-4 4h3m7-6v10',
  training: 'M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5m-5 0 8-8m-4 4V4m0 4h4M12 2v2M2 12h2m8 8v2',
  settings: 'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 6a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z' +
    'm6 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0Zm-6 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0Z',
  exit: 'M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5',
  pin: 'M19 10c0 4-7 11-7 11S5 14 5 10a7 7 0 0 1 14 0Zm-4.5 0a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Z',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
};

export function menuGlyph(id) {
  const ns = 'http://www.w3.org/2000/svg';
  const icon = document.createElementNS(ns, 'svg');
  icon.setAttribute('viewBox', '0 0 24 24');
  icon.setAttribute('aria-hidden', 'true');
  icon.setAttribute('class', 'console-glyph');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', PATHS[id]);
  icon.append(path);
  return icon;
}
