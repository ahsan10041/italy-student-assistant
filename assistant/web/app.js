const $ = id => document.getElementById(id);
const form = $("form"), input = $("question"), send = $("send"), thread = $("thread");
let history = [];
let busy = null;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function sourceLink(source, text) {
  const link = el("a", text);
  link.href = source.page ? `${source.url}#page=${source.page}` : source.url;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

const titled = source => source.page ? `${source.title}, page ${source.page}` : source.title;
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

function showChat(open) {
  document.body.classList.toggle("chat", open);
  $("intro").hidden = $("examples").hidden = open;
  input.placeholder = open ? "Ask a follow-up question" : "Type your question";
}

function resize() {
  input.style.height = "";
  if (input.value && input.scrollHeight > input.clientHeight) input.style.height = `${input.scrollHeight}px`;
}

function sourceItem(source) {
  const item = el("li");
  const body = el("div");
  const checked = new Date(source.fetched_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  body.append(sourceLink(source, titled(source)), el("small", `${source.publisher}, checked ${checked}`));
  for (const quote of source.quotes) {
    const block = el("blockquote");
    block.append(el("q", quote));
    body.append(block);
  }
  item.append(el("span", String(source.number), "number"), body);
  return item;
}

function traceItem(title, ...lines) {
  const item = el("li");
  item.append(el("b", title), ...lines.map(line => el("div", line)));
  return item;
}

function traceDetails(steps, answer) {
  const list = el("ol", "", "trace");
  let drafted = 0;
  for (const step of steps) {
    if (step.queries) list.append(traceItem("Searched in Italian and English", ...step.queries));
    if (step.passages) {
      const places = new Set(step.passages.map(p => `${p.publisher}: ${titled(p)}`));
      list.append(traceItem(`Read ${plural(step.passages.length, "passage")}`, ...places));
    }
    if ("drafted" in step) drafted = step.drafted;
  }
  const kept = answer.statements.length;
  if (drafted) {
    list.append(traceItem(
      "Checked every quote and number against the source",
      kept ? `${kept} of ${plural(drafted, "statement")} passed` : "Nothing passed, so there is no answer",
    ));
  }
  const details = el("details");
  details.append(el("summary", "How this answer was found"), list);
  return details;
}

function render(turn, answer, steps) {
  if (answer.definition) {
    turn.append(el("p", answer.definition), el("p", "General explanation, not quoted from a source.", "unsourced"));
  }
  if (answer.message) turn.append(el("p", answer.message));

  const items = new Map(answer.citations.map(source => [source.number, sourceItem(source)]));
  const cites = [];
  const mark = number => {
    items.forEach((item, key) => item.classList.toggle("on", key === number));
    cites.forEach(cite => cite.classList.toggle("on", cite.textContent === String(number)));
  };
  for (const statement of answer.statements) {
    const p = el("p", statement.text);
    for (const number of statement.citations) {
      const cite = el("button", String(number), "cite");
      cite.type = "button";
      cite.setAttribute("aria-label", `Show source ${number}`);
      cite.addEventListener("click", () => {
        mark(number);
        items.get(number).scrollIntoView({ block: "nearest" });
      });
      cites.push(cite);
      p.append(cite);
    }
    turn.append(p);
  }
  if (items.size) {
    const list = el("ol", "", "sources");
    list.setAttribute("aria-label", "Sources");
    list.append(...items.values());
    turn.append(list);
  }
  if (steps.length) turn.append(traceDetails(steps, answer));
}

async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const [name, data] = buffer.slice(0, end).split("\n");
      buffer = buffer.slice(end + 2);
      yield [name.slice(7), JSON.parse(data.slice(6))];
    }
  }
}

async function ask(question) {
  showChat(true);
  const turn = el("article");
  const status = el("p", "Understanding the question", "status");
  turn.append(el("h2", question), status);
  thread.append(turn);
  turn.scrollIntoView({ block: "start" });
  const request = busy = new AbortController();
  const steps = [];
  send.disabled = true;
  try {
    const response = await fetch("/api/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: history.slice(-6) }),
      signal: request.signal,
    });
    if (!response.ok) {
      const reply = await response.json().catch(() => ({}));
      throw new Error(typeof reply.detail === "string" ? reply.detail : "Please rephrase the question and try again.");
    }
    let answered = false;
    for await (const [name, data] of events(response)) {
      if (name === "error") throw new Error(data.message);
      if (name === "stage") {
        status.textContent = data.message;
        steps.push(data);
      }
      if (name === "answer") {
        answered = true;
        status.remove();
        render(turn, data, data.status === "out_of_scope" ? [] : steps);
        const text = [data.definition, ...data.statements.map(s => s.text), data.message].filter(Boolean).join(" ");
        history.push({ role: "user", content: question }, { role: "assistant", content: text.slice(0, 4000) });
      }
    }
    if (!answered) throw new Error("The connection closed before the answer arrived. Please try again.");
  } catch (error) {
    if (request.signal.aborted) return;
    status.textContent = error.message;
    status.className = "error";
  } finally {
    if (busy === request) {
      busy = null;
      send.disabled = false;
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || busy) return;
  input.value = "";
  resize();
  ask(question);
  if (matchMedia("(hover: hover)").matches) input.focus({ preventScroll: true });
});
input.addEventListener("input", resize);
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
$("examples").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button && !busy) ask(button.querySelector("span").textContent);
});
$("new").addEventListener("click", () => {
  busy?.abort();
  busy = null;
  send.disabled = false;
  history = [];
  thread.replaceChildren();
  showChat(false);
  input.focus();
});

fetch("/api/sources").then(r => r.ok ? r.json() : []).then(documents => {
  const groups = Map.groupBy(documents, d => d.publisher);
  for (const [publisher, entries] of groups) {
    $("library").append(el("h3", publisher), ...entries.map(d => sourceLink(d, d.title)));
  }
}).catch(() => {});
