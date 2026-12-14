"use strict";

const byId = (id) => document.getElementById(id);
const model = { scenarios: [], incidents: [], detail: null, events: [], config: null,
  incidentPage: { cursors: [null], next: null }, auditPage: { cursors: [null], next: null },
  summaryEvents: [], selected: null, busy: null, loaded: false, loadError: false, health: null };
let csrf = null;
let confirmation = null;

const states = {
  DETECTED: ["Detected", "info"], ANALYZED: ["Analyzed", "info"],
  PROPOSED: ["Proposed", "info"], VALIDATING: ["Validating", "warn"],
  AWAITING_APPROVAL: ["Awaiting approval", "warn"], APPLIED: ["Applied", "good"],
  ROLLED_BACK: ["Rolled back", "good"], FAILED: ["Failed", "bad"],
  REJECTED: ["Rejected", "bad"], STALE: ["Stale", "bad"],
  NEEDS_REVIEW: ["Needs review", "warn"], NO_ACTION: ["No action", "good"],
};
const stages = [
  ["Detected", "DETECTED"], ["Analyze", "ANALYZED"], ["Propose", "PROPOSED"],
  ["Validate", "VALIDATED"], ["Approve", "APPROVED"], ["Apply", "APPLIED"],
  ["Rollback", "ROLLED_BACK"],
];
const actions = {
  analyze: { label: "Analyze drift", pending: "Analyzing the provider contracts…" },
  propose: { label: "Generate candidate", pending: "Generating a policy-checked candidate…" },
  validate: { label: "Run Docker validation", pending: "Running isolated Docker validation…" },
  approve: {
    label: "Approve candidate", pending: "Recording explicit approval…",
    confirm: "Approve this validated candidate for a separate apply action?",
  },
  reject: {
    label: "Reject candidate", pending: "Recording rejection…", style: "danger",
    confirm: "Reject this candidate and close the incident?",
  },
  apply: {
    label: "Apply approved candidate", pending: "Applying the approved candidate…",
    confirm: "Replace the authorized synthetic adapter with these exact approved bytes?",
  },
  verify: { label: "Verify integration", pending: "Checking the current adapter in Docker…" },
  rollback: {
    label: "Roll back", pending: "Restoring the original adapter…", style: "danger",
    confirm: "Restore the original source bytes? This can reintroduce incompatibility with provider v2.",
  },
};

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = String(text);
  if (className) item.className = className;
  return item;
}

