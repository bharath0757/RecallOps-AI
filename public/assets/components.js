/** Shadcn-inspired & 21st.dev-inspired UI primitives, skeleton loaders, and GSAP motion helpers. */

export const esc = (value) =>
  String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export const fmtDate = (value) =>
  new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

export function badge(value, type = '') {
  return `<span class="badge ${esc(type || value)}">${esc(value)}</span>`;
}

export function empty(title, description, icon = 'ri-sparkling-2-line') {
  return `<div class="empty"><span class="empty-symbol"><i class="${esc(icon)}" aria-hidden="true"></i></span><h3>${esc(title)}</h3><p>${esc(description)}</p></div>`;
}

export function head(kicker, title, subtitle, actionHtml = '') {
  return `<div class="page-head"><div><div class="eyebrow">${esc(kicker)}</div><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></div>${actionHtml}</div>`;
}

export function pills(label, value, options, actionAttr) {
  return `<div role="radiogroup" aria-label="${esc(label)}" class="sh-pills">${options
    .map(
      ([optVal, optLabel]) =>
        `<button type="button" role="radio" aria-checked="${optVal === value ? 'true' : 'false'}" class="sh-pill" ${actionAttr}="${esc(optVal)}">${esc(optLabel)}</button>`
    )
    .join('')}</div>`;
}

export function heroBentoTile(stats, incidents, settings) {
  const active = stats.open ?? 0;
  const resolved = stats.resolved ?? 0;
  const total = stats.incidents ?? incidents.length ?? 0;
  const bars = Array.from({ length: 16 }, (_, idx) => {
    const inc = incidents[idx];
    if (inc) {
      const h = inc.status === 'resolved' ? 78 : inc.severity === 'critical' ? 96 : inc.severity === 'high' ? 74 : 52;
      return {
        h,
        up: inc.status === 'resolved',
        label: `${inc.id} · ${inc.service} (${inc.status})`,
      };
    }
    const wave = 24 + ((idx * 17 + total * 11) % 44);
    return {
      h: wave,
      up: idx % 3 !== 0,
      label: `Slot ${idx + 1} · Ready for intake`,
    };
  });

  return `<section class="hero bento-anim">
    <div class="hero-top">
      <div>
        <div class="hero-label"><span class="dot"></span> CONTINUOUS LEARNING</div>
        <h2>Your best engineer’s experience.<br>Available to the whole team.</h2>
        <p>Connect the dots between past failures and current incidents. Recall what worked and avoid repeating failed fixes.</p>
        <div class="hero-actions">
          <a class="button light" href="#compare"><i class="ri-git-branch-line" aria-hidden="true"></i>Explore comparison lab</a>
          <a class="text-link" href="#memories">View memory <i class="ri-arrow-right-line" aria-hidden="true"></i></a>
        </div>
      </div>
      <div class="hero-metric">
        <small>Workspace incidents</small>
        <strong data-countup="${total}">${total}</strong>
        <small class="mono"><span class="purple-text">${resolved} resolved</span> · ${active} open</small>
      </div>
    </div>
    <div class="pnl-strip">
      <div class="pnl-bars" role="group" aria-label="Workspace incident activity strip">
        ${bars
          .map(
            (b) =>
              `<button type="button" class="pnl-bar ${b.up ? 'bar-up' : 'bar-down'}" data-bar-h="${b.h}" data-bar-label="${esc(b.label)}" aria-label="${esc(b.label)}"></button>`
          )
          .join('')}
      </div>
      <div class="pnl-foot">
        <span>${esc(settings.llm_provider && settings.llm_provider !== 'none' ? settings.model : 'Deterministic planner')}</span>
        <strong id="strip-readout" aria-live="polite">Workspace telemetry · ${total} tracked</strong>
        <span>Today</span>
      </div>
    </div>
  </section>`;
}

