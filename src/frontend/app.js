// WebWeaver Frontend
let ws = null;
let totalSubtasks = 0;
let completedSubtasks = 0;
let totalActions = 0;
let subtasks = [];
let activeTab = "browser";

const $ = (id) => document.getElementById(id);

function esc(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.textContent;
}

async function startTask() {
  const goal = $("goalInput").value.trim();
  if (!goal) return;

  resetUI();
  $("runBtn").disabled = true;
  $("progressText").textContent = "Starting...";

  try {
    const resp = await fetch("/api/task", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ goal }),
    });
    const data = await resp.json();
    connectWebSocket(data.task_id);
  } catch (e) {
    addThinking("system", `Error: ${e.message}`, "error");
    $("runBtn").disabled = false;
  }
}

function connectWebSocket(taskId) {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws/${taskId}`);

  ws.onmessage = (evt) => {
    const event = JSON.parse(evt.data);
    handleEvent(event);
  };

  ws.onclose = () => {
    $("runBtn").disabled = false;
  };

  ws.onerror = () => {
    addThinking("system", "WebSocket connection error", "error");
    $("runBtn").disabled = false;
  };
}

function handleEvent(event) {
  const { type, data } = event;

  switch (type) {
    case "thinking": {
      const msg = typeof data === "string" ? data : (data.message || "");
      addThinking("Orchestrator", msg);
      $("progressText").textContent = msg;
      break;
    }
    case "plan_created":
      handlePlanCreated(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "dom_snapshot":
      handleDomSnapshot(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "subtask_started":
      handleSubtaskStarted(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "action_executed":
      handleActionExecuted(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "screenshot":
      updateScreenshot(data.base64_png || data.screenshot_b64);
      break;

    case "subtask_verified":
      handleSubtaskVerified(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "recovery_started":
      handleRecoveryStarted(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "recovery_strategy":
      handleRecoveryStrategy(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "agent_message": {
      const msg = typeof data === "string" ? JSON.parse(data) : data;
      addThinking(msg.author || "agent", msg.text || "");
      break;
    }
    case "task_completed":
      handleTaskCompleted(typeof data === "string" ? JSON.parse(data) : data);
      break;

    case "error": {
      const err = typeof data === "string" ? JSON.parse(data) : data;
      addThinking("system", `Error: ${err.message || "unknown"}`, "error");
      $("progressText").textContent = "Error";
      $("runBtn").disabled = false;
      break;
    }
  }
}

function handlePlanCreated(plan) {
  subtasks = plan.subtasks || [];
  totalSubtasks = subtasks.length;
  completedSubtasks = 0;

  const list = $("planList");
  list.replaceChildren();

  subtasks.forEach((st, i) => {
    const li = document.createElement("li");
    li.className = "plan-item pending";
    li.id = `subtask-${i}`;

    const icon = document.createElement("span");
    icon.className = "icon";

    const label = document.createElement("span");
    label.textContent = st.action;

    li.appendChild(icon);
    li.appendChild(label);
    list.appendChild(li);
  });

  addThinking("Planner", `Created plan with ${totalSubtasks} subtasks`);
  updateProgress();
}

function handleSubtaskStarted(data) {
  const idx = data.index;
  const el = $(`subtask-${idx}`);
  if (el) el.className = "plan-item running";
  addThinking("Navigator", `Executing: ${esc(data.action)}`);
  $("progressText").textContent = `Step ${idx + 1} of ${totalSubtasks}: ${data.action}`;
}

function handleActionExecuted(data) {
  totalActions++;
  $("statsText").textContent = `${totalActions} actions`;

  if (data.screenshot_b64) updateScreenshot(data.screenshot_b64);
  if (data.url) $("urlBar").textContent = data.url;

  // Add to timeline using safe DOM methods
  const timeline = $("timeline");
  const entry = document.createElement("div");
  entry.className = "timeline-entry";

  const time = document.createElement("span");
  time.className = "time";
  time.textContent = new Date().toLocaleTimeString("en-US", {
    hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit"
  });

  const action = document.createElement("span");
  action.className = "action";
  action.textContent = data.action || "action";

  const args = document.createElement("span");
  args.className = "args";
  args.textContent = data.args ? JSON.stringify(data.args) : "";

  entry.appendChild(time);
  entry.appendChild(action);
  entry.appendChild(args);
  timeline.appendChild(entry);
  timeline.scrollTop = timeline.scrollHeight;
}

function handleSubtaskVerified(data) {
  const idx = data.index;
  const el = $(`subtask-${idx}`);
  if (el) el.className = data.success ? "plan-item completed" : "plan-item failed";

  if (data.success) {
    completedSubtasks++;
    addThinking("Verifier", `Step ${idx + 1} verified: ${esc(data.reason || "OK")}`, "success");
  } else {
    addThinking("Verifier", `Step ${idx + 1} failed: ${esc(data.reason || "unknown")}`, "error");
  }
  updateProgress();
}

function handleRecoveryStarted(data) {
  addThinking("ErrorRecovery", `Attempt ${data.attempt} for step ${data.index + 1}`, "recovery");
}

function handleRecoveryStrategy(data) {
  addThinking("ErrorRecovery", `Strategy: ${esc(data.modified_action)}`, "recovery");
  if (data.reasoning) {
    addThinking("ErrorRecovery", `Reasoning: ${esc(data.reasoning)}`, "recovery");
  }
}

function handleTaskCompleted(data) {
  $("progressText").textContent = "Task completed!";
  $("progressFill").style.width = "100%";
  $("runBtn").disabled = false;

  // Show prominent result banner
  const headline = data.headline || data.summary || "Task completed";
  const detail = data.summary || "";
  $("resultHeadline").textContent = headline;
  $("resultDetail").textContent = (headline !== detail) ? detail : "";
  $("resultBanner").style.display = "flex";

  // Still add to thinking log for reference
  if (data.summary) addThinking("Summarizer", data.summary, "success");
}

function updateScreenshot(base64) {
  if (!base64) return;
  const img = $("screenshotImg");
  const placeholder = $("screenshotPlaceholder");
  img.src = `data:image/png;base64,${base64}`;
  img.style.display = "block";
  if (placeholder) placeholder.style.display = "none";
}

function updateProgress() {
  const pct = totalSubtasks > 0 ? (completedSubtasks / totalSubtasks) * 100 : 0;
  $("progressFill").style.width = `${pct}%`;
}

function addThinking(agent, message, type) {
  const log = $("thinkingLog");
  const entry = document.createElement("div");
  entry.className = "thinking-entry";

  const nameSpan = document.createElement("span");
  nameSpan.className = "agent-name";
  nameSpan.textContent = agent + ": ";

  const msgSpan = document.createElement("span");
  msgSpan.textContent = message;

  if (type === "recovery") {
    nameSpan.classList.add("recovery");
  } else if (type === "error") {
    nameSpan.style.color = "var(--error)";
    msgSpan.style.color = "var(--error)";
  } else if (type === "success") {
    nameSpan.style.color = "var(--success)";
    msgSpan.style.color = "var(--success)";
  }

  entry.appendChild(nameSpan);
  entry.appendChild(msgSpan);
  log.appendChild(entry);
  log.scrollTop = log.scrollHeight;
}

// --- Tab system ---
function switchTab(tabName) {
  activeTab = tabName;
  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-pane").forEach((p) => {
    p.classList.toggle("active", p.id === `pane-${tabName}`);
  });
  if (tabName === "tree") {
    $("treeBadge").classList.remove("visible");
  }
}

// --- Tree renderer ---
function getRoleClass(role) {
  const map = {
    button: "role-interactive",
    link: "role-link",
    textbox: "role-input",
    combobox: "role-input",
    searchbox: "role-input",
    spinbutton: "role-input",
    checkbox: "role-toggle",
    radio: "role-toggle",
    switch: "role-toggle",
    heading: "role-heading",
    navigation: "role-structural",
    banner: "role-structural",
    contentinfo: "role-structural",
    main: "role-structural",
    complementary: "role-structural",
    group: "role-structural",
    list: "role-structural",
    listitem: "role-structural",
    dialog: "role-dialog",
    alertdialog: "role-dialog",
    alert: "role-dialog",
  };
  return map[role] || "role-default";
}

function renderTree(node, container, isLast = true) {
  if (!node) return;
  const role = node.role || "";
  const name = node.name || "";
  const value = node.value || "";
  const children = node.children || [];

  // Build node card
  const card = document.createElement("div");
  card.className = `tree-node-card ${getRoleClass(role)}`;

  const roleSpan = document.createElement("span");
  roleSpan.className = "tree-role";
  roleSpan.textContent = role;
  card.appendChild(roleSpan);

  if (name) {
    const labelSpan = document.createElement("span");
    labelSpan.className = "tree-label";
    labelSpan.textContent = name;
    card.appendChild(labelSpan);
  }
  if (value) {
    const valSpan = document.createElement("span");
    valSpan.className = "tree-value";
    valSpan.textContent = `= "${value}"`;
    card.appendChild(valSpan);
  }

  if (children.length > 0) {
    const details = document.createElement("details");
    details.className = "tree-branch";
    details.open = true;

    const summary = document.createElement("summary");
    summary.className = `tree-row${isLast ? " last" : ""}`;
    const arrow = document.createElement("span");
    arrow.className = "tree-expand-arrow";
    summary.appendChild(arrow);
    summary.appendChild(card);
    details.appendChild(summary);

    const childContainer = document.createElement("div");
    childContainer.className = "tree-children";
    children.forEach((child, i) => {
      renderTree(child, childContainer, i === children.length - 1);
    });
    details.appendChild(childContainer);
    container.appendChild(details);
  } else {
    const row = document.createElement("div");
    row.className = `tree-row tree-leaf${isLast ? " last" : ""}`;
    row.appendChild(card);
    container.appendChild(row);
  }
}

function handleDomSnapshot(data) {
  const container = $("treeContainer");
  container.replaceChildren();
  if (data.tree) {
    renderTree(data.tree, container);
  } else {
    const ph = document.createElement("div");
    ph.className = "tree-placeholder";
    ph.textContent = data.text || "(empty)";
    container.appendChild(ph);
  }

  // Update text panel
  $("treeTextPanel").textContent = data.text || "";

  // Update source badge
  let sourceText = "—";
  if (data.source === "planning") sourceText = "Planning";
  else if (data.source === "post_navigation")
    sourceText = `After Step ${(data.subtask_index ?? 0) + 1}`;
  else if (data.source === "recovery") sourceText = "Error Recovery";
  $("sourceLabel").textContent = sourceText;
  $("sourceLabel").className = `source-badge source-${data.source}`;

  // Timestamp
  if (data.timestamp) {
    const d = new Date(data.timestamp * 1000);
    $("treeTimestamp").textContent = d.toLocaleTimeString("en-US", {
      hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
  }

  // Badge on tab if not active
  if (activeTab !== "tree") {
    $("treeBadge").classList.add("visible");
  }
}

function expandAllNodes() {
  $("treeContainer").querySelectorAll("details").forEach((d) => (d.open = true));
}

function collapseAllNodes() {
  $("treeContainer").querySelectorAll("details").forEach((d) => (d.open = false));
}

function toggleTreeView() {
  const panel = $("treeTextPanel");
  const btn = $("toggleTextBtn");
  const visible = panel.style.display !== "none";
  panel.style.display = visible ? "none" : "block";
  btn.textContent = visible ? "Show Text" : "Hide Text";
}

function resetUI() {
  const list = $("planList");
  list.replaceChildren();
  const li = document.createElement("li");
  li.className = "plan-item pending pulsing";
  li.style.color = "var(--text-dim)";
  const icon = document.createElement("span");
  icon.className = "icon";
  const label = document.createElement("span");
  label.textContent = "Analyzing goal...";
  li.appendChild(icon);
  li.appendChild(label);
  list.appendChild(li);

  $("thinkingLog").replaceChildren();
  $("timeline").replaceChildren();
  $("screenshotImg").style.display = "none";
  $("screenshotPlaceholder").style.display = "flex";
  $("urlBar").textContent = "-";
  $("progressFill").style.width = "0%";
  $("statsText").textContent = "0 actions";
  totalSubtasks = 0;
  completedSubtasks = 0;
  totalActions = 0;
  subtasks = [];

  // Reset tree tab
  switchTab("browser");
  const tc = $("treeContainer");
  tc.replaceChildren();
  const ph = document.createElement("div");
  ph.className = "tree-placeholder";
  ph.textContent = "Tree will appear after page analysis";
  tc.appendChild(ph);
  $("treeTextPanel").textContent = "";
  $("treeTextPanel").style.display = "none";
  $("toggleTextBtn").textContent = "Show Text";
  $("sourceLabel").textContent = "—";
  $("sourceLabel").className = "source-badge";
  $("treeTimestamp").textContent = "";
  $("treeBadge").classList.remove("visible");
  $("resultBanner").style.display = "none";
}

// Allow Enter key to start task
$("goalInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") startTask();
});
