// Keystone web chat. No framework: fetch, a small markdown renderer, and server-sent events.

const $ = (id) => document.getElementById(id);
const thread = $("thread"), scroller = $("scroll"), input = $("input"), send = $("send");
const state = { people: [], person: null, conversation: newId(), busy: false };

const ICONS = {
  gear: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  lock: '<svg viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  chevron: '<svg viewBox="0 0 24 24"><path d="M9 6l6 6-6 6"/></svg>',
};
const TOOL_LABEL = {
  list_measures: "Browsed the catalog", describe_measure: "Read a definition",
  query_measure: "Queried", search: "Searched",
};
const ROLE_COLOR = {
  analyst: "#0E7C66", finance: "#C2571A", project_manager: "#3B6FB6",
  purchasing: "#7A4FB0", sales: "#B5376A", engineering: "#8A6A12",
};

function newId() {
  return (crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random()));
}

// ------------------------------------------------------------------ markdown (small, safe subset)
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const isNumberish = (s) => /^[\s$€£(−-]*[\d.,]+\s*(%|[kKmMbB]|h|hrs|days)?\)?\s*$/.test(s);

function inline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
}

function md(src) {
  const lines = src.replace(/\r/g, "").split("\n");
  const out = [];
  let i = 0;
  const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const code = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
      i++;
      out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
    } else if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || "")) {
      const head = cells(line);
      i += 2;
      const body = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(cells(lines[i++]));
      const numeric = head.map((_, c) => body.length && body.every((r) => !r[c] || isNumberish(r[c])));
      out.push('<div class="table-wrap"><table><thead><tr>' +
        head.map((h, c) => `<th class="${numeric[c] ? "num" : ""}">${inline(h)}</th>`).join("") +
        "</tr></thead><tbody>" +
        body.map((r) => "<tr>" + head.map((_, c) => `<td class="${numeric[c] ? "num" : ""}">${inline(r[c] || "")}</td>`).join("") + "</tr>").join("") +
        "</tbody></table></div>");
    } else if (/^#{1,6}\s/.test(line)) {
      out.push(`<h4>${inline(line.replace(/^#+\s*/, ""))}</h4>`);
      i++;
    } else if (/^\s*[-*•]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items = [];
      while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/).test(lines[i])) {
        items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ""));
      }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>${items.map((t) => `<li>${inline(t)}</li>`).join("")}</${tag}>`);
    } else if (!line.trim()) {
      i++;
    } else {
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^(```|#{1,6}\s|\s*[-*•]\s+|\s*\d+[.)]\s+|\s*\|)/.test(lines[i])) {
        para.push(lines[i++]);
      }
      if (!para.length) para.push(lines[i++]);
      out.push(`<p>${para.map(inline).join("<br>")}</p>`);
    }
  }
  return out.join("");
}

// ------------------------------------------------------------------ page setup
async function boot() {
  const [about, people] = await Promise.all([
    fetch("/api/about").then((r) => r.json()),
    fetch("/api/people").then((r) => r.json()),
  ]);
  $("bannerTitle").textContent = about.title;
  $("bannerBody").textContent = about.lines.join(" ");
  $("bannerFine").textContent = about.disclaimer;
  if (!about.api_key) {
    $("notice").hidden = false;
    $("notice").textContent = "ANTHROPIC_API_KEY isn't set on the server, so questions can't be answered yet. " +
      "Set it, restart python -m web, and reload this page.";
  }
  state.people = people;
  const select = $("person");
  select.innerHTML = people.map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  const saved = localStorage.getItem("keystone.person");
  choose(people.find((p) => p.id === saved) || people.find((p) => p.id === "umesh") || people[0]);
  select.addEventListener("change", () => choose(state.people.find((p) => p.id === select.value), true));
}

function choose(person, announce = false) {
  state.person = person;
  $("person").value = person.id;
  try { localStorage.setItem("keystone.person", person.id); } catch (e) { /* private mode */ }
  const avatar = $("avatar");
  avatar.textContent = person.name.slice(0, 1).toUpperCase();
  avatar.style.background = ROLE_COLOR[person.role] || "var(--accent)";
  newChat(announce);
  if (window.KS && window.KS.personChanged) window.KS.personChanged();
}

function renderHero() {
  const p = state.person;
  $("roleCard").innerHTML =
    `<span>Role <strong>${esc(p.role.replace("_", " "))}</strong> · can query</span>` +
    p.models.map((m) => `<span class="tag yes">${esc(m.replace("_", " "))}</span>`).join("") +
    (p.sees_people ? '<span class="tag">people-level detail</span>' : "");
  $("suggestions").innerHTML = p.suggestions.map((s) =>
    `<button class="suggestion" type="button" data-q="${esc(s.text)}">${esc(s.text)}` +
    (s.off_limits ? `<small>${ICONS.lock} outside this role: watch it refuse</small>` : "") +
    "</button>").join("");
  for (const b of document.querySelectorAll(".suggestion")) b.addEventListener("click", () => ask(b.dataset.q));
}

function newChat() {
  if (state.busy) return;
  fetch("/api/reset", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user: state.person.id, conversation: state.conversation }) }).catch(() => {});
  state.conversation = newId();
  for (const el of [...thread.children]) if (el.id !== "hero") el.remove();
  $("hero").hidden = false;
  renderHero();
  input.focus();
}

// ------------------------------------------------------------------ messages
function addUser(text) {
  const el = document.createElement("div");
  el.className = "msg user";
  el.innerHTML = `<div class="bubble">${esc(text)}</div>`;
  thread.appendChild(el);
}

