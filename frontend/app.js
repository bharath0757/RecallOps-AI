import { api, setApiKey } from './api.js';

const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const date = (value) => new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
const titles = { overview: 'Overview', incidents: 'Incident workspace', memories: 'Memory explorer', history: 'Incident history', analytics: 'Learning analytics', compare: 'Comparison lab', settings: 'Settings & connections' };
let state = { incidents: [], memories: [], stats: {}, settings: {}, selected: null, comparison: null };
let loading = false;
let renderVersion = 0;

function toast(message, error = false) {
  $('#toast').textContent = message;
  $('#toast').className = error ? 'show error' : 'show';
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $('#toast').className = ''; }, 6500);
}
function badge(value, type = '') { return `<span class="badge ${esc(type || value)}">${esc(value)}</span>`; }
function empty(title, description) { return `<div class="empty"><span class="empty-symbol">◈</span><h3>${esc(title)}</h3><p>${esc(description)}</p></div>`; }
function head(kicker, title, subtitle, action = '') {
  return `<div class="page-head"><div><div class="eyebrow">${esc(kicker)}</div><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></div>${action}</div>`;
}
function newButton() { return '<button class="button primary" data-new><span>＋</span> New incident</button>'; }
function stats() {
  const s = state.stats;
  return `<div class="stats-grid">${[
    ['Active incidents', s.open ?? 0, 'Awaiting engineer resolution', 'ϟ', 'orange'],
    ['Verified outcomes', s.resolved ?? 0, 'Engineer-reported resolutions', '✓', 'green'],
    ['Retained experiences', s.memories ?? 0, state.settings.memory_provider === 'demo' ? 'Stored in offline demo memory' : `${s.synced ?? 0} synchronized to Hindsight`, '◈', 'purple'],
    ['Investigations', s.investigations ?? 0, 'Saved investigation plans', '↗', 'blue'],
  ].map(([label, value, note, icon, color]) => `<article class="stat"><div class="stat-label">${label}<span class="stat-icon ${color}">${icon}</span></div><strong>${value}</strong><small>${note}</small></article>`).join('')}</div>`;
}
function incidentRows(incidents) {
  if (!incidents.length) return empty('A clean slate', 'Create an incident or load the synthetic demo to begin.');
  return `<div class="table-wrap"><table><thead><tr><th>Incident</th><th>Service</th><th>Severity</th><th>Status</th><th>Created</th><th><span class="sr-only">Open</span></th></tr></thead><tbody>${incidents.map(i => `<tr><td><button class="row-title" data-open="${esc(i.id)}">${esc(i.title)}</button><small class="mono">${esc(i.id)}</small></td><td><span class="service-tag">${esc(i.service)}</span></td><td>${badge(i.severity)}</td><td>${badge(i.status, i.status === 'resolved' ? 'green' : 'purple')}</td><td class="muted">${date(i.created_at)}</td><td><button class="icon-button" data-open="${esc(i.id)}" aria-label="Open ${esc(i.title)}">↗</button></td></tr>`).join('')}</tbody></table></div>`;
}
function overview() {
  return head('YOUR OPERATIONS, WITH CONTEXT', 'A little wiser. Every incident.', 'Turn today’s investigations into tomorrow’s institutional knowledge.', newButton()) +
    `<div class="hero"><div class="hero-copy"><div class="hero-label"><span class="dot"></span> CONTINUOUS LEARNING</div><h2>Your best engineer’s experience.<br>Available to the whole team.</h2><p>Connect the dots between past failures and current incidents.<br>Recall what worked. Learn from what didn’t.</p><div class="hero-actions"><a class="button light" href="#compare">Explore the comparison lab <span>↗</span></a><a class="text-link" href="#memories">View memory →</a></div></div><div class="memory-orbit" aria-hidden="true"><div class="orbit one"></div><div class="orbit two"></div><div class="orbit three"></div><div class="orbit-core">R<span>RECALL</span></div><span class="orbit-tag tag-one">↙ Past incidents</span><span class="orbit-tag tag-two">✓ Verified outcomes</span><span class="orbit-tag tag-three">↗ Better context</span><i class="orbit-dot d1"></i><i class="orbit-dot d2"></i></div></div>` + stats() +
    `<div class="overview-grid"><section class="panel"><div class="panel-head"><div><h2>Recent incidents</h2><p>Investigations across your workspace</p></div><a href="#incidents" class="text-link">View all →</a></div>${incidentRows(state.incidents.slice(0, 5))}</section><section class="panel activity"><div class="panel-head"><div><h2>The memory loop</h2><p>Experience that stays with your team</p></div><span class="purple-text">◈</span></div><div class="loop"><div><span class="loop-icon">↓</span><h3>Retain</h3><p>Save verified outcomes, causes and failed approaches.</p></div><div><span class="loop-icon">⌕</span><h3>Recall</h3><p>Find relevant experience when a new incident appears.</p></div><div><span class="loop-icon">✧</span><h3>Reflect</h3><p>Reason with history. Verify the next step together.</p></div></div><div class="panel-foot">${esc(state.settings.memory_label || 'Connecting to memory')}</div></section></div>` +
    (state.incidents.length ? '' : `<div class="demo-callout"><div><strong>See the learning loop in action</strong><p>Load six clearly labeled synthetic incidents. No external systems are touched.</p></div><button class="button secondary" data-seed>Load demo workspace →</button></div>`);
}
function incidentPage() {
  if (state.selected) return detail();
  return head('INVESTIGATE', 'Incident workspace', 'A focused workspace for symptoms, evidence and next steps.', newButton()) + `<section class="panel"><div class="filter-bar"><label class="search"><span>⌕</span><input id="incident-search" placeholder="Search title, ID or service" aria-label="Search incidents"></label><select id="status-filter" aria-label="Filter status"><option value="all">All statuses</option><option value="open">Open</option><option value="resolved">Resolved</option></select></div><div id="incident-results">${incidentRows(state.incidents)}</div></section>`;
}
function planCard(result, label) {
  if (!result) return empty('Ready to investigate', 'Run an investigation to retrieve relevant memories and prepare a plan.');
  const p = result.plan;
  return `<div class="analysis-top">${badge(label, 'purple')}<span class="muted mono">${esc(result.model)} · ${result.elapsed_ms} ms</span></div><h3>${esc(p.summary)}</h3><div class="hypothesis"><span class="eyebrow">HYPOTHESIS · REQUIRES VERIFICATION</span><p>${esc(p.hypothesis)}</p></div><ol class="steps">${p.steps.map(s => `<li>${esc(s)}</li>`).join('')}</ol>${p.cautions.map(c => `<p class="caution">△ ${esc(c)}</p>`).join('')}`;
}
function detail() {
  const i = state.incidents.find(v => v.id === state.selected);
  if (!i) { state.selected = null; return incidentPage(); }
  const a = i.analysis;
  return `<button class="back-link" data-back>← All incidents</button>` + head(i.id, i.title, `${i.service} / ${i.environment}`, i.status === 'open' ? `<button class="button primary" data-investigate="${esc(i.id)}">✧ ${a ? 'Investigate again' : 'Investigate incident'}</button>` : badge('resolved', 'green')) +
    `<div class="detail-grid"><div><section class="panel content-panel"><div class="section-line"><h2>Incident context</h2>${badge(i.severity)}</div><p class="preserve">${esc(i.description)}</p>${i.logs ? `<div class="log-title">ERROR LOGS</div><pre>${esc(i.logs)}</pre>` : ''}</section><section class="panel content-panel"><h2>Investigation plan</h2>${planCard(a, a?.memory_provider === 'hindsight' ? 'Hindsight enabled' : 'Offline demo')}</section>${i.status === 'open' ? feedbackForm(i) : `<section class="panel content-panel"><h2>Verified outcome</h2><p>${esc(i.feedback.root_cause)}</p><div class="hypothesis"><strong>Resolution</strong><p>${esc(i.feedback.resolution)}</p></div><p class="muted">Engineer-reported · ${i.feedback.duration_minutes || 'Unrecorded'} minutes</p></section>`}</div><aside><section class="panel content-panel evidence-panel"><div class="section-line"><h2>Recalled evidence</h2>${badge(a?.evidence.length || 0, 'purple')}</div><p class="muted">Historical context, with provenance.</p>${a?.evidence.length ? a.evidence.map(m => `<details class="evidence"><summary>${esc(m.source_id || m.id)}</summary><p class="preserve">${esc(m.text)}</p>${m.source_id && !m.reference ? `<button class="text-button" data-open="${esc(m.source_id)}">Open source incident →</button>` : ''}</details>`).join('') : empty('No evidence yet', 'Relevant memories appear here after investigation.')}<div class="reflection"><span class="eyebrow">REFLECTION</span><p class="preserve">${esc(a?.reflection || 'History will inform the next investigation.')}</p></div></section><div class="note">Recommendations are advisory. RecallOps never executes infrastructure changes.</div></aside></div>`;
}
function feedbackForm(i) {
  return `<section class="panel content-panel"><h2>Close the learning loop</h2><p class="muted">Record an observed outcome so future investigations can learn from it.</p><form id="feedback-form" data-id="${esc(i.id)}" data-version="${i.version}"><label>Outcome<select name="outcome"><option value="resolved">Resolved — fix verified by engineer</option><option value="failed">Attempt failed — keep incident open</option></select></label><label>Root cause / current finding<textarea name="root_cause" required minlength="5" maxlength="2000" rows="2"></textarea></label><label>Resolution or attempted fix<textarea name="resolution" required minlength="5" maxlength="4000" rows="2"></textarea></label><label>Unsuccessful approaches<textarea name="failed_attempts" maxlength="4000" rows="2"></textarea></label><label>Resolution time in minutes (optional)<input name="duration_minutes" type="number" min="1" max="100000"></label><button class="button primary" type="submit">Save outcome & retain memory →</button></form></section>`;
}
function referenceCard(m) {
  return `<article class="panel memory-card"><div class="section-line">${badge('External reference', 'purple')}${badge(m.sync_state, m.sync_state === 'synced' || m.sync_state === 'local' ? 'green' : 'orange')}</div><div class="eyebrow">${esc(m.payload.dataset)} · ${esc(m.payload.service)}</div><h2>${esc(m.payload.title)}</h2><p>${esc(m.payload.root_cause)}</p><div class="memory-resolution"><span class="eyebrow">PUBLIC REPORT · NOT WORKSPACE-VERIFIED</span><p class="preserve">${esc(m.payload.original_url || m.payload.source_url)}</p><small>${esc(m.payload.license)}</small></div>${m.sync_error ? `<p class="caution">${esc(m.sync_error)}</p>` : ''}</article>`;
}
function memoryCards(items) {
  return items.length ? `<div class="memory-grid">${items.map(m => m.payload.outcome === "reference" ? referenceCard(m) : `<article class="panel memory-card"><div class="section-line"><span class="memory-symbol">◈</span>${badge(m.sync_state, m.sync_state === 'synced' || m.sync_state === 'local' ? 'green' : 'orange')}</div><div class="eyebrow">${esc(m.payload.service)}</div><h2>${esc(m.payload.title)}</h2><p>${esc(m.payload.root_cause)}</p><div class="memory-resolution"><span class="eyebrow">${m.payload.outcome === 'resolved' ? 'VERIFIED RESOLUTION' : 'FAILED ATTEMPT'}</span><p>${esc(m.payload.resolution)}</p></div>${m.payload.failed_attempts ? `<p class="caution">Previously unsuccessful: ${esc(m.payload.failed_attempts)}</p>` : ''}<div class="memory-card-foot"><button class="text-button" data-open="${esc(m.incident_id)}">${esc(m.incident_id)} ↗</button><small>${date(m.created_at)}</small></div>${m.sync_error ? `<p class="caution">${esc(m.sync_error)}</p>` : ''}</article>`).join('')}</div>` : empty('No memories found', 'Record an incident outcome to build your team’s experience.');
}
function memories() {
  return head('INSTITUTIONAL KNOWLEDGE', 'Experience worth remembering.', 'Inspect engineer-reported outcomes and clearly labeled external references.', '<button class="button secondary" data-sync>↻ Retry memory sync</button>') + `<div class="filter-bar standalone"><label class="search"><span>⌕</span><input id="memory-search" aria-label="Search memories" placeholder="Search causes, fixes or services"></label><span class="muted">${state.memories.length} records · ${state.memories.filter(m => m.payload.outcome === "reference").length} external references</span></div><div id="memory-results">${memoryCards(state.memories)}</div>`;
}
function history() { return head('YOUR AUDIT TRAIL', 'Incident history', 'Every investigation and engineer-reported outcome, preserved.') + `<section class="panel">${incidentRows(state.incidents)}</section>`; }
function analytics() {
  const s = state.stats;
  const services = [...new Set(state.incidents.map(i => i.service))];
  return head('LEARNING, MADE VISIBLE', 'Learning analytics', 'Measured workspace activity. Synthetic demo data is included when loaded.') + stats() + `<div class="two-col"><section class="panel content-panel"><h2>Outcomes by service</h2><p class="muted">Incident counts, not predicted success rates.</p><div class="bars">${services.length ? services.map(service => {const items = state.incidents.filter(i => i.service === service); return `<div class="bar-row"><div><span>${esc(service)}</span><small>${items.filter(i => i.status === 'resolved').length} resolved / ${items.length} total</small></div><meter min="0" max="${Math.max(...services.map(v => state.incidents.filter(i => i.service === v).length))}" value="${items.length}">${items.length}</meter></div>`;}).join('') : empty('No activity yet', 'Create incidents to see a service breakdown.')}</div></section><section class="panel content-panel"><h2>Resolution time</h2><div class="big-number">${s.mean_resolution_minutes ?? '—'}<span>min</span></div><p class="muted">Mean engineer-reported resolution time across ${s.duration_sample_size || 0} timed resolved incidents.</p><div class="hypothesis"><strong>Read the evidence fairly</strong><p>This descriptive metric does not measure time saved by AI. Demonstrating improvement requires a controlled evaluation on held-out incidents.</p></div><h3>Memory synchronization</h3><p>${s.synced || 0} Hindsight-synchronized / ${s.memories || 0} local memory records (including ${s.external_references || 0} external references).</p></section></div>`;
}
function compare() {
  const c = state.comparison;
  return head('THE DIFFERENCE IS EXPERIENCE', 'Same incident. More context.', 'Compare the same planner with and without recalled history.') + `<section class="panel compare-select"><label>Choose an incident<select id="compare-incident">${state.incidents.map(i => `<option value="${esc(i.id)}">${esc(i.title)}</option>`).join('')}</select></label><button class="button primary" data-compare ${state.incidents.length ? '' : 'disabled'}>Run comparison ⇄</button></section>${c ? `<div class="two-col compare-grid"><section class="panel content-panel"><div class="eyebrow">WITHOUT MEMORY</div>${planCard(c.baseline, 'Baseline')}</section><section class="panel content-panel highlighted"><div class="eyebrow">WITH MEMORY</div>${planCard(c.enhanced, 'Memory enabled')}<h3>${c.enhanced.evidence.length} recalled evidence items</h3>${c.enhanced.evidence.map(m => `<details class="evidence"><summary>${esc(m.source_id || m.id)}</summary><p class="preserve">${esc(m.text)}</p></details>`).join('')}</section></div><p class="note">${esc(c.qualification)}</p>` : `<section class="panel comparison-empty"><div class="comparison-symbol">◌ <span>→</span> ◉</div><h2>Make memory’s contribution visible.</h2><p>Load the demo, then choose the checkout incident. Compare a first-time investigation with one informed by a past connection-pool failure.</p>${state.incidents.length ? '' : '<button class="button secondary" data-seed>Load synthetic demo</button>'}</section>`}`;
}
function settings() {
  const s = state.settings;
  if (s.browser_demo) return head('DEMO CONFIGURATION', 'Browser demo settings', 'The public demo uses synthetic data and stores its changes only in this browser.') + `<div class="two-col"><section class="panel content-panel"><h2>Memory connection</h2><dl><dt>Provider</dt><dd>Local browser simulation</dd><dt>Hindsight</dt><dd>Not connected</dd><dt>Planner</dt><dd>Deterministic demo</dd></dl><button class="button secondary" data-health>Check demo connection</button><div id="health-result" role="status"></div><div class="hypothesis"><strong>Run the real AI agent</strong><p>Use the FastAPI application in the repository with a configured Hindsight bank and model provider. No API keys are accepted by this public demo.</p><a class="text-link" href="https://github.com/bharath0757/RecallOps-AI">View the GitHub repository</a></div></section><section class="panel content-panel"><h2>Local demo data</h2><p>Only use fictional incident data. Records are stored in this browser and are not synchronized with other devices or Hindsight.</p><button class="button secondary" data-seed>Load synthetic demo incidents</button><p>Remove all incidents, investigations and memories created in this browser.</p><button class="button secondary" data-reset>Reset browser demo</button></section></div>`;
  return head('WORKSPACE CONFIGURATION', 'Connections & settings', 'Credentials stay on the server. Application access keys stay in this tab’s memory.') + `<div class="two-col"><section class="panel content-panel"><h2>Memory connection</h2><dl><dt>Provider</dt><dd>${esc(s.memory_provider || 'Unavailable')}</dd><dt>Bank</dt><dd>${esc(s.bank || '—')}</dd><dt>Planner</dt><dd>${esc(s.llm_provider || 'none')}</dd><dt>Configured model</dt><dd>${esc(s.model || '—')}</dd></dl><button class="button secondary" data-health>Test memory connection ↗</button><div id="health-result" role="status"></div><div class="hypothesis"><strong>Enable real Hindsight</strong><p>Install requirements-hindsight.txt, set MEMORY_PROVIDER=hindsight, HINDSIGHT_URL, HINDSIGHT_BANK and the server API key in .env, then restart the backend.</p></div></section><section class="panel content-panel"><h2>Application access</h2><p class="muted">If the server requires authentication, enter the APP_API_KEY provided by your workspace administrator.</p><form id="auth-form"><label>Application API key<input type="password" name="key" autocomplete="off" required></label><button class="button primary">Connect workspace →</button></form><div class="hypothesis"><strong>Operating mode</strong><p>Demo mode uses local lexical retrieval and an explicitly labeled simulator. Hindsight mode calls Retain, Recall and Reflect through the official client. Configure Gemini, Groq or Ollama for model-generated investigation plans.</p></div></section></div>`;
}
function currentPage() { const name = location.hash.slice(1).split('/')[0]; return titles[name] ? name : 'overview'; }
function render() {
  const page = currentPage();
  $('#breadcrumb').textContent = titles[page];
  document.title = `${titles[page]} · RecallOps AI`;
  document.querySelectorAll('nav a').forEach(a => { a.classList.toggle('active', a.dataset.page === page); if (a.dataset.page === page) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  $('#mode').textContent = state.settings.memory_provider === 'hindsight' ? 'Hindsight mode' : 'Offline demo mode';
  $('#main').innerHTML = ({ overview, incidents: incidentPage, memories, history, analytics, compare, settings })[page]();
  if (state.settings.browser_demo) {
    $('#mode').textContent = 'Browser demo · Hindsight offline';
    const sync = document.querySelector('[data-sync]');
    if (sync) { sync.disabled = true; sync.textContent = 'Browser-local memory only'; }
  }
}
async function refresh() {
  const version = ++renderVersion;
  const [settings, incidents, memories, stats] = await Promise.all([api('/settings'), api('/incidents?limit=200'), api('/memories'), api('/stats')]);
  if (version !== renderVersion) return;
  state = { ...state, settings, incidents, memories, stats };
  render();
}
async function action(button, label, task) {
  if (loading) return;
  loading = true;
  const previous = button?.textContent;
  if (button) { button.disabled = true; button.textContent = label; button.setAttribute('aria-busy', 'true'); }
  try { await task(); } catch (error) { toast(error.message, true); }
  finally { loading = false; if (button?.isConnected) { button.disabled = false; button.textContent = previous; button.removeAttribute('aria-busy'); } }
}
document.addEventListener('click', async (event) => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.hasAttribute('data-reset')) {
    if (!window.confirm('Remove all RecallOps demo data stored in this browser?')) return;
    await action(button, 'Resetting…', async () => { await api('/demo/reset', {}); state.selected = null; state.comparison = null; await refresh(); toast('Browser demo reset.'); });
    return;
  }
  if (button.hasAttribute('data-new')) { $('#new-incident').showModal(); return; }
  if (button.hasAttribute('data-close')) { $('#new-incident').close(); return; }
  if (button.dataset.open) { state.selected = button.dataset.open; location.hash = 'incidents'; render(); return; }
  if (button.hasAttribute('data-back')) { state.selected = null; render(); return; }
  if (button.hasAttribute('data-seed')) await action(button, 'Loading demo…', async () => { await api('/demo/seed', {}); await refresh(); toast('Synthetic demo workspace loaded.'); });
  if (button.dataset.investigate) await action(button, 'Recalling & investigating…', async () => { await api(`/incidents/${encodeURIComponent(button.dataset.investigate)}/investigate`, {}); await refresh(); toast('Investigation saved. Review the evidence and verify the plan.'); });
  if (button.hasAttribute('data-sync')) await action(button, 'Synchronizing…', async () => { const s = await api('/memories/sync', {}); await refresh(); toast(s.pending ? `${s.pending} memories still pending. Check connection settings.` : 'Memory sync complete.'); });
  if (button.hasAttribute('data-health')) await action(button, 'Checking…', async () => { const result = await api('/readiness'); $('#health-result').textContent = result.detail; });
  if (button.hasAttribute('data-compare')) await action(button, 'Comparing…', async () => { state.comparison = await api('/compare', { incident_id: $('#compare-incident').value }); render(); });
});
document.addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  const payload = Object.fromEntries(new FormData(form));
  await action(form.querySelector('[type="submit"]') || form.querySelector('button'), 'Saving…', async () => {
    if (form.id === 'incident-form') { const i = await api('/incidents', payload); state.selected = i.id; $('#new-incident').close(); form.reset(); location.hash = 'incidents'; await refresh(); toast('Incident created. Ready to investigate.'); }
    if (form.id === 'feedback-form') { payload.duration_minutes = payload.duration_minutes ? Number(payload.duration_minutes) : null; payload.version = Number(form.dataset.version); const result = await api(`/incidents/${encodeURIComponent(form.dataset.id)}/feedback`, payload); await refresh(); toast(['failed', 'pending'].includes(result.sync) ? 'Outcome saved locally. Hindsight sync needs a retry.' : 'Outcome retained. Future investigations can recall this experience.'); }
    if (form.id === 'auth-form') { setApiKey(payload.key); await refresh(); toast('Workspace authenticated.'); }
  });
});
document.addEventListener('input', (event) => {
  if (event.target.id === 'memory-search') $('#memory-results').innerHTML = memoryCards(state.memories.filter(m => m.content.toLowerCase().includes(event.target.value.toLowerCase())));
  if (['incident-search', 'status-filter'].includes(event.target.id)) { const q = $('#incident-search').value.toLowerCase(); const status = $('#status-filter').value; $('#incident-results').innerHTML = incidentRows(state.incidents.filter(i => `${i.title} ${i.id} ${i.service}`.toLowerCase().includes(q) && (status === 'all' || i.status === status))); }
});
window.addEventListener('hashchange', () => { render(); window.scrollTo(0, 0); });
refresh().catch(error => { state.settings = {}; location.hash = 'settings'; render(); toast(error.message, true); });
