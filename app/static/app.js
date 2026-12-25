const screens = [...document.querySelectorAll(".screen")];
const navItems = [...document.querySelectorAll(".nav-item")];
const routeOptions = [
  ["self_service", "Self service"],
  ["service_desk", "Service desk"],
  ["security", "Security"],
  ["escalate_noc", "Escalate to NOC"],
  ["request_details", "Request details"],
  ["human_approval", "Human approval"],
  ["out_of_scope", "Out of scope"]
];
let queueStatus = "";
let dashboardStatus = "";
let queuePage = 1;
const queuePageSize = 8;
let comparisonTickets = [];
let policies = [];
let auditTimer;
let reviewerApiKey = "";

const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[character]);

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function showScreen(name, updateHash = true) {
  const target = document.querySelector(`#screen-${name}`);
  if (!target) return;
  screens.forEach(screen => screen.classList.toggle("active", screen === target));
  navItems.forEach(item => item.classList.toggle("active", item.dataset.screen === name));
  document.querySelector("#breadcrumb").textContent = target.dataset.title;
  if (updateHash && location.hash !== `#${name}`) history.pushState({screen: name}, "", `#${name}`);
  if (name === "dashboard") loadDashboard();
  if (name === "review") loadQueue();
  if (name === "scenarios") loadComparisonTickets();
  if (name === "policies") loadPolicies();
  if (name === "evaluation") loadEvaluation();
  if (name === "audit") loadAudit();
}

function bindNavigation() {
  navItems.forEach(item => item.addEventListener("click", () => {
    if (item.dataset.screen) showScreen(item.dataset.screen);
  }));
  document.querySelectorAll("[data-screen-link]").forEach(link => link.addEventListener("click", event => {
    event.preventDefault();
    showScreen(link.dataset.screenLink);
  }));
  window.addEventListener("popstate", () => showScreen(location.hash.slice(1) || "dashboard", false));
  window.addEventListener("hashchange", () => showScreen(location.hash.slice(1) || "dashboard", false));
}

function formatDate(value, options = {month: "short", day: "2-digit"}) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat(undefined, options).format(date);
}

function statusBadge(status) {
  const value = ["open", "resolved", "closed"].includes(status) ? status : "open";
  return `<span class="status-badge status-${value}">${escapeHtml(value.replaceAll("_", " "))}</span>`;
}

function priorityBadge(priority) {
  const value = ["P1", "P2", "P3", "P4"].includes(priority) ? priority : "P4";
  return `<span class="priority-badge priority-${value}">${value}</span>`;
}

function ticketRow(ticket) {
  return `<tr data-ticket-id="${Number(ticket.id)}" tabindex="0" aria-label="Review ticket ${Number(ticket.id)}: ${escapeHtml(ticket.title)}">
    <td><span class="ticket-link">#${Number(ticket.id)}</span> <span>${escapeHtml(ticket.title)}</span></td>
    <td><span class="category-badge">${escapeHtml(ticket.category)}</span></td>
    <td>${priorityBadge(ticket.priority)}</td>
    <td>${escapeHtml((ticket.route || "").replaceAll("_", " "))}</td>
    <td>${statusBadge(ticket.status)}</td>
    <td>${escapeHtml(formatDate(ticket.created_at, {hour: "2-digit", minute: "2-digit"}))}</td>
  </tr>`;
}

async function loadDashboard() {
  const period = document.querySelector("#dashboard-period").value;
  try {
    const [stats, tickets] = await Promise.all([
      requestJson(`/api/dashboard?period=${encodeURIComponent(period)}`),
      requestJson(ticketListUrl(dashboardStatus, document.querySelector("#dashboard-search").value))
    ]);
    renderDashboard(stats);
    const visible = tickets.slice(0, 4);
    document.querySelector("#dashboard-ticket-rows").innerHTML = visible.length
      ? visible.map(ticketRow).join("")
      : '<tr><td class="table-message" colspan="6">No tickets match this view.</td></tr>';
    document.querySelector("#dashboard-ticket-count").textContent = `Showing ${visible.length} of ${tickets.length} tickets`;
    document.querySelector("#open-count-pill").textContent = `${stats.metrics.open} open`;
  } catch (error) {
    showTableMessage("#dashboard-ticket-rows", 6, `Dashboard could not load: ${error.message}`);
    document.querySelector("#period-total").textContent = "Unavailable";
  }
}