export function accentEngineTile(settings, stats, hasIncidents) {
  const isHindsight = settings.memory_provider === 'hindsight';
  const synced = stats.synced ?? 0;
  const totalMem = stats.memories ?? 0;
  const pct = totalMem > 0 ? Math.min(100, Math.round((synced / totalMem) * 100)) : isHindsight ? 100 : 0;

  return `<section class="accent-tile bento-anim">
    <div class="accent-tile-head">
      <h3>Memory engine</h3>
      <span class="accent-pill"><span class="dot-ink"></span>${isHindsight ? 'Connected' : 'Simulator'}</span>
    </div>
    <p class="accent-big" data-countup="${totalMem}">${totalMem}</p>
    <p class="accent-sub">${isHindsight ? `${synced} synced to Hindsight` : 'Local browser / SQLite records'}</p>
    <div class="accent-box">
      <div class="accent-box-row">
        <span>Retention coverage</span>
        <span class="mono">${pct}%</span>
      </div>
      <div class="accent-track"><div class="accent-fill" data-fill-pct="${pct}"></div></div>
    </div>
    <dl class="accent-dl">
      <div><dt>Provider</dt><dd>${esc(settings.memory_provider || 'demo')}</dd></div>
      <div><dt>Bank</dt><dd>${esc(settings.bank || 'local')}</dd></div>
      <div><dt>Planner</dt><dd>${esc(settings.llm_provider || 'none')}</dd></div>
    </dl>
    <div class="accent-tile-foot">
      ${
        hasIncidents
          ? '<a class="ink-button" href="#compare"><i class="ri-scales-3-line" aria-hidden="true"></i>Compare with memory</a>'
          : '<button type="button" class="ink-button" data-seed><i class="ri-database-2-line" aria-hidden="true"></i>Load demo workspace</button>'
      }
    </div>
  </section>`;
}

export function allocationTile(stats, datasetStatus) {
  const synced = stats.synced ?? 0;
  const extRefs = stats.external_references ?? 0;
  const pending = stats.pending ?? 0;
  const open = stats.open ?? 0;
  const segments = [
    { label: 'Synced', value: Math.max(synced, 0), cls: 'seg-accent' },
    { label: 'References', value: Math.max(extRefs, 0), cls: 'seg-accent2' },
    { label: 'Open cases', value: Math.max(open, 0), cls: 'seg-sky' },
    { label: 'Pending sync', value: Math.max(pending, 0), cls: 'seg-amber' },
  ];
  const sum = segments.reduce((acc, s) => acc + s.value, 0);
  const activeSegments = sum > 0 ? segments.filter((s) => s.value > 0) : segments;
  const pmRefs = datasetStatus?.postmortems?.references ?? 0;
  const logCases = datasetStatus?.loghub?.cases ?? 0;

  return `<section class="panel alloc-tile bento-anim">
    <div class="alloc-tile-head">
      <h3>Knowledge mix</h3>
      <span class="badge lime">${pmRefs + logCases} public</span>
    </div>
    <p class="alloc-total" data-countup="${sum}">${sum}</p>
    <div class="alloc-bar" aria-hidden="true">
      ${activeSegments
        .map((s) => {
          const pct = sum > 0 ? Math.max(8, Math.round((s.value / sum) * 100)) : 25;
          return `<span class="alloc-seg ${sum > 0 ? s.cls : 'seg-muted'}" data-seg-pct="${pct}" title="${esc(s.label)}: ${s.value}"></span>`;
        })
        .join('')}
    </div>
    <ul class="alloc-legend">
      ${segments
        .map((s) => {
          const pct = sum > 0 ? ((s.value / sum) * 100).toFixed(1) : '0.0';
          return `<li><span class="key"><span class="alloc-dot ${s.cls}"></span>${esc(s.label)}</span><span class="mono muted">${s.value} (${pct}%)</span></li>`;
        })
        .join('')}
    </ul>
  </section>`;
}

export function detailSkeleton() {
  return `<div class="skel-stack" aria-label="Loading incident" aria-busy="true">
    <span class="skel skel-line sm"></span>
    <div class="page-head">
      <div class="skel-stack skel-head-copy"><span class="skel skel-line sm"></span><span class="skel skel-title"></span><span class="skel skel-line md"></span></div>
      <span class="skel skel-btn"></span>
    </div>
    <div class="detail-grid">
      <div>
        <div class="panel content-panel skel-card"><span class="skel skel-line sm"></span><span class="skel skel-line"></span><span class="skel skel-line md"></span><span class="skel skel-row"></span></div>
        <div class="panel content-panel skel-card"><span class="skel skel-line sm"></span><span class="skel skel-line"></span><span class="skel skel-line"></span><span class="skel skel-line md"></span></div>
      </div>
      <aside><div class="panel content-panel skel-card"><span class="skel skel-line sm"></span><span class="skel skel-row"></span><span class="skel skel-row"></span><span class="skel skel-line md"></span></div></aside>
    </div>
  </div>`;
}

