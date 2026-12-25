import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";

const source = readFileSync(new URL("../app/static/app.js", import.meta.url), "utf8");

function createBrowserContext() {
  const panel = {
    classList: {remove() {}},
    innerHTML: "",
    scrollIntoView() {},
  };
  const element = {addEventListener() {}};
  const document = {
    querySelectorAll() {
      return [];
    },
    querySelector(selector) {
      if (selector === "#ticket-detail") return panel;
      return element;
    },
    addEventListener() {},
  };
  return {context: {document}, panel};
}

const ticket = {
  id: 42,
  title: "VPN issue",
  description: "VPN connectivity is unstable.",
  category: "VPN",
  priority: "P2",
  route: "service_desk",
  status: "resolved",
  recommendation: "Follow the VPN runbook.",
  ai_draft: "Follow the VPN runbook.",
  reviewer_note: "Escalated after vendor confirmation.",
  reviewer_draft: null,
  approval_status: null,
  evidence: [],
  audit: [],
};

{
  const {context, panel} = createBrowserContext();
  let requestedUrl;
  context.fetch = async url => {
    requestedUrl = url;
    return {
      ok: true,
      async json() {
        return ticket;
      },
    };
  };
  runInNewContext(source, context);
  await context.loadTicketDetail(42);

  assert.equal(requestedUrl, "/api/tickets/42");
  assert.match(panel.innerHTML, /<h3>Reviewer note<\/h3>/);
  assert.match(panel.innerHTML, /<div class="detail-copy">Escalated after vendor confirmation\.<\/div>/);
}

{
  const {context} = createBrowserContext();
  let enteredKey = "";
  const sandbox = {...context, FormData: class FakeFormData {
    constructor() {
      return new Map([
        ["route", "service_desk"],
        ["status", "resolved"],
        ["approval_status", ""],
        ["reviewer_draft", "Follow the VPN runbook."],
        ["note", "Escalated after vendor confirmation."],
        ["reviewer_key", enteredKey],
      ]);
    }
  }};
  const requests = [];
  const errorElement = {classList: {add() {}, remove() {}}, textContent: ""};
  let keyFieldVisible = false;
  const keyField = {
    classList: {
      add() {
        keyFieldVisible = false;
      },
      remove() {
        keyFieldVisible = true;
      },
    },
  };
  const keyInput = {value: ""};
  const button = {disabled: false};
  const form = {
    querySelector(selector) {
      if (selector === "#review-error") return errorElement;
      if (selector === "#reviewer-key-field") return keyField;
      if (selector === "#reviewer-key") return keyInput;
      return button;
    },
  };
  runInNewContext(source, sandbox);
  sandbox.requestJson = async (url, options) => {
    requests.push({url, options});
    if (!options.headers["X-Reviewer-Key"]) {
      throw Object.assign(new Error("Reviewer authorization required."), {status: 401});
    }
  };
  sandbox.loadQueue = async () => {};
  sandbox.loadDashboard = async () => {};
  sandbox.loadAudit = async () => {};
  sandbox.loadTicketDetail = async () => {};
  await sandbox.saveReview({currentTarget: form, preventDefault() {}}, 42);

  assert.equal(keyFieldVisible, true);
  assert.match(errorElement.textContent, /Enter the reviewer key/);
  assert.equal(JSON.parse(requests[0].options.body).note, "Escalated after vendor confirmation.");
  assert.equal("reviewer_key" in JSON.parse(requests[0].options.body), false);

  enteredKey = "test-reviewer-key";
  await sandbox.saveReview({currentTarget: form, preventDefault() {}}, 42);

  assert.equal(requests[1].url, "/api/tickets/42/review");
  assert.equal(requests[1].options.headers["X-Reviewer-Key"], "test-reviewer-key");
  assert.equal(JSON.parse(requests[1].options.body).note, "Escalated after vendor confirmation.");
  assert.equal("reviewer_key" in JSON.parse(requests[1].options.body), false);
  assert.equal(keyFieldVisible, false);
  assert.equal(keyInput.value, "");
}

console.log("Reviewer note frontend regression tests passed.");