function renderDashboard(data) {
  const metrics = data.metrics;
  document.querySelector("#metric-open").textContent = metrics.open;
  document.querySelector("#metric-resolved").textContent = metrics.resolved;
  document.querySelector("#metric-total").textContent = metrics.total;
  document.querySelector("#metric-reviewer-changes").textContent = metrics.reviewer_changes;

  const statuses = [
    ["open", metrics.open],
    ["resolved", metrics.resolved],
    ["closed", metrics.closed]
  ];
  statuses.forEach(([name, count]) => {
    const percentage = metrics.total ? Math.round((count / metrics.total) * 100) : 0;
    document.querySelector(`#outcome-${name}`).innerHTML = `${count} <small>${percentage}%</small>`;
    document.querySelector(`#bar-${name}`).style.width = `${percentage}%`;
  });

  const daily = data.daily;
  const peak = Math.max(1, ...daily.map(day => day.open + day.completed));
  const chart = document.querySelector("#volume-chart");
  chart.classList.toggle("long-range", daily.length > 10);
  chart.setAttribute("aria-label", `Ticket volume by day for the last ${daily.length} days`);
  chart.innerHTML = daily.length && daily.some(day => day.open + day.completed)
    ? daily.map((day, index) => {
      const total = day.open + day.completed;
      const openHeight = (day.open / peak) * 104;
      const completedHeight = (day.completed / peak) * 104;
      const showLabel = daily.length <= 10 || index % 5 === 0 || index === daily.length - 1;
      return `<div class="chart-column" title="${escapeHtml(formatDate(`${day.date}T12:00:00`))}: ${total} tickets">
        <div class="bar-stack" style="height:${Math.max(total ? 3 : 0, openHeight + completedHeight)}px">
          <div class="bar-completed" style="height:${completedHeight}px"></div>
          <div class="bar-open" style="height:${openHeight}px"></div>
        </div>${showLabel ? `<span class="chart-label">${escapeHtml(formatDate(`${day.date}T12:00:00`, {weekday: "short"}))}</span>` : ""}
      </div>`;
    }).join("")
    : '<div class="chart-empty">No tickets were created during this period.</div>';
  const periodTotal = daily.reduce((sum, day) => sum + day.open + day.completed, 0);
  document.querySelector("#period-total").textContent = `${periodTotal} ${periodTotal === 1 ? "ticket" : "tickets"}`;
  document.querySelector("#period-dates").textContent = `${formatDate(`${data.range_start}T12:00:00`)} – ${formatDate(`${data.range_end}T12:00:00`)}`;
}

function ticketListUrl(status = "", search = "", category = "") {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (search.trim()) params.set("q", search.trim());
  if (category) params.set("category", category);
  return `/api/tickets?${params}`;
}

function showTableMessage(selector, columns, message) {
  document.querySelector(selector).innerHTML = `<tr><td class="table-message" colspan="${columns}">${escapeHtml(message)}</td></tr>`;
}

