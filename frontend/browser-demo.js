/** Browser-only demo transport. No network calls, secrets, or remote memory writes. */
const storageKey = 'recallops.browser.demo.v1';
const now = () => new Date().toISOString();
const makeId = () => `INC-${crypto.randomUUID().replaceAll('-', '').slice(0, 8).toUpperCase()}`;
const empty = () => ({ incidents: [], memories: [], investigations: 0 });
let seedData;

function load() {
  try {
    const value = localStorage.getItem(storageKey);
    return value ? JSON.parse(value) : empty();
  } catch {
    throw new Error('Browser storage is unavailable. Enable site storage or clear the demo data in browser settings.');
  }
}
function save(data) {
  try { localStorage.setItem(storageKey, JSON.stringify(data)); }
  catch { throw new Error('Browser storage is full or unavailable. Your changes have not been saved.'); }
}
function clean(value, min, max, label) {
  const s = typeof value === 'string' ? value.trim() : '';
  if (s.length < min || s.length > max) throw new Error(`${label} must contain ${min}–${max} characters.`);
  return s.replace(/(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,;]+/gi, '$1[REDACTED]')
    .replace(/((?:api[_-]?key|password|passwd|token|secret)\s*[=:]\s*)[^\s,;]+/gi, '$1[REDACTED]')
    .replace(/\b(?:sk-|gsk_|ghp_)[A-Za-z0-9_-]{12,}\b/g, '[REDACTED]')
    .replace(/(:\/\/[^:\s/]+:)[^@\s]+(@)/g, '$1[REDACTED]$2')
    .replace(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, '[REDACTED_EMAIL]');
}
function choice(value, options, label) {
  if (!options.includes(value)) throw new Error(`Invalid ${label}.`);
  return value;
}
function find(data, id) {
  const incident = data.incidents.find(item => item.id === id);
  if (!incident) throw new Error('Incident not found. Refresh the workspace.');
  return incident;
}
function create(data, body, id = makeId()) {
  if (data.incidents.length >= 200) throw new Error('Demo limit reached: reset the workspace in Settings.');
  const item = {
    id, title: clean(body.title, 5, 160, 'Title'), service: clean(body.service, 2, 80, 'Service'),
    description: clean(body.description, 10, 8000, 'Description'), logs: clean(body.logs ?? '', 0, 20000, 'Logs'),
    severity: choice(body.severity ?? 'high', ['critical', 'high', 'medium', 'low'], 'severity'),
    environment: choice(body.environment ?? 'production', ['production', 'staging', 'development'], 'environment'),
    created_at: now(), status: 'open', version: 1, analysis: null, feedback: null,
  };
  data.incidents.unshift(item);
  return item;
}
function feedback(data, incident, body) {
  if (incident.status !== 'open' || body.version !== incident.version) throw new Error('Incident changed or was already resolved. Reload before saving.');
  const duration = body.duration_minutes ?? null;
  if (duration !== null && (!Number.isInteger(duration) || duration < 1 || duration > 100000)) throw new Error('Invalid resolution time.');
  const result = {
    outcome: choice(body.outcome, ['resolved', 'failed'], 'outcome'),
    root_cause: clean(body.root_cause, 5, 2000, 'Root cause'),
    resolution: clean(body.resolution, 5, 4000, 'Resolution'),
    failed_attempts: clean(body.failed_attempts ?? '', 0, 4000, 'Failed attempts'),
    duration_minutes: duration, version: body.version,
  };
  const content = [`Incident: ${incident.title} (${incident.id})`, `Service: ${incident.service}; environment: ${incident.environment}`,
    `Symptoms: ${incident.description}`, `Logs: ${incident.logs}`, `Engineer-reported outcome: ${result.outcome}`,
    `Root cause: ${result.root_cause}`, `Resolution or attempted fix: ${result.resolution}`, `Failed attempts: ${result.failed_attempts}`].join('\n');
  incident.feedback = result;
  incident.status = result.outcome === 'resolved' ? 'resolved' : 'open';
  incident.version++;
  const prior = data.memories.find(m => m.incident_id === incident.id);
  data.memories = [{ id: prior?.id ?? crypto.randomUUID(), incident_id: incident.id, content,
    payload: { ...result, title: incident.title, service: incident.service, source_id: incident.id },
    created_at: now(), sync_state: 'local', sync_error: null }, ...data.memories.filter(m => m.incident_id !== incident.id)];
  return { incident, sync: 'local' };
}
const stop = new Set(['the', 'and', 'with', 'from', 'this', 'that', 'service', 'production']);
const tokens = value => new Set((value.toLowerCase().match(/[a-z0-9_]{3,}/g) || []).filter(v => !stop.has(v)));
function plan(data, incident, enabled) {
  const started = performance.now();
  const terms = tokens([incident.title, incident.service, incident.description, incident.logs].join('\n'));
  const evidence = enabled ? data.memories.filter(m => m.incident_id !== incident.id).map(m => {
    const words = tokens(m.content);
    return { id: m.id, text: m.content, source_id: m.incident_id, outcome: m.payload.outcome, overlap: [...terms].filter(t => words.has(t)).length };
  }).filter(m => m.overlap >= 2).sort((a, b) => b.overlap - a.overlap).slice(0, 5) : [];
  const steps = ['Check service health, error rates and the time of the latest deployment.',
    'Compare current configuration and dependency health against the last known healthy state.',
    'Inspect the supplied logs and verify a candidate cause before making a change.'];
  if (evidence.length) {
    const match = data.memories.find(m => m.id === evidence[0].id);
    steps.unshift(`Review ${match.incident_id}: ${match.payload.root_cause}`);
    steps.push(`Compare the engineer-reported ${match.payload.outcome === 'resolved' ? 'resolution' : 'failed attempt'} against this environment: ${match.payload.resolution}`);
    if (match.payload.failed_attempts) steps.push(`Previously unsuccessful: ${match.payload.failed_attempts}`);
  }
  return { plan: {
    summary: `Investigation prepared from incident data${evidence.length ? ' and recalled evidence' : ''}.`,
    hypothesis: evidence.length ? 'A recurring failure may be relevant. Verify the linked evidence before applying its resolution.' : 'Insufficient evidence for a root cause. Begin with service, deployment and dependency checks.',
    steps, cautions: ['Browser demo: deterministic planner and lexical recall. No Hindsight or LLM calls were made.', 'Recommendations require engineer review; no actions are executed.'],
  }, evidence, reflection: !enabled ? 'Memory disabled for this comparison.' : evidence.length ? 'Browser simulation: compare past outcomes to current symptoms and validate applicability.' : 'No relevant historical evidence. Treat this as a new case.',
  memory_enabled: enabled, memory_provider: 'demo', planner: 'none', model: 'deterministic-browser-demo', elapsed_ms: Math.round(performance.now() - started) };
}
function stats(data) {
  const resolved = data.incidents.filter(i => i.status === 'resolved').length;
  const durations = data.memories.filter(m => m.payload.outcome === 'resolved' && m.payload.duration_minutes).map(m => m.payload.duration_minutes);
  return { incidents: data.incidents.length, open: data.incidents.length - resolved, resolved,
    investigations: data.investigations, memories: data.memories.length, synced: 0,
    mean_resolution_minutes: durations.length ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length * 10) / 10 : null, duration_sample_size: durations.length };
}
export function setApiKey() { throw new Error('This browser demo does not accept credentials.'); }

