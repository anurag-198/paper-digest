function indexDigest({editions, profile}) {
  const tracks = Object.fromEntries(profile.tracks.map(t => [t.id, t]));
  const papers = editions.flatMap(issue => issue.papers);
  return {editions, profile, tracks, byId:new Map(papers.map(p => [p.id, p]))};
}
let {editions, profile, tracks, byId} = indexDigest(window.digest);
const sydneyDate = new Intl.DateTimeFormat('sv-SE', {timeZone:'Australia/Sydney'});
let checkingEdition = false;
let lastEditionCheck = 0;
const main = document.querySelector('main');
const dialog = document.querySelector('dialog');
const theme = document.querySelector('#theme');
const titles = { today: 'Today', archive: 'Archive', saved: 'Saved', interests: 'Interests' };
const paths = {
  today: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M12 9h6m-6 4h6"/>',
  archive: '<rect x="2.5" y="4" width="19" height="4.5" rx="1"/><path d="M4.5 9v10a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1V9M10 12h4"/>',
  saved: '<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4.5L5 21V4a1 1 0 0 1 1-1z"/>',
  interests: '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.4"/><circle cx="15" cy="17" r="2.4"/>',
  moon: '<path d="M20.7 14a9 9 0 0 1-11-11 9.2 9.2 0 1 0 11 11z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  vision: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8" cy="9" r="1.5"/><path d="m4 18 5-5 3 3 4-5 5 6"/>',
  agents: '<path d="M5 8V5a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3M12 4V2"/><rect x="3" y="8" width="18" height="12" rx="3"/><path d="M8.5 13v2m7-2v2M1 13v2m22-2v2"/>',
  human: '<circle cx="9" cy="8" r="3.5"/><path d="M2 20v-1a6 5 0 0 1 6-5h2a6 5 0 0 1 6 5v1m0-15a3.5 3.5 0 0 1 0 6.5M18 14q4 1 4 6"/>',
  improve: '<path d="M4 11a8 8 0 0 1 14-4l2 2m0-5v5h-5m5 4a8 8 0 0 1-14 4l-2-2m0 5v-5h5"/>',
  star: '<path fill="currentColor" stroke="none" d="m12 1 3.2 7.1L23 9l-5.8 5.4 1.6 7.8-6.8-4-6.8 4 1.6-7.8L1 9l7.8-.9z"/>',
  arrow: '<path d="M4 12h16m-7-7 7 7-7 7"/>',
  out: '<path d="M5 19 19 5M6 5h13v13"/>',
  close: '<path d="m6 6 12 12m0-12L6 18"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v8q0 2 2 2"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  file: '<path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM13 2v7h7M8 13h8m-8 4h6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  search: '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>'
};
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24">${paths[name]}</svg>`;
const esc = text => String(text).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
function date(value, full = false) {
  const options = full ? {weekday:'long', day:'numeric', month:'long', year:'numeric'} :
    {day:'numeric', month:'short', year:'numeric'};
  return new Date(value + 'T12:00:00').toLocaleDateString('en-AU', options);
}