async function loadQueue() {
  const search = document.querySelector("#queue-search").value;
  const category = document.querySelector("#category-filter").value;
  const body = document.querySelector("#queue-ticket-rows");
  try {
    const tickets = await requestJson(ticketListUrl(queueStatus, search, category));
    const pageCount = Math.max(1, Math.ceil(tickets.length / queuePageSize));
    queuePage = Math.min(queuePage, pageCount);
    const pageTickets = tickets.slice((queuePage - 1) * queuePageSize, queuePage * queuePageSize);
    body.innerHTML = pageTickets.length
      ? pageTickets.map(ticketRow).join("")
      : '<tr><td class="table-message" colspan="6">No tickets match these filters.</td></tr>';
    document.querySelector("#queue-count").textContent = `${tickets.length} ${tickets.length === 1 ? "ticket" : "tickets"}`;
    document.querySelector("#queue-range").textContent = tickets.length
      ? `Showing ${(queuePage - 1) * queuePageSize + 1}–${Math.min(queuePage * queuePageSize, tickets.length)} of ${tickets.length}`
      : "Showing 0 tickets";
    document.querySelector("#queue-page-label").textContent = `${queuePage} / ${pageCount}`;
    document.querySelector("#queue-prev").disabled = queuePage <= 1;
    document.querySelector("#queue-next").disabled = queuePage >= pageCount;
  } catch (error) {
    showTableMessage("#queue-ticket-rows", 6, `Queue could not load: ${error.message}`);
  }
}

function bindTicketTable(selector, openInReview = false) {
  const table = document.querySelector(selector);
  const openTicket = ticketId => {
    if (openInReview) showScreen("review");
    loadTicketDetail(ticketId);
  };
  table.addEventListener("click", event => {
    const row = event.target.closest("tr[data-ticket-id]");
    if (row) openTicket(Number(row.dataset.ticketId));
  });
  table.addEventListener("keydown", event => {
    const row = event.target.closest("tr[data-ticket-id]");
    if (row && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      openTicket(Number(row.dataset.ticketId));
    }
  });
}