function addBot() {
  const el = document.createElement("div");
  el.className = "msg bot";
  el.innerHTML = '<img src="/static/keystone.svg" alt="" width="30" height="30">' +
    '<div class="body"><div class="steps"></div><div class="notes"></div>' +
    '<div class="answer"><div class="working"><i></i><i></i><i></i></div></div></div>';
  thread.appendChild(el);
  return {
    steps: el.querySelector(".steps"), notes: el.querySelector(".notes"),
    answer: el.querySelector(".answer"), body: el.querySelector(".body"),
  };
}

function stickToBottom(force = false) {
  const near = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 160;
  if (force || near) scroller.scrollTop = scroller.scrollHeight;
}

function fmt(v, column = "") {
  if (typeof v === "number" && /year/i.test(column)) return String(v);      // 2025, not 2,025
  if (typeof v === "number") return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return v === null || v === undefined ? "—" : String(v);
}

function howPanel(steps) {
  const queries = steps.filter((s) => s.tool === "query_measure" && s.status === "ok" && s.detail);
  const refused = steps.filter((s) => s.status === "refused");
  if (!queries.length && !refused.length) return "";
  const parts = queries.map((s) => {
    const d = s.detail, rows = d.rows || [];
    const table = '<div class="table-wrap"><table><thead><tr>' +
      d.columns.map((c) => `<th>${esc(c)}</th>`).join("") + "</tr></thead><tbody>" +
      rows.slice(0, 10).map((r) => "<tr>" + r.map((v, c) => `<td class="${typeof v === "number" ? "num" : ""}">${esc(fmt(v, d.columns[c]))}</td>`).join("") + "</tr>").join("") +
      "</tbody></table></div>";
    return `<div class="how-q"><h5>Certified ${d.measures.map((m) => `<span class="tag">${esc(m)}</span>`).join("")}</h5>` +
      `<pre class="sql">${esc(d.sql || "")}${d.params && d.params.length ? `\n-- params: ${esc(JSON.stringify(d.params))}` : ""}</pre>` +
      table + (d.row_count > 10 ? `<p class="more">Showing 10 of ${d.row_count} rows.</p>` : "") + "</div>";
  });
  for (const s of refused) parts.push(`<div class="how-q"><h5>Refused by the access policy</h5><p class="more">${esc(s.summary)}</p></div>`);
  const label = queries.length ? `${queries.length} certified ${queries.length === 1 ? "query" : "queries"}` : "access check";
  return `<details class="how"><summary>${ICONS.chevron} How I got this · ${label}</summary>` +
    `<div class="how-body">${parts.join("")}</div></details>`;
}

// ------------------------------------------------------------------ asking
async function ask(question) {
  question = question.trim();
  if (!question || state.busy) return;
  state.busy = true;
  send.disabled = true;
  $("hero").hidden = true;
  input.value = "";
  autosize();
  addUser(question);
  const bot = addBot();
  stickToBottom(true);

  let buffer = "";
  const showText = () => { bot.answer.innerHTML = md(buffer) || '<div class="working"><i></i><i></i><i></i></div>'; };
  const handlers = {
    step(d) {
      const chip = document.createElement("span");
      chip.className = `step ${d.status === "refused" ? "refused" : ""}`;
      const label = d.status === "refused" ? "Refused" : (TOOL_LABEL[d.tool] || d.tool);
      chip.innerHTML = `${d.status === "refused" ? ICONS.lock : ICONS.gear}${esc(label)}` +
        `<span>${esc(d.summary)}</span>`;
      chip.title = d.summary;
      bot.steps.appendChild(chip);
    },
    text(d) { buffer += d.t; showText(); },
    turn() {
      if (buffer.trim()) {
        const note = document.createElement("p");
        note.className = "note";
        note.textContent = buffer.trim();
        bot.notes.appendChild(note);
      }
      buffer = "";
      showText();
    },
    done(d) {
      bot.answer.innerHTML = md(d.text || buffer);
      bot.body.insertAdjacentHTML("beforeend", howPanel(d.steps) +
        `<p class="meta">${esc(d.model)} · ${d.steps.length} tool call${d.steps.length === 1 ? "" : "s"} · ` +
        `${d.tokens.toLocaleString()} tokens · audited as “web”</p>`);
    },
    error(d) { bot.answer.innerHTML = `<div class="error">${esc(d.message)}</div>`; },
  };

  try {
    const res = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user: state.person.id, message: question, conversation: state.conversation }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: res.statusText }));
      handlers.error({ message: err.error || "Request failed" });
    } else {
      const reader = res.body.getReader(), decoder = new TextDecoder();
      let pending = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        pending += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = pending.indexOf("\n\n")) >= 0) {
          const block = pending.slice(0, cut);
          pending = pending.slice(cut + 2);
          const kind = (block.match(/^event: (.+)$/m) || [])[1];
          const data = (block.match(/^data: (.*)$/m) || [])[1];
          if (kind && handlers[kind]) handlers[kind](JSON.parse(data || "{}"));
          stickToBottom();
        }
      }
    }
  } catch (e) {
    handlers.error({ message: "Couldn't reach the Keystone server. Is python -m web still running?" });
  } finally {
    state.busy = false;
    send.disabled = false;
    stickToBottom();
    input.focus();
  }
}

// ------------------------------------------------------------------ composer
function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
}
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    ask(input.value);
  }
});
$("composer").addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
$("newChat").addEventListener("click", () => newChat());

window.KS = { state, esc, md, ask, ICONS };

boot().catch(() => {
  $("notice").hidden = false;
  $("notice").textContent = "Couldn't load people from the warehouse. Is Postgres running (docker compose up -d)?";
});
