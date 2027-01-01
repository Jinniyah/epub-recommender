"use strict";
const token = document.querySelector('meta[name="launch-token"]').content;

// Asks the app for something, and says it in plain words if the app isn't there, or was started again since
async function reach(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error(`The app isn't running. Open ${document.body.dataset.start}, then use the new page it opens. What you typed is still here, so copy it first if you need it.`);
  }
  if (response.status === 403) throw new Error("The app was started again after this page was opened. Copy what you typed if you need it, then refresh the page.");
  return response;
}

// Every change goes through here, because the server refuses a POST without the launch token.
async function post(url, data = {}, signal = undefined) {
  const response = await reach(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Launch-Token": token },
    body: JSON.stringify(data),
    signal,
  });
  const reply = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(reply.error || "That didn't work. Refresh the page and try again.");
  return reply;
}

// The one message bar. `undo` puts back everything the action changed, and may say what it did.
const bar = document.getElementById("bar");
const undoButton = document.getElementById("undo");
let undoLast = null;
const panel = document.getElementById("panel");

function say(text, undo = null, more = "", button = "Undo") {
  const place = document.activeElement?.id;
  undoLast = undo;
  document.getElementById("more").innerHTML = more; // from the app itself, where every name is escaped
  if (place) document.getElementById(place)?.focus();
  undoButton.hidden = !undo;
  undoButton.textContent = button;
  undoButton.disabled = false;
  bar.hidden = false;
  document.getElementById("message").textContent = text;
  // The pressed button may be gone. Without this, the keyboard would start at the top of the page again
  if (!document.activeElement || document.activeElement === document.body) bar.focus();
}

undoButton.addEventListener("click", async () => {
  undoButton.disabled = true;
  try {
    say((await undoLast()) || "Undone.");
  } catch (error) {
    say(error.message, undoLast);
  }
});

document.getElementById("close-bar").addEventListener("click", () => { bar.hidden = true; });

// Loads this page again without leaving it, so the message bar and the keyboard's place stay.
async function refresh() {
  const place = document.activeElement?.id, open = [...document.querySelectorAll("main details[id][open]")].map((one) => one.id);
  const page = new DOMParser().parseFromString(await (await reach(location.href)).text(), "text/html");
  document.querySelector("main").replaceWith(page.querySelector("main"));
  for (const id of open) document.getElementById(id)?.setAttribute("open", "");
  if (place) document.getElementById(place)?.focus({ preventScroll: true });
}

// What the Undo button does, from what the server said: `undo` has an address and what to send there.
function undoing(undo) {
  return undo && (async () => {
    const back = await post(undo.url, undo.data);
    await refresh();
    return back.message;
  });
}

// Sends one change. The answer says where to go, or what to tell the reader, how to undo it and what else to ask.
// `swap` has new versions of parts of the page, by ID. Without it, the whole page is loaded again.
async function act(url, data, signal) {
  const before = new Set([...document.querySelectorAll(".card")].map((card) => card.id));
  try {
    const done = await post(url, data, signal);
    if (done.ask) {
      panel.innerHTML = done.ask; // from the app itself, where every name is escaped
      bar.hidden = true;
      if (!panel.open) panel.showModal();
      return;
    }
    if (done.go) {
      if (done.message) sessionStorage.setItem("said", JSON.stringify(done)); // the next page says it
      leaving = true;
      location.href = done.go;
      return;
    }
    const parts = Object.entries(done.swap ?? {});
    panel.close();
    if (done.stay) {
      // nothing on the page changed
    } else if (parts.length && parts.every(([id]) => document.getElementById(id))) {
      for (const [id, html] of parts) document.getElementById(id).outerHTML = html;
    } else {
      await refresh();
    }
    if (done.mark) for (const card of document.querySelectorAll(".card")) card.classList.toggle("new", !before.has(card.id));
    const undo = undoing(done.undo);
    say(done.message, undo, done.more);
    if (done.then) follow(done, undo);
    return true;
  } catch (error) {
    if (error.name !== "AbortError") complain(error.message);
    return false;
  }
}

