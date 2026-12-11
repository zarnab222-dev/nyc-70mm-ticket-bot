"use strict";
const node = id => document.getElementById(id);
let action, token, validToken, latestStatus, emailAvailable;
const time = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York"
});
const labels = {
  not_configured: ["Watch not active", "This preview isn’t connected to a verified ticket source."],
  pending_first_check: ["Waiting for the first check", "No seller result yet."],
  unavailable: ["Showtime feed unavailable", "This does not mean tickets are sold out. Check the seller directly."],
  closed: ["This watch has ended", "The alarm is closed. Check the seller for current listings."],
  waiting: ["No matching tickets verified", "IMAX 70mm isn’t confirmed at this theater."],
  on_sale: ["A matching showtime is listed", "Check availability with the seller. Nothing is reserved."]
};
function setStatus(state, data = {}) {
  [node("status").textContent, node("detail").textContent] = labels[state] || labels.unavailable;
  if (data.starts_at && state === "on_sale") node("detail").textContent = time.format(new Date(data.starts_at)) + " ET. Check availability with the seller.";
  if (data.buy_url && state === "on_sale") {
    const url = new URL(data.buy_url);
    if (url.origin === "https://tickets.fandango.com") {
      node("buy").href = url.href;
      node("booking").hidden = false;
    }
  }
  if (data.checked) {
    node("checked").textContent = "Last checked " + time.format(new Date(data.checked)) + " ET";
    node("checked").hidden = false;
  }
  latestStatus = state;
  emailAvailable = data.email_available === true;
  node("signup-panel").hidden = !(state === "waiting" && emailAvailable && validToken && !action);
}
function announce(message) {
  node("notice").textContent = message;
  node("notice").hidden = false;
  node("notice").focus();
}
async function submit(event, verb, email) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch("/api/alarm/" + verb, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({token, email})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "The alarm is temporarily unavailable.");
    form.reset();
    (verb === "subscribe" ? node("signup-panel") : form).hidden = true;
    announce({
      check_email: "Check your inbox for a confirmation link. The alert is off until you confirm.",
      confirmed: "You’re signed up. You’ll get one email if a matching showtime becomes bookable.",
      cancelled: "The alert is off."
    }[data.state] || "Done.");
    if (action) history.replaceState(null, "", location.pathname);
  } catch (err) {
    announce(err.message === "Failed to fetch" ? "Couldn’t reach the alarm. Try again." : err.message);
  } finally {
    button.disabled = false;
  }
}
node("signup").addEventListener("submit", event => submit(event, "subscribe", node("email").value));

function syncLocation() {
  const parts = new URLSearchParams(location.hash.slice(1));
  action = parts.has("confirm") ? "confirm" : parts.has("cancel") ? "cancel" : null;
  token = parts.get(action || "invite");
  validToken = /^[A-Za-z0-9_-]{43}$/.test(token || "");
  node("signup-panel").hidden = !(latestStatus === "waiting" && emailAvailable && validToken && !action);
  node("action").hidden = !(action && validToken);
  node("action-button").textContent = action === "cancel" ? "Cancel this alert" : "Confirm email";
  node("notice").hidden = true;
}
node("action").addEventListener("submit", event => submit(event, action));
window.addEventListener("hashchange", syncLocation);
syncLocation();
fetch("/api/status", {cache: "no-store"})
  .then(response => response.json())
  .then(data => setStatus(data.state, data))
  .catch(() => setStatus("unavailable"));
