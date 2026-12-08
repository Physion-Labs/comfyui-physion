// Draws Galileo2-PM's progress and result on the node itself.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE_TYPE = "PhysionGalileo2PM";
const STATUS_EVENT = "physion.galileo2pm.status";

const STYLE = `
.physion-pm { font: 12px/1.45 system-ui, sans-serif; color: #ddd; padding: 6px 8px; box-sizing: border-box;
  overflow-y: auto; height: 100%; }
.physion-pm .head { font-weight: 600; font-size: 13px; margin-bottom: 4px; }
.physion-pm .ok { color: #6fcf7f; }
.physion-pm .bad { color: #f0a050; }
.physion-pm .err { color: #f06a6a; white-space: pre-wrap; }
.physion-pm .muted { color: #999; }
.physion-pm .issue { display: flex; gap: 6px; margin-top: 8px; }
.physion-pm .num { color: #999; min-width: 14px; }
.physion-pm .seg { color: #fff; font-weight: 500; }
`;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function show(node, build) {
  const box = node.__physionBox;
  if (!box) return;
  box.replaceChildren();
  build(box);
  node.setDirtyCanvas(true, true);
}

function showIdle(node) {
  show(node, (b) => b.append(el("div", "muted", "Run to check whether the video follows the prompt.")));
}

function showStatus(node, text) {
  show(node, (b) => b.append(el("div", "muted", `${text}…`)));
}

function showError(node, message) {
  show(node, (b) => {
    b.append(el("div", "head err", "Could not check this video"));
    b.append(el("div", "err", message));
  });
}

function showVerdict(node, v) {
  show(node, (b) => {
    if (!v.has_prompt_misalignment) {
      b.append(el("div", "head ok", "✓ Follows the prompt"));
      return;
    }
    const n = v.issues.length;
    b.append(el("div", "head bad", `✗ Does not follow the prompt${n ? ` (${n} issue${n === 1 ? "" : "s"})` : ""}`));
    v.issues.forEach((i, k) => {
      const row = el("div", "issue");
      row.append(el("div", "num", `${k + 1}.`));
      const body = el("div");
      if (i.prompt_segment) body.append(el("div", "seg", `“${i.prompt_segment}”`));
      body.append(el("div", "", answerOf(i.description)));
      row.append(body);
      b.append(row);
    });
  });
}

// The API's description reads "<the requirement as a question>? — <what the video shows>".
// The question repeats the quoted prompt segment, so the node shows the answer alone.
function answerOf(description) {
  const at = description.indexOf(" — ");
  return at >= 0 ? description.slice(at + 3) : description;
}

function findNode(id) {
  const node = app.graph?.getNodeById?.(id) ?? app.graph?.getNodeById?.(Number(id));
  return node?.comfyClass === NODE_TYPE ? node : null;
}

app.registerExtension({
  name: "Physion.Galileo2PM",

  // Stored in ComfyUI's per-user settings file, so it never travels with a workflow.
  settings: [
    {
      id: "Physion.APIKey",
      category: ["Physion", "Galileo2-PM", "API key"],
      name: "Physion API key",
      type: "text",
      defaultValue: "",
      tooltip: "Create a key at physionlabs.ai (Console > API keys). Used by the Galileo2-PM node.",
    },
  ],

  setup() {
    const style = document.createElement("style");
    style.textContent = STYLE;
    document.head.append(style);

    api.addEventListener(STATUS_EVENT, ({ detail }) => {
      const node = findNode(detail?.node);
      if (node) showStatus(node, detail.text);
    });
    api.addEventListener("execution_error", ({ detail }) => {
      const node = findNode(detail?.node_id);
      if (node) showError(node, detail.exception_message || "Unknown error");
    });
  },

  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_TYPE) return;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = onNodeCreated?.apply(this, arguments);
      const box = el("div", "physion-pm");
      this.__physionBox = box;
      this.addDOMWidget("physion_result", "physion_result", box, {
        serialize: false,
        getMinHeight: () => 90,
      });
      showIdle(this);
      return r;
    };

    const onExecuted = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      onExecuted?.apply(this, arguments);
      const v = message?.physion_verdict?.[0];
      if (v) showVerdict(this, v);
    };
  },
});
