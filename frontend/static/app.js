/* Фронтенд: отправка ссылки, чтение SSE-потока, вывод лога и результата. */

const form = document.getElementById("analyzeForm");
const urlInput = document.getElementById("urlInput");
const analyzeBtn = document.getElementById("analyzeBtn");
const statusLine = document.getElementById("statusLine");
const logSection = document.getElementById("logSection");
const logEl = document.getElementById("log");
const resultSection = document.getElementById("resultSection");
const resultEl = document.getElementById("result");
const downloadBtn = document.getElementById("downloadBtn");

let busy = false;
let lastMarkdown = "";

downloadBtn.addEventListener("click", () => {
  if (!lastMarkdown) return;
  let host = "site";
  try {
    host = new URL(urlInput.value.trim().match(/^https?:\/\//) ? urlInput.value.trim() : "https://" + urlInput.value.trim()).hostname;
  } catch (_) { /* не URL — имя по умолчанию */ }
  const blob = new Blob([lastMarkdown], { type: "text/markdown;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `seo-yadro-${host}.md`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
});

form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  analyze();
});

async function analyze() {
  const url = urlInput.value.trim();
  if (!url) return;

  busy = true;
  analyzeBtn.disabled = true;
  analyzeBtn.textContent = "Анализирую...";

  logEl.innerHTML = "";
  logSection.classList.remove("hidden");
  resultSection.classList.add("hidden");
  resultEl.innerHTML = "";
  lastMarkdown = "";
  removeAll(".error");
  setStatus("Работаю, это займёт пару минут...");

  try {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    if (!resp.ok || !resp.body) {
      let detail = `Ошибка HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        if (err.detail) detail = err.detail;
      } catch (_) { /* тело ответа не JSON */ }
      showError(detail);
      return;
    }

    // Читаем SSE-поток: события разделены пустой строкой, данные в строках "data: ..."
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const chunks = buffer.split("\n\n");
      buffer = chunks.pop();
      for (const chunk of chunks) {
        const dataLine = chunk.split("\n").find((l) => l.startsWith("data: "));
        if (!dataLine) continue;
        handleEvent(JSON.parse(dataLine.slice(6)));
      }
    }
  } catch (err) {
    showError("Соединение прервано: " + err.message);
  } finally {
    finish();
  }
}

function handleEvent(ev) {
  switch (ev.type) {
    case "log":
      appendLog(ev.message);
      break;

    case "step_start":
      setStatus(`Шаг ${ev.index} из ${ev.total}: ${ev.title}`);
      break;

    case "step_done": {
      appendLog(`\n— Шаг ${ev.index}/${ev.total}: ${ev.title} —`, "step-title");
      addStepResult(ev.index, ev.total, ev.title, ev.text);
      break;
    }

    case "final":
      setStatus("Готово! SEO-ядро собрано.");
      lastMarkdown = ev.text;
      resultEl.innerHTML = renderMarkdown(ev.text);
      resultSection.classList.remove("hidden");
      break;

    case "error":
      showError(ev.message);
      break;

    case "done":
      break;
  }
}

function finish() {
  busy = false;
  analyzeBtn.disabled = false;
  analyzeBtn.textContent = "Анализировать";
}

// ---------- отрисовка ----------

function appendLog(text, cls = "fade") {
  const line = document.createElement("div");
  if (cls) line.className = cls;
  line.textContent = text;
  logEl.appendChild(line);
  logEl.scrollTop = logEl.scrollHeight;
}

function addStepResult(index, total, title, text) {
  const block = document.createElement("details");
  block.className = "fade";
  block.open = index === total; // последний шаг развернём, остальные в свёрнутом виде

  const summary = document.createElement("summary");
  summary.textContent = `▶ Результат шага ${index}/${total}: ${title}`;
  block.appendChild(summary);

  const body = document.createElement("div");
  body.innerHTML = renderMarkdown(text); // шаги тоже бывают с таблицами — рендерим как финал
  body.style.marginTop = "6px";
  body.classList.add("step-body");
  block.appendChild(body);

  logEl.appendChild(block);
  logEl.scrollTop = logEl.scrollHeight;
}

// Рендер markdown в HTML: заголовки, списки, таблицы, жирный текст, inline-код.
// HTML из текста модели экранируется — внутрь страницы попадает только наша разметка.
function renderMarkdown(md) {
  const escape = (s) =>
    s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inline = (s) =>
    s
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  const lines = escape(md).split("\n");
  let html = "";
  let inList = false;
  let table = null; // { rows: string[][], header: boolean }

  const closeList = () => {
    if (inList) { html += "</ul>"; inList = false; }
  };
  const closeTable = () => {
    if (!table) return;
    const head = table.header ? table.rows[0] : null;
    const body = table.header ? table.rows.slice(1) : table.rows;
    html += "<table>";
    if (head) {
      html += "<thead><tr>" + head.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead>";
    }
    html += "<tbody>" + body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("") + "</tbody>";
    html += "</table>";
    table = null;
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();

    // Таблицы: строки, начинающиеся с |; ряд из дефисов/двоеточий — разделитель заголовка
    if (/^\|/.test(line)) {
      const cells = line.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const isSeparator = cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
      if (isSeparator) {
        if (table) table.header = true;
        continue;
      }
      if (!table) table = { rows: [], header: false };
      table.rows.push(cells);
      continue;
    }
    closeTable();

    if (!line) { closeList(); continue; }

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      closeList();
      const level = Math.min(heading[1].length + 1, 6);
      html += `<h${level}>${inline(heading[2])}</h${level}>`;
      continue;
    }

    if (/^([-*•]|\d+[.)])\s+/.test(line)) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inline(line.replace(/^([-*•]|\d+[.)])\s+/, ""))}</li>`;
      continue;
    }

    closeList();
    html += `<p>${inline(line)}</p>`;
  }
  closeTable();
  closeList();

  return html;
}

function setStatus(text) {
  statusLine.textContent = text;
  statusLine.classList.remove("hidden");
}

function showError(message) {
  removeAll(".error");
  const err = document.createElement("div");
  err.className = "error";
  err.textContent = "⚠️ " + message;
  form.after(err);
  setStatus("");
}

function removeAll(selector) {
  document.querySelectorAll(selector).forEach((el) => el.remove());
}