let prefs = {};
try { prefs = JSON.parse(localStorage.getItem('paperOrbit')) || {}; } catch {}
const saved = new Set(prefs.saved);
const read = new Set(prefs.read);
let dark = prefs.dark ?? matchMedia('(prefers-color-scheme: dark)').matches;
let page, timer;
function notify(text) {
  const notice = document.querySelector('#notice');
  notice.textContent = text;
  clearTimeout(timer);
  timer = setTimeout(() => notice.textContent = '', 2600);
}
function persist() {
  try {
    localStorage.setItem('paperOrbit', JSON.stringify({saved:[...saved], read:[...read], dark}));
  } catch { notify('Storage unavailable. Changes last for this visit.'); }
}
function applyTheme() {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  theme.innerHTML = icon(dark ? 'sun' : 'moon');
  theme.title = dark ? 'Use light mode' : 'Use dark mode';
  theme.setAttribute('aria-label', theme.title);
  document.querySelector('meta[name="theme-color"]').content = dark ? '#131720' : '#fafaf8';
}
theme.onclick = () => { dark = !dark; applyTheme(); persist(); drawOrbit(); };
const tag = id => `<span class="tag ${id}">${icon(id)}${esc(tracks[id].name)}</span>`;
const link = (url, label) => `<a target="_blank" rel="noopener noreferrer" href="${esc(url)}">${label}${icon('out')}</a>`;
function paperUrl(p) {
  return p.version ? 'https://arxiv.org/abs/' + p.version : p.record;
}
function pdfUrl(p) {
  return p.version ? 'https://arxiv.org/pdf/' + p.version : null;
}
function badge(p) {
  return `<span class="venue">${link(p.record || paperUrl(p), esc(p.venue || 'arXiv preprint'))}</span>`;
}
function zoteroButton(p) {
  return `<button data-zotero="${p.id}"><b aria-hidden="true">Z</b>Zotero</button>`;
}
function bookmark(p) {
  const active = saved.has(p.id);
  const label = active ? 'Remove from saved' : 'Save paper';
  return `<button data-save="${p.id}" class="icon-button bookmark" title="${label}" aria-label="${label}" aria-pressed="${active}">${icon('saved')}</button>`;
}
function highlight(text) {
  return esc(text).replace(/\b\d+(?:\.\d+)?(?:\s*(?:percentage points?|points?|pp\b|%|×))/gi, '<strong>$&</strong>');
}
function card(p) {
  const authors = p.authors.length > 2 ? p.authors[0] + ' et al.' : p.authors.join(' & ');
  return `<article>
    <div class="row">${tag(p.track)}${p.top ? `<span class="pick">${icon('star')}Top pick</span>` : ''}${bookmark(p)}</div>
    <h2><button data-open="${p.id}">${esc(p.title)}</button></h2>
    <div class="meta">${esc(authors)} <span>·</span> ${date(p.published)} ${badge(p)}</div>
    <div class="overview">
      <p class="gap"><strong>Research gap</strong> ${esc(p.gap)}</p>
      <p><strong>Approach</strong> ${esc(p.approach)}</p>
      <p><strong>Key result</strong> ${highlight(p.result)}</p>
    </div>
    <div class="actions"><button class="primary" data-open="${p.id}">Read brief ${icon('arrow')}</button>
      ${read.has(p.id) ? `<span class="read">${icon('check')}Read</span>` : ''}
      ${zoteroButton(p)}
      ${pdfUrl(p) ? link(pdfUrl(p), 'PDF') : link(paperUrl(p), 'Paper')}</div>
  </article>`;
}
const grid = papers => `<div class="grid">${papers.map(card).join('')}</div>`;

function synthesis(issue) {
  const ideas = issue.synthesis;
  if (!ideas) return '';
  return `<section class="synthesis">
    <h3>Connecting the dots</h3>
    <p>${esc(ideas.connection)}</p>
    <h4>AI-generated research question</h4>
    <p class="question">${esc(ideas.question)}</p>
    <p><strong>Suggested experiment</strong> ${esc(ideas.experiment)}</p>
  </section>`;
}