// The second part of a change, such as asking the AI about a book that is saved already. It only speaks up if the bar is still about that
async function follow(done, undo) {
  let text;
  try {
    text = (await post(done.then.url)).message;
  } catch (error) {
    text = `${done.then.failed} ${error.message}`;
  }
  if (undoLast === undo) say(text, undo, done.more);
}

// Anything with data-post makes a change: a form when it's sent, a button when it's pressed, a group of choices when one is picked
document.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (event.target.dataset.go) {
    location.href = `${event.target.dataset.go}?${new URLSearchParams(new FormData(event.target))}`;
    return;
  }
  const button = event.submitter ?? event.target.querySelector("button:not([type=button])");
  if (button.dataset.busy) return;
  button.dataset.busy = "yes"; // a disabled button would lose the keyboard focus
  const stopping = "stop" in event.target.dataset ? new AbortController() : null;
  const stop = stopping && (async () => { stopping.abort(); return "Stopped. What you typed is still here."; });
  if (event.target.dataset.wait && !panel.open) say(event.target.dataset.wait, stop, "", "Stop");
  await act(event.target.dataset.post, { ...JSON.parse(event.target.dataset.with ?? "{}"), ...contents(event.target) }, stopping?.signal);
  delete button.dataset.busy;
});
document.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-post]");
  if (!button || button.dataset.busy) return;
  closeMenu(button.closest("details.menu"));
  button.dataset.busy = "yes";
  await act(button.dataset.post, JSON.parse(button.dataset.send));
  delete button.dataset.busy;
});

// The button of a list of ticks says how many there are
document.addEventListener("change", (event) => {
  const form = event.target.closest("form[data-count]"), button = form?.querySelector("button[data-many]");
  if (!button) return;
  const count = form.querySelectorAll(`input[name="${form.dataset.count}"]:checked`).length;
  button.textContent = count === 1 ? button.dataset.one : button.dataset.many.replace("{}", count);
});

// What a form holds. A box with a value of its own is one of a list, any other box is yes or no
function contents(form) {
  const data = Object.fromEntries(new FormData(form));
  for (const box of form.querySelectorAll("input[type=checkbox]")) {
    data[box.name] = box.hasAttribute("value")
      ? [...form.querySelectorAll(`input[name="${box.name}"]:checked`)].map((one) => one.value) : box.checked;
  }
  return data;
}

// A dropdown for the reading status. The arrow keys change it at once, so that only counts after Enter or leaving it
let typed = false;
async function choose(list) {
  if (list.value === list.dataset.now) return;
  const before = list.dataset.now;
  list.dataset.now = list.value; // so leaving it while this runs doesn't send it twice
  const done = await act(list.dataset.status, { ...JSON.parse(list.dataset.with), status: list.value });
  if (!done) list.value = list.dataset.now = before;
}
document.addEventListener("pointerdown", (event) => { if (event.target.closest("select[data-status]")) typed = false; });
document.addEventListener("keydown", (event) => {
  const list = event.target.closest("select[data-status]");
  if (!list) return;
  const waiting = typed && list.value !== list.dataset.now;
  if (event.key === "Enter" && waiting) {
    event.preventDefault();
    typed = false;
    choose(list);
  } else if (event.key === "Escape" && waiting) {
    list.value = list.dataset.now;
    say("Nothing was changed.");
  } else if (event.key === " " || event.key === "Enter" || event.altKey) {
    typed = false; // these open the list, and there a choice is only made with Enter or a click
  } else if (event.key !== "Tab" && event.key !== "Shift") {
    typed = true;
  }
});
document.addEventListener("change", (event) => {
  const list = event.target.closest("select[data-status]");
  if (!list) return;
  if (!typed) choose(list);
  else say(`Press Enter to choose “${list.selectedOptions[0].text}”, or Esc to leave it as it was.`);
});
document.addEventListener("focusout", (event) => {
  const list = event.target.closest?.("select[data-status]");
  if (!list || !typed) return;
  typed = false;
  choose(list);
});

