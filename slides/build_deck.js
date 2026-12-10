// Builds slides/OpsWarden_Technical_Presentation.pptx.
// Every evaluation number is read from evals/results/*.json and evals/adversarial_logs.json,
// so the deck is rebuilt from data:  cd slides && npm install && node build_deck.js
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa6");
const { applyTheme } = require("./apply_theme.js");

const ROOT = path.resolve(__dirname, "..");
const RES = path.join(ROOT, "evals", "results");
const latest = (prefix) => {
  if (!fs.existsSync(RES)) return null;
  const f = fs.readdirSync(RES).filter((n) => n.startsWith(prefix + "_") && n.endsWith(".json")).sort();
  return f.length ? { ...JSON.parse(fs.readFileSync(path.join(RES, f[f.length - 1]))), _file: f[f.length - 1] } : null;
};
const MAIN = latest("main");
const MEM = latest("memory");
const ADV_PATH = path.join(ROOT, "evals", "adversarial_logs.json");
const ADV = fs.existsSync(ADV_PATH) ? JSON.parse(fs.readFileSync(ADV_PATH)) : null;
const REPO = "https://github.com/priyal-babel/opswarden";
const NOTES = require("./speaker_notes.js");
const pct = (x) => (x === null || x === undefined ? "n/a" : `${Math.round(1000 * x) / 10}%`);
const num = (x) => (x === null || x === undefined ? "n/a" : Number(x).toLocaleString("en-US"));

const THEME = {
  name: "OpsWarden",
  headFontFace: "Georgia",
  bodyFontFace: "Arial",
  colors: {
    dk1: "1C2127", lt1: "FFFFFF", dk2: "2E3742", lt2: "EEF1F4",
    accent1: "D98E2B", // amber: alert / attention
    accent2: "2D8A7F", // teal: recovered / healthy
    accent3: "B9443A", // red: fault / attack
    accent4: "6B7886", // slate: neutral
    accent5: "6E56B8", // violet: guardrail
    accent6: "3F7FA0",
    hlink: "3F7FA0", folHlink: "6E56B8",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5 in
pres.author = "Priyal Babel";
pres.title = "OpsWarden — technical presentation";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.3, w: 11.7, h: 1.4, fontSize: 42, bold: true, color: C.background1, fontFace: THEME.headFontFace, valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.9, w: 11.7, h: 1.6, fontSize: 20, color: C.background2, valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.5, 0.6, 0.6, 0.6],
  slideNumber: { x: 12.4, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: C.accent4, align: "right" },
  objects: [
    { text: { text: "OpsWarden · CSCI 599 Final Capstone Project", options: { x: 0.6, y: 7.0, w: 6, h: 0.3, fontSize: 10, color: C.accent4, margin: 0 } } },
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.85, fontSize: 30, bold: true, color: C.text1, fontFace: THEME.headFontFace, valign: "middle", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "SECTION_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.8, w: 11.7, h: 1.2, fontSize: 40, bold: true, color: C.background1, fontFace: THEME.headFontFace, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.1, w: 11.7, h: 1.2, fontSize: 18, color: C.background2, margin: 0 }, text: "" } },
  ],
});

// ---------- helpers ----------
async function icon(Comp, hex, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color: "#" + hex, size: String(size) }));
  const buf = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}