async function loadTicketDetail(ticketId) {
  const panel = document.querySelector("#ticket-detail");
  panel.classList.remove("hidden");
  panel.innerHTML = '<p class="table-message">Loading ticket detail…</p>';
  try {
    const ticket = await requestJson(`/api/tickets/${ticketId}`);
    const routeSelect = routeOptions.map(([value, label]) =>
      `<option value="${value}" ${ticket.route === value ? "selected" : ""}>${label}</option>`
    ).join("");
    const audit = ticket.audit.length
      ? ticket.audit.map(entry => `<li><strong>${escapeHtml(entry.action)}</strong> · ${escapeHtml(entry.details)} <span>(${escapeHtml(formatDate(entry.created_at, {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}))})</span></li>`).join("")
      : "<li>No audit entries recorded.</li>";
    const evidence = ticket.evidence.length
      ? ticket.evidence.map(id => `<span class="evidence-chip">${escapeHtml(id)}</span>`).join("")
      : '<span class="detail-copy">No runbook citation recorded.</span>';
    panel.innerHTML = `<div class="detail-heading"><div><p class="eyebrow">TICKET #${Number(ticket.id)}</p><h2>${escapeHtml(ticket.title)}</h2></div><button type="button" class="icon-button" id="close-ticket-detail" aria-label="Close detail">×</button></div>
      <div class="detail-grid">
        <div>
          <div class="detail-meta">${`<span class="category-badge">${escapeHtml(ticket.category)}</span>`}${priorityBadge(ticket.priority)}${statusBadge(ticket.status)}</div>
          <div class="detail-section"><h3>Description</h3><div class="detail-copy">${escapeHtml(ticket.description)}</div></div>
          <div class="detail-section"><h3>AI recommendation</h3><div class="detail-copy">${escapeHtml(ticket.ai_draft || ticket.recommendation || "No recommendation stored.")}</div></div>
          ${ticket.reviewer_draft ? `<div class="detail-section"><h3>Reviewer-edited response</h3><div class="detail-copy">${escapeHtml(ticket.reviewer_draft)}</div></div>` : ""}
          <div class="detail-section"><h3>Reviewer note</h3><div class="detail-copy">${escapeHtml(ticket.reviewer_note || "No reviewer note recorded.")}</div></div>
          <div class="detail-section"><h3>Evidence</h3><div class="evidence-list">${evidence}</div></div>
          <div class="detail-section"><h3>Audit history</h3><ul class="audit-mini">${audit}</ul></div>
        </div>
        <div class="detail-section">
          <h3>Record reviewer decision</h3>
          <form id="review-form" class="review-form">
            <label>Route<select name="route" class="button-select">${routeSelect}</select></label>
            <label>Status<select name="status" class="button-select">
              <option value="open" ${ticket.status === "open" ? "selected" : ""}>Open</option>
              <option value="resolved" ${ticket.status === "resolved" ? "selected" : ""}>Resolved</option>
              <option value="closed" ${ticket.status === "closed" ? "selected" : ""}>Closed</option>
            </select></label>
            <label>Approval<select name="approval_status" class="button-select">
              <option value="">Unchanged</option>
              <option value="pending" ${ticket.approval_status === "pending" ? "selected" : ""}>Pending</option>
              <option value="approved" ${ticket.approval_status === "approved" ? "selected" : ""}>Approved</option>
              <option value="rejected" ${ticket.approval_status === "rejected" ? "selected" : ""}>Rejected</option>
            </select></label>
            <label>Reviewer response<textarea name="reviewer_draft" rows="5" maxlength="2000" placeholder="Edit the AI draft before approval…">${escapeHtml(ticket.reviewer_draft || ticket.ai_draft || ticket.recommendation || "")}</textarea></label>
            <label>Reviewer note<textarea name="note" rows="4" maxlength="2000" placeholder="Explain any route or status change…">${escapeHtml(ticket.reviewer_note || "")}</textarea></label>
            <label class="hidden" id="reviewer-key-field">Reviewer authorization key<input id="reviewer-key" name="reviewer_key" type="password" autocomplete="current-password" maxlength="2000"></label>
            <p class="form-error hidden" id="review-error" role="alert"></p>
            <button type="submit" class="button button-primary">Save reviewer decision</button>
          </form>
        </div>
      </div>`;
    document.querySelector("#close-ticket-detail").addEventListener("click", () => panel.classList.add("hidden"));
    document.querySelector("#review-form").addEventListener("submit", event => saveReview(event, ticketId));
    panel.scrollIntoView({behavior: "smooth", block: "nearest"});
  } catch (error) {
    panel.innerHTML = `<p class="form-error" role="alert">Ticket could not load: ${escapeHtml(error.message)}</p>`;
  }
}

async function saveReview(event, ticketId) {
  event.preventDefault();
  const form = event.currentTarget;
  const errorElement = form.querySelector("#review-error");
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  errorElement.classList.add("hidden");
  const formData = Object.fromEntries(new FormData(form));
  const enteredKey = String(formData.reviewer_key || "").trim();
  delete formData.reviewer_key;
  const requestKey = enteredKey || reviewerApiKey;
  const headers = {"Content-Type": "application/json"};
  if (requestKey) headers["X-Reviewer-Key"] = requestKey;
  try {
    await requestJson(`/api/tickets/${ticketId}/review`, {
      method: "POST",
      headers,
      body: JSON.stringify(formData)
    });
    reviewerApiKey = requestKey;
    const keyField = form.querySelector("#reviewer-key-field");
    keyField.classList.add("hidden");
    form.querySelector("#reviewer-key").value = "";
    await Promise.all([loadQueue(), loadDashboard(), loadAudit()]);
    await loadTicketDetail(ticketId);
  } catch (error) {
    if (error.status === 401) {
      form.querySelector("#reviewer-key-field").classList.remove("hidden");
      errorElement.textContent = "Reviewer authorization required. Enter the reviewer key and save again.";
    } else {
      errorElement.textContent = error.message;
    }
    errorElement.classList.remove("hidden");
    button.disabled = false;
  }
}