function words(value) {
  const words = String(value || "unknown").toLowerCase().replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function tag(label, tone = "") {
  return node("span", label, `tag ${tone}`);
}

function stateTag(state) {
  return tag(...(states[state] || [words(state), ""]));
}

function info(rows) {
  const list = node("dl", null, "metadata");
  for (const [name, value, mono] of rows) {
    if (value == null || value === "") continue;
    const term = node("dt", name);
    const description = node("dd");
    description.append(node(mono ? "code" : "span", value, mono ? "hash" : ""));
    list.append(term, description);
  }
  return list;
}

function disclosure(label, value) {
  const details = node("details");
  const pre = node("pre", typeof value === "string" ? value : JSON.stringify(value, null, 2), "pre");
  pre.tabIndex = 0;
  details.append(node("summary", label), pre);
  return details;
}

function heading(title, marker) {
  const head = node("div", null, "entry-head");
  head.append(node("h3", title));
  if (marker) head.append(marker);
  return head;
}

function message(text, tone = "") {
  const notice = byId(csrf === null ? "sign-in-notice" : "notice");
  notice.hidden = !text;
  notice.textContent = text || "";
  notice.className = `notice ${tone}`;
}

function timestamp(value) {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString();
}

function scenarioName(id) {
  return model.scenarios.find((item) => item.id === id)?.label || id;
}

class RequestFailure extends Error {
  constructor(status, text) {
    super(text);
    this.status = status;
  }
}

function clearSession() {
  csrf = null;
  model.detail = null;
  model.events = [];
  model.incidents = [];
  model.summaryEvents = [];
  model.incidentPage = { cursors: [null], next: null };
  model.auditPage = { cursors: [null], next: null };
  model.selected = null;
  model.loaded = false;
  model.loadError = false;
  for (const id of ["incident-list", "baseline-result", "contracts", "impact", "candidates", "validation", "mutations", "audit"]) {
    byId(id).replaceChildren();
  }
}

async function request(path, payload, { token = csrf, credential, paged = false } = {}) {
  const headers = {};
  const options = { credentials: "same-origin", cache: "no-store", redirect: "error", headers };
  if (token !== null) headers["X-CSRF-Token"] = token;
  if (credential !== undefined) headers["X-SchemaShield-Operator-Credential"] = credential;
  if (payload !== undefined) {
    options.method = "POST";
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    if (csrf !== null && token === csrf && [401, 403].includes(response.status)) {
      clearSession();
      throw new RequestFailure(response.status, "Operator session ended. Sign in again.");
    }
    const detail = body?.detail;
    const text = typeof detail === "string" ? detail :
      Array.isArray(detail) ? detail.map((item) => item.msg).join(". ") :
        `Request failed (HTTP ${response.status}).`;
    throw new RequestFailure(response.status, text);
  }
  if (body === null) throw new Error("The API returned an unreadable response.");
  return paged ? { items: body, next: response.headers.get("X-SchemaShield-Next-Cursor") } : body;
}

function incidentPath(id) {
  return `/incidents/${encodeURIComponent(id)}`;
}

function incidentPage(cursor) {
  const suffix = cursor === null ? "" : `?after=${encodeURIComponent(cursor)}`;
  return request(`/incidents${suffix}`, undefined, { paged: true });
}

function auditPage(id, cursor) {
  const query = new URLSearchParams({ order: "desc" });
  if (cursor !== null) query.set("after", cursor);
  return request(`${incidentPath(id)}/events?${query}`, undefined, { paged: true });
}

async function loadDetail(id) {
  const [detail, page] = await Promise.all([request(incidentPath(id)), auditPage(id, null)]);
  model.detail = detail;
  model.events = page.items.slice().reverse();
  model.summaryEvents = model.events;
  model.auditPage = { cursors: [null], next: page.next };
}

async function useIncidentPage(page, cursors) {
  model.incidentPage = { cursors, next: page.next };
  model.incidents = page.items;
  if (!model.incidents.some((item) => item.id === model.selected)) {
    model.selected = model.incidents[0]?.id || null;
    model.detail = null;
    model.events = [];
  }
  if (model.selected) await loadDetail(model.selected);
}

function showPages(target, state, update) {
  const { cursors, next } = state;
  const controls = [];
  if (cursors.length > 1) {
    controls.push(button("Newer", "secondary", () => update(cursors.slice(0, -1))));
  }
  if (next !== null) {
    controls.push(button("Older", "secondary", () => update([...cursors, next])));
  }
  byId(target).replaceChildren(...controls);
}

async function load() {
  const selectedScenario = byId("scenario").value;
  const [health, scenarios, incidents, config] = await Promise.allSettled([
    request("/health"), request("/scenarios"), incidentPage(model.incidentPage.cursors.at(-1)), request("/dashboard/config"),
  ]);
  if (csrf === null) throw new Error("Operator session ended. Sign in again.");
  model.health = health.status === "fulfilled" && health.value.status === "ok" ? true : false;
  model.loadError = incidents.status === "rejected";
  if (scenarios.status === "fulfilled") {
    model.scenarios = scenarios.value;
    const select = byId("scenario");
    const options = model.scenarios.map((item) => {
      const option = node("option", item.id);
      option.value = item.id;
      return option;
    });
    if (!options.length) options.push(node("option", "No registered scenarios"));
    select.replaceChildren(...options);
    if (model.scenarios.some((item) => item.id === selectedScenario)) select.value = selectedScenario;
  }
  if (config.status === "fulfilled") model.config = config.value;
  if (incidents.status === "fulfilled") {
    await useIncidentPage(incidents.value, model.incidentPage.cursors);
  } else {
    model.detail = null;
    model.events = [];
  }
  model.loaded = true;
  if ([health, scenarios, incidents, config].some((item) => item.status === "rejected")) {
    throw new Error("Some workspace data could not be refreshed. Check the local API and try Refresh.");
  }
}

function latest() {
  return model.detail?.candidates.at(-1) || null;
}

function button(label, style, onClick, key) {
  const btn = node("button", label, `button ${style}`);
  btn.type = "button";
  if (key) btn.dataset.action = key;
  btn.disabled = Boolean(model.busy);
  btn.addEventListener("click", onClick);
  return btn;
}

function overview() {
  const health = byId("service-health");
  health.textContent = model.health === null ? "Checking API" : model.health ? "API online" : "API unavailable";
  health.className = `tag ${model.health === null ? "" : model.health ? "good" : "bad"}`;
  byId("workspace-kind").textContent = model.config ?
    (model.config.demo_workspace ? "Disposable demo workspace" : "Local workspace") : "";
  byId("scenario-count").textContent = model.loaded ? model.scenarios.length : "—";
  byId("provider-label").textContent = model.config ?
    `Configured repair provider · ${model.config.repair_provider}` : "Repair provider unavailable";
  byId("incident-count").textContent = model.loaded && !model.loadError ? model.incidents.length : "—";
  const counts = new Map();
  for (const item of model.incidents) counts.set(item.state, (counts.get(item.state) || 0) + 1);
  byId("incident-breakdown").textContent = model.loadError ? "Incident list unavailable" :
    counts.size ? [...counts].map(([state, n]) => `${n} ${words(state).toLowerCase()}`).join(" · ") :
      model.loaded ? "No incidents recorded" : "Loading incident states";
  byId("attempt-count").textContent = model.loaded && !model.loadError ?
    model.incidents.reduce((count, item) => count + item.attempts, 0) : "—";
  byId("attempt-budget").textContent = model.config ?
    `Up to ${model.config.max_attempts} per incident` : "Attempt budget unavailable";
  const validation = latest()?.validation;
  const validating = model.detail?.state === "VALIDATING" || model.busy === "validate";
  const status = byId("validation-metric");
  status.textContent = validating ? "Running" :
    validation ? validation.passed ? "Passed" : words(validation.result.status) : "—";
  status.className = validating ? "warn" : validation ? validation.passed ? "good" : "bad" : "";
  byId("validation-note").textContent = validating ? "Isolated Docker checks" :
    validation ? `${validation.result.duration_ms} ms · attempt ${latest().attempt}` :
      model.detail ? "No recorded result" : "Select an incident";
}

function showList() {
  const target = byId("incident-list");
  const focused = target.contains(document.activeElement) ? document.activeElement.dataset.incident : null;
  target.replaceChildren();
  for (const item of model.incidents) {
    const link = node("button", null, "incident-option");
    link.type = "button";
    link.dataset.incident = item.id;
    link.disabled = Boolean(model.busy);
    if (item.id === model.selected) link.setAttribute("aria-current", "true");
    const meta = node("small");
    meta.append(stateTag(item.state), node("span", `v${item.version}`), node("span", item.id.slice(0, 8)));
    link.append(node("strong", scenarioName(item.scenario_id)), meta);
    link.addEventListener("click", () => selectIncident(item.id));
    const row = node("li");
    row.append(link);
    target.append(row);
    if (focused === item.id && !model.busy) link.focus();
  }
  showPages("incident-pages", model.incidentPage, (cursors) =>
    run("incident-page", "Loading incidents…", async () => {
      await useIncidentPage(await incidentPage(cursors.at(-1)), cursors);
    }));
  byId("list-count").textContent = model.loaded && !model.loadError ? model.incidents.length : "";
  byId("list-message").hidden = !model.loadError && model.incidents.length > 0;
  byId("list-message").textContent = model.loadError ? "Incident list unavailable." :
    model.loaded ? "No incidents yet." : "Loading incidents…";
}

function permitted(detail) {
  if (detail.state === "DETECTED") return ["analyze"];
  if (detail.state === "ANALYZED") return ["propose"];
  if (detail.state === "PROPOSED" && latest()) return ["validate"];
  if (detail.state === "AWAITING_APPROVAL") {
    const candidate = latest();
    if (candidate?.validation?.passed !== true || candidate.validation.result.receipt_schema_version !== 2) return [];
    const approval = detail.approval;
    if (!approval) return ["approve", "reject"];
    const bound = approval.decision === "approve" && approval.candidate_id === candidate.id &&
      approval.candidate_sha256 === candidate.candidate_sha256 && approval.incident_version === detail.version &&
      approval.receipt_sha256 === candidate.validation.receipt_sha256;
    return bound ? ["apply"] : [];
  }
  if (detail.state === "APPLIED" && detail.mutations.some((item) => item.kind === "apply" && item.status === "COMPLETED")) {
    return ["verify", "rollback"];
  }
  if (detail.state === "ROLLED_BACK") return ["verify"];
  return [];
}

function summary(detail) {
  byId("incident-title").textContent = scenarioName(detail.scenario_id);
  byId("incident-id").textContent = detail.id;
  byId("incident-state").replaceWith(Object.assign(stateTag(detail.state), { id: "incident-state" }));
  byId("incident-version").textContent = `Version ${detail.version}`;
  const reached = new Set(detail.completed_stages);
  const current = {
    DETECTED: "DETECTED", ANALYZED: "ANALYZED", PROPOSED: "PROPOSED", VALIDATING: "VALIDATED",
    AWAITING_APPROVAL: detail.approval ? "APPLIED" : "APPROVED", APPLIED: "APPLIED", ROLLED_BACK: "ROLLED_BACK",
  }[detail.state];
  byId("flow").replaceChildren(...stages.map(([label, event]) => {
    const step = node("span", label, `step ${reached.has(event) ? "reached" : ""} ${current === event ? "current" : ""}`);
    if (current === event) step.setAttribute("aria-current", "step");
    return step;
  }));
  const keys = permitted(detail);
  const guidance = {
    DETECTED: "Compare the registered old and target contracts.",
    ANALYZED: "Use the recorded drift and AST evidence to propose a repair.",
    PROPOSED: "Run the candidate against the immutable test bundle.",
    VALIDATING: "Waiting for isolated Docker checks.",
    AWAITING_APPROVAL: detail.approval ?
      "Approval is recorded. The adapter changes only after a separate apply request." :
      "Review the exact diff and validation receipt before deciding.",
    APPLIED: "Verify the applied bytes in Docker or restore the original adapter.",
    ROLLED_BACK: "The original bytes are restored. Provider v2 may be incompatible again.",
    FAILED: "Inspect validation and audit evidence. Start a new incident after resolving the failure.",
    REJECTED: "A local operator rejected this candidate.",
    STALE: "The authorized inputs changed. Reanalyze them in a new incident.",
    NEEDS_REVIEW: "Review the audit evidence before taking further action.",
    NO_ACTION: "The recorded comparison needs no repair.",
  };
  const historical = detail.state === "AWAITING_APPROVAL" &&
    latest()?.validation?.result.receipt_schema_version !== 2;
  byId("next-action").textContent = historical ?
    "Start a new incident and validate again before approving or applying." :
    guidance[detail.state] || "Review the incident evidence.";
  byId("actions").replaceChildren(...keys.map((key) => {
    const action = actions[key];
    return button(action.label, action.style || (key === "verify" ? "secondary" : "primary"),
      () => selectAction(key), key);
  }));
}

function showContracts(detail) {
  const section = byId("contracts");
  const versions = node("div", null, "versions");
  versions.append(
    info([["Original API", `v${detail.old_contract.api_version}`], ["SHA-256", detail.old_sha256, true]]),
    info([["Target API", `v${detail.target_contract.api_version}`], ["SHA-256", detail.target_sha256, true]]),
  );
  const colors = { breaking: "bad", potentially_breaking: "warn", compatible: "good", unknown: "warn" };
  const entries = detail.changes.map((change) => {
    const item = node("div", null, "entry");
    item.append(heading(words(change.kind), tag(words(change.classification), colors[change.classification])),
      info([
        ["Operation", change.operation?.join(" "), true], ["Section", change.section],
        ["Response", change.status, true], ["Media type", change.media_type, true],
        ["Field", change.field?.join("."), true], ["Old JSON pointer", change.old_pointer, true],
        ["Target JSON pointer", change.new_pointer, true],
      ]), disclosure("Change evidence", change.evidence));
    return item;
  });
  byId("change-count").textContent = detail.changes.length;
  section.replaceChildren(versions, ...(entries.length ? entries : [
    node("p", detail.state === "DETECTED" ? "Analyze the incident to compare contract changes." :
      "No changes recorded.", "muted"),
  ]));
}

function showImpact(detail) {
  byId("impact-count").textContent = detail.impacts.length;
  byId("impact").replaceChildren(...(detail.impacts.length ? detail.impacts.map((impact) => {
    const item = node("div", null, "entry");
    item.append(heading(words(impact.reason), tag(words(impact.status), impact.status === "observed" ? "good" : "warn")));
    item.append(info([["Adapter", impact.relative_path, true], ["Line", impact.line, true]]));
    if (impact.expression) item.append(node("pre", impact.expression, "pre"));
    item.append(node("p", impact.evidence, "muted"));
    return item;
  }) : [node("p", "No AST findings recorded.", "muted")]));
}

function diff(text) {
  const output = node("pre", null, "pre diff");
  output.tabIndex = 0;
  output.setAttribute("aria-label", "Unified candidate diff");
  const lines = text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  for (const line of lines) {
    const tone = line.startsWith("+++") || line.startsWith("---") ? "context" :
      line.startsWith("+") ? "addition" : line.startsWith("-") ? "deletion" : "context";
    output.append(node("span", line || " ", tone));
  }
  return output;
}

function showProvenance(evidence) {
  if (!evidence) return node("p", "Historical provider evidence unavailable.", "muted");
  return info([
    ["Historical provider", evidence.provider === "ollama" ? "Ollama" : words(evidence.provider)],
    ["Proposal outcome", words(evidence.outcome)],
    ["Reason", evidence.reason && words(evidence.reason)],
    ["Configured model at proposal", evidence.configured_model],
    ["Daemon-reported model", evidence.reported_model],
    ["Generation response model", evidence.response_model],
    ["Daemon-reported manifest SHA-256", evidence.model_digest, true],
    ["Runtime version", evidence.runtime],
    ["Inference outcome", evidence.inference_outcome && words(evidence.inference_outcome)],
    ["Proposal duration (ms)", evidence.duration_ms],
    ["Generated tokens", evidence.generated_tokens],
    ["Prompt tokens", evidence.prompt_tokens],
  ]);
}

function showCandidates(detail) {
  const budget = model.config?.max_attempts;
  const remaining = budget == null ? "Attempt budget unavailable" :
    `${detail.attempts} of ${budget} validation attempts used · ${Math.max(0, budget - detail.attempts)} remaining`;
  const entries = detail.candidates.map((candidate) => {
    const item = node("div", null, "entry");
    item.append(heading(`Candidate · attempt ${candidate.attempt}`, tag("Policy gate passed", "good")));
    item.append(info([
      ["Candidate SHA-256", candidate.candidate_sha256, true],
      ["Source SHA-256", candidate.source_sha256, true],
      ["Trusted hint SHA-256", candidate.hint_sha256, true],
      ["Adapter", `${candidate.relative_path}:${candidate.edit.line}`, true],
      ["Original expression", candidate.edit.expected_original_expression, true],
      ["Replacement expression", candidate.edit.replacement_expression, true],
      ["Changed diff lines", candidate.changed_lines],
    ]), showProvenance(candidate.provenance), diff(candidate.diff));
    return item;
  });
  for (const evidence of detail.proposal_provenance ?? []) {
    if (evidence.candidate_id) continue;
    const item = node("div", null, "entry");
    item.append(heading(`Proposal · attempt ${evidence.attempt}`), showProvenance(evidence));
    entries.push(item);
  }
  if (detail.candidates.length === 0 && !detail.proposal_provenance?.length &&
      ["NO_ACTION", "NEEDS_REVIEW"].includes(detail.state)) {
    entries.push(showProvenance(null));
  }
  if (detail.approval) {
    const approved = detail.approval.decision === "approve";
    const approval = node("div", null, "entry");
    approval.append(heading("Decision", tag(approved ? "Approved" : "Rejected", approved ? "good" : "bad")),
      info([
        ["Actor", detail.approval.actor_label], ["Incident version", detail.approval.incident_version, true],
        ["Candidate SHA-256", detail.approval.candidate_sha256, true],
        ["Validation receipt", detail.approval.receipt_sha256, true],
      ]));
    entries.push(approval);
  }
  byId("candidates").replaceChildren(node("p", remaining, "muted"),
    ...(entries.length ? entries : [node("p", "No candidate recorded.", "muted")]));
}

const checkLabels = {
  provider_v1_contract: "Provider v1 contract",
  provider_v2_contract: "Provider v2 contract",
  legacy_v1_canonical_output: "Original adapter on v1 · canonical output",
  legacy_v2_missing_field: "Original adapter on v2 · missing field",
  candidate_v2_canonical_output: "Candidate on v2 · canonical output",
  applied_v2_canonical_output: "Applied adapter on v2 · canonical output",
};

function testList(tests) {
  const list = node("ul", null, "check-list");
  for (const test of tests || []) {
    const item = node("li");
    const check = node("div", null, "check-line");
    const expectedFailure = test.name === "legacy_v2_missing_field" && test.passed;
    const label = checkLabels[test.name] || words(test.name);
    check.append(node("span", label), tag(expectedFailure ? "Failure reproduced" :
      test.passed ? "Passed" : "Failed", expectedFailure ? "warn" : test.passed ? "good" : "bad"));
    item.append(check, disclosure("Check evidence", test.evidence));
    list.append(item);
  }
  return list;
}

function validationBox(title, result, passed, receipt) {
  const item = node("div", null, "entry");
  item.append(heading(title, tag(passed ? "Passed" : result.status === "passed" ?
    "Evidence rejected" : words(result.status), passed ? "good" : "bad")));
  item.append(info([
    ["Duration", `${result.duration_ms} ms`, true], ["Exit code", result.exit_code ?? "Unavailable", true],
    ["Cleanup", result.cleanup_confirmed === true ? "Confirmed" :
      result.cleanup_confirmed === false ? "Unconfirmed" : "Not recorded"],
    ["Test bundle SHA-256", result.test_bundle_sha256, true], ["Receipt SHA-256", receipt, true],
  ]));
  if (result.detail) item.append(node("p", result.detail, "muted"));
  if (result.tests?.length) item.append(testList(result.tests));
  if (result.isolation) item.append(disclosure("Verified container isolation", result.isolation));
  if (result.log) item.append(disclosure(result.output_truncated ? "Docker logs · truncated" : "Docker logs", result.log));
  return item;
}

function showValidation(detail) {
  const entries = detail.candidates.filter((item) => item.validation).map((item) =>
    validationBox(`Attempt ${item.attempt}`, item.validation.result, item.validation.passed, item.validation.receipt_sha256));
  if (detail.state === "VALIDATING" || model.busy === "validate") {
    entries.unshift(node("p", "Isolated Docker checks are in progress.", "muted"));
  }
  if (!entries.length) {
    const interrupted = detail.repair_attempts.find((item) => item.status === "INTERRUPTED");
    entries.push(node("p", interrupted ? "Validation was interrupted. See the audit timeline." :
      "No validation result recorded.", "muted"));
  }
  byId("validation").replaceChildren(...entries);
}

function showMutations(detail) {
  const entries = detail.mutations.map((mutation) => {
    const item = node("div", null, "entry");
    item.append(heading(words(mutation.kind), tag(words(mutation.status),
      mutation.status === "COMPLETED" ? "good" : mutation.status === "PENDING" ? "warn" : "bad")),
    info([["Before SHA-256", mutation.before_sha256, true], ["After SHA-256", mutation.after_sha256, true],
      ["Incident version", mutation.incident_version, true], ["Recorded", timestamp(mutation.created_at)]]));
    return item;
  });
  const latestCheck = model.summaryEvents.findLast((event) =>
    ["INTEGRATION_VERIFIED", "INTEGRATION_CHECK_FAILED"].includes(event.event_type) &&
      event.payload.state === detail.state);
  if (latestCheck) {
    const proof = latestCheck.payload;
    const titles = {
      applied: "Applied bytes · v2 integration",
      restored: "Restored bytes · v1 and v2 integration",
    };
    const title = titles[proof.result.mode] || "Historical integration check";
    const box = validationBox(title, proof.result, proof.passed);
    box.append(info([["Verified live SHA-256", proof.live_sha256, true]]));
    entries.push(box);
  }
  const refusal = model.summaryEvents.findLast((event) =>
    ["APPLY_REFUSED", "ROLLBACK_REFUSED", "MUTATION_CONFLICT"].includes(event.event_type));
  if (refusal) {
    const text = refusal.payload.reason || "Source differs from the journal. Manual review is required.";
    entries.push(node("p", `${words(refusal.event_type)}. ${text}`, "notice bad"));
  }
  if (!entries.length) entries.push(node("p", "No adapter mutations recorded.", "muted"));
  byId("mutations").replaceChildren(...entries);
}

function showAudit() {
  showPages("audit-pages", model.auditPage, (cursors) =>
    run("audit-page", "Loading audit events…", async () => {
      const page = await auditPage(model.selected, cursors.at(-1));
      model.events = page.items.slice().reverse();
      model.auditPage = { cursors, next: page.next };
    }));
  byId("audit-count").textContent = model.events.length;
  const timeline = node("ol", null, "timeline");
  for (const event of model.events) {
    const item = node("li", null, "entry");
    const version = event.payload.version;
    const metadata = node("small");
    const time = node("time", timestamp(event.created_at));
    time.dateTime = event.created_at;
    time.title = event.created_at;
    metadata.append(time);
    if (version != null) metadata.append(` · version ${version}`);
    item.append(heading(words(event.event_type), tag(`Event ${event.sequence}`)),
      metadata, disclosure("Audit evidence", event.payload));
    timeline.append(item);
  }
  byId("audit").replaceChildren(model.events.length ? timeline :
    node("p", "No audit events loaded.", "muted"));
}

function render() {
  const authorized = csrf !== null;
  byId("operator-panel").hidden = authorized;
  byId("incident-workspace").hidden = !authorized;
  byId("workspace-toolbar").hidden = !authorized;
  byId("sign-in").disabled = Boolean(model.busy);
  byId("operator-credential").disabled = Boolean(model.busy);
  if (!authorized) return;
  overview();
  byId("refresh").disabled = Boolean(model.busy);
  byId("scenario").disabled = Boolean(model.busy) || !model.scenarios.length;
  showScenarioDescription();
  byId("create").disabled = byId("scenario").disabled;
  byId("baseline-panel").hidden = model.config?.demo_workspace !== true;
  byId("baseline").disabled = Boolean(model.busy);
  showList();
  const detail = model.detail;
  byId("incident").hidden = !detail;
  byId("empty").hidden = Boolean(detail);
  if (!detail) {
    byId("empty-title").textContent = model.loadError ? "Incident list unavailable" :
      model.busy ? "Loading workspace" : model.loaded ? "Select or create an incident" : "Loading workspace";
    byId("empty-description").textContent = model.loadError ? "Check the local API and refresh." :
      model.busy ? "Getting incident data from the local API." :
        "Use the scenario selector to start comparing provider contracts.";
    return;
  }
  summary(detail);
  showContracts(detail);
  showImpact(detail);
  showCandidates(detail);
  showValidation(detail);
  showMutations(detail);
  showAudit();
}

async function run(key, pending, operation, { mutation = false } = {}) {
  if (model.busy) return;
  const restoreFocus = Boolean(document.activeElement?.dataset.action);
  model.busy = key;
  message(pending);
  render();
  try {
    message(await operation(), "good");
  } catch (error) {
    if (error.status === 409) {
      try {
        await load();
        message(`Conflict (409). Refreshed the incident because the displayed state may be stale. ${error.message}`, "warn");
      } catch {
        model.detail = null;
        message(`Conflict (409). Refresh the incident before trying an action again. ${error.message}`, "warn");
      }
    } else {
      if (mutation && csrf !== null) {
        try { await load(); } catch { model.detail = null; }
      }
      const hint = error.status === 503 ?
        " Check Docker Desktop and the trusted validation image, then review the incident." : "";
      message(`${error.message || "The operation failed."}${hint}`, "bad");
    }
  } finally {
    model.busy = null;
    render();
    if (csrf === null) byId("operator-credential").focus();
    else if (restoreFocus) (byId("actions").querySelector("button") || byId("refresh")).focus();
    else if (key === "sign-in") byId("refresh").focus();
  }
}

function selectIncident(id) {
  run("select", "Loading incident evidence…", async () => {
    model.selected = id;
    model.detail = null;
    model.events = [];
    await loadDetail(id);
  });
}

function showScenarioDescription() {
  const description = byId("scenario-description");
  const scenario = model.scenarios.find((item) => item.id === byId("scenario").value);
  description.hidden = !scenario;
  description.textContent = scenario?.label || "";
}

function selectAction(key) {
  const detail = model.detail;
  if (!detail || model.busy || !permitted(detail).includes(key)) return;
  const action = actions[key];
  const snapshot = { key, id: detail.id, version: detail.version };
  if (["approve", "reject", "apply"].includes(key)) snapshot.hash = latest().candidate_sha256;
  if (!action.confirm) {
    perform(snapshot);
    return;
  }
  confirmation = snapshot;
  byId("confirmation-title").textContent = action.label;
  byId("confirmation-description").textContent = `${action.confirm} Incident version ${snapshot.version}.`;
  byId("confirmation-hash").textContent = snapshot.hash || "";
  byId("confirm-action").textContent = action.label;
  const dialog = byId("confirmation");
  dialog.returnValue = "";
  dialog.showModal();
}

function perform(snapshot) {
  const detail = model.detail;
  if (!detail || detail.id !== snapshot.id || detail.version !== snapshot.version ||
      !permitted(detail).includes(snapshot.key)) {
    message("The displayed incident changed. Refresh and review it before confirming again.", "warn");
    return;
  }
  const { key, id, version, hash } = snapshot;
  run(key, actions[key].pending, async () => {
    const decision = key === "approve" || key === "reject";
    const payload = { expected_version: version };
    if (hash) payload.candidate_hash = hash;
    if (decision) payload.decision = key;
    const data = await request(`${incidentPath(id)}/${decision ? "decision" : key}`, payload);
    await load();
    if (key === "verify") {
      if (!data.passed) {
        throw new Error("Integration verification did not pass. See the recorded evidence.");
      }
      return data.result.mode === "restored"
        ? "Restored v1 integration passed. The v2 missing-field failure was reproduced."
        : "Applied bytes produced the canonical v2 output.";
    }
    if (key === "validate" && data.state !== "AWAITING_APPROVAL") {
      throw new Error("Validation did not pass. See the test results and audit evidence.");
    }
    if (key === "approve") return "Approval recorded. Apply remains a separate action.";
    if (key === "apply") return "Approved bytes applied. Verify the v2 integration in Docker.";
    if (key === "rollback") return "Original source restored. Provider v2 may be incompatible again.";
    return `Incident updated · ${states[data.state]?.[0] || words(data.state)}.`;
  }, { mutation: true });
}

byId("scenario").addEventListener("change", showScenarioDescription);
byId("create-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const scenario = byId("scenario").value;
  if (!model.scenarios.some((item) => item.id === scenario)) return;
  run("create", "Creating incident…", async () => {
    const data = await request("/incidents", { scenario_id: scenario });
    model.selected = data.id;
    model.incidentPage = { cursors: [null], next: null };
    await load();
    return "Incident created. Analyze the contract drift to continue.";
  }, { mutation: true });
});

