"use strict";
const token = document.querySelector('meta[name="launch-token"]').content;

// Every change goes through here, because the server refuses a POST without the launch token.
async function post(url, data = {}) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Launch-Token": token },
      body: JSON.stringify(data),
    });
  } catch {
    throw new Error("The recommender isn't running. Start it again, then use the new page it opens.");
  }
  const reply = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(reply.error || "That didn't work. Refresh the page and try again.");
  return reply;
}

// The one message bar. `undo` puts back everything the action changed, and may say what it did.
const bar = document.getElementById("bar");
const undoButton = document.getElementById("undo");
let undoLast = null;

function say(text, undo = null) {
  undoLast = undo;
  undoButton.hidden = !undo;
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