// Going back keeps the place on the page and the way back from there. The link itself works too, such as in a new tab
document.addEventListener("click", (event) => {
  if (!event.target.closest("a[data-back]") || event.ctrlKey || event.shiftKey || event.metaKey || history.length < 2) return;
  event.preventDefault();
  history.back();
});

// "Show more" adds to this page instead of opening another, so the place and the way back stay
document.addEventListener("click", async (event) => {
  const link = event.target.closest("a[data-more]");
  if (!link || event.ctrlKey || event.shiftKey || event.metaKey) return;
  event.preventDefault();
  const here = new URL(link.href), first = here.hash.slice(1);
  here.hash = "";
  history.replaceState(null, "", here);
  await refresh();
  document.getElementById(first)?.focus();
});

// Home: an example goes into the box, where the reader can still change it
document.addEventListener("click", (event) => {
  const idea = event.target.closest("[data-idea]");
  if (!idea) return;
  const box = document.getElementById("ask");
  box.value = idea.textContent;
  box.focus();
});

// Dragging a book to its new place in a list. The arrow buttons do the same
let dragged = null;
function mark(name, item) {
  for (const old of document.querySelectorAll(`.order .${name}`)) old.classList.remove(name);
  item?.classList.add(name);
}
document.addEventListener("dragstart", (event) => {
  dragged = event.target.closest?.("[data-drag]");
  if (!dragged) return;
  event.dataTransfer.effectAllowed = "move";
  mark("dragged", dragged);
});
document.addEventListener("dragover", (event) => {
  const place = dragged && event.target.closest("[data-drag]");
  if (place) event.preventDefault(); // only then can it be dropped here
  if (dragged) mark("target", place === dragged ? null : place);
});
document.addEventListener("drop", (event) => {
  const place = dragged && event.target.closest("[data-drag]");
  if (!place) return;
  event.preventDefault();
  if (place !== dragged) act(`${place.closest("[data-list]").dataset.list}/${dragged.dataset.drag}/place`, { place: Number(place.dataset.place) });
});
document.addEventListener("dragend", () => {
  dragged = null;
  mark("dragged");
  mark("target");
});

// The one panel. The browser keeps Tab inside it, closes it with Esc and gives the focus back to where it was
document.addEventListener("click", async (event) => {
  if (event.target === panel || event.target.closest("[data-close]")) panel.close();
  const button = event.target.closest("button[data-open]");
  if (!button) return;
  closeMenu(button.closest("details.menu"));
  try {
    const response = await reach(button.dataset.open);
    if (!response.ok) throw new Error("That didn't open. Refresh the page and try again.");
    panel.innerHTML = await response.text(); // from the app itself, where every name is escaped
    panel.showModal();
  } catch (error) {
    say(error.message);
  }
});

// Behind an open panel the message bar can't be reached, so the panel shows what went wrong itself
function complain(text) {
  const place = panel.open && document.getElementById("panel-error");
  if (!place) return say(text);
  place.textContent = text;
  place.hidden = false;
}

// A menu closes with Esc, with a choice, or with a press elsewhere. The keyboard goes back to its button
function closeMenu(menu) {
  if (!menu?.open) return;
  const inside = menu.contains(document.activeElement);
  menu.open = false;
  if (inside) menu.querySelector("summary").focus();
}
document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll("details.menu[open]")) if (!menu.contains(event.target)) closeMenu(menu);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeMenu(document.querySelector("details.menu[open]"));
});
document.addEventListener("change", (event) => {
  const one = event.target.closest("input[data-switch]"); // on or off at once, without a button
  if (one) act(one.dataset.switch, { on: one.checked }).then((done) => { if (!done) one.checked = !one.checked; });
  const group = event.target.closest("fieldset[data-post]");
  if (group) act(group.dataset.post, { choices: { [event.target.name]: event.target.value } });
});
document.addEventListener("keydown", (event) => {
  if (event.target.matches("form[data-post] textarea:not([data-lines])") && event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    event.target.form.requestSubmit();
  }
});

