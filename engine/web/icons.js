// The workbench uses one stroke weight at every size.
const iconPaths = {
  mark: '<path d="M3 7.8 19.2 3l1 3.4L4 11.2zM4 11h16.5v9H4zM7.3 6.7l3.7 2.5m2-4.2 3.7 2.5"/><path d="M8 16h5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  upload: '<path d="M12 15V3m-5 5 5-5 5 5M4 14v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
  script: '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h5"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m4 18 6-6 4 4 2-2 5 4"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16m10-16v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
  layers: '<path d="m3 8 9-5 9 5-9 5zm0 5 9 5 9-5m-18 4 9 5 9-5"/>',
  nodes: '<rect x="2.5" y="8.5" width="6" height="6" rx="1.3"/><rect x="15" y="3" width="6" height="6" rx="1.3"/><rect x="15" y="15" width="6" height="6" rx="1.3"/><path d="M8.5 11.5h2c2.8 0 1.5-5.5 4.5-5.5m-6.5 5.5h2c2.8 0 1.5 6.5 4.5 6.5"/>',
  shield: '<path d="m12 2 8 3v6c0 5-3 8-8 11-5-3-8-6-8-11V5z"/><path d="m8.5 11.5 2.5 2.5 4.5-5"/>',
  focus: '<path d="M3 8V3h5m8 0h5v5m0 8v5h-5M8 21H3v-5"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
  layout: '<rect x="3" y="3" width="6" height="7" rx="1"/><rect x="15" y="3" width="6" height="12" rx="1"/><path d="M3 15h6m-6 5h6m6 0h6"/>',
  copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 8V3H3v13h5"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  arrowUpRight: '<path d="M6 18 18 6M7 6h11v11"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  spark: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  chevronUp: '<path d="m6 15 6-6 6 6"/>',
  folder: '<path d="M3 6h7l2 2h9v12H3z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  edit: '<path d="m4 20 1-5L16 4l4 4L9 19zM14 6l4 4"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  audio: '<path d="M3 10v4m4-8v12m5-16v20m5-16v12m4-8v4"/>',
  sliders: '<path d="M4 6h7m4 0h5M4 12h2m4 0h10M4 18h11m4 0h1"/><circle cx="13" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  compare: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 2v20"/>',
  maximize: '<path d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6"/>'
};
iconPaths.x = iconPaths.close;
iconPaths.pencil = iconPaths.edit;
function icon(name, size = 18) {
  return '<svg aria-hidden="true" focusable="false" width="' + Number(size) + '" height="' + Number(size) +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' +
    (iconPaths[name] || '') + '</svg>';
}
