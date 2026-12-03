const main = document.querySelector("#main");
const nav = document.querySelector("#nav");
let view = "chat";
let taskId = null;
let pollTimer = null;
let providers = [];
let config = null;
let meta = null;
let language = "zh-CN";
let catalogs = { "zh-CN": {}, "en-US": {} };
let conversations = [];
let activeConv = null;
let liveTask = null;
let pendingFile = null;
let searchTimer = null;
let paintGen = 0;

function t(key, vars) {
  const primary = catalogs[language] || {};
  const fallback = catalogs["zh-CN"] || {};
  let text = Object.prototype.hasOwnProperty.call(primary, key) ? primary[key] : fallback[key];
  if (text === undefined) text = key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      text = String(text).split("{" + name + "}").join(String(value));
    }
  }
  return text;
}

function statusText(status) {
  const key = "status." + status;
  const text = t(key);
  return text === key ? status : text;
}

function roleText(role) {
  const key = "role." + role;
  const text = t(key);
  return text === key ? role : text;
}

function applyChrome() {
  document.documentElement.lang = language === "en-US" ? "en" : "zh-CN";
  document.title = t("window.title");
  const title = document.querySelector("#title");
  if (title && meta) title.textContent = language === "en-US" ? meta.name_en : meta.name_zh;
  const subtitle = document.querySelector("#subtitle");
  if (subtitle && meta) subtitle.textContent = `${language === "en-US" ? meta.name_zh : meta.name_en} · ${meta.author}`;
  const toggle = document.querySelector("#lang-toggle");
  if (toggle) toggle.textContent = t("lang.switch");
  for (const node of document.querySelectorAll("[data-i18n]")) {
    node.textContent = t(node.dataset.i18n);
  }
  const themeBtn = document.querySelector("#theme-toggle");
  if (themeBtn) themeBtn.textContent = document.documentElement.dataset.theme === "light" ? t("theme.to_dark") : t("theme.to_light");
  const newer = document.querySelector("#new-chat");
  if (newer) newer.textContent = t("chat.new");
  const search = document.querySelector("#conv-search");
  if (search) search.placeholder = t("chat.search_ph");
  const splash = document.querySelector("#splash");
  if (splash) splash.setAttribute("aria-label", t("splash.label"));
  const pill = document.querySelector("#mode-pill");
  if (pill && config) {
    pill.textContent = config.safety.mode === "auto" ? t("mode.auto") : t("mode.confirm");
    pill.classList.toggle("warn", config.safety.mode === "auto");
  }
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (value !== null && value !== undefined) node.setAttribute(key, value);
  }
  for (const child of children) {
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await response.text();
  let data = {};
  if (text) {
    try { data = JSON.parse(text); } catch { data = { detail: text }; }
  }
  if (!response.ok) {
    const detail = data.detail || data.error || (catalogs["zh-CN"]["err.request"] ? t("err.request") : "请求失败");
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

function setView(next) {
  view = next;
  document.body.dataset.view = view;
  document.body.classList.remove("nav-open");
  for (const button of nav.querySelectorAll("button")) {
    button.classList.toggle("active", button.dataset.view === view);
  }
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  const renderers = { chat: renderChat, knowledge: renderKnowledge, costs: renderCosts, memory: renderMemory, servers: renderServers, deploy: renderDeploy, schedule: renderSchedule, review: renderReview, tools: renderTools, local: renderLocal, skills: renderSkills, plugins: renderPlugins, monitor: renderMonitor, team: renderTeam, settings: renderSettings, maintain: renderMaintain, audit: renderAudit, about: renderAbout };
  renderers[view]();
}

nav.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) setView(button.dataset.view);
});

async function loadMeta() {
  const pack = await api("/api/i18n");
  catalogs = pack.catalogs || catalogs;
  language = pack.language || language;
  meta = await api("/api/health");
  document.querySelector("#version-pill").textContent = `v${meta.version}`;
  config = await api("/api/config");
  language = config.language || language;
  applyTheme(config.theme || localStorage.getItem("genius-theme") || "dark", false);
  applyChrome();
  providers = (await api("/api/providers")).providers;
  await loadConversations();
}

function applyTheme(theme, persist) {
  const next = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("genius-theme", next); } catch (e) {}
  if (persist) {
    api("/api/config", { method: "PUT", body: JSON.stringify({ theme: next }) }).then((saved) => { config = saved; }).catch(() => {});
  }
  const themeBtn = document.querySelector("#theme-toggle");
  if (themeBtn && catalogs[language]) themeBtn.textContent = next === "light" ? t("theme.to_dark") : t("theme.to_light");
}