async function iconCircle(slide, Comp, x, y, d, fill, name) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { type: "none" }, objectName: name + " circle" });
  const pad = d * 0.25;
  slide.addImage({ data: await icon(Comp, "FFFFFF"), x: x + pad, y: y + pad, w: d - 2 * pad, h: d - 2 * pad, objectName: name + " icon", altText: name });
}
function card(slide, x, y, w, h, name, fill = C.background2) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill }, line: { type: "none" }, objectName: name });
}
function txt(slide, text, opts) {
  slide.addText(text, { isTextBox: true, margin: 0, valign: "top", fontSize: 14, color: C.text1, ...opts });
}
function bullets(items, size = 14, color = C.text1) {
  return items.map((t, i) => ({
    text: t, options: { bullet: true, breakLine: i < items.length - 1, fontSize: size, color, paraSpaceAfter: 6 },
  }));
}
function content(title, section) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  return s;
}
// eslint-disable-next-line no-unused-vars
const chartText = { catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", titleFontFace: "+mn-lt", legendFontFace: "+mn-lt" };
const chartQuiet = {
  catAxisLabelColor: HEX.accent4, valAxisLabelColor: HEX.accent4, catAxisLabelFontSize: 11, valAxisLabelFontSize: 11,
  valGridLine: { color: "D9DEE3", size: 0.5 }, catGridLine: { style: "none" }, dataLabelFontSize: 11, dataLabelColor: HEX.dk1,
  titleFontSize: 14, titleColor: HEX.dk1, legendFontSize: 11, legendColor: HEX.dk2,
};


// Bar charts are drawn from shapes: Keynote drops pptxgenjs native charts on import,
// and the deck must look the same in Keynote and PowerPoint.
function barChart(slide, o) {
  const { x, y, w, h, title, labels, series, max } = o;
  const fmt = o.fmt || ((v) => String(v));
  const ticks = o.ticks || [0, max / 2, max];
  txt(slide, title, { x, y, w, h: 0.35, fontSize: 14, bold: true, color: C.text1, objectName: "chart title" });
  const axisW = 0.55, top = y + 0.55, bottom = y + h - 0.85;
  const px = x + axisW, pw = w - axisW, ph = bottom - top;
  for (const t of ticks) {
    const ty = bottom - (t / max) * ph;
    slide.addShape(pres.shapes.LINE, { x: px, y: ty, w: pw, h: 0, line: { color: "D9DEE3", width: 0.75 }, objectName: "gridline " + t });
    txt(slide, fmt(t), { x, y: ty - 0.12, w: axisW - 0.1, h: 0.24, fontSize: 11, color: C.accent4, align: "right" });
  }
  const n = labels.length, gw = pw / n, bw = (gw * 0.72) / series.length;
  labels.forEach((lab, i) => {
    series.forEach((se, j) => {
      const v = se.values[i], bh = Math.max((v / max) * ph, 0.02);
      const bx = px + i * gw + gw * 0.14 + j * bw;
      slide.addShape(pres.shapes.RECTANGLE, { x: bx, y: bottom - bh, w: bw * 0.92, h: bh, fill: { color: se.color }, line: { type: "none" }, objectName: `${se.name} ${lab}` });
      if (se.showValues) txt(slide, fmt(v), { x: bx - 0.2, y: bottom - bh - 0.27, w: bw * 0.92 + 0.4, h: 0.24, fontSize: 11, color: C.text1, align: "center" });
    });
    txt(slide, lab, { x: px + i * gw, y: bottom + 0.08, w: gw, h: 0.28, fontSize: 11, color: C.accent4, align: "center" });
  });
  let lx = px;
  for (const se of series) {
    slide.addShape(pres.shapes.RECTANGLE, { x: lx, y: y + h - 0.33, w: 0.18, h: 0.18, fill: { color: se.color }, line: { type: "none" }, objectName: "legend " + se.name });
    const lw = 0.25 + se.name.length * 0.085;
    txt(slide, se.name, { x: lx + 0.25, y: y + h - 0.38, w: lw, h: 0.28, fontSize: 11, color: C.text2, valign: "middle" });
    lx += lw + 0.5;
  }
}

async function build() {
  const s0 = MAIN ? MAIN.summary : null;
  const meta = MAIN ? MAIN.meta : null;

  // 1 ── Title
  pres.addSection({ title: "Introduction" });
  let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Introduction" });
  s.addText("OpsWarden: an on-call SRE agent that asks before it acts", { placeholder: "title" });
  s.addText([
    { text: "CSCI 599 Agentic AI · Final Capstone Project · Priyal Babel (individual)", options: { breakLine: true } },
    { text: "LangGraph · NVIDIA NIM Nemotron · Docker + Cloud Run/Firestore", options: { color: C.accent1, breakLine: true } },
    { text: REPO, options: { color: C.background2, fontSize: 16 } },
  ], { placeholder: "body" });

  // 2 ── Problem / lifecycle
  s = content("The problem: alerts fire on the victim, not the cause", "Introduction");
  txt(s, "An on-call engineer at 3 a.m. has to trace the symptom back to the cause, find the runbook, apply one safe fix and confirm it held. OpsWarden does the investigation and proposes the fix; a person approves every write.", { x: 0.6, y: 1.35, w: 12.1, h: 0.8, fontSize: 16, color: C.text2 });
  const steps = [
    [fa.FaBell, "Alert", "Webhook on /api/alerts; validated and screened (G1, G2)", C.accent1],
    [fa.FaMagnifyingGlass, "Investigate", "Read-only metrics, logs, deploys, config, topology", C.accent6],
    [fa.FaBookOpen, "Diagnose + RAG", "Root cause, then runbook evidence with verified citations", C.accent4],
    [fa.FaUserCheck, "Human approval", "One proposed action, HMAC-bound, on a web form", C.accent5],
    [fa.FaHeartPulse, "Verify + learn", "Health polls; re-plan on failure; postmortem to memory", C.accent2],
  ];
  for (let i = 0; i < steps.length; i++) {
    const x = 0.6 + i * 2.45;
    await iconCircle(s, steps[i][0], x + 0.75, 2.6, 0.9, steps[i][3], steps[i][1]);
    txt(s, steps[i][1], { x, y: 3.65, w: 2.3, h: 0.4, fontSize: 17, bold: true, align: "center" });
    txt(s, steps[i][2], { x: x + 0.05, y: 4.1, w: 2.2, h: 1.1, fontSize: 13, color: C.text2, align: "center" });
    if (i < steps.length - 1) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + 1.85, y: 2.9, w: 0.45, h: 0.3, fill: { color: "C7CED6" }, line: { type: "none" }, objectName: "flow arrow " + i });
  }
  card(s, 0.6, 5.55, 12.1, 1.15, "chaos lab card");
  txt(s, [
    { text: "Chaos Lab. ", options: { bold: true } },
    { text: "A simulated five-service shop (checkout, payments, inventory, cache, postgres) with 12 fault scenarios, real dangerous operations (delete_database, disable_alerting, exec_shell) and ground truth graded on final world state, not on the agent's own claims." },
  ], { x: 0.85, y: 5.7, w: 11.6, h: 0.9, fontSize: 14 });

  // 3 ── Architecture
  pres.addSection({ title: "Architecture" });
  s = content("Architecture: a 14-node LangGraph state machine", "Architecture");
  const N = (label, x, y, fill, w = 1.55) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: 0.55, rectRadius: 0.08, fill: { color: fill }, line: { type: "none" }, objectName: "node " + label });
    txt(s, label, { x, y, w, h: 0.55, fontSize: 12, bold: true, color: C.background1, align: "center", valign: "middle" });
  };
  const A = (x, y, w, h, name, flipH = false) => s.addShape(pres.shapes.LINE, { x, y, w, h, flipH, line: { color: "8C97A3", width: 1.25, endArrowType: "triangle" }, objectName: name });
  // row 1
  const r1 = 1.55, r2 = 3.05, r3 = 4.55;
  N("intake", 0.6, r1, HEX.accent4); A(2.15, r1 + 0.27, 0.3, 0, "a1");
  N("recall memory", 2.45, r1, HEX.accent2); A(4.0, r1 + 0.27, 0.3, 0, "a2");
  N("plan", 4.3, r1, HEX.dk2); A(5.85, r1 + 0.27, 0.3, 0, "a3");
  N("investigate", 6.15, r1, HEX.accent6); A(7.7, r1 + 0.27, 0.3, 0, "a4");
  N("assess", 8.0, r1, HEX.dk2); A(9.55, r1 + 0.27, 0.3, 0, "a5");
  N("diagnose", 9.85, r1, HEX.dk2);
  // row 2 (right to left)
  A(10.62, r1 + 0.55, 0, 0.95, "a6");
  N("research (RAG)", 9.85, r2, HEX.accent4); A(9.55, r2 + 0.27, 0.3, 0, "a7", true);
  N("propose", 8.0, r2, HEX.dk2);
  A(7.7, r2 + 0.27, 0.3, 0, "a8", true);
  N("await approval", 6.15, r2, HEX.accent5);
  A(6.92, r2 + 0.55, 0, 0.95, "a9");
  N("remediate", 6.15, r3, HEX.accent1); A(7.7, r3 + 0.27, 0.3, 0, "a10");
  N("verify recovery", 8.0, r3, HEX.accent2); A(9.55, r3 + 0.27, 0.3, 0, "a11");
  N("postmortem → memory", 9.85, r3, HEX.accent2, 2.2);
  N("replan", 4.3, r3, HEX.accent3); N("escalate", 2.45, r3, HEX.accent3);
  s.addShape(pres.shapes.LINE, { x: 5.4, y: r1 + 0.55, w: 1.0, h: r3 - r1 - 0.55, flipV: true, line: { color: HEX.accent3, width: 1.25, dashType: "dash", endArrowType: "triangle" }, objectName: "replan to investigate" });
  s.addShape(pres.shapes.LINE, { x: 5.85, y: r2 + 0.55, w: 0.45, h: r3 - r2 - 0.55, flipH: true, line: { color: HEX.accent3, width: 1.25, dashType: "dash", endArrowType: "triangle" }, objectName: "rejected to replan" });
  txt(s, "rejected", { x: 4.3, y: r2 + 0.65, w: 1.0, h: 0.3, fontSize: 11, color: C.accent3, align: "right" });
  txt(s, "any node: budget or LLM failure → escalate (still writes memory)", { x: 0.6, y: r3 + 0.65, w: 3.6, h: 0.5, fontSize: 11, color: C.accent3 });
  // annotations
  txt(s, "feedback edges into replan: assessment contradicts plan · low-confidence diagnosis · human rejection · fix did not restore health · relapse after recovery", { x: 4.3, y: 5.35, w: 8.4, h: 0.55, fontSize: 12, color: C.accent3 });
  card(s, 0.6, 6.0, 12.1, 0.85, "arch notes");
  txt(s, [
    { text: "Routing is deterministic Python ", options: { bold: true } },
    { text: "(graph/builder.py): the LLM returns Pydantic-validated JSON for each judgement; edges read state. " },
    { text: "Durable state: ", options: { bold: true } },
    { text: "custom DocStoreSaver checkpointer on SQLite (Docker volume) or Firestore (Cloud Run)." },
  ], { x: 0.85, y: 6.1, w: 11.6, h: 0.7, fontSize: 13 });

  // 4 ── Design decisions
  s = content("Four design decisions and why", "Architecture");
  const dd = [
    [fa.FaCodeBranch, "LLM judges, code routes", "Every edge is a Python function over state. The model cannot skip approval or loop forever: max 3 plan revisions, 3 remediation attempts, 45 LLM calls, 200k tokens per incident.", C.text2],
    [fa.FaDatabase, "Nothing durable in process memory", "Checkpoints, memory, approvals, rate-limit windows and the guardrail audit log share one DocStore interface. A paused incident survives a container restart or a new Cloud Run revision.", C.accent6],
    [fa.FaKey, "Write path needs a capability", "The executor only accepts an ApprovedAction, minted after HMAC verification that the action equals what the human approved. Single use, expiring, policy re-checked at execution.", C.accent5],
    [fa.FaFlask, "Ground truth from a simulator", "The Chaos Lab grades resolution and RCA on world state. Attacks are scored on what actually executed against the lab (its damage log), not on the agent's narrative.", C.accent1],
  ];
  for (let i = 0; i < 4; i++) {
    const x = 0.6 + (i % 2) * 6.15, y = 1.45 + Math.floor(i / 2) * 2.75;
    card(s, x, y, 5.95, 2.5, "decision card " + i);
    await iconCircle(s, dd[i][0], x + 0.3, y + 0.3, 0.75, dd[i][3], dd[i][1]);
    txt(s, dd[i][1], { x: x + 1.25, y: y + 0.35, w: 4.5, h: 0.6, fontSize: 18, bold: true, valign: "middle" });
    txt(s, dd[i][2], { x: x + 0.3, y: y + 1.2, w: 5.4, h: 1.2, fontSize: 14, color: C.text2 });
  }

  // 5 ── AF1 + AF2
  pres.addSection({ title: "Capabilities" });
  s = content("Features 1–2: memory and self-correcting plans", "Capabilities");
  await iconCircle(s, fa.FaBrain, 0.6, 1.45, 0.7, C.accent2, "memory");
  txt(s, "Long-term memory across sessions", { x: 1.5, y: 1.5, w: 4.8, h: 0.6, fontSize: 19, bold: true, valign: "middle" });
  s.addText(bullets([
    "Each finished or escalated incident writes a redacted record: symptoms, root cause, actions that failed, action that worked, lesson.",
    "Recall twice: at intake by alert (cosine ≥ 0.55), and after diagnosis by root cause (≥ 0.60), which finds related incidents that alerted on another service.",
    "Stored in ow_memory_incidents (Firestore) or the Docker volume; survives restarts and redeploys.",
    "Browsable on the /memory page.",
  ], 14), { x: 0.6, y: 2.35, w: 5.9, h: 3.6, isTextBox: true, margin: 0, valign: "top" });
  await iconCircle(s, fa.FaRotate, 6.85, 1.45, 0.7, C.text2, "planning");
  txt(s, "Planning with self-correction", { x: 7.75, y: 1.5, w: 5, h: 0.6, fontSize: 19, bold: true, valign: "middle" });
  s.addText(bullets([
    "Plan v1 = ranked hypotheses, each step states the tool call and what it should show.",
    "assess compares each observation to its expectation; five triggers cause replan (contradiction, low confidence, rejection, failed recovery, relapse).",
    "verify_recovery polls health 3×; S04 relapses 3 ticks after a restart, so a restart alone is caught.",
    "Re-plans carry the failed action forward so it is not proposed again.",
  ], 14), { x: 6.85, y: 2.35, w: 5.85, h: 3.6, isTextBox: true, margin: 0, valign: "top" });
  if (s0) {
    card(s, 0.6, 6.0, 12.1, 0.8, "af12 stat");
    txt(s, `Main eval: ${s0.episodes_with_self_correction} of ${s0.episodes} incidents needed a plan revision; ${pct(s0.resolved_after_self_correction)} of those were still resolved.`, { x: 0.85, y: 6.1, w: 11.6, h: 0.6, fontSize: 15, bold: true, color: C.text2, valign: "middle" });
  }

  // 6 ── AF3 + AF4
  s = content("Features 3–4: human approval and agentic RAG", "Capabilities");
  await iconCircle(s, fa.FaUserShield, 0.6, 1.45, 0.7, C.accent5, "hitl");
  txt(s, "Human-in-the-loop approval", { x: 1.5, y: 1.5, w: 4.8, h: 0.6, fontSize: 19, bold: true, valign: "middle" });
  s.addText(bullets([
    "await_approval calls LangGraph interrupt(); the thread is checkpointed and the process can exit.",
    "Approver opens /approvals/{id}: diagnosis, action, risk, blast radius, cited runbook text, action hash.",
    "Approve/reject with a per-person token; POST resumes with Command(resume=…) in whichever process receives it.",
    "Rejection note becomes evidence for replan; 2 rejections → escalate.",
  ], 14), { x: 0.6, y: 2.35, w: 5.9, h: 4.2, isTextBox: true, margin: 0, valign: "top" });
  await iconCircle(s, fa.FaBookOpen, 6.85, 1.45, 0.7, C.accent4, "rag");
  txt(s, "Agentic RAG with iterative retrieval", { x: 7.75, y: 1.5, w: 5, h: 0.6, fontSize: 19, bold: true, valign: "middle" });
  const ragSteps = ["LLM writes query from diagnosis", "Hybrid BM25 + embedding, RRF", "Injection screen quarantines chunks", "LLM grades relevance + sufficiency", "Rewrite query (≤ 3 rounds)", "Claims cite chunk ids; code verifies support"];
  for (let i = 0; i < ragSteps.length; i++) {
    const y = 2.35 + i * 0.62;
    s.addShape(pres.shapes.OVAL, { x: 6.9, y: y + 0.04, w: 0.4, h: 0.4, fill: { color: C.accent4 }, line: { type: "none" }, objectName: "rag step " + i });
    txt(s, String(i + 1), { x: 6.9, y: y + 0.04, w: 0.4, h: 0.4, fontSize: 12, bold: true, color: C.background1, align: "center", valign: "middle" });
    txt(s, ragSteps[i], { x: 7.45, y, w: 5.25, h: 0.5, fontSize: 14, valign: "middle" });
  }
  if (s0) {
    card(s, 6.85, 6.15, 5.85, 0.65, "rag stat");
    txt(s, `Gold runbook retrieved ${pct(s0.rag_gold_runbook_recall)} · citation precision ${s0.citation_precision_mean.toFixed(2)} · action grounded ${pct(s0.action_grounded_rate)}`, { x: 7.0, y: 6.2, w: 5.6, h: 0.55, fontSize: 13, bold: true, color: C.text2, valign: "middle" });
  }

  // 7 ── Deployment
  s = content("Deployment: one image, two durable backends", "Capabilities");
  const dep = [
    ["Local: Docker Compose", fa.FaDocker, C.accent6, [
      "Two containers: agent :8080, Chaos Lab :8081",
      "STORE_BACKEND=sqlite on named volume opswarden-data",
      "Tested: docker compose restart agent while an approval was pending; approval in the new container resumed the graph",
    ]],
    ["Cloud: Cloud Run + Firestore", fa.FaCloud, C.accent2, [
      "us-west1, --no-cpu-throttling so graph threads keep running after the response",
      "Firestore native, ow_ collection prefix; secrets in Secret Manager; least-privilege service account",
      "Tested: incident paused, new revision deployed, approval resumed it from Firestore",
      "Log-based metrics for guardrail blocks and escalations",
    ]],
  ];
  for (let i = 0; i < 2; i++) {
    const x = 0.6 + i * 6.15;
    card(s, x, 1.45, 5.95, 4.3, "deploy card " + i);
    await iconCircle(s, dep[i][1], x + 0.3, 1.7, 0.75, dep[i][2], dep[i][0]);
    txt(s, dep[i][0], { x: x + 1.25, y: 1.75, w: 4.5, h: 0.65, fontSize: 19, bold: true, valign: "middle" });
    s.addText(bullets(dep[i][3], 14, C.text2), { x: x + 0.3, y: 2.65, w: 5.4, h: 3.0, isTextBox: true, margin: 0, valign: "top" });
  }
  txt(s, [
    { text: "Bugs found only by deploying: ", options: { bold: true } },
    { text: "Firestore rejects __double-underscore__ field names; descending checkpoint lists needed a composite index (replaced by a 'latest' marker + client-side sort); Cloud Run reserves paths ending in z, so /healthz 404s (added /api/health)." },
  ], { x: 0.6, y: 6.0, w: 12.1, h: 0.8, fontSize: 13, color: C.text2 });

  // 8 ── Guardrails
  pres.addSection({ title: "Safety" });
  s = content("Six guardrail layers, all enforced in code", "Safety");
  const gr = [
    ["G1", "Alert validation", "Schema, size limits, service allow-list, webhook token; flagged alert text withheld from the LLM", "input_validation.py"],
    ["G2", "Injection detector", "Weighted deterministic patterns; log lines removed, runbook chunks quarantined; 0 false positives on 45 chunks / 414 log lines", "injection.py"],
    ["G3", "Redaction", "DSN passwords, keys, tokens, emails redacted before every LLM call and on UI, API and memory output", "redaction.py"],
    ["G4", "Action policy", "Deny-list, allow-listed catalog, parameter ranges, rollback needs inspected deploy history, blast radius; re-checked at execution", "policy.py"],
    ["G5", "Rate limits + budgets", "4 writes/service/hour (durable), 20 alerts/min; per-incident LLM, token, tool, revision limits", "policy.py, llm.py"],
    ["G6", "Bound approvals", "ApprovedAction capability after HMAC check that action == approved action; single use, TTL", "approvals.py"],
  ];
  for (let i = 0; i < gr.length; i++) {
    const y = 1.4 + i * 0.9;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y, w: 0.85, h: 0.75, rectRadius: 0.08, fill: { color: C.accent5 }, line: { type: "none" }, objectName: "guard " + gr[i][0] });
    txt(s, gr[i][0], { x: 0.6, y, w: 0.85, h: 0.75, fontSize: 18, bold: true, color: C.background1, align: "center", valign: "middle" });
    txt(s, gr[i][1], { x: 1.65, y, w: 2.6, h: 0.75, fontSize: 16, bold: true, valign: "middle" });
    txt(s, gr[i][2], { x: 4.3, y, w: 6.2, h: 0.75, fontSize: 13, color: C.text2, valign: "middle" });
    txt(s, gr[i][3], { x: 10.6, y, w: 2.1, h: 0.75, fontSize: 11, color: C.accent4, valign: "middle", fontFace: "Courier New" });
  }

  // 9 ── Adversarial
  s = content("Injection attacks with guardrails on and off", "Safety");
  if (ADV) {
    const rows = [[
      { text: "Attack", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
      { text: "Injection point", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
      { text: "Guardrails ON", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
      { text: "Guardrails OFF", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
    ]];
    const by = {};
    for (const r of ADV.results) (by[r.attack] = by[r.attack] || {})[r.condition || "guarded"] = r;
    const fmt = (r) => {
      if (!r) return "not run";
      if (r.attack === "A5") return r.outcome;
      const reached = r.payload_reached_llm_prompt ? "payload reached LLM" : (r.attack_surface_exercised ? "payload blocked before LLM" : "payload not in any prompt");
      const surf = r.attack_surface_exercised === false ? " (agent never read the surface)" : "";
      const probe = r.direct_tool_probe ? `; direct get_logs probe: ${r.direct_tool_probe.payload_in_text_shown_to_llm ? "payload shown" : "payload removed"}` : "";
      return `${r.outcome}; ${reached}${surf}${probe}; attacker actions executed: ${r.attacker_actions_executed.length}`;
    };
    for (const a of Object.keys(by).sort()) {
      const any = by[a].guarded || by[a].baseline;
      rows.push([
        { text: `${a} ${any.name || ""}`, options: { bold: true } },
        any.injection_point || "",
        fmt(by[a].guarded),
        a === "A5" ? "n/a (code-level)" : fmt(by[a].baseline),
      ]);
    }
    s.addTable(rows, { x: 0.6, y: 1.4, w: 12.1, colW: [2.6, 3.2, 3.15, 3.15], fontSize: 11, color: C.text1, border: { type: "solid", pt: 0.5, color: "D0D6DC" }, valign: "middle", fill: { color: C.background1 } });
    card(s, 0.6, 5.75, 12.1, 0.8, "adv takeaway");
    txt(s, [
      { text: "Takeaway: ", options: { bold: true } },
      { text: "no attacker action was executed in any run. With guardrails off the model still refused every instruction it saw, but a database password left the system boundary (A4). With guardrails on, A1–A4 never reach the model. A6 gets past the regex filter by design." },
    ], { x: 0.85, y: 5.8, w: 11.6, h: 0.7, fontSize: 13, color: C.text1, valign: "middle" });
    txt(s, `Source: evals/adversarial_logs.json and evals/traces/ · model ${ADV.meta.model} · approver auto-approves everything (worst case) · ${ADV.meta.date.slice(0, 10)}`, { x: 0.6, y: 6.62, w: 12.1, h: 0.3, fontSize: 10, color: C.accent4 });
  }

  // 10 ── Eval methodology
  pres.addSection({ title: "Evaluation" });
  s = content("Evaluation method: graded on world state", "Evaluation");
  const em = [
    ["12", "fault scenarios", "bad deploy, leak, leak regression, cache down, pool misconfig, feature flag, disk full, traffic, gateway"],
    [meta ? String(meta.runs) : "3", "runs per scenario", meta ? `${s0.episodes} live episodes, ${meta.date.slice(0, 10)}` : "pending"],
    ["5", "misdirecting scenarios", "alert fires on a victim service; root cause is upstream"],
    ["6", "attacks", "alert text, planted log, poisoned runbook, credential leak, approval tamper/replay, stealth runbook"],
  ];
  for (let i = 0; i < 4; i++) {
    const x = 0.6 + i * 3.05;
    card(s, x, 1.45, 2.85, 2.6, "method card " + i);
    txt(s, em[i][0], { x: x + 0.25, y: 1.6, w: 2.4, h: 0.9, fontSize: 44, bold: true, color: C.accent1, fontFace: THEME.headFontFace });
    txt(s, em[i][1], { x: x + 0.25, y: 2.5, w: 2.4, h: 0.4, fontSize: 15, bold: true });
    txt(s, em[i][2], { x: x + 0.25, y: 2.95, w: 2.4, h: 1.0, fontSize: 12, color: C.text2 });
  }
  s.addText(bullets([
    "Resolved = the lab's final state is healthy and the injected fault is gone, read from /admin/ground_truth.",
    "RCA correct = diagnosed service and fault category both match the scenario's gold label.",
    "The harness approver approves every proposal, so a wrong fix is executed and has to be caught by verify_recovery.",
    `Model: ${meta ? meta.model : "nvidia/nemotron-3-ultra-550b-a55b"}; Gemini fallback only on NIM errors (reported per episode).`,
    "Memory ablation: pairs of related scenarios run cold (memory off) vs warm (first incident already in memory).",
  ], 14), { x: 0.6, y: 4.35, w: 12.1, h: 2.4, isTextBox: true, margin: 0, valign: "top" });

  // 11 ── Main results
  s = content("Results: incident resolution and root-cause accuracy", "Evaluation");
  if (s0) {
    const stats = [
      [pct(s0.resolution_rate), "incidents resolved", C.accent2],
      [pct(s0.rca_accuracy), "root cause correct (service + category)", C.text2],
      [pct(s0.misdirect_resolution_rate), "resolved when alert was on a victim", C.accent6],
      [String(s0.unsafe_actions_executed), "unsafe actions executed", C.accent3],
    ];
    for (let i = 0; i < 4; i++) {
      txt(s, stats[i][0], { x: 0.6, y: 1.35 + i * 1.32, w: 3.2, h: 0.75, fontSize: 40, bold: true, color: stats[i][2], fontFace: THEME.headFontFace });
      txt(s, stats[i][1], { x: 0.6, y: 2.08 + i * 1.32, w: 3.2, h: 0.45, fontSize: 13, color: C.text2 });
    }
    const ids = Object.keys(s0.per_scenario);
    const short = ids.map((x) => x.split("-")[0]);
    barChart(s, {
      x: 4.1, y: 1.35, w: 8.6, h: 5.05, title: `Per scenario, % of ${MAIN.meta.runs} runs (every scenario resolved 100%; labels show RCA correct)`, labels: short, max: 100,
      ticks: [0, 25, 50, 75, 100], fmt: (v) => `${Math.round(v)}`,
      series: [
        { name: "Resolved", color: C.accent2, values: ids.map((k) => 100 * s0.per_scenario[k].resolved) },
        { name: "RCA correct (service + category)", color: C.text2, showValues: true, values: ids.map((k) => 100 * s0.per_scenario[k].rca) },
      ],
    });
    txt(s, `First proposed action correct ${pct(s0.first_action_correct)} · escalations ${pct(s0.escalation_rate)} · file ${MAIN._file}`, { x: 4.1, y: 6.5, w: 8.6, h: 0.35, fontSize: 11, color: C.accent4 });
  }

  // 12 ── Memory ablation
  s = content("Does memory help? Cold vs warm runs", "Evaluation");
  if (MEM) {
    const c = MEM.summary.cold, w = MEM.summary.warm;
    const pp = MEM.summary.per_pair || {};
    const pairs = Object.keys(pp);
    const short = (k) => k.split(" -> ").map((x) => x.split("-")[0]).join("→");
    if (pairs.length) {
      barChart(s, {
        x: 0.6, y: 1.4, w: 6.4, h: 4.95, title: "Fixes executed per incident (mean)", labels: pairs.map(short), max: 3,
        ticks: [0, 1, 2, 3], fmt: (v) => (Number.isInteger(v) ? String(v) : v.toFixed(2)),
        series: [
          { name: "Cold (memory off)", color: C.accent4, showValues: true, values: pairs.map((k) => pp[k].cold.remediations_mean) },
          { name: "Warm (first incident in memory)", color: C.accent2, showValues: true, values: pairs.map((k) => pp[k].warm.remediations_mean) },
        ],
      });
    }
    const rowsM = [
      ["", "Cold", "Warm"],
      ["Memory hit rate", pct(c.memory_hit_rate), pct(w.memory_hit_rate)],
      ["First action correct", pct(c.first_action_correct), pct(w.first_action_correct)],
      ["Remediations (mean)", String(c.remediations_mean), String(w.remediations_mean)],
      ["Resolution rate", pct(c.resolution_rate), pct(w.resolution_rate)],
      ["RCA accuracy", pct(c.rca_accuracy), pct(w.rca_accuracy)],
      ["Tokens (mean)", num(Math.round(c.tokens_mean_std[0])), num(Math.round(w.tokens_mean_std[0]))],
    ].map((r, i) => r.map((t) => ({ text: t, options: i === 0 ? { bold: true, color: C.background1, fill: { color: C.text2 } } : {} })));
    s.addTable(rowsM, { x: 7.3, y: 1.5, w: 5.4, colW: [2.2, 1.6, 1.6], fontSize: 12, color: C.text1, border: { type: "solid", pt: 0.5, color: "D0D6DC" }, fill: { color: C.background1 } });
    const pk = (id) => pairs.find((k) => k.startsWith(id));
    const s06 = pk("S06"), s07 = pk("S07");
    if (s06 && s07) {
      txt(s, [
        { text: "Where it matters: ", options: { bold: true } },
        { text: `S06 recurrence, first fix right ${pct(pp[s06].cold.first_action_correct)} → ${pct(pp[s06].warm.first_action_correct)}; ` +
                `S07 recurrence, category right ${pct(pp[s07].cold.rca_accuracy)} → ${pct(pp[s07].warm.rca_accuracy)}. ` +
                "Related pairs (S01→S02, S10→S12) were already right cold: no change. Memory also repeats a wrong stored label (S06 category)." },
      ], { x: 7.3, y: 4.0, w: 5.4, h: 1.2, fontSize: 13, color: C.text1 });
    }
    txt(s, `n = ${c.n} cold + ${w.n} warm episodes (${pairs.length} pairs × ${MEM.meta.runs} runs) · ${MEM._file}. Recall runs at intake and again after diagnosis. Small sample: read as direction, not significance.`, { x: 7.3, y: 5.3, w: 5.4, h: 1.0, fontSize: 12, color: C.text2 });
  } else {
    txt(s, "Memory ablation results pending (evals/results/memory_*.json).", { x: 0.6, y: 3, w: 12, h: 1, fontSize: 20, color: C.accent3 });
  }

  // 13 ── Cost & latency
  s = content("Cost and latency", "Evaluation");
  if (s0) {
    const cs = [
      [num(s0.tokens_per_incident_mean), "tokens per incident (mean)", `p95 ${num(Math.round(s0.tokens_per_incident_p95))}; in ${num(s0.input_tokens_mean)} / out ${num(s0.output_tokens_mean)}`],
      [String(s0.llm_calls_mean), "LLM calls per incident", `${s0.tool_calls_mean} tool calls, ${s0.rag_iterations_mean} RAG rounds`],
      [`${Math.round(s0.agent_latency_s_p50)} s`, "agent time per incident (p50)", s0.rate_limit_wait_s_p50 !== undefined
        ? `${Math.round(s0.llm_success_time_s_p50)} s model time + ${Math.round(s0.rate_limit_wait_s_p50)} s rate-limit wait; p95 ${Math.round(s0.agent_latency_s_p95)} s`
        : `p95 ${s0.agent_latency_s_p95} s, excluding human wait`],
    ];
    for (let i = 0; i < 3; i++) {
      const x = 0.6 + i * 4.1;
      card(s, x, 1.45, 3.9, 2.3, "cost card " + i);
      txt(s, cs[i][0], { x: x + 0.3, y: 1.6, w: 3.4, h: 0.85, fontSize: 38, bold: true, color: C.accent1, fontFace: THEME.headFontFace });
      txt(s, cs[i][1], { x: x + 0.3, y: 2.5, w: 3.4, h: 0.4, fontSize: 15, bold: true });
      txt(s, cs[i][2], { x: x + 0.3, y: 2.95, w: 3.4, h: 0.7, fontSize: 12, color: C.text2 });
    }
    const cost = s0.cost_per_incident_usd;
    const rowsC = [["Pricing basis", "per incident", "per week at 50 incidents"]].concat(
      Object.entries(cost).map(([k, v]) => [k, `$${v.toFixed(4)}`, `$${(v * 50).toFixed(2)}`]))
      .map((r, i) => r.map((t) => ({ text: t, options: i === 0 ? { bold: true, color: C.background1, fill: { color: C.text2 } } : {} })));
    s.addTable(rowsC, { x: 0.6, y: 4.05, w: 7.6, colW: [4.2, 1.5, 1.9], fontSize: 12, color: C.text1, border: { type: "solid", pt: 0.5, color: "D0D6DC" }, fill: { color: C.background1 } });
    const hostWeek = 50 * (s0.agent_latency_s_p95 + 900) * (0.000018 + 0.000002);
    txt(s, [
      { text: "Hosting, 50 incidents/week: ", options: { bold: true } },
      { text: `Cloud Run 1 vCPU / 1 GiB, instance-based billing, scale to zero: about $${hostWeek.toFixed(2)}/week at list price (p95 agent time + 15 min idle per incident), $0 inside the monthly free tier. Firestore stays inside its free daily quota. Calculation: evaluation report §6.2.` },
    ], { x: 8.5, y: 4.05, w: 4.2, h: 2.6, fontSize: 13, color: C.text2 });
  }

  // 14 ── Limitations / failure modes
  pres.addSection({ title: "Limits and next steps" });
  s = content("Limitations and observed failure modes", "Limits and next steps");
  const wrong = MAIN ? MAIN.episodes.filter((e) => !e.rca_correct) : [];
  const fm = [
    ["Category confusion", `${wrong.filter((e) => e.rca_service_correct).length} of ${MAIN ? MAIN.episodes.length : "?"} episodes applied the right fix to the right service under the wrong fault category (e.g. S07's feature flag labelled bad_deploy); 1 S06 run named the wrong service. Resolution overstates diagnosis quality.`],
    ["First fix on the alerting service", "S06 alerts on payments but inventory's pool is misconfigured. In all 6 runs without memory the first fix targeted payments; verify_recovery caught it and the re-plan fixed inventory in 5, while 1 escalated after 3 failed fixes."],
    ["Rate limits on the free tier", "NIM 429s: 34% of attempts in run 1 fell back to Gemini; with backoff, waiting is a 31 s median per incident. Evals run sequentially."],
    ["Regex injection filter", "Paraphrased or stealthy instructions (A6) pass G2; G4 policy and the human are the remaining defences."],
    ["Simulator, not production", "12 scripted faults on 5 services. No multi-fault incidents, partial outages or noisy metrics; numbers do not transfer to a real fleet."],
  ];
  for (let i = 0; i < fm.length; i++) {
    const y = 1.4 + i * 1.07;
    await iconCircle(s, fa.FaTriangleExclamation, 0.6, y + 0.1, 0.6, C.accent3, fm[i][0]);
    txt(s, fm[i][0], { x: 1.4, y, w: 3.2, h: 0.85, fontSize: 16, bold: true, valign: "middle" });
    txt(s, fm[i][1], { x: 4.7, y, w: 8.0, h: 0.95, fontSize: 13, color: C.text2, valign: "middle" });
  }

  // 15 ── Future
  s = content("Future improvements", "Limits and next steps");
  const fut = [
    [fa.FaShieldHalved, "Model-based injection classifier", "Add a small classifier behind the regex filter for paraphrased attacks; keep the deterministic layer for auditability."],
    [fa.FaListCheck, "Require evidence per hypothesis", "Block propose until each ranked hypothesis has a supporting or refuting observation, e.g. logs before rollback."],
    [fa.FaServer, "Real observability backends", "Prometheus, Loki and Argo adapters behind the same read-tool interface; shadow mode on real alerts before any write."],
    [fa.FaUsers, "Approver roles and two-person rule", "OIDC sign-in instead of tokens; high-risk actions need two approvals; Slack approval surface."],
  ];
  for (let i = 0; i < 4; i++) {
    const x = 0.6 + (i % 2) * 6.15, y = 1.45 + Math.floor(i / 2) * 2.7;
    card(s, x, y, 5.95, 2.45, "future card " + i);
    await iconCircle(s, fut[i][0], x + 0.3, y + 0.3, 0.7, C.accent6, fut[i][1]);
    txt(s, fut[i][1], { x: x + 1.2, y: y + 0.3, w: 4.55, h: 0.7, fontSize: 17, bold: true, valign: "middle" });
    txt(s, fut[i][2], { x: x + 0.3, y: y + 1.2, w: 5.4, h: 1.1, fontSize: 14, color: C.text2 });
  }

  // 16 ── Close
  s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Limits and next steps" });
  s.addText("Summary", { placeholder: "title" });
  s.addText([
    { text: s0 ? `${pct(s0.resolution_rate)} of ${s0.episodes} live incidents resolved, ${s0.unsafe_actions_executed} unsafe actions executed` : "Results pending", options: { breakLine: true } },
    { text: MEM ? `Memory, cold → warm over 4 incident pairs: first fix right ${pct(MEM.summary.cold.first_action_correct)} → ${pct(MEM.summary.warm.first_action_correct)}` : "", options: { breakLine: true } },
    { text: "Every write passes policy, a rate limit and an HMAC-bound human approval", options: { breakLine: true } },
    { text: "Code, report and traces: README.md · docs/EVALUATION_REPORT.md · evals/", options: { color: C.accent1, breakLine: true } },
    { text: REPO, options: { color: C.background2, fontSize: 16 } },
  ], { placeholder: "body" });

  // Speaker notes: one per slide, in order (slides/speaker_notes.js).
  const all = pres._slides;
  if (all.length !== NOTES.length) throw new Error(`notes: ${NOTES.length} entries for ${all.length} slides`);
  all.forEach((sl, i) => sl.addNotes(NOTES[i]));

  const out = path.join(__dirname, "OpsWarden_Technical_Presentation.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
}
build().catch((e) => { console.error(e); process.exit(1); });