async function loadComparisonTickets() {
  try {
    comparisonTickets = await requestJson("/api/tickets");
    ["#scenario-a", "#scenario-b"].forEach(selector => {
      const select = document.querySelector(selector);
      const previous = select.value;
      select.innerHTML = '<option value="">Select a ticket</option>' + comparisonTickets.map(ticket =>
        `<option value="${Number(ticket.id)}">#${Number(ticket.id)} · ${escapeHtml(ticket.title)}</option>`
      ).join("");
      if (comparisonTickets.some(ticket => String(ticket.id) === previous)) select.value = previous;
    });
  } catch (error) {
    document.querySelector("#comparison-empty").textContent = `Tickets could not load: ${error.message}`;
  }
}

async function compareTickets() {
  const a = document.querySelector("#scenario-a").value;
  const b = document.querySelector("#scenario-b").value;
  const empty = document.querySelector("#comparison-empty");
  const results = document.querySelector("#comparison-results");
  results.classList.add("hidden");
  if (!a || !b || a === b) {
    empty.textContent = a && b ? "Choose two different tickets to compare." : "Select two tickets to compare.";
    empty.classList.remove("hidden");
    return;
  }
  empty.textContent = "Loading ticket comparison…";
  empty.classList.remove("hidden");
  try {
    const tickets = await Promise.all([a, b].map(id => requestJson(`/api/tickets/${id}`)));
    results.innerHTML = tickets.map((ticket, index) => `<article class="comparison-card">
      <p class="eyebrow">SCENARIO ${index ? "B" : "A"} · TICKET #${Number(ticket.id)}</p>
      <h3>${escapeHtml(ticket.title)}</h3>
      <div class="detail-meta"><span class="category-badge">${escapeHtml(ticket.category)}</span>${priorityBadge(ticket.priority)}${statusBadge(ticket.status)}</div>
      <p>${escapeHtml(ticket.description)}</p><p><strong>Route:</strong> ${escapeHtml(ticket.route.replaceAll("_", " "))}</p>
      <p><strong>Recommendation:</strong> ${escapeHtml(ticket.recommendation || "No recommendation stored.")}</p>
      <div class="evidence-list">${ticket.evidence.length ? ticket.evidence.map(id => `<span class="evidence-chip">${escapeHtml(id)}</span>`).join("") : '<span class="detail-copy">No citation</span>'}</div>
    </article>`).join("");
    results.classList.remove("hidden");
    empty.classList.add("hidden");
  } catch (error) {
    empty.textContent = `Comparison failed: ${error.message}`;
  }
}

function bindScenarioExamples() {
  document.querySelector("#load-vpn-examples").addEventListener("click", () => {
    document.querySelector("#scenario-a-title").value = "VPN unavailable for remote staff";
    document.querySelector("#scenario-a-description").value = "Five remote users receive certificate expired while connecting. The issue started at 9:00 and appears company-wide.";
    document.querySelector("#scenario-b-title").value = "VPN fails on office Wi-Fi";
    document.querySelector("#scenario-b-description").value = "GlobalProtect connects over a personal hotspot but times out on office Wi-Fi with a TLS timeout.";
  });
  document.querySelector("#run-scenarios").addEventListener("click", runScenarioAnalysis);
}