byId("baseline").addEventListener("click", () => {
  run("baseline", "Checking the original adapter in Docker…", async () => {
    const report = await request("/demo/baseline", {});
    const result = report.result;
    const output = byId("baseline-result");
    const box = validationBox("Original adapter · baseline checks", result, report.passed);
    box.append(info([["Verified live SHA-256", report.live_sha256, true]]));
    output.replaceChildren(box);
    if (!report.passed) {
      throw new Error(result.detail || "Baseline checks did not complete. Check Docker Desktop and the trusted image.");
    }
    return "Original v1 integration passed. The v2 missing-field failure was reproduced.";
  });
});
const dialog = byId("confirmation");
byId("cancel-action").addEventListener("click", () => dialog.close("cancel"));
byId("confirm-action").addEventListener("click", () => dialog.close("confirm"));
dialog.addEventListener("close", () => {
  const snapshot = confirmation;
  confirmation = null;
  if (dialog.returnValue === "confirm" && snapshot) perform(snapshot);
});
byId("refresh").addEventListener("click", () => run("refresh", "Refreshing the workspace…", async () => {
  await load();
  return "Workspace refreshed.";
}));
byId("operator-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = byId("operator-credential");
  const credential = input.value.trim();
  input.value = "";
  if (!credential || csrf !== null) return;
  run("sign-in", "Signing in…", async () => {
    const guest = await request("/session");
    const operator = await request("/session/authenticate", {}, { token: guest.csrf_token, credential });
    csrf = operator.csrf_token;
    byId("sign-in-notice").hidden = true;
    await load();
    return "Signed in.";
  });
});
render();
