import { $, esc, fmt } from '/assets/common.js';

const id = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const SIM = '<span class="chip" title="Simulated number, not measured">SIM</span>';
const lei = (v) => (v === null || v === undefined ? 'n/a' : Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const money = (v) => `${lei(v)}<small>lei</small>${SIM}`;
const count = (v, unit) => `${fmt(v)}${unit ? `<small>${unit}</small>` : ''}${SIM}`;
const line = (k, v, cls = '', sub = '') => `<li class="${cls}"><span class="k">${k}${sub ? `<small>${sub}</small>` : ''}</span><span class="lead"></span><span class="v">${v}</span></li>`;

const STATUS = { active: 'Open', closed: 'Closed', draft: 'Waiting for approval' };
const CLOSED = { filled: 'all spots taken', expired: 'time ran out', source_cleared: 'crowd cleared', dest_filling: 'destination filling', budget: 'budget reached' };

function view(r) {
  const used = r.budget ? Math.max(0, Math.min(1, r.budget_used / r.budget)) : 0;
  const rows = r.quests.map((q) => `<tr>
    <td><div class="t">${esc(q.title)}</div><div class="sub">${q.proof === 'clip' ? 'Film a clip' : 'Wristband tap'}</div></td>
    <td>${esc(q.destination)}</td>
    <td class="n">${fmt(q.slots)}${SIM}</td><td class="n">${fmt(q.accepted)}${SIM}</td><td class="n">${fmt(q.completed)}${SIM}</td>
    <td><span class="st ${esc(q.status)}">${esc(STATUS[q.status] || q.status)}</span>${q.closed_reason ? `<div class="sub">${esc(CLOSED[q.closed_reason] || q.closed_reason)}</div>` : ''}</td></tr>`).join('');
  return `<header class="head">
    <div><h1>${esc(r.sponsor.name)}</h1><div class="for">Sponsor statement for ${esc(r.festival)}, ${esc(r.day)}</div></div>
    <div class="doc">Receipt</div>
  </header>
  <p class="note">Every figure on this statement is simulated. Visits are wristband taps by simulated and demo fans, not real purchases.</p>

  <h2>Delivered</h2>
  <ul class="lines">
    ${line('Visitors delivered', count(r.visitors, 'visitors'), 'big', 'Verified wristband taps at your quests\' destinations')}
    ${line('Clips delivered', count(r.clips, 'clips'), '', 'Fan clips filmed for your quests')}
  </ul>

  <h2>Charges</h2>
  <ul class="lines">
    ${line('Fee per visitor', money(r.fee_per_visitor))}
    ${line('Fee per clip', money(r.fee_per_clip))}
    ${line('Fees total', money(r.fees_total))}
    ${line('Reward cost', money(r.reward_cost), '', 'Rewards paid out to fans for your quests')}
    ${line('Total charged', money(r.budget_used), 'total')}
  </ul>

  <h2>Budget</h2>
  <ul class="lines">
    ${line('Budget', money(r.budget))}
    ${line('Used', money(r.budget_used))}
    ${line('Left', money(r.budget_left))}
  </ul>
  <div class="meter" style="--used:${(used * 100).toFixed(1)}%"><i></i></div>
  <div class="meter-cap"><span>${Math.round(used * 100)}% used</span><span>${SIM}</span></div>
  <ul class="lines">
    ${line('Cost per visit', r.cost_per_visit === null ? 'n/a' : money(r.cost_per_visit), 'total', 'Fees and rewards on tap quests, divided by visitors')}
  </ul>

  <h2>Your quests</h2>
  ${r.quests.length ? `<table><thead><tr><th>Quest</th><th>Destination</th><th class="n">Spots</th><th class="n">Accepted</th><th class="n">Completed</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table>`
    : '<p class="empty">No quests for this sponsor yet. They appear once the organizer approves one.</p>'}
  <p class="foot">All amounts in lei, simulated. Fees and rewards are charged when a fan completes a quest.</p>`;
}

let last = '';
async function poll() {
  const sheet = $('#sheet');
  try {
    const r = await fetch('/api/sponsor/' + encodeURIComponent(id), { credentials: 'same-origin' });
    const text = await r.text();
    if (text === last) return;
    last = text;
    if (!r.ok) {
      let d = {}; try { d = JSON.parse(text); } catch (_) {}
      sheet.innerHTML = `<p class="err">${r.status === 401 ? 'Open this page from the organizer screen, or with the organizer link.' : esc(d.detail || 'No statement for this sponsor.')}</p>`;
      return;
    }
    sheet.innerHTML = view(JSON.parse(text));
    document.title = JSON.parse(text).sponsor.name + ' statement';
  } catch (_) { /* keep the last statement on screen */ }
}
poll();
setInterval(poll, 3000);