// ---- Edit details. Each field knows its default, which is only put back on the page: it counts after Save
let leaving = false;
function boxes(field) {
  return [field.querySelector("[name]"), field.querySelector("[data-unsure]")];
}
function valueOf(field) {
  const [box, unsure] = boxes(field);
  return unsure?.checked ? "" : box.value;
}
function fill(field, value) {
  const [box, unsure] = boxes(field);
  box.value = value;
  if (unsure) box.disabled = unsure.checked = value === "";
}
function sync(field) {
  const changed = valueOf(field).replaceAll("\r\n", "\n").trim() !== field.dataset.default.replaceAll("\r\n", "\n").trim(), from = field.querySelector("[data-from]");
  from.textContent = changed ? "From you." : from.dataset.from;
  field.querySelector("[data-reset]").hidden = !changed;
}
async function syncRating(form) {
  const levels = Object.fromEntries([...form.querySelectorAll("[data-score]")].map((list) => [list.name, list.value]));
  if (!Object.keys(levels).length) return;
  try {
    const now = await post(form.dataset.rating, levels);
    document.getElementById("movie").textContent = now.rating;
    document.getElementById("movie-why").textContent = now.because;
  } catch (error) {
    say(error.message);
  }
}
document.addEventListener("input", (event) => {
  const field = event.target.closest(".detail-field"), unsure = event.target.matches("[data-unsure]");
  if (!field) return;
  if (unsure) boxes(field)[0].disabled = event.target.checked;
  sync(field);
  if (event.target.matches("[data-score]")) syncRating(event.target.form);
});
document.addEventListener("click", (event) => {
  const one = event.target.closest("[data-reset]"), all = event.target.closest("[data-reset-all]");
  if (!one && !all) return;
  const form = event.target.closest("form");
  const fields = one ? [one.closest(".detail-field")] : [...form.querySelectorAll(".detail-field")].filter((field) => field.closest(all.dataset.resetAll));
  const before = fields.map(valueOf);
  const put = (values) => {
    fields.forEach((field, number) => { fill(field, values[number]); sync(field); });
    syncRating(form);
  };
  put(fields.map((field) => field.dataset.default));
  if (one) boxes(fields[0]).find((box) => box && !box.disabled).focus(); // the button is gone now
  say("Back to the default. Press Save details to keep it that way.", async () => put(before));
});

// Leaving with unsaved changes asks first. The browser asks by itself when the tab is closed
for (const field of document.querySelectorAll("form[data-guard] .detail-field")) field.dataset.now = valueOf(field);
function unsaved() {
  return !leaving && [...document.querySelectorAll("form[data-guard] .detail-field")].some((field) => valueOf(field) !== field.dataset.now);
}
window.addEventListener("beforeunload", (event) => { if (unsaved()) event.preventDefault(); });
document.addEventListener("click", (event) => {
  const way = event.target.closest("a[href], #exit");
  if (!way || way.hash && way.pathname === location.pathname || event.ctrlKey || event.shiftKey || event.metaKey || !unsaved()) return;
  event.preventDefault();
  event.stopPropagation();
  panel.replaceChildren(document.getElementById("leaving").content.cloneNode(true));
  panel.querySelector("[data-leave]").addEventListener("click", () => {
    leaving = true;
    panel.close();
    way.click();
  });
  panel.showModal();
}, true);
document.addEventListener("click", (event) => {
  const answer = event.target.closest("[data-answer]");
  if (!answer) return;
  const form = document.querySelector("form[data-guard]");
  form.elements.same.value = answer.dataset.answer;
  form.requestSubmit();
  form.elements.same.value = "";
});

// What the page before this one had to say
const said = JSON.parse(sessionStorage.getItem("said") ?? "null");
sessionStorage.removeItem("said");
if (said) say(said.message, undoing(said.undo), said.more);

document.getElementById("exit").addEventListener("click", async (event) => {
  event.target.disabled = true;
  try {
    await post("/exit");
    document.title = "The app is off";
    document.querySelector("header").remove();
    bar.remove();
    const main = document.querySelector("main");
    main.replaceChildren(document.getElementById("off").content.cloneNode(true));
    main.tabIndex = -1;
    main.focus();
  } catch (error) {
    event.target.disabled = false;
    say(error.message);
  }
});