document.querySelector("#lang-toggle").addEventListener("click", async () => {
  const next = language === "en-US" ? "zh-CN" : "en-US";
  const saved = await api("/api/language", { method: "PUT", body: JSON.stringify({ language: next }) });
  language = saved.language;
  config = await api("/api/config");
  providers = (await api("/api/providers")).providers;
  applyChrome();
  setView(view);
});

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function highlight(code, lang) {
  const escaped = escapeHtml(code);
  const source = lang || "";
  if (!/^(py|python|js|javascript|ts|json|bash|sh|ps1|css|html)$/i.test(source) && source) {
    return escaped;
  }
  return escaped
    .replace(/(^|\n)(#.*)/g, '$1<span class="tok-cmt">$2</span>')
    .replace(/(\/\/.*$)/gm, '<span class="tok-cmt">$1</span>')
    .replace(/(&quot;.*?&quot;|&#39;.*?&#39;|`.*?`)/g, '<span class="tok-str">$1</span>')
    .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="tok-num">$1</span>')
    .replace(/\b(def|class|return|if|else|elif|for|while|import|from|as|try|except|with|async|await|function|const|let|var|new|true|false|null|None|True|False)\b/g, '<span class="tok-key">$1</span>');
}

function renderMarkdown(text) {
  const blocks = [];
  const source = String(text || "").replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) => {
    blocks.push({ lang: lang || "", code: code.replace(/\n$/, "") });
    return "\u0000CODE" + (blocks.length - 1) + "\u0000";
  });
  let html = escapeHtml(source);
  html = html.replace(/`([^`]+)`/g, (_, code) => `<code class="inline">${code}</code>`);
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/(^|\s)\*([^*\n]+)\*/g, "$1<em>$2</em>");
  html = html.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
  html = html.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  html = html.replace(/^## (.+)$/gm, "<h3>$1</h3>");
  html = html.replace(/^# (.+)$/gm, "<h2>$1</h2>");
  html = html.replace(/^(?:- |\* )(.+)$/gm, "<li>$1</li>");
  html = html.replace(/(?:<li>[\s\S]*?<\/li>\n?)+/g, (match) => `<ul>${match}</ul>`);
  html = html.replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>");
  html = `<p>${html}</p>`;
  html = html.replace(/\u0000CODE(\d+)\u0000/g, (_, index) => {
    const block = blocks[Number(index)];
    const label = block.lang || "code";
    return `<div class="codebox"><div class="codebar"><span>${escapeHtml(label)}</span><button type="button" data-copy="1">${t("chat.copy")}</button></div><pre><code class="lang-${escapeHtml(block.lang)}">${highlight(block.code, block.lang)}</code></pre></div>`;
  });
  return html;
}

function mountRich(node, text, typing) {
  node.classList.toggle("caret", Boolean(typing));
  node.innerHTML = renderMarkdown(text || "");
  node.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const code = button.parentElement.parentElement.querySelector("code").innerText;
      try {
        await navigator.clipboard.writeText(code);
      } catch (e) {
        const area = document.createElement("textarea");
        area.value = code;
        document.body.append(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      button.textContent = t("chat.copied");
    });
  });
}

async function loadConversations() {
  const q = document.querySelector("#conv-search")?.value || "";
  const data = await api("/api/conversations?q=" + encodeURIComponent(q));
  conversations = data.conversations || [];
  renderConvList();
}

function renderConvList() {
  const box = document.querySelector("#conv-list");
  if (!box) return;
  box.replaceChildren();
  if (!conversations.length) {
    box.append(el("div", { class: "conv-empty" }, [t("conv.empty")]));
    return;
  }
  for (const conv of conversations) {
    const row = el("div", { class: "conv" + (conv.id === activeConv ? " active" : ""), "data-id": conv.id });
    row.addEventListener("click", () => openConversation(conv.id));
    const text = el("div", {}, [
      el("strong", {}, [conv.title || t("conv.untitled")]),
      el("small", {}, [conv.preview || ""]),
    ]);
    const actions = el("span", { class: "conv-actions" }, [
      el("button", { type: "button", class: "icon-btn", title: t("chat.rename"), onclick: (event) => { event.stopPropagation(); renameConversation(conv); } }, ["✎"]),
      el("button", { type: "button", class: "icon-btn", title: t("chat.delete"), onclick: (event) => { event.stopPropagation(); deleteConversation(conv); } }, ["✕"]),
    ]);
    row.append(text, actions);
    box.append(row);
  }
}

async function openConversation(id) {
  activeConv = id;
  taskId = null;
  liveTask = null;
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  renderConvList();
  if (view !== "chat") setView("chat");
  else renderChat();
}

async function renameConversation(conv) {
  const title = window.prompt(t("conv.rename_prompt"), conv.title || "");
  if (title === null) return;
  await api("/api/conversations/" + conv.id, { method: "PATCH", body: JSON.stringify({ title }) });
  await loadConversations();
}

async function deleteConversation(conv) {
  if (!window.confirm(t("conv.delete_confirm"))) return;
  await api("/api/conversations/" + conv.id, { method: "DELETE" });
  if (activeConv === conv.id) activeConv = null;
  await loadConversations();
  if (view === "chat") renderChat();
}

async function ensureConversation(title) {
  if (activeConv) return activeConv;
  const created = await api("/api/conversations", { method: "POST", body: JSON.stringify({ title: title || "" }) });
  activeConv = created.id;
  await loadConversations();
  return activeConv;
}

function renderChat() {
  main.replaceChildren();
  const thread = el("div", { class: "thread", id: "thread" });
  const approval = el("div", { id: "approval" });
  const prompt = el("textarea", { id: "prompt", rows: "2", placeholder: t("chat.placeholder") });
  prompt.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      startTask();
    }
  });
  prompt.addEventListener("input", () => {
    prompt.style.height = "auto";
    prompt.style.height = Math.min(prompt.scrollHeight, 180) + "px";
  });
  const file = el("input", { id: "attach-file", type: "file" });
  file.addEventListener("change", () => {
    const chosen = file.files && file.files[0];
    if (!chosen) return;
    const reader = new FileReader();
    reader.onload = () => {
      pendingFile = { name: chosen.name, text: String(reader.result || "") };
      const chip = document.querySelector("#attach-chip");
      if (chip) {
        chip.hidden = false;
        chip.textContent = chosen.name;
      }
    };
    reader.readAsText(chosen);
  });
  const model = el("select", { id: "model-select", "aria-label": t("chat.model") });
  const mode = el("select", { id: "task-mode" }, [
    el("option", { value: "" }, [t("chat.mode.keep")]),
    el("option", { value: "confirm" }, [t("chat.mode.confirm")]),
    el("option", { value: "auto" }, [t("chat.mode.auto")]),
  ]);
  const workspace = el("input", { id: "task-workspace", placeholder: t("chat.workspace_ph") });
  const chip = el("span", { id: "attach-chip", class: "attach-chip" }, [pendingFile ? pendingFile.name : ""]);
  if (!pendingFile) chip.hidden = true;
  main.append(
    thread,
    approval,
    el("form", { class: "composer", onsubmit: (event) => { event.preventDefault(); startTask(); } }, [
      el("div", { class: "composer-box" }, [
        prompt,
        el("div", { class: "composer-bar" }, [
          el("button", { type: "button", class: "ghost", onclick: () => file.click() }, [t("chat.attach")]),
          file,
          chip,
          model,
          mode,
          workspace,
          el("button", { type: "submit", class: "primary", id: "send-btn" }, [t("chat.send")]),
          el("button", { type: "button", class: "danger", id: "stop-btn", disabled: "disabled", onclick: cancelTask }, [t("chat.stop")]),
          el("span", { class: "hint" }, [t("chat.hint")]),
        ]),
      ]),
    ]),
  );
  file.hidden = true;
  paintThread();
  loadModelChoices(model);
}

async function loadModelChoices(select) {
  const current = (config && config.provider && config.provider.model) || "";
  const add = (id) => {
    if (![...select.options].some((option) => option.value === id)) {
      select.append(el("option", { value: id }, [id]));
    }
  };
  if (current) add(current);
  select.value = current;
  try {
    const data = await api("/api/models");
    for (const item of data.models || []) add(item.id);
    if (!data.models || !data.models.length) {
      select.parentElement.append(el("div", { class: "muted" }, [t("models.empty")]));
    }
  } catch (error) {
    select.parentElement.append(el("div", { class: "banner" }, [error.message]));
  }
  select.value = current || select.value;
  select.addEventListener("change", async () => {
    if (!select.value) return;
    config = await api("/api/config", { method: "PUT", body: JSON.stringify({ model: select.value }) });
  });
}

function paintThread() {
  const thread = document.querySelector("#thread");
  if (!thread) return;
  const gen = ++paintGen;
  const draw = (item) => {
    if (gen !== paintGen || !document.querySelector("#thread")) return;
    thread.replaceChildren();
    const messages = (item && item.messages) || [];
    if (!messages.length && !(liveTask && (liveTask.events || []).length)) {
      thread.append(el("div", { class: "empty-thread" }, [
        el("img", { src: "/assets/logo-icon.png", alt: "" }),
        el("h2", {}, [t("chat.title")]),
        el("p", {}, [t("chat.empty_thread")]),
      ]));
    }
    for (const message of messages) {
      thread.append(messageBubble(message.role, message.content || "", message.steps || [], false));
    }
    if (liveTask && taskId) {
      const typing = liveTask.status === "running" || liveTask.status === "awaiting_approval";
      const text = assistantLiveText(liveTask);
      const steps = (liveTask.events || []).filter((event) => ["thinking", "plan", "tool_start", "tool_end", "notice", "error", "budget"].includes(event.type));
      if (text || steps.length || typing) thread.append(messageBubble("assistant", text, steps, typing));
    }
    thread.scrollTop = thread.scrollHeight;
  };
  if (!activeConv) {
    draw(null);
    return;
  }
  api("/api/conversations/" + activeConv).then(draw).catch((error) => {
    if (gen !== paintGen) return;
    thread.append(el("div", { class: "banner" }, [error.message]));
  });
}

function assistantLiveText(task) {
  const tokens = (task.events || []).filter((event) => event.type === "token").map((event) => event.text || "").join("");
  const finalEvent = [...(task.events || [])].reverse().find((event) => event.type === "final");
  if (finalEvent && finalEvent.text) return finalEvent.text;
  if (tokens) return tokens;
  if (task.error) return task.error;
  return "";
}

function messageBubble(role, text, steps, typing) {
  const user = role === "user";
  const bubble = el("div", { class: "bubble" });
  if (user) bubble.textContent = text;
  else mountRich(bubble, text || (typing ? t("chat.typing") : ""), typing && !text);
  if (!user && typing && text) bubble.classList.add("caret");
  const stepsBox = el("div");
  for (const step of steps || []) {
    const summary = step.type === "tool_start" || step.type === "tool_end"
      ? t("chat.tool_card") + " · " + (step.tool || "")
      : step.type === "thinking"
        ? t("chat.step", { step: step.step })
        : step.type === "plan"
          ? t("chat.step_card")
          : step.type === "notice"
            ? step.text || ""
            : (step.text || step.type || "");
    const body = step.result || (step.args ? JSON.stringify(step.args, null, 2) : "") || (step.steps ? JSON.stringify(step.steps, null, 2) : "");
    const card = el("details", { class: "step" }, [el("summary", {}, [summary])]);
    if (body) card.append(el("pre", {}, [body]));
    stepsBox.append(card);
  }
  const column = el("div", {}, [stepsBox, bubble]);
  if (user) return el("div", { class: "msg user" }, [column]);
  return el("div", { class: "msg assistant" }, [
    el("img", { class: "avatar", src: "/assets/logo-icon.png", alt: "" }),
    column,
  ]);
}

async function cancelTask() {
  if (!taskId) return;
  await api(`/api/tasks/${taskId}/cancel`, { method: "POST", body: "{}" });
}

async function renderSkills() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("skills.title")]), el("p", { class: "lead" }, [t("skills.lead")]));
  const data = await api("/api/skills");
  const list = el("div");
  for (const skill of data.skills) {
    const folder = el("input", { value: skill.name, placeholder: t("skills.folder_ph") });
    list.append(el("article", { class: "card" }, [
      el("h3", {}, [skill.name]),
      el("div", {}, [skill.summary || ""]),
      el("div", { class: "muted" }, [skill.source === "user" ? t("skills.user") : t("skills.builtin")]),
      el("div", { class: "row" }, [
        folder,
        el("button", { class: "primary", type: "button", onclick: () => applySkill(skill.name, folder.value) }, [t("skills.apply")]),
      ]),
    ]));
  }
  main.append(list);
}

async function applySkill(name, destination) {
  const result = await api(`/api/skills/${name}/apply`, { method: "POST", body: JSON.stringify({ destination }) });
  alert(t("skills.applied", { count: result.files.length }));
}

async function renderTeam() {
  main.replaceChildren();
  main.append(
    el("h2", {}, [t("team.title")]),
    el("p", { class: "lead" }, [t("team.lead")]),
  );
  const prompt = el("textarea", { id: "team-prompt", placeholder: t("team.placeholder") });
  const log = el("div", { id: "team-log" });
  main.append(prompt, el("button", { class: "primary", type: "button", onclick: () => startTeam(prompt.value, log) }, [t("team.start")]), log);
}

async function startTeam(prompt, log) {
  if (!prompt.trim()) {
    log.replaceChildren(el("div", { class: "banner" }, [t("chat.need_prompt")]));
    return;
  }
  const created = await api("/api/team", { method: "POST", body: JSON.stringify({ prompt }) });
  taskId = created.id;
  log.replaceChildren(el("div", { class: "event" }, [t("team.started")]));
  pollTimer = setInterval(async () => {
    const task = await api(`/api/tasks/${taskId}`);
    log.replaceChildren();
    for (const event of task.events) {
      if (event.type === "team") log.append(el("div", { class: "event" }, [`${roleText(event.role)} · ${event.status === "done" ? t("team.done") : t("team.running")}`]));
      else if (event.type === "final") log.append(el("div", { class: "event final" }, [event.text || ""]));
      else if (event.type === "error") log.append(el("div", { class: "event error" }, [event.text || ""]));
    }
    if (task.status === "done" || task.status === "error" || task.status === "cancelled") {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }, 800);
}

async function startTask() {
  const box = document.querySelector("#prompt");
  const thread = document.querySelector("#thread");
  if (!box) return;
  let prompt = box.value.trim();
  if (!prompt && !(pendingFile && pendingFile.text)) {
    if (thread) thread.append(el("div", { class: "banner" }, [t("chat.need_prompt")]));
    return;
  }
  const attachments = [];
  if (pendingFile && pendingFile.text) {
    attachments.push(pendingFile.name);
    prompt = (prompt ? prompt + "\n\n" : "") + "[附件 " + pendingFile.name + "]\n" + pendingFile.text;
  }
  const workspace = (document.querySelector("#task-workspace")?.value || "").trim();
  const mode = document.querySelector("#task-mode")?.value || "";
  try {
    await ensureConversation(prompt.slice(0, 32));
    const body = { prompt, conversation_id: activeConv, attachments };
    if (workspace) body.workspace = workspace;
    if (mode) body.mode = mode;
    const created = await api("/api/tasks", { method: "POST", body: JSON.stringify(body) });
    taskId = created.id;
    liveTask = { status: "running", events: [], error: "" };
    box.value = "";
    pendingFile = null;
    const chip = document.querySelector("#attach-chip");
    if (chip) {
      chip.hidden = true;
      chip.textContent = "";
    }
    const stop = document.querySelector("#stop-btn");
    if (stop) stop.disabled = false;
    await loadConversations();
    paintThread();
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => refreshTask(), 500);
  } catch (error) {
    if (thread) thread.append(el("div", { class: "banner" }, [error.message]));
  }
}

async function refreshTask() {
  if (!taskId) return;
  const task = await api(`/api/tasks/${taskId}`);
  const approval = document.querySelector("#approval");
  const stop = document.querySelector("#stop-btn");
  if (stop) stop.disabled = !(task.status === "running" || task.status === "awaiting_approval");
  if (approval) {
    approval.replaceChildren();
    if (task.status === "awaiting_approval" && task.pending) {
      approval.append(el("div", { class: "approval" }, [
        el("strong", {}, [t("chat.need_confirm")]),
        el("p", {}, [task.pending.reason || t("chat.danger_default")]),
        el("pre", {}, [JSON.stringify(task.pending.args, null, 2)]),
        el("div", { class: "row" }, [
          el("button", { class: "primary", type: "button", onclick: () => decide(true) }, [t("chat.allow")]),
          el("button", { class: "ghost", type: "button", onclick: () => decide(false) }, [t("chat.reject")]),
        ]),
      ]));
    }
  }
  const terminal = task.status === "done" || task.status === "error" || task.status === "cancelled";
  if (terminal) {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = null;
    liveTask = null;
    taskId = null;
    await loadConversations();
    paintThread();
    return;
  }
  liveTask = task;
  paintThread();
}

async function decide(approved) {
  await api(`/api/tasks/${taskId}/decision`, { method: "POST", body: JSON.stringify({ approved }) });
}

async function renderMemory() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("memory.title")]), el("p", { class: "lead" }, [t("memory.lead")]));
  const query = el("input", { id: "mem-q", placeholder: t("memory.search_ph") });
  const scope = el("select", { id: "mem-scope" }, [
    el("option", { value: "global" }, [t("memory.global")]),
    el("option", { value: "project" }, [t("memory.project")]),
  ]);
  const list = el("div", { id: "mem-list" });
  const title = el("input", { id: "mem-title", placeholder: t("memory.title_ph") });
  const tags = el("input", { id: "mem-tags", placeholder: t("memory.tags_ph") });
  const body = el("textarea", { id: "mem-body", placeholder: t("memory.body_ph") });
  main.append(
    el("div", { class: "row" }, [
      query,
      scope,
      el("button", { class: "ghost", type: "button", onclick: () => loadMemories(list) }, [t("memory.search")]),
    ]),
    el("div", { class: "card stack" }, [
      el("h3", {}, [t("memory.write")]),
      title, tags, body,
      el("button", { class: "primary", type: "button", onclick: () => addMemory(list) }, [t("memory.save")]),
    ]),
    list,
  );
  await loadMemories(list);
}

async function loadMemories(list) {
  const q = document.querySelector("#mem-q").value.trim();
  const scope = document.querySelector("#mem-scope").value;
  const data = await api(`/api/memories?scope=${encodeURIComponent(scope)}&q=${encodeURIComponent(q)}`);
  list.replaceChildren();
  if (!data.memories.length) {
    list.append(el("div", { class: "empty" }, [t("memory.empty")]));
    return;
  }
  for (const item of data.memories) {
    const card = el("article", { class: "card" }, [
      el("h3", {}, [item.title]),
      el("div", { class: "muted" }, [`${item.id} · ${item.tags || t("memory.no_tags")} · ${item.updated_at}`]),
      el("pre", {}, [item.body]),
      el("button", { class: "danger", type: "button", onclick: () => removeMemory(item.id, scope, list) }, [t("memory.delete")]),
    ]);
    list.append(card);
  }
}

async function addMemory(list) {
  const payload = {
    title: document.querySelector("#mem-title").value,
    body: document.querySelector("#mem-body").value,
    tags: document.querySelector("#mem-tags").value,
    scope: document.querySelector("#mem-scope").value,
  };
  try {
    await api("/api/memories", { method: "POST", body: JSON.stringify(payload) });
    document.querySelector("#mem-title").value = "";
    document.querySelector("#mem-body").value = "";
    document.querySelector("#mem-tags").value = "";
    document.querySelector("#mem-q").value = "";
    await loadMemories(list);
  } catch (error) {
    list.prepend(el("div", { class: "banner" }, [error.message]));
  }
}

async function removeMemory(id, scope, list) {
  await api(`/api/memories/${id}?scope=${encodeURIComponent(scope)}`, { method: "DELETE" });
  await loadMemories(list);
}

async function renderServers() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("servers.title")]), el("p", { class: "lead" }, [t("servers.lead")]));
  const list = el("div", { id: "server-list" });
  const name = el("input", { id: "sv-name", placeholder: t("servers.name_ph") });
  const host = el("input", { id: "sv-host", placeholder: t("servers.host_ph") });
  const user = el("input", { id: "sv-user", placeholder: t("servers.user_ph"), value: "ubuntu" });
  const port = el("input", { id: "sv-port", placeholder: t("servers.port_ph"), value: "22" });
  const auth = el("select", { id: "sv-auth" }, [el("option", { value: "key" }, [t("servers.auth_key")]), el("option", { value: "password" }, [t("servers.auth_password")])]);
  const keyPath = el("input", { id: "sv-key", placeholder: t("servers.key_ph") });
  const notes = el("input", { id: "sv-notes", placeholder: t("servers.notes_ph") });
  main.append(
    el("div", { class: "card stack" }, [
      el("h3", {}, [t("servers.add")]),
      el("div", { class: "row" }, [name, host, user, port, auth]),
      keyPath, notes,
      el("button", { class: "primary", type: "button", onclick: () => addServer(list) }, [t("servers.save")]),
    ]),
    list,
  );
  await loadServers(list);
}

async function loadServers(list) {
  const data = await api("/api/servers");
  list.replaceChildren();
  if (!data.servers.length) {
    list.append(el("div", { class: "empty" }, [t("servers.empty")]));
    return;
  }
  for (const server of data.servers) {
    const password = el("input", { type: "password", placeholder: t("servers.password_ph") });
    list.append(el("article", { class: "card" }, [
      el("h3", {}, [server.name]),
      el("div", {}, [`${server.user}@${server.host}:${server.port} · ${server.auth === "key" ? t("servers.auth_key") : t("servers.auth_password")}`]),
      el("div", { class: "muted" }, [server.notes || t("servers.no_notes")]),
      el("div", { class: "row" }, [
        password,
        el("button", { class: "ghost", type: "button", onclick: () => saveServerPassword(server.name, password) }, [t("servers.save_password")]),
        el("button", { class: "danger", type: "button", onclick: () => deleteServer(server.name, list) }, [t("servers.remove")]),
      ]),
    ]));
  }
}

async function addServer(list) {
  const payload = {
    name: document.querySelector("#sv-name").value.trim(),
    host: document.querySelector("#sv-host").value.trim(),
    user: document.querySelector("#sv-user").value.trim() || "root",
    port: Number(document.querySelector("#sv-port").value || 22),
    auth: document.querySelector("#sv-auth").value,
    key_path: document.querySelector("#sv-key").value.trim() || null,
    notes: document.querySelector("#sv-notes").value.trim(),
  };
  try {
    await api("/api/servers", { method: "POST", body: JSON.stringify(payload) });
    for (const id of ["sv-name", "sv-host", "sv-key", "sv-notes"]) {
      document.querySelector("#" + id).value = "";
    }
    document.querySelector("#sv-user").value = "ubuntu";
    document.querySelector("#sv-port").value = "22";
    await loadServers(list);
  } catch (error) {
    list.prepend(el("div", { class: "banner" }, [error.message]));
  }
}

async function saveServerPassword(name, input) {
  try {
    await api(`/api/servers/${encodeURIComponent(name)}/password`, {
      method: "POST",
      body: JSON.stringify({ password: input.value }),
    });
    input.value = "";
    alert(t("servers.password_saved"));
  } catch (error) {
    alert(error.message);
  }
}

async function deleteServer(name, list) {
  await api(`/api/servers/${encodeURIComponent(name)}`, { method: "DELETE" });
  await loadServers(list);
}

async function renderTools() {
  main.replaceChildren();
  main.append(
    el("h2", {}, [t("tools.title")]),
    el("p", { class: "lead" }, [t("tools.lead")]),
    el("button", { class: "ghost", type: "button", onclick: renderTools }, [t("tools.rescan")]),
  );
  const data = await api("/api/toolchain");
  const table = el("table", {}, [
    el("thead", {}, [el("tr", {}, [el("th", {}, [t("tools.tool")]), el("th", {}, [t("tools.status")]), el("th", {}, [t("tools.path")])])]),
  ]);
  const body = el("tbody");
  for (const row of data.tools) {
    body.append(el("tr", {}, [
      el("td", {}, [row.label]),
      el("td", {}, [row.installed ? t("tools.installed") : t("tools.missing")]),
      el("td", {}, [row.path || ""]),
    ]));
  }
  table.append(body);
  main.append(el("h3", {}, [t("tools.dev")]), table);
  const re = el("div");
  if (!data.re_tools.some((row) => row.installed)) {
    re.append(el("div", { class: "empty" }, [t("tools.re_empty")]));
  } else {
    for (const row of data.re_tools) {
      re.append(el("div", { class: "card" }, [`${row.label}: ${row.installed ? row.path : t("tools.missing")}`]));
    }
  }
  main.append(el("h3", {}, [t("tools.re")]), re);
}

async function renderPlugins() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("plugin.title")]), el("p", { class: "lead" }, [t("plugin.lead")]));
  const git = el("input", { id: "plugin-git", placeholder: t("plugin.git_ph") });
  const indexUrl = el("input", { id: "plugin-index", placeholder: t("plugin.index_ph") });
  const name = el("input", { id: "plugin-name", placeholder: t("plugin.name_ph") });
  const list = el("div");
  async function reload() {
    const data = await api("/api/plugins");
    list.replaceChildren();
    if (!data.plugins.length) list.append(el("div", { class: "empty" }, [t("plugin.empty")]));
    for (const plugin of data.plugins) {
      list.append(el("article", { class: "card" }, [
        el("strong", {}, [`${plugin.name} ${plugin.version}`]),
        el("div", { class: "muted" }, [`${plugin.author} · ${(plugin.permissions || []).join(", ")}`]),
        el("div", {}, [plugin.enabled ? t("plugin.enabled") : t("plugin.disabled")]),
        el("div", { class: "row" }, [
          el("button", { class: "primary", type: "button", onclick: () => pluginAction(plugin.name, "enable") }, [t("plugin.enable")]),
          el("button", { class: "ghost", type: "button", onclick: () => pluginAction(plugin.name, "disable") }, [t("plugin.disable")]),
          el("button", { class: "ghost", type: "button", onclick: () => pluginAction(plugin.name, "update") }, [t("plugin.update")]),
          el("button", { class: "danger", type: "button", onclick: () => pluginAction(plugin.name, "remove") }, [t("plugin.remove")]),
        ]),
      ]));
    }
  }
  main.append(
    el("div", { class: "stack card" }, [
      git, indexUrl, name,
      el("button", { class: "primary", type: "button", onclick: async () => {
        const body = { git: git.value.trim(), index_url: indexUrl.value.trim(), name: name.value.trim(), confirmed: false };
        const pending = await api("/api/plugins/install", { method: "POST", body: JSON.stringify(body) });
        const allowed = window.confirm(t("plugin.confirm", { name: pending.name, permissions: (pending.permissions || []).join(", ") }));
        if (!allowed) { await reload(); return; }
        await api("/api/plugins/install", { method: "POST", body: JSON.stringify({ ...body, confirmed: true }) });
        await reload();
      } }, [t("plugin.install")]),
    ]),
    list,
  );
  await reload();
}

async function pluginAction(name, action) {
  if (action === "remove") await api(`/api/plugins/${encodeURIComponent(name)}`, { method: "DELETE" });
  else await api(`/api/plugins/${encodeURIComponent(name)}/${action}`, { method: "POST", body: "{}" });
  renderPlugins();
}

async function renderMonitor() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("monitor.title")]), el("p", { class: "lead" }, [t("monitor.lead")]));
  const box = el("div");
  main.append(box);
  const data = await api("/api/monitor");
  const latest = {};
  for (const row of data.history) latest[row.server] = row;
  const charts = el("div");
  const rows = Object.values(latest);
  if (!rows.length) charts.append(el("div", { class: "empty" }, [t("monitor.empty")]));
  for (const row of rows) {
    charts.append(el("article", { class: "card" }, [
      el("strong", {}, [row.server]),
      el("div", {}, [t("monitor.sample", row)]),
      el("div", { class: "muted" }, [(row.alerts || []).join("；") || t("monitor.ok")]),
    ]));
  }
  const service = el("input", { id: "play-service", placeholder: "nginx" });
  const server = el("input", { id: "play-server", placeholder: t("monitor.server_ph") });
  async function play(name) {
    const body = { name, server: server.value.trim(), service: service.value.trim(), confirmed: false };
    const plan = await api("/api/monitor/playbook", { method: "POST", body: JSON.stringify(body) });
    if (plan.needs_confirm) {
      const allowed = window.confirm(t("monitor.confirm_play", { command: plan.command }));
      if (!allowed) return;
      const done = await api("/api/monitor/playbook", { method: "POST", body: JSON.stringify({ ...body, confirmed: true }) });
      alert(done.error || t("monitor.ran"));
      return;
    }
    alert(plan.error || t("monitor.ran"));
  }
  box.append(
    charts,
    el("div", { class: "row" }, [
      el("button", { class: "primary", type: "button", onclick: async () => { await api("/api/monitor/collect", { method: "POST", body: "{}" }); renderMonitor(); } }, [t("monitor.collect")]),
    ]),
    el("div", { class: "stack card" }, [
      el("h3", {}, [t("monitor.playbooks")]),
      server, service,
      el("div", { class: "row" }, [
        el("button", { class: "ghost", type: "button", onclick: () => play("restart_service") }, [t("monitor.restart")]),
        el("button", { class: "ghost", type: "button", onclick: () => play("clean_logs") }, [t("monitor.clean_logs")]),
        el("button", { class: "ghost", type: "button", onclick: () => play("clean_disk") }, [t("monitor.clean_disk")]),
      ]),
    ]),
  );
}

async function renderLocal() {
  main.replaceChildren();
  main.append(
    el("h2", {}, [t("local.title")]),
    el("p", { class: "lead" }, [t("local.lead")]),
  );
  const box = el("div");
  main.append(box);
  let status;
  try {
    status = await api("/api/local/status");
  } catch (error) {
    box.append(el("div", { class: "banner" }, [error.message]));
    return;
  }
  if (status.error) box.append(el("div", { class: "banner" }, [status.error]));
  const hardware = status.hardware || {};
  const gpu = (hardware.gpus || []).map((item) => item.name).join(", ") || t("local.no_gpu");
  const reasoning = el("input", { id: "local-r1", type: "checkbox" });
  const security = el("input", { id: "local-sec", type: "checkbox" });
  const agree = el("input", { id: "local-yes", type: "checkbox" });
  const log = el("div", { id: "local-log" });
  const list = el("div");
  for (const item of status.plan.items) {
    list.append(el("article", { class: "card" }, [
      el("strong", {}, [t({ coding: "local.role.coding", reverse: "local.role.reverse", reasoning: "local.role.reasoning", pentest: "local.role.pentest" }[item.role])]),
      el("div", {}, [`${item.model} · ${item.size_gb} GB`]),
      el("div", { class: "muted" }, [item.optional ? t("local.optional") : t("local.required"), item.fits ? "" : t("local.tight")]),
    ]));
  }
  box.append(
    el("p", {}, [t("local.hardware", { gpu, vram: hardware.vram_gb, ram: hardware.ram_gb, disk: hardware.disk_free_gb, source: hardware.source })]),
    el("p", {}, [status.ollama ? t("local.ollama_yes") : t("local.ollama_no")]),
    el("p", { class: "muted" }, [t("local.install_cmd", { cmd: (status.installer_argv || []).join(" "), url: status.installer_url })]),
    list,
    el("label", { class: "row" }, [reasoning, t("local.include_r1")]),
    el("label", { class: "row" }, [security, t("local.include_security")]),
    el("label", { class: "row" }, [agree, t("local.confirm")]),
    el("button", { class: "primary", type: "button", onclick: () => startLocalSetup(log, agree.checked, reasoning.checked, security.checked) }, [t("local.start")]),
    log,
  );
  const coding = el("input", { id: "local-coding", value: status.local.coding_model || "" });
  const reverse = el("input", { id: "local-reverse", value: status.local.reverse_model || "" });
  const pentest = el("input", { id: "local-pentest", value: status.local.pentest_model || "" });
  const enabled = el("input", { id: "local-enabled", type: "checkbox" });
  enabled.checked = !!status.local.enabled;
  box.append(el("form", { class: "stack card", onsubmit: async (event) => {
    event.preventDefault();
    config = await api("/api/config", { method: "PUT", body: JSON.stringify({
      local_enabled: enabled.checked,
      local_coding_model: coding.value,
      local_reverse_model: reverse.value,
      local_pentest_model: pentest.value,
    }) });
    alert(t("local.saved"));
  } }, [
    el("h3", {}, [t("local.edit")]),
    el("label", { class: "row" }, [enabled, t("local.enabled")]),
    el("label", {}, [t("local.role.coding"), coding]),
    el("label", {}, [t("local.role.reverse"), reverse]),
    el("label", {}, [t("local.role.pentest"), pentest]),
    el("button", { class: "ghost", type: "submit" }, [t("settings.save")]),
  ]));
}

async function startLocalSetup(log, confirmed, includeReasoning, includeSecurity) {
  if (!confirmed) {
    log.replaceChildren(el("div", { class: "banner" }, [t("local.need_confirm")]));
    return;
  }
  const created = await api("/api/local/setup", {
    method: "POST",
    body: JSON.stringify({ confirmed: true, include_reasoning: includeReasoning, include_security: includeSecurity }),
  });
  pollTimer = setInterval(async () => {
    const job = await api(`/api/local/jobs/${created.id}`);
    log.replaceChildren();
    if (!job.events.length) log.append(el("div", { class: "event" }, [t("local.working")]));
    for (const event of job.events) {
      log.append(el("div", { class: "event" }, [`${event.model || ""} ${event.percent || 0}% ${event.status || ""}`]));
    }
    if (job.status !== "running") {
      clearInterval(pollTimer);
      pollTimer = null;
      log.append(el("div", { class: job.status === "done" ? "event final" : "banner" }, [job.error || t("local.ready")]));
    }
  }, 600);
}

async function renderSettings() {
  main.replaceChildren();
  config = await api("/api/config");
  const preset = el("select", { id: "set-preset" });
  for (const item of providers) {
    const option = el("option", { value: item.id }, [`${item.label}（${item.id}）`]);
    if (item.id === config.provider.preset) option.selected = true;
    preset.append(option);
  }
  const model = el("input", { id: "set-model", value: config.provider.model });
  const base = el("input", { id: "set-base", value: config.provider.base_url });
  const mode = el("select", { id: "set-mode" }, [
    el("option", { value: "confirm" }, [t("settings.mode_confirm")]),
    el("option", { value: "auto" }, [t("settings.mode_auto")]),
  ]);
  mode.value = config.safety.mode;
  const scope = el("select", { id: "set-scope" }, [
    el("option", { value: "workspace" }, [t("settings.scope_workspace")]),
    el("option", { value: "machine" }, [t("settings.scope_machine")]),
  ]);
  scope.value = config.safety.file_scope;
  const key = el("input", { id: "set-key", type: "password", placeholder: t("settings.key_ph") });
  const sandbox = el("select", { id: "set-sandbox" }, [
    el("option", { value: "auto" }, [t("settings.sandbox_auto")]),
    el("option", { value: "docker" }, [t("settings.sandbox_docker")]),
    el("option", { value: "windows-sandbox" }, [t("settings.sandbox_windows")]),
    el("option", { value: "none" }, [t("settings.sandbox_none")]),
  ]);
  sandbox.value = config.sandbox.backend;
  const planning = el("select", { id: "set-plan" }, [
    el("option", { value: "true" }, [t("settings.plan_on")]),
    el("option", { value: "false" }, [t("settings.plan_off")]),
  ]);
  planning.value = config.planning.enabled ? "true" : "false";
  const routing = el("select", { id: "set-route" }, [
    el("option", { value: "false" }, [t("settings.routing_off")]),
    el("option", { value: "true" }, [t("settings.routing_on")]),
  ]);
  routing.value = config.routing.enabled ? "true" : "false";
  const cheap = el("input", { id: "set-cheap", value: config.routing.cheap.model, placeholder: t("settings.cheap") });
  const strong = el("input", { id: "set-strong", value: config.routing.strong.model, placeholder: t("settings.strong") });
  const updateUrl = el("input", { id: "set-update", value: config.update.manifest_url, placeholder: t("settings.update_ph") });
  const localOn = el("input", { id: "set-local", type: "checkbox" });
  localOn.checked = !!(config.local && config.local.enabled);
  const localCoding = el("input", { id: "set-local-coding", value: (config.local && config.local.coding_model) || "", placeholder: "qwen2.5-coder:7b" });
  const localReverse = el("input", { id: "set-local-reverse", value: (config.local && config.local.reverse_model) || "", placeholder: "deepseek-coder-v2:16b" });
  const localPentest = el("input", { id: "set-local-pentest", value: (config.local && config.local.pentest_model) || "", placeholder: "whiterabbitneo" });
  const lang = el("select", { id: "set-lang" }, [
    el("option", { value: "zh-CN" }, [t("lang.zh")]),
    el("option", { value: "en-US" }, [t("lang.en")]),
  ]);
  lang.value = language;
  const hint = el("p", { class: "muted", id: "preset-hint" }, []);
  preset.addEventListener("change", () => {
    const item = providers.find((row) => row.id === preset.value);
    if (!item) return;
    model.value = item.model;
    base.value = item.base_url;
    hint.textContent = `${item.hint} ${t("settings.env", { name: item.api_key_env })}`;
  });
  preset.dispatchEvent(new Event("change"));
  main.append(
    el("h2", {}, [t("settings.title")]),
    el("p", { class: "lead" }, [t("settings.lead")]),
    el("div", { class: "stack card" }, [
      el("label", {}, [t("settings.provider"), preset]),
      hint,
      el("label", {}, [t("settings.model"), model]),
      el("label", {}, [t("settings.base"), base]),
      el("label", {}, [t("settings.safety"), mode]),
      el("label", {}, [t("settings.scope"), scope]),
      el("label", {}, [t("settings.sandbox"), sandbox]),
      el("label", {}, [t("settings.plan"), planning]),
      el("label", {}, [t("settings.routing"), routing]),
      el("label", {}, [t("settings.cheap"), cheap]),
      el("label", {}, [t("settings.strong"), strong]),
      el("label", {}, [t("settings.update"), updateUrl]),
      el("label", { class: "row" }, [localOn, t("local.enabled")]),
      el("label", {}, [t("local.role.coding"), localCoding]),
      el("label", {}, [t("local.role.reverse"), localReverse]),
      el("label", {}, [t("local.role.pentest"), localPentest]),
      el("label", {}, [t("settings.language"), lang]),
      el("button", { class: "primary", type: "button", onclick: saveSettings }, [t("settings.save")]),
    ]),
    el("div", { class: "stack card" }, [
      el("h3", {}, [t("settings.key")]),
      key,
      el("button", { class: "ghost", type: "button", onclick: saveKey }, [t("settings.key_save")]),
    ]),
  );
}

async function saveSettings() {
  try {
    config = await api("/api/config", {
      method: "PUT",
      body: JSON.stringify({
        preset: document.querySelector("#set-preset").value,
        model: document.querySelector("#set-model").value,
        base_url: document.querySelector("#set-base").value,
        safety_mode: document.querySelector("#set-mode").value,
        file_scope: document.querySelector("#set-scope").value,
        sandbox_backend: document.querySelector("#set-sandbox").value,
        planning_enabled: document.querySelector("#set-plan").value === "true",
        routing_enabled: document.querySelector("#set-route").value === "true",
        cheap_model: document.querySelector("#set-cheap").value,
        strong_model: document.querySelector("#set-strong").value,
        update_url: document.querySelector("#set-update").value,
        language: document.querySelector("#set-lang").value,
        local_enabled: document.querySelector("#set-local").checked,
        local_coding_model: document.querySelector("#set-local-coding").value,
        local_reverse_model: document.querySelector("#set-local-reverse").value,
        local_pentest_model: document.querySelector("#set-local-pentest").value,
      }),
    });
    language = config.language || language;
    await loadMeta();
    setView("settings");
    alert(t("settings.saved"));
  } catch (error) {
    alert(error.message);
  }
}

async function saveKey() {
  try {
    await api("/api/config/key", {
      method: "POST",
      body: JSON.stringify({
        api_key: document.querySelector("#set-key").value,
        preset: document.querySelector("#set-preset").value,
      }),
    });
    document.querySelector("#set-key").value = "";
    alert(t("settings.key_saved"));
  } catch (error) {
    alert(error.message);
  }
}

function chartBlock(title, rows) {
  const max = Math.max(0.000001, ...rows.map((row) => Number(row.cost) || 0));
  const box = el("div", { class: "chart" }, [el("h3", {}, [title])]);
  if (!rows.length) {
    box.append(el("div", { class: "empty" }, [t("cost.empty")]));
    return box;
  }
  for (const row of rows) {
    const cost = Number(row.cost) || 0;
    const width = Math.max(2, Math.round((cost / max) * 100));
    const tokens = (row.input_tokens || row.output_tokens)
      ? t("cost.tokens", { input: row.input_tokens || 0, output: row.output_tokens || 0 })
      : "";
    box.append(el("div", { class: "bar-row" }, [
      el("span", {}, [row.name || t("cost.unlabeled")]),
      el("div", { class: "bar", style: `width:${width}%` }),
      el("span", {}, [cost.toFixed(4) + tokens]),
    ]));
  }
  return box;
}

async function renderKnowledge() {
  main.replaceChildren();
  main.append(
    el("h2", {}, [t("knowledge.title")]),
    el("p", { class: "lead" }, [t("knowledge.lead")]),
  );
  const query = el("input", { id: "kb-query", placeholder: t("knowledge.search_ph") });
  const hits = el("div");
  const overviewBox = el("div", { class: "card" });
  async function loadOverview() {
    const data = await api("/api/knowledge");
    overviewBox.replaceChildren(
      el("strong", {}, [data.ready ? t("knowledge.ready", { count: data.files }) : t("knowledge.empty")]),
      el("p", { class: "muted" }, [t("knowledge.stats", data)]),
    );
    if (data.tree && data.tree.length) {
      overviewBox.append(el("p", {}, [data.tree.map((item) => `${item.name}（${item.files}）`).join("，")]));
    }
  }
  async function runSearch() {
    const data = await api(`/api/knowledge/search?q=${encodeURIComponent(query.value)}`);
    hits.replaceChildren();
    if (!data.hits.length) {
      hits.append(el("div", { class: "empty" }, [t("knowledge.no_hit")]));
      return;
    }
    for (const hit of data.hits) {
      const where = hit.line ? `${hit.path}:${hit.line}` : hit.path;
      hits.append(el("article", { class: "card" }, [
        el("strong", {}, [`${hit.kind} ${hit.symbol}`.trim() || hit.path]),
        el("div", { class: "muted" }, [where]),
        el("p", {}, [hit.summary || ""]),
      ]));
    }
  }
  async function rebuild(full) {
    const data = await api(`/api/knowledge/rebuild?full=${full ? "true" : "false"}`, { method: "POST", body: "{}" });
    await loadOverview();
    alert(t("knowledge.alert", data));
  }
  main.append(
    el("div", { class: "row" }, [
      query,
      el("button", { class: "ghost", type: "button", onclick: runSearch }, [t("knowledge.search")]),
      el("button", { class: "primary", type: "button", onclick: () => rebuild(false) }, [t("knowledge.refresh")]),
      el("button", { class: "ghost", type: "button", onclick: () => rebuild(true) }, [t("knowledge.rebuild")]),
    ]),
    overviewBox,
    hits,
  );
  try {
    await loadOverview();
  } catch (error) {
    overviewBox.replaceChildren(el("div", { class: "banner" }, [error.message]));
  }
}

async function renderCosts() {
  main.replaceChildren();
  main.append(
    el("h2", {}, [t("cost.title")]),
    el("p", { class: "lead" }, [t("cost.lead")]),
  );
  const box = el("div");
  main.append(box);
  let summary;
  try {
    summary = await api("/api/costs/summary");
  } catch (error) {
    box.append(el("div", { class: "banner" }, [error.message]));
    return;
  }
  const limit = el("input", { id: "budget-limit", type: "number", min: "0", step: "0.01", value: String(summary.limit ?? 0) });
  const warn = el("input", { id: "budget-warn", type: "number", min: "0", max: "1", step: "0.05", value: String(config?.budget?.warn_ratio ?? 0.8) });
  const stop = el("input", { id: "budget-stop", type: "checkbox" });
  if (config?.budget?.hard_stop !== false) stop.checked = true;
  const message = el("p", { class: "muted" }, [summary.warning || ""]);
  box.append(
    el("p", {}, [t("cost.summary", { month: summary.month, spent: Number(summary.spent || 0).toFixed(4), limit: Number(summary.limit || 0).toFixed(4) })]),
    chartBlock(t("cost.day"), summary.by_day || []),
    chartBlock(t("cost.model"), summary.by_model || []),
    chartBlock(t("cost.provider"), summary.by_provider || []),
    chartBlock(t("cost.role"), summary.by_role || []),
    el("form", { class: "stack", onsubmit: async (event) => {
      event.preventDefault();
      try {
        const saved = await api("/api/budget", {
          method: "PUT",
          body: JSON.stringify({
            monthly_limit: Number(limit.value || 0),
            warn_ratio: Number(warn.value || 0.8),
            hard_stop: stop.checked,
          }),
        });
        config.budget = saved;
        message.textContent = t("cost.saved");
      } catch (error) {
        message.textContent = error.message;
      }
    } }, [
      el("label", {}, [t("cost.limit"), limit]),
      el("label", {}, [t("cost.warn"), warn]),
      el("label", { class: "row" }, [stop, t("cost.stop")]),
      el("button", { class: "primary", type: "submit" }, [t("cost.save")]),
      message,
    ]),
  );
}

async function renderMaintain() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("maintain.title")]), el("p", { class: "lead" }, [t("maintain.lead")]));
  const box = el("div");
  main.append(box);
  const [tasks, costs, watch, updateInfo, maintain] = await Promise.all([
    api("/api/checkpoints"),
    api("/api/costs"),
    api("/api/watch"),
    api("/api/update").catch((error) => ({ ok: false, error: error.message })),
    api("/api/memory/maintain"),
  ]);
  const taskList = el("div");
  if (!tasks.tasks.length) taskList.append(el("div", { class: "empty" }, [t("maintain.no_tasks")]));
  for (const task of tasks.tasks) {
    taskList.append(el("article", { class: "card" }, [
      el("strong", {}, [task.prompt || task.id]),
      el("div", { class: "muted" }, [t("maintain.steps", { id: task.id, status: statusText(task.status), steps: task.steps })]),
      el("button", { class: "ghost", type: "button", onclick: () => resumeTask(task.id) }, [t("maintain.resume")]),
    ]));
  }
  const dupes = el("div");
  if (!maintain.duplicates.length && !maintain.stale.length) dupes.append(el("div", { class: "empty" }, [t("maintain.no_dupes")]));
  for (const pair of maintain.duplicates) {
    dupes.append(el("article", { class: "card" }, [
      el("div", {}, [t("maintain.similar", { keep: pair.keep.title, drop: pair.drop.title, score: pair.score })]),
      el("button", { class: "primary", type: "button", onclick: () => maintainAction({ action: "merge", keep_id: pair.keep.id, drop_id: pair.drop.id }) }, [t("maintain.merge")]),
    ]));
  }
  for (const item of maintain.stale) {
    dupes.append(el("article", { class: "card" }, [
      el("div", {}, [t("maintain.stale", { title: item.title })]),
      el("button", { class: "danger", type: "button", onclick: () => maintainAction({ action: "expire", ids: [item.id] }) }, [t("maintain.expire")]),
    ]));
  }
  if (maintain.backups.length) {
    dupes.append(el("button", { class: "ghost", type: "button", onclick: () => maintainAction({ action: "undo", backup: maintain.backups[0] }) }, [t("maintain.undo")]));
  }
  box.append(
    el("h3", {}, [t("maintain.tasks")]),
    taskList,
    el("h3", {}, [t("maintain.costs")]),
    el("p", {}, [t("maintain.total", { total: costs.total })]),
    el("h3", {}, [t("maintain.servers")]),
    el("p", {}, [watch.alerts && watch.alerts.length ? watch.alerts.join("；") : t("maintain.no_watch")]),
    el("button", { class: "ghost", type: "button", onclick: runWatch }, [t("maintain.watch_now")]),
    el("h3", {}, [t("maintain.update")]),
    el("p", {}, [updateInfo.error || (updateInfo.newer ? t("maintain.update_new", { version: updateInfo.version }) : t("maintain.update_current", { version: updateInfo.current || "" }))]),
    el("h3", {}, [t("maintain.memory")]),
    dupes,
  );
}

async function resumeTask(id) {
  const created = await api(`/api/checkpoints/${id}/resume`, { method: "POST", body: "{}" });
  taskId = created.id;
  liveTask = { status: "running", events: [], error: "" };
  setView("chat");
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(() => refreshTask(), 500);
}

async function runWatch() {
  const report = await api("/api/watch/run", { method: "POST", body: "{}" });
  alert(report.alerts && report.alerts.length ? report.alerts.join("\n") : t("maintain.watch_ok"));
  renderMaintain();
}

async function maintainAction(body) {
  await api("/api/memory/maintain", { method: "POST", body: JSON.stringify(body) });
  renderMaintain();
}

async function renderAudit() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("audit.title")]), el("p", { class: "lead" }, [t("audit.lead")]));
  const data = await api("/api/audit");
  if (!data.events.length) {
    main.append(el("div", { class: "empty" }, [t("audit.empty")]));
    return;
  }
  for (const event of data.events) {
    main.append(el("article", { class: "card" }, [
      el("strong", {}, [`${event.tool} · ${event.ok ? t("audit.ok") : t("audit.fail")} · ${t({ safe: "risk.level.safe", dangerous: "risk.level.dangerous", hard_deny: "risk.level.hard_deny" }[event.risk] || "risk.level.safe")}`]),
      el("div", { class: "muted" }, [event.ts]),
      el("pre", {}, [event.summary || ""]),
    ]));
  }
}

async function renderDeploy() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("deploy.title")]), el("p", { class: "lead" }, [t("deploy.lead")]));
  const appName = el("input", { placeholder: t("deploy.app_ph") });
  const server = el("input", { placeholder: t("deploy.server_ph") });
  const domain = el("input", { placeholder: t("deploy.domain_ph") });
  const email = el("input", { placeholder: t("deploy.email_ph") });
  const box = el("div");
  async function preview() {
    const plan = await api("/api/deploy/preview", { method: "POST", body: JSON.stringify({ app: appName.value.trim(), server: server.value.trim(), domain: domain.value.trim(), email: email.value.trim() }) });
    box.replaceChildren(el("pre", {}, [JSON.stringify(plan, null, 2)]));
    return plan;
  }
  main.append(
    el("div", { class: "stack card" }, [appName, server, domain, email, el("div", { class: "row" }, [
      el("button", { class: "ghost", type: "button", onclick: () => preview().catch((error) => box.replaceChildren(el("div", { class: "banner" }, [error.message]))) }, [t("deploy.preview")]),
      el("button", { class: "primary", type: "button", onclick: async () => {
        const plan = await preview();
        if (!plan.needs_confirm) return;
        if (!window.confirm(t("deploy.confirm"))) return;
        const done = await api("/api/deploy/apply", { method: "POST", body: JSON.stringify({ app: appName.value.trim(), server: server.value.trim(), domain: domain.value.trim(), email: email.value.trim(), confirmed: true }) });
        box.replaceChildren(el("pre", {}, [JSON.stringify(done, null, 2)]));
      } }, [t("deploy.apply")]),
      el("button", { class: "danger", type: "button", onclick: async () => {
        const plan = await api("/api/deploy/rollback", { method: "POST", body: JSON.stringify({ app: appName.value.trim(), server: server.value.trim(), confirmed: false }) });
        if (!plan.needs_confirm || !window.confirm(t("deploy.rollback_confirm", { command: plan.command || "" }))) {
          box.replaceChildren(el("pre", {}, [JSON.stringify(plan, null, 2)]));
          return;
        }
        const done = await api("/api/deploy/rollback", { method: "POST", body: JSON.stringify({ app: appName.value.trim(), server: server.value.trim(), confirmed: true }) });
        box.replaceChildren(el("pre", {}, [JSON.stringify(done, null, 2)]));
      } }, [t("deploy.rollback")]),
    ])]),
    box,
  );
}

async function renderSchedule() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("schedule.title")]), el("p", { class: "lead" }, [t("schedule.lead")]));
  const data = await api("/api/schedules");
  const list = el("div");
  if (!data.jobs.length) list.append(el("div", { class: "empty" }, [t("schedule.empty")]));
  for (const job of data.jobs) {
    list.append(el("article", { class: "card" }, [
      el("strong", {}, [`${job.name} · ${job.kind} · ${job.cron}`]),
      el("div", { class: "muted" }, [job.prompt || job.remote_path || ""]),
      el("button", { class: "ghost", type: "button", onclick: async () => { await api(`/api/schedules/${job.id}`, { method: "DELETE" }); renderSchedule(); } }, [t("schedule.remove")]),
    ]));
  }
  const name = el("input", { placeholder: t("schedule.name_ph") });
  const kind = el("select", {}, [
    el("option", { value: "backup" }, [t("schedule.kind.backup")]),
    el("option", { value: "audit" }, [t("schedule.kind.audit")]),
    el("option", { value: "prompt" }, [t("schedule.kind.prompt")]),
  ]);
  const cron = el("input", { placeholder: "0 3 * * *", value: "0 3 * * *" });
  const server = el("input", { placeholder: t("schedule.server_ph") });
  const prompt = el("textarea", { placeholder: t("schedule.prompt_ph") });
  const history = await api("/api/schedules/history");
  const past = el("div");
  for (const row of history.history || []) {
    past.append(el("article", { class: "card" }, [
      el("strong", {}, [`${row.name} · ${row.ok ? "OK" : "FAIL"}`]),
      el("div", {}, [row.summary || ""]),
      el("div", { class: "muted" }, [row.ts || ""]),
    ]));
  }
  main.append(
    list,
    el("div", { class: "stack card" }, [
      name, kind, cron, server, prompt,
      el("button", { class: "primary", type: "button", onclick: async () => {
        await api("/api/schedules", { method: "POST", body: JSON.stringify({ name: name.value.trim(), kind: kind.value, cron: cron.value.trim(), server: server.value.trim(), prompt: prompt.value.trim(), channels: ["gui", "tray", "telegram", "qq", "wecom"] }) });
        renderSchedule();
      } }, [t("schedule.add")]),
    ]),
    el("h3", {}, [t("schedule.history")]),
    past,
    el("button", { class: "ghost", type: "button", onclick: async () => {
      const plan = await api("/api/schedules/register", { method: "POST", body: JSON.stringify({ confirmed: false }) });
      if (!window.confirm(t("schedule.register_confirm"))) return;
      const done = await api("/api/schedules/register", { method: "POST", body: JSON.stringify({ confirmed: true }) });
      alert(done.error || (plan.argv || []).join(" "));
    } }, [t("schedule.register")]),
  );
}

async function renderReview() {
  main.replaceChildren();
  main.append(el("h2", {}, [t("review.title")]), el("p", { class: "lead" }, [t("review.lead")]));
  const box = el("div");
  main.append(box, el("div", { class: "row" }, [
    el("button", { class: "primary", type: "button", onclick: async () => {
      const report = await api("/api/review", { method: "POST", body: JSON.stringify({ use_model: true }) });
      box.replaceChildren();
      if (report.empty) box.append(el("div", { class: "empty" }, [t("review.empty")]));
      for (const item of report.findings || []) {
        box.append(el("article", { class: "card" }, [
          el("strong", { class: "sev-" + item.severity }, [`${item.severity} · ${item.source} · ${item.title}`]),
          el("div", { class: "muted" }, [`${item.file || ""}${item.line ? ":" + item.line : ""}`]),
          el("div", {}, [item.detail || ""]),
        ]));
      }
      if (report.missing_tools && report.missing_tools.length) {
        box.append(el("p", { class: "muted" }, [t("review.missing", { tools: report.missing_tools.join(", ") })]));
      }
    } }, [t("review.run")]),
    el("button", { class: "ghost", type: "button", onclick: async () => {
      const plan = await api("/api/review/hook", { method: "POST", body: JSON.stringify({ confirmed: false }) });
      if (!plan.needs_confirm || !window.confirm(t("review.hook_confirm"))) return;
      const done = await api("/api/review/hook", { method: "POST", body: JSON.stringify({ confirmed: true }) });
      alert(done.error || done.path || "");
    } }, [t("review.hook")]),
  ]));
}

function dismissSplash() {
  const splash = document.querySelector("#splash");
  if (!splash) return;
  window.setTimeout(() => {
    splash.classList.add("hide");
    window.setTimeout(() => splash.remove(), 400);
  }, 1200);
}

async function renderAbout() {
  const meta = await api("/api/meta");
  const checks = await api("/api/doctor");
  main.replaceChildren();
  main.append(
    el("img", { class: "about-logo", src: "/assets/logo-full.png", alt: t("splash.label") }),
    el("h2", {}, [meta.name_zh]),
    el("p", { class: "lead" }, [`${meta.name_en} ${meta.version} · ${t("about.author")} ${meta.author}`]),
    el("p", {}, [t("about.tagline")]),
    el("p", { class: "muted" }, [meta.copyright]),
  );
  const table = el("table");
  for (const row of checks.checks) {
    table.append(el("tr", {}, [
      el("td", {}, [row.name]),
      el("td", {}, [row.ok ? t("about.pass") : t("about.needs")]),
      el("td", {}, [String(row.detail)]),
    ]));
  }
  main.append(el("h3", {}, [t("about.env")]), table);
  main.append(el("p", { class: "note" }, [t("about.note")]));
}

document.querySelector("#theme-toggle").addEventListener("click", () => {
  applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light", true);
});
document.querySelector("#new-chat").addEventListener("click", async () => {
  const created = await api("/api/conversations", { method: "POST", body: "{}" });
  activeConv = created.id;
  taskId = null;
  liveTask = null;
  await loadConversations();
  setView("chat");
});
document.querySelector("#conv-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadConversations().catch(() => {}), 200);
});
document.querySelector("#brand-home").addEventListener("click", () => setView("chat"));
document.querySelector("#sidebar-toggle").addEventListener("click", () => document.body.classList.toggle("nav-open"));
document.querySelector("#backdrop").addEventListener("click", () => document.body.classList.remove("nav-open"));

loadMeta().then(() => {
  setView("chat");
  dismissSplash();
}).catch((error) => {
  dismissSplash();
  const offline = catalogs["zh-CN"]["chat.offline"]
    ? t("chat.offline", { message: error.message })
    : `控制台没有连上本地服务：${error.message}`;
  main.replaceChildren(el("div", { class: "banner" }, [offline]));
});
