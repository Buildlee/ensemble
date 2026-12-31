const paths={
  sidebar:"M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm4 0v16",
  settings:"M10 3h4l.7 2.3 2 .9 2.2-1 2 3.6-1.7 1.7v2.9l1.7 1.7-2 3.7-2.2-.9-2 .9L14 21h-4l-.7-2.2-2-.9-2.2.9-2-3.7 1.7-1.7v-2.9L3 8.8l2-3.6 2.2 1 2-.9L10 3Zm5.4 9a3.4 3.4 0 1 0-6.8 0 3.4 3.4 0 0 0 6.8 0Z",
  project:"M3 18V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v1M3 18l2-7h17l-2 7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z",
  network:"M8 3h8v5H8ZM3 16h7v5H3Zm11 0h7v5h-7ZM12 8v4M6.5 16v-4h11v4",
  team:"M15 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2M9 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 1 0 0 7ZM16 4a3.4 3.4 0 0 1 0 6m1 4a4 4 0 0 1 4 4v2",
  engines:"M6 8h12v4a6 6 0 0 1-12 0ZM9 8V3m6 5V3m-3 15v3M4 8h16",
  history:"M3 4v5h5M3.5 9a9 9 0 1 1 .4 7M12 7v5l3 2",
  board:"M4 4h16v16H4zM9 4v16M4 9h16M14.5 9v11",
  arrow:"M5 12h14m-6-6 6 6-6 6",
  send:"M12 20V4m-7 7 7-7 7 7",
  right:"m9 6 6 6-6 6",down:"m6 9 6 6 6-6",back:"m14 6-6 6 6 6",
  plus:"M12 5v14M5 12h14",minus:"M5 12h14",close:"m6 6 12 12M18 6 6 18",
  fit:"M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M9 10h6v4H9Z",
  expand:"M14 4h6v6M4 14v6h6M13 11l7-7M4 20l7-7",collapse:"M20 10h-6V4M4 14h6v6m4-10 6-6M4 20l6-6",
  check:"m5 12 4 4 10-10",paused:"M8 5v14m8-14v14",play:"M6 4v16l14-8Z",
  stop:"M6 6h12v12H6Z",archive:"M4 9h16v11H4ZM3 4h18v5H3Zm6 9h6",
  edit:"m4 16 13-13 4 4L8 20l-5 1ZM14 6l4 4",
  sliders:"M4 7h3m4 0h9M4 17h9m4 0h3M7 4h4v6H7zm6 10h4v6h-4z",
  terminal:"M4 5h16v14H4Zm3 4 3 3-3 3m6 0h4",code:"m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  file:"M5 3h9l5 5v13H5Zm9 0v6h5M9 13h6m-6 4h5",
  refresh:"M20 4v5h-5M4 20v-5h5M20 9a8 8 0 0 0-15-1m-1 7a8 8 0 0 0 15 1",
  lock:"M5 10h14v10H5Zm3 0V7a4 4 0 0 1 8 0v3m-4 4v2",
  crown:"m3 6 4.5 4L12 4l4.5 6L21 6l-2 11H5Zm3 14h12",
  chat:"M4 4h16v13H9l-5 4ZM8 9h8m-8 4h5",mutual:"M3 8h17l-4-4M21 16H4l4 4",
  diff:"M8 4v16M4 8h8m2 8h7",copy:"M8 8h12v13H8ZM4 16V4h11",
  sun:"M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  moon:"M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z",auto:"M3 4h18v13H3Zm5 17h8m-4-4v4",
  menu:"M4 6h16M4 12h16M4 18h16",help:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM9 9a3 3 0 1 1 4 2.8c-1 .5-1 1-1 2.2m0 3h.01",
  warn:"M12 3 2 20h20ZM12 9v4m0 3.5h.01",dot:"M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0Z",
  trash:"M4 6h16M6 6l1 15h10l1-15m-9 0V3h6v3m-5 4v7m4-7v7",
  pulse:"M2 12h5l3-9 4 18 3-9h5",
  person:"M5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z",
  switch:"M6 5h12v14H6zM2 8v8m20-8v8",
  git:"M6 3v13m0-1c0-6 12 0 12-7M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM21 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z"
};
function icon(name,size=17){
  if(name==="ensemble")return `<img class="icon" width="${size}" height="${size}" src="ensemble.svg" alt="">`;
  return `<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]||paths.dot}"/></svg>`;
}
function esc(v){return String(v??"").replace(/[<>&"']/g,c=>({"<":"&lt;",">":"&gt;","&":"&amp;",'"':"&quot;","'":"&#39;"}[c]))}
function iconButton(act,ico,label,attr="",cls=""){
  return `<button class="tool ${cls}" data-act="${act}" title="${esc(label)}" aria-label="${esc(label)}" ${attr}>${icon(ico)}</button>`;
}
function avatar(person,n=34){
  const id=person?.engine;
  const designs={
    hermes:`<path d="m4 15 5-9v12l6-12v12l5-9"/>`,
    codex:`<path d="m8 6-5 6 5 6m8-12 5 6-5 6m-2-13-4 14"/>`,
    opencode:`<path d="M5 5h14v14H5Z"/><path d="M10 11h4v5h-4z" fill="currentColor" stroke="none"/>`,
    antigravity:`<path d="M3 18c4 0 5-12 9-12s5 12 9 12M8.5 18l3.5-6 3.5 6"/>`,
    api:`<path d="M12 3 4 7.5v9L12 21l8-4.5v-9Z"/><path d="m8.5 12 2.2 2.2 4.8-4.8"/>`
  };
  return `<span class="avatar ${Object.hasOwn(designs,id)?id:"local"}" style="--size:${n}px" aria-hidden="true"><svg width="70%" height="70%" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="2">${designs[id]||'<path d="M4 7l8-4 8 4v10l-8 4-8-4Zm0 0 8 5 8-5M12 12v9"/>'}</svg></span>`;
}