function list() {
  const filter = main.querySelector('select')?.value;
  const query = main.querySelector('input')?.value.trim().toLowerCase() || '';
  const issues = page === 'today' ? editions.slice(0, 1) : editions;
  const html = issues.map(issue => {
    const papers = issue.papers.filter(p => {
      if (page === 'saved' && !saved.has(p.id)) return false;
      if (filter && filter !== p.track) return false;
      return [p.title, ...p.authors, ...p.projects, p.venue || 'arXiv preprint', p.gap, p.approach, p.result, issue.date, date(issue.date, true)]
        .join(' ').toLowerCase().includes(query);
    });
    if (!papers.length) return '';
    const heading = page === 'today' ? '' : `<h3>${date(issue.date, true)}</h3>`;
    const complete = page !== 'saved' && !query && !filter;
    return heading + grid(papers) + (complete ? synthesis(issue) : '');
  }).join('');
  const empty = page === 'saved' && !saved.size ? 'Tap the bookmark on any paper to save it on this device.' : 'No papers match these filters.';
  main.querySelector('#list').innerHTML = html || `<p class="empty">${empty}</p>`;
}
function render() {
  dialog.close();
  page = Object.hasOwn(titles, location.hash.slice(1)) ? location.hash.slice(1) : 'today';
  document.title = titles[page] + ' · Paper Orbit';
  document.querySelector('nav').innerHTML = Object.entries(titles).map(([id,name]) =>
    `<a href="#${id}" ${id===page?'aria-current="page"':''}>${icon(id)}${name}</a>`).join('');
  const latest = editions[0];
  const local = sydneyDate.format(new Date());
  const heading = local === latest.date ? 'Today’s digest' : 'Latest digest';
  const sub = {archive:'Search previous editions by date, author, project or title.', saved:'Your bookmarks on this device.', interests:'The research tracks and projects behind your daily picks.'};
  main.innerHTML = page === 'today' ? `<section class="hero">
    <canvas aria-hidden="true"></canvas>
    <div class="hero-copy"><div class="date">${icon('calendar')}${date(latest.date, true)}</div>
    <h1>${heading}</h1>
    <div class="stats">4 papers <span>·</span> ${new Set(latest.papers.map(p=>p.track)).size} research tracks</div></div>
    </section>` : `<section class="heading"><h1>${titles[page]}</h1><p>${sub[page]}</p></section>`;
  if (page === 'interests') {
    main.insertAdjacentHTML('beforeend', `<div class="grid">${profile.tracks.map(t =>
      `<article>${tag(t.id)}<p>${esc(t.description)}</p></article>`).join('')}</div>
      <h3>Active projects</h3><ul>${profile.projects.map(p=>`<li>${esc(p.name)}</li>`).join('')}</ul>
      <p>Each four-paper edition aims for three verified publications and favors a recent arXiv preprint for the fourth pick. When fewer accepted papers qualify, other relevant papers fill the edition. Venue badges link to publication records.</p>
      <p>Nomic embeddings match papers to your research tracks. Qwen3.5-4B reranks up to 24 candidates. Verified publication contributes 30% of the ranking score. The site owner can edit the research profile in ${window.digest.repository ? link(window.digest.repository + '/edit/main/profile.json', 'profile.json') : 'profile.json'}.</p>`);
  } else {
    if (page !== 'today') {
      main.insertAdjacentHTML('beforeend', `<div class="filters"><label>${icon('search')}<input aria-label="Search papers" type="search" placeholder="Search papers"></label>
      <select aria-label="Filter by track"><option value="">All research tracks</option>${profile.tracks.map(t =>
      `<option value="${t.id}">${esc(t.name)}</option>`).join('')}</select></div>`);
      main.querySelector('input').oninput = list;
      main.querySelector('select').onchange = list;
    }
    main.insertAdjacentHTML('beforeend', '<div id="list"></div>');
    list();
  }
  drawOrbit();
  window.scrollTo(0, 0);
  refreshEdition();
}