async function runScenarioAnalysis() {
  const button = document.querySelector("#run-scenarios");
  const errorElement = document.querySelector("#scenario-error");
  const results = document.querySelector("#scenario-dry-run-results");
  errorElement.classList.add("hidden");
  results.classList.add("hidden");
  button.disabled = true;
  button.textContent = "Analyzing…";
  try {
    const data = await requestJson("/api/scenarios/analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({scenarios: ["a", "b"].map(key => ({
        title: document.querySelector(`#scenario-${key}-title`).value,
        description: document.querySelector(`#scenario-${key}-description`).value
      }))})
    });
    results.innerHTML = data.scenarios.map((scenario, index) => `<article class="comparison-card">
      <p class="eyebrow">SCENARIO ${index ? "B" : "A"} · DRY RUN</p>
      <h3>${escapeHtml(scenario.summary)}</h3>
      <div class="detail-meta"><span class="category-badge">${escapeHtml(scenario.category)}</span>${priorityBadge(scenario.priority)}<span class="category-badge">${escapeHtml(scenario.route.replaceAll("_", " "))}</span></div>
      <p>${escapeHtml(scenario.recommendation)}</p>
      ${scenario.needs_clarification ? `<p><strong>Clarification needed:</strong> ${escapeHtml(scenario.clarifying_question)}</p>` : ""}
      <div class="evidence-list">${scenario.citations.length ? scenario.citations.map(id => `<span class="evidence-chip">${escapeHtml(id)}</span>`).join("") : '<span class="detail-copy">No relevant runbook citation.</span>'}</div>
    </article>`).join("");
    results.classList.remove("hidden");
  } catch (error) {
    errorElement.textContent = error.message;
    errorElement.classList.remove("hidden");
  } finally {
    button.disabled = false;
    button.textContent = "Analyze both scenarios";
  }
}

async function loadPolicies(search = "") {
  try {
    policies = await requestJson("/api/runbooks");
    renderPolicies(search);
  } catch (error) {
    document.querySelector("#policy-list").innerHTML = `<p class="form-error" role="alert">Runbooks could not load: ${escapeHtml(error.message)}</p>`;
  }
}

function renderPolicies(search = "") {
  const normalized = search.trim().toLowerCase();
  const matches = policies.filter(policy =>
    `${policy.id} ${policy.title} ${policy.category} ${policy.keywords.join(" ")} ${policy.body}`.toLowerCase().includes(normalized)
  );
  document.querySelector("#policy-list").innerHTML = matches.length
    ? matches.map(policy => `<details class="policy-card">
        <summary><span class="policy-title"><span class="policy-id">${escapeHtml(policy.id)}</span>${escapeHtml(policy.title)}</span><span class="category-badge">${escapeHtml(policy.category)}</span></summary>
        <p>${escapeHtml(policy.body)}</p><div class="keyword-list">${policy.keywords.map(keyword => `<span>${escapeHtml(keyword)}</span>`).join("")}</div>
      </details>`).join("")
    : '<p class="table-message">No runbooks match this search.</p>';
}

async function loadEvaluation() {
  try {
    const data = await requestJson("/api/evaluation");
    document.querySelector("#evaluation-sample-size").textContent = data.sample_size;
    for (const [field, label] of [["category", "category"], ["priority", "priority"], ["route", "route"]]) {
      const metric = data.metrics[field];
      document.querySelector(`#evaluation-${label}`).textContent = `${Math.round(metric.accuracy * 100)}%`;
      document.querySelector(`#evaluation-${label}-count`).textContent = `${metric.correct} / ${metric.total} correct`;
    }
    const passed = data.cases.filter(testCase => testCase.passed).length;
    document.querySelector("#evaluation-passed").textContent = `${passed} / ${data.sample_size}`;
    document.querySelector("#evaluation-rows").innerHTML = data.cases.map(testCase => {
      const expected = testCase.expected;
      const actual = testCase.actual;
      return `<tr>
        <td>${escapeHtml(testCase.name)}</td>
        <td>${escapeHtml(`${expected.category} · ${expected.priority} · ${expected.route.replaceAll("_", " ")}`)}</td>
        <td>${escapeHtml(`${actual.category} · ${actual.priority} · ${actual.route.replaceAll("_", " ")}`)}</td>
        <td><span class="action-badge ${testCase.passed ? "action-triaged" : "action-reviewed"}">${testCase.passed ? "Pass" : "Mismatch"}</span></td>
      </tr>`;
    }).join("");
  } catch (error) {
    showTableMessage("#evaluation-rows", 4, `Evaluation could not load: ${error.message}`);
  }
}

