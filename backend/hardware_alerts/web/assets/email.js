const $ = (selector) => document.querySelector(selector);
const authorityNames = {
  ambulance: "Ambulance",
  rescue_force: "Rescue Force",
  road_authority: "Road Authority",
  fire_brigade: "Fire Brigade",
};

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) throw new Error(data?.detail || `Request failed (${response.status}).`);
  return data;
}

function notify(message, kind = "") {
  const notice = $("#emailNotice");
  notice.textContent = message;
  notice.className = `notice ${kind}`.trim();
}

function createRecipientRow(authority, address) {
  const row = document.createElement("li");
  row.className = "recipient-row";
  const text = document.createElement("span");
  text.textContent = address;
  const actions = document.createElement("div");
  actions.className = "recipient-actions";
  const test = document.createElement("button");
  test.type = "button";
  test.textContent = "Test";
  test.addEventListener("click", async () => {
    try {
      await api("/email/recipients/test", {
        method: "POST",
        body: JSON.stringify({ authority, email: address }),
      });
      notify(`Test email queued for ${address}.`, "success");
    } catch (error) {
      notify(error.message, "error");
    }
  });
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "remove";
  remove.textContent = "Remove";
  remove.addEventListener("click", async () => {
    try {
      await api("/email/recipients", {
        method: "DELETE",
        body: JSON.stringify({ authority, email: address }),
      });
      notify(`Removed ${address} from ${authorityNames[authority]}.`, "success");
      await loadRecipients();
    } catch (error) {
      notify(error.message, "error");
    }
  });
  actions.append(test, remove);
  row.append(text, actions);
  return row;
}

async function loadRecipients() {
  const groups = await api("/email/recipients");
  const container = $("#recipientGroups");
  container.replaceChildren();
  for (const [authority, name] of Object.entries(authorityNames)) {
    const panel = document.createElement("article");
    panel.className = "panel recipient-group";
    const heading = document.createElement("h2");
    heading.textContent = name;
    const list = document.createElement("ul");
    list.className = "recipient-list";
    const addresses = groups[authority] || [];
    if (!addresses.length) {
      const empty = document.createElement("li");
      empty.className = "hint";
      empty.textContent = "No recipients added.";
      list.append(empty);
    } else {
      for (const address of addresses) list.append(createRecipientRow(authority, address));
    }
    panel.append(heading, list);
    container.append(panel);
  }
}

async function loadStatus() {
  try {
    const status = await api("/email/status");
    const badge = $("#emailBadge");
    badge.textContent = status.configured ? "Configured" : "Not configured";
    badge.className = `badge ${status.configured ? "ok" : "warn"}`;
    const total = Object.values(status.recipient_counts).reduce((sum, count) => sum + count, 0);
    $("#emailSummary").textContent = status.configured
      ? `${status.smtp_host} is ready. ${total} recipient${total === 1 ? "" : "s"} configured.`
      : "Gmail SMTP credentials are missing. Add an app password in the server .env file.";
  } catch (error) {
    $("#emailBadge").textContent = "Unavailable";
    $("#emailBadge").className = "badge error";
    $("#emailSummary").textContent = error.message;
  }
}

$("#recipientForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const authority = $("#authority").value;
  const email = $("#email").value.trim();
  try {
    await api("/email/recipients", {
      method: "POST",
      body: JSON.stringify({ authority, email }),
    });
    $("#email").value = "";
    notify(`Added ${email} to ${authorityNames[authority]}.`, "success");
    await Promise.all([loadRecipients(), loadStatus()]);
  } catch (error) {
    notify(error.message, "error");
  }
});

$("#testAll").addEventListener("click", async () => {
  try {
    await api("/email/test", { method: "POST" });
    notify("Test emails queued for configured recipients.", "success");
  } catch (error) {
    notify(error.message, "error");
  }
});

Promise.all([loadRecipients(), loadStatus()]).catch((error) => notify(error.message, "error"));