export function investigationSkeleton() {
  return `<div class="skel-stack" aria-label="Generating investigation plan" aria-busy="true">
    <div class="section-line"><span class="skel skel-pill"></span><span class="skel skel-line sm"></span></div>
    <span class="skel skel-title"></span>
    <div class="hypothesis"><span class="skel skel-line sm"></span><span class="skel skel-line"></span></div>
    <span class="skel skel-line"></span>
    <span class="skel skel-line md"></span>
    <span class="skel skel-line"></span>
  </div>`;
}

export function memoryGridSkeleton() {
  return `<div class="memory-grid" aria-label="Loading memories" aria-busy="true">${Array.from(
    { length: 6 },
    () =>
      `<article class="panel memory-card skel-card"><div class="section-line"><span class="skel skel-pill"></span><span class="skel skel-pill"></span></div><span class="skel skel-line sm"></span><span class="skel skel-title"></span><span class="skel skel-line"></span><span class="skel skel-row"></span></article>`
  ).join('')}</div>`;
}

export function compareSkeleton() {
  return `<div class="two-col" aria-label="Running comparison" aria-busy="true">${Array.from(
    { length: 2 },
    () =>
      `<section class="panel content-panel skel-card"><span class="skel skel-line sm"></span><span class="skel skel-pill"></span><span class="skel skel-title"></span><span class="skel skel-row"></span><span class="skel skel-line"></span><span class="skel skel-line md"></span></section>`
  ).join('')}</div>`;
}

export function timelineSkeleton() {
  return `<div class="skel-stack" aria-label="Loading timeline" aria-busy="true">${Array.from(
    { length: 2 },
    () =>
      `<article class="panel content-panel skel-card"><span class="skel skel-line sm"></span><span class="skel skel-title"></span><span class="skel skel-line"></span><span class="skel skel-line md"></span></article>`
  ).join('')}</div>`;
}

export function hydrateMotion(root) {
  if (!root) return;
  const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const g = !reduced && window.gsap ? window.gsap : null;

  root.querySelectorAll('[data-bar-h]').forEach((el) => {
    const h = `${el.dataset.barH}%`;
    if (g) {
      g.fromTo(el, { height: '10%' }, { height: h, duration: 0.65, ease: 'power3.out' });
    } else {
      el.style.height = h;
    }
  });

  root.querySelectorAll('[data-seg-pct]').forEach((el) => {
    const pct = `${el.dataset.segPct}%`;
    el.style.flexBasis = pct;
    if (g) {
      g.fromTo(el, { scaleX: 0.25, opacity: 0.5 }, { scaleX: 1, opacity: 1, duration: 0.55, ease: 'power3.out', transformOrigin: 'left center', clearProps: 'transform,opacity' });
    }
  });

  root.querySelectorAll('[data-fill-pct]').forEach((el) => {
    const pct = `${el.dataset.fillPct}%`;
    if (g) {
      g.fromTo(el, { width: '0%' }, { width: pct, duration: 0.75, ease: 'power2.out' });
    } else {
      el.style.width = pct;
    }
  });

  if (!g) return;

  const cards = root.querySelectorAll('.bento-anim');
  if (cards.length) {
    g.fromTo(
      cards,
      { y: 12, opacity: 0.85 },
      { y: 0, opacity: 1, duration: 0.42, stagger: 0.045, ease: 'power3.out', clearProps: 'transform,opacity' }
    );
  }

  root.querySelectorAll('[data-countup]').forEach((el) => {
    const target = Number(el.dataset.countup);
    if (!Number.isFinite(target) || target <= 0) return;
    const isFloat = !Number.isInteger(target);
    const state = { val: 0 };
    g.to(state, {
      val: target,
      duration: 0.35,
      ease: 'power2.out',
      onUpdate: () => {
        el.textContent = isFloat ? state.val.toFixed(1) : String(Math.round(state.val));
      },
      onComplete: () => {
        el.textContent = String(target);
      },
    });
  });

  root.querySelectorAll('.learning-curve polyline').forEach((line) => {
    try {
      const length = line.getTotalLength();
      g.fromTo(
        line,
        { strokeDasharray: length, strokeDashoffset: length },
        { strokeDashoffset: 0, duration: 0.9, ease: 'power2.out', clearProps: 'strokeDasharray,strokeDashoffset' }
      );
    } catch {
      /* SVG length may be unavailable before layout */
    }
  });
}