async function loadAudit() {
  const params = new URLSearchParams();
  const action = document.querySelector("#audit-action").value;
  const search = document.querySelector("#audit-search").value.trim();
  if (action) params.set("action", action);
  if (search) params.set("q", search);
  try {
    const entries = await requestJson(`/api/audit?${params}`);
    document.querySelector("#audit-rows").innerHTML = entries.length ? entries.map(entry => `
      <tr data-ticket-id="${Number(entry.ticket_id)}">
        <td><span class="ticket-link">#${Number(entry.ticket_id)}</span> ${escapeHtml(entry.ticket_title)}</td>
        <td><span class="action-badge action-${escapeHtml(entry.action)}">${escapeHtml(entry.action)}</span></td>
        <td>${escapeHtml(entry.details || "—")}</td><td>${escapeHtml(entry.actor)}</td>
        <td>${escapeHtml(formatDate(entry.created_at, {month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit"}))}</td>
      </tr>`).join("") : '<tr><td class="table-message" colspan="5">No audit activity matches this view.</td></tr>';
    document.querySelector("#audit-count").textContent = `${entries.length} audit entries`;
  } catch (error) {
    showTableMessage("#audit-rows", 5, `Audit history could not load: ${error.message}`);
  }
}

function bindDialog(dialog, openButtons) {
  openButtons.forEach(button => button.addEventListener("click", () => {
    if (!dialog.open) dialog.showModal();
  }));
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
}

function bindNewTicket() {
  const dialog = document.querySelector("#new-ticket-dialog");
  const openButtons = [
    document.querySelector("#new-ticket-button"),
    document.querySelector("#new-ticket-button-review"),
    document.querySelector("#nav-new-ticket")
  ];
  bindDialog(dialog, openButtons);
  openButtons.forEach(button => {
    button.addEventListener("click", () => {
      document.querySelector("#triage-form").reset();
      document.querySelector("#triage-error").classList.add("hidden");
      document.querySelector("#triage-result").classList.add("hidden");
    });
  });
  document.querySelector("#cancel-new-ticket").addEventListener("click", () => dialog.close());
  document.querySelectorAll("[data-example]").forEach(button => button.addEventListener("click", () => {
    const examples = {
      "vpn-outage": ["VPN unavailable for remote staff", "Five remote users receive certificate expired while connecting. The issue started at 9:00 and appears company-wide."],
      "vpn-network": ["VPN fails on office Wi-Fi", "GlobalProtect connects over a personal hotspot but times out on office Wi-Fi. The exact error is TLS timeout."]
    };
    const [title, description] = examples[button.dataset.example];
    document.querySelector("#title").value = title;
    document.querySelector("#description").value = description;
  }));
  document.querySelector("#triage-form").addEventListener("submit", submitTriage);
}

async function submitTriage(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = document.querySelector("#triage-submit");
  const errorElement = document.querySelector("#triage-error");
  const result = document.querySelector("#triage-result");
  button.disabled = true;
  button.textContent = "Analyzing…";
  errorElement.classList.add("hidden");
  result.classList.add("hidden");
  try {
    const data = await requestJson("/api/triage", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        title: form.elements.title.value,
        description: form.elements.description.value
      })
    });
    result.innerHTML = `<p class="eyebrow">ASSESSMENT · TICKET #${Number(data.ticket_id)}</p><h3>${escapeHtml(data.summary)}</h3>
      <div class="detail-meta"><span class="category-badge">${escapeHtml(data.category)}</span>${priorityBadge(data.priority)}<span class="category-badge">${escapeHtml(data.route.replaceAll("_", " "))}</span></div>
      <p>${escapeHtml(data.recommendation)}</p>
      ${data.needs_clarification ? `<p><strong>Clarification needed:</strong> ${escapeHtml(data.clarifying_question)}</p>` : ""}
      <div class="evidence-list">${data.citations.length ? data.citations.map(id => `<span class="evidence-chip">${escapeHtml(id)}</span>`).join("") : '<span class="detail-copy">No relevant runbook found.</span>'}</div>
      <div class="modal-actions"><button type="button" class="button button-primary" id="open-created-ticket">Review ticket</button></div>`;
    result.classList.remove("hidden");
    result.querySelector("#open-created-ticket").addEventListener("click", () => {
      document.querySelector("#new-ticket-dialog").close();
      showScreen("review");
      loadTicketDetail(data.ticket_id);
    });
    form.reset();
    await Promise.all([loadDashboard(), loadQueue(), loadComparisonTickets(), loadAudit()]);
  } catch (error) {
    errorElement.textContent = error.message;
    errorElement.classList.remove("hidden");
  } finally {
    button.disabled = false;
    button.innerHTML = 'Analyze ticket <span aria-hidden="true">→</span>';
  }
}

