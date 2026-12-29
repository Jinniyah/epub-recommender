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

document.getElementById("exit").addEventListener("click", async (event) => {
  event.target.disabled = true;
  const status = document.getElementById("status");
  try {
    await post("/exit");
    document.title = "Recommender is off";
    document.querySelector("header").remove();
    document.querySelector("main").remove();
    status.textContent = "The recommender is off. You can close this tab.";
  } catch (error) {
    status.textContent = error.message;
    event.target.disabled = false;
  }
});