export async function api(path, body) {
  const [route, query = ''] = path.split('?');
  if (route === '/settings') return { browser_demo: true, memory_provider: 'demo', memory_label: 'Browser-local demo · Hindsight not connected', llm_provider: 'none', model: 'deterministic-browser-demo', bank: 'local browser', auth_required: false };
  if (route === '/readiness') return { available: true, mode: 'demo', detail: 'Browser demo available. No Hindsight or model connection configured.' };
  if (route === '/demo/reset' && body !== undefined) { save(empty()); return { ok: true }; }
  if (route === '/demo/seed' && body !== undefined) {
    if (!seedData) {
      const response = await fetch('/assets/demo-data.json');
      if (!response.ok) throw new Error('Synthetic dataset could not be loaded. Retry.');
      seedData = await response.json();
    }
    const data = load();
    for (const row of seedData) {
      if (data.incidents.some(i => i.id === row.id)) continue;
      const item = create(data, row.incident, row.id);
      if (row.feedback) feedback(data, item, { ...row.feedback, version: item.version });
    }
    save(data); return stats(data);
  }
  const data = load();
  if (route === '/stats') return stats(data);
  if (route === '/incidents' && body === undefined) {
    const params = new URLSearchParams(query), offset = Number(params.get('offset') || 0), limit = Number(params.get('limit') || 100);
    return data.incidents.slice(offset, offset + limit);
  }
  if (route === '/incidents' && body !== undefined) { const result = create(data, body); save(data); return result; }
  if (route === '/memories') return data.memories;
  if (route === '/memories/sync') return { pending: 0, synced: 0 };
  if (route === '/compare') {
    const item = find(data, body.incident_id);
    return { baseline: plan(data, item, false), enhanced: plan(data, item, true), qualification: 'Browser-local deterministic comparison; not a Hindsight run, accuracy benchmark or measured time saving.' };
  }
  const match = /^\/incidents\/([^/]+)(?:\/(investigate|feedback))?$/.exec(route);
  if (match) {
    const item = find(data, decodeURIComponent(match[1]));
    if (!match[2]) return item;
    if (match[2] === 'investigate') {
      if (item.status !== 'open') throw new Error('Resolved incidents cannot be reinvestigated.');
      item.analysis = plan(data, item, true); item.version++; data.investigations++; save(data); return item;
    }
    const result = feedback(data, item, body); save(data); return result;
  }
  throw new Error('Unsupported browser demo operation.');
}