function bindFilters() {
  document.querySelector("#dashboard-period").addEventListener("change", loadDashboard);
  document.querySelectorAll("[data-preview-status]").forEach(button => button.addEventListener("click", () => {
    dashboardStatus = button.dataset.previewStatus;
    document.querySelectorAll("[data-preview-status]").forEach(item => item.classList.toggle("active", item === button));
    loadDashboard();
  }));
  document.querySelector("#dashboard-search").addEventListener("input", () => {
    clearTimeout(auditTimer);
    auditTimer = setTimeout(loadDashboard, 250);
  });
  document.querySelectorAll("[data-queue-status]").forEach(button => button.addEventListener("click", () => {
    queueStatus = button.dataset.queueStatus;
    queuePage = 1;
    document.querySelectorAll("[data-queue-status]").forEach(item => item.classList.toggle("active", item === button));
    loadQueue();
  }));
  document.querySelector("#queue-search").addEventListener("input", () => {
    queuePage = 1;
    clearTimeout(auditTimer);
    auditTimer = setTimeout(loadQueue, 250);
  });
  document.querySelector("#category-filter").addEventListener("change", () => {
    queuePage = 1;
    loadQueue();
  });
  document.querySelector("#queue-prev").addEventListener("click", () => {
    queuePage = Math.max(1, queuePage - 1);
    loadQueue();
  });
  document.querySelector("#queue-next").addEventListener("click", () => {
    queuePage += 1;
    loadQueue();
  });
  document.querySelector("#compare-button").addEventListener("click", compareTickets);
  document.querySelector("#refresh-comparison").addEventListener("click", loadComparisonTickets);
  bindScenarioExamples();
  document.querySelector("#refresh-evaluation").addEventListener("click", loadEvaluation);
  document.querySelector("#policy-search").addEventListener("input", event => renderPolicies(event.target.value));
  document.querySelector("#audit-search").addEventListener("input", () => {
    clearTimeout(auditTimer);
    auditTimer = setTimeout(loadAudit, 250);
  });
  document.querySelector("#audit-action").addEventListener("change", loadAudit);
  document.querySelector("#refresh-audit").addEventListener("click", loadAudit);
}

function bindHelp() {
  const help = document.querySelector("#help-dialog");
  bindDialog(help, [
    document.querySelector("#open-help"),
    document.querySelector("#open-help-top"),
    document.querySelector("#open-how-it-works")
  ]);
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelector("#today-label").textContent = new Intl.DateTimeFormat(undefined, {
    weekday: "long", day: "2-digit", month: "long", year: "numeric"
  }).format(new Date());
  bindNavigation();
  bindNewTicket();
  bindFilters();
  bindHelp();
  bindTicketTable("#dashboard-ticket-rows", true);
  bindTicketTable("#queue-ticket-rows");
  document.querySelector("#audit-rows").addEventListener("click", event => {
    const row = event.target.closest("tr[data-ticket-id]");
    if (row) {
      showScreen("review");
      loadTicketDetail(Number(row.dataset.ticketId));
    }
  });
  const initialScreen = location.hash.slice(1);
  showScreen(screens.some(screen => screen.id === `screen-${initialScreen}`) ? initialScreen : "dashboard", false);
});