async function refreshEdition() {
  if (page !== 'today' || document.hidden || dialog.open) return;
  if (editions[0].date >= sydneyDate.format(new Date())) return;
  main.querySelector('h1').textContent = 'Latest digest';
  if (!['http:', 'https:'].includes(location.protocol) || !navigator.onLine || checkingEdition) return;
  if (Date.now() - lastEditionCheck < 30000) return;
  lastEditionCheck = Date.now();
  checkingEdition = true;
  try {
    const response = await fetch('digest.json', {cache:'no-cache', signal:AbortSignal.timeout(20000)});
    if (!response.ok) return;
    const updated = await response.json();
    if (updated.editions[0].date <= editions[0].date) return;
    if (page !== 'today' || document.hidden || dialog.open) return;
    ({editions, profile, tracks, byId} = indexDigest(updated));
    window.digest = updated;
    render();
  } catch {
    // Keep the embedded edition available while offline or during a deployment.
  } finally {
    checkingEdition = false;
  }
}
function reportedSections(p) {
  return [
    ['Motivation', p.motivation], ['Research gap', p.gap], ['Problem statement', p.problem],
    ['Approach', p.approach], ['What’s new', p.novelty], ['Key result', p.result],
    ['Limitations', p.limitations]
  ];
}
function ideasFor(p) {
  return [['Project relevance', p.why], ['Research opportunity', p.opportunity],
          ['Experiment to try', p.experiment]];
}
function renderSections(sections) {
  return sections.map(([label, text]) =>
    `<h4>${label}</h4><p>${label === 'Key result' ? highlight(text) : esc(text)}</p>`).join('');
}
function resources(p) {
  return `<div class="links">${badge(p)}${p.record && p.version ? link(paperUrl(p),'arXiv') : ''}${pdfUrl(p) ? link(pdfUrl(p),icon('file')+'PDF') : ''}${p.code ? link(p.code,'Code') : ''}</div>`;
}
function brief(p) {
  dialog.querySelector('.inside').innerHTML = `<div class="row">${tag(p.track)}${bookmark(p)}<button class="icon-button" aria-label="Close brief" data-close>${icon('close')}</button></div>
  <h2 id="paper-title">${esc(p.title)}</h2><div class="meta">${esc(p.authors.join(', '))} · ${date(p.published)}</div>
  <details><summary>Based on the abstract · View source</summary><p>${esc(p.abstract)}</p></details>
  ${renderSections(reportedSections(p))}
  <section class="ideas"><h3>Ideas for your research</h3><small>AI-generated suggestions</small>
  ${renderSections(ideasFor(p))}</section>
  <h4>Resources</h4>${resources(p)}
  <div class="tools">${zoteroButton(p)}<button data-copy="${p.id}">${icon('copy')}Copy research note</button><button data-read="${p.id}"></button></div>
  <small>Paste the research note into your personal Zotero library.</small>
  <textarea aria-label="Note template" hidden readonly></textarea>`;
  updateRead(p.id);
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
function updateRead(id) {
  const button = dialog.querySelector('[data-read]');
  button.innerHTML = read.has(id) ? icon('check')+'Mark unread' : 'Mark as read';
}
function zotero(p) {
  const url = paperUrl(p);
  const canShare = navigator.share && (!navigator.canShare || navigator.canShare({url}));
  dialog.querySelector('.inside').innerHTML = `
    <div class="row"><h2 id="paper-title">Zotero</h2><button class="icon-button" aria-label="Close Zotero" data-close>${icon('close')}</button></div>
    <p class="paper-name">${esc(p.title)}</p>
    <h4>Save paper</h4>
    <p>On your phone, share the paper link and choose Zotero. On desktop, open the paper and click the ${link('https://www.zotero.org/download/', 'Zotero Connector')} in your browser.</p>
    <div class="tools save-tools">${canShare ? `<button data-share="${p.id}">Share paper</button>` : ''}${link(url,'Open paper')}</div>
    <h4>Add your research note</h4>
    <p>Copy the research gap, approach, results and suggested experiment. In Zotero, select the saved paper, add a note and paste.</p>
    <div class="tools save-tools"><button data-copy="${p.id}">${icon('copy')}Copy research note</button>${link('https://www.zotero.org/mylibrary','Open Zotero Library')}</div>
    <textarea aria-label="Research note" hidden readonly></textarea>
    <button class="primary" data-open="${p.id}">Read brief</button>`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  dialog.querySelector('[data-close]').focus();
}
async function sharePaper(p) {
  try {
    await navigator.share({title:p.title, url:paperUrl(p)});
  } catch (error) {
    if (error.name !== 'AbortError') dialog.querySelector('[data-share]').textContent = 'Share failed. Try Open paper';
  }
}
async function copyNote(p) {
  const citation = [p.authors.join(', '), p.title, p.venue || 'arXiv preprint', date(p.published)].join(' · ');
  const blocks = [
    [citation, p.record || paperUrl(p), p.record && p.version ? paperUrl(p) : '', p.code].filter(Boolean).join('\n'),
    'Paper brief · Based on the abstract',
    ...reportedSections(p).map(section => section.join('\n')),
    'Ideas for your research · AI-generated suggestions',
    ...ideasFor(p).map(section => section.join('\n')),
    'My thoughts\n'
  ];
  const template = blocks.join('\n\n');
  try {
    await navigator.clipboard.writeText(template);
    dialog.querySelector('[data-copy]').innerHTML = icon('check') + 'Note copied';
  } catch {
    const field = dialog.querySelector('textarea');
    field.hidden = false;
    field.value = template;
    field.focus();
    field.select();
  }
}
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  const {open, save, copy, read: id, zotero: note, share} = button.dataset;
  if (note) zotero(byId.get(note));
  if (share) sharePaper(byId.get(share));
  if (open) brief(byId.get(open));
  if (button.hasAttribute('data-close')) dialog.close();
  if (save) {
    if (saved.has(save)) saved.delete(save); else saved.add(save);
    if (!dialog.open) notify(saved.has(save) ? 'Saved on this device' : 'Bookmark removed');
    persist();
    if (page === 'saved') list();
    document.querySelectorAll(`[data-save="${save}"]`).forEach(b => b.outerHTML = bookmark(byId.get(save)));
  }
  if (copy) copyNote(byId.get(copy));
  if (id) {
    if (read.has(id)) read.delete(id); else read.add(id);
    persist();
    updateRead(id);
    list();
  }
});
dialog.onclick = e => { if (e.target === dialog) dialog.close(); };
dialog.addEventListener('close', refreshEdition);
document.addEventListener('visibilitychange', refreshEdition);
window.addEventListener('pageshow', refreshEdition);
window.addEventListener('online', refreshEdition);
window.addEventListener('focus', refreshEdition);
window.setInterval(refreshEdition, 5 * 60 * 1000);
window.onhashchange = render;
window.onresize = drawOrbit;
applyTheme();
render();
