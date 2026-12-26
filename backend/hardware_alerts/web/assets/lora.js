const $ = (selector) => document.querySelector(selector);
const senderLog = $("#senderLog");
const receiverLog = $("#receiverLog");
const browserMessages = [];
let webSerialPort = null;
let webSerialReader = null;
let receiving = false;

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    throw new Error(data?.detail || `Request failed (${response.status}).`);
  }
  return data;
}

function showNotice(message, kind = "") {
  const notice = $("#loraNotice");
  notice.textContent = message;
  notice.className = `notice ${kind}`.trim();
}

function setBadge(element, label, kind) {
  element.textContent = label;
  element.className = `badge ${kind}`.trim();
}

function addEmpty(list, message) {
  const item = document.createElement("li");
  item.className = "empty";
  item.textContent = message;
  list.replaceChildren(item);
}

function renderMessages(list, messages, emptyText) {
  list.replaceChildren();
  if (!messages.length) {
    addEmpty(list, emptyText);
    return;
  }
  for (const message of messages) {
    const item = document.createElement("li");
    const meta = document.createElement("div");
    meta.className = "message-meta";
    const time = document.createElement("time");
    time.textContent = message.created_at || message.received_at || "Just now";
    const mode = document.createElement("span");
    mode.textContent = message.mode === "simulation" ? "SIMULATION · not transmitted" : "HARDWARE";
    meta.append(time, mode);
    const text = document.createElement("p");
    text.className = "message-text";
    text.textContent = message.message || "";
    item.append(meta, text);
    list.append(item);
  }
}

async function refreshStatus() {
  try {
    const status = await api("/lora/status");
    $("#senderMode").textContent = status.mode === "hardware" ? "HARDWARE CONNECTED" : "SIMULATION MODE";
    if (status.connected) {
      setBadge($("#senderBadge"), "Connected", "ok");
      $("#senderSummary").textContent = `Connected to ${status.port} at ${status.baud_rate} baud.`;
    } else {
      setBadge($("#senderBadge"), "Simulation", "warn");
      $("#senderSummary").textContent = status.last_error
        ? `No board connected. Retrying ${status.port || "serial"}; messages are simulated.`
        : "No sender board connected. Messages are simulated and are not transmitted.";
    }
    const messages = await api("/lora/messages?limit=30");
    renderMessages(senderLog, messages, "No messages sent yet.");
  } catch (error) {
    setBadge($("#senderBadge"), "Unavailable", "error");
    $("#senderSummary").textContent = error.message;
  }
}

async function refreshReceiver() {
  try {
    const messages = await api("/lora/receiver/messages?limit=30");
    const merged = [...browserMessages, ...messages].slice(0, 40);
    renderMessages(receiverLog, merged, "No receiver messages yet.");
    const latest = merged[0];
    if (latest) {
      $("#latestRssi").textContent = `${latest.rssi} dBm`;
      $("#latestSnr").textContent = `${latest.snr} dB`;
      if (!receiving) {
        setBadge($("#receiverBadge"), "Receiving", "ok");
        $("#receiverSummary").textContent = "Receiver telemetry is arriving over serial.";
      }
    }
  } catch (error) {
    $("#receiverSummary").textContent = error.message;
  }
}

async function loadPortSettings() {
  try {
    const settings = await api("/lora/settings");
    const select = $("#portSelect");
    select.replaceChildren();
    const simulation = document.createElement("option");
    simulation.value = "";
    simulation.textContent = "Simulation - no USB board selected";
    select.append(simulation);
    for (const item of settings.available_ports) {
      const option = document.createElement("option");
      option.value = item.port;
      option.textContent = `${item.port} - ${item.description}`;
      select.append(option);
    }
    if (settings.port && !settings.available_ports.some((item) => item.port === settings.port)) {
      const option = document.createElement("option");
      option.value = settings.port;
      option.textContent = `${settings.port} - configured`;
      select.append(option);
    }
    select.value = settings.port || "";
  } catch (error) {
    showNotice(error.message, "error");
  }
}

function addBrowserMessage(line) {
  const parts = line.split("|", 3);
  if (parts.length < 3 || parts[0] !== "RECEIVER") return;
  const rssi = Number(parts[1]);
  const snr = Number(parts[2]);
  if (!Number.isFinite(rssi) || !Number.isFinite(snr)) return;
  browserMessages.unshift({
    received_at: new Date().toISOString(),
    rssi,
    snr,
    message: line.split("|").slice(3).join("|"),
    mode: "hardware",
  });
  browserMessages.splice(40);
  $("#latestRssi").textContent = `${rssi} dBm`;
  $("#latestSnr").textContent = `${snr} dB`;
  setBadge($("#receiverBadge"), "Browser connected", "ok");
  $("#receiverSummary").textContent = "Live receiver data is coming through Web Serial.";
  refreshReceiver();
}

async function connectReceiver() {
  if (!("serial" in navigator)) {
    $("#serialSupport").textContent = "Web Serial is not available in this browser. Use a Chromium browser on localhost or HTTPS.";
    return;
  }
  try {
    webSerialPort = await navigator.serial.requestPort();
    await webSerialPort.open({ baudRate: 9600 });
    receiving = true;
    $("#connectReceiver").textContent = "Disconnect receiver";
    setBadge($("#receiverBadge"), "Browser connected", "ok");
    $("#receiverSummary").textContent = "Listening to receiver telemetry at 9600 baud.";
    const decoder = new TextDecoder();
    let buffer = "";
    webSerialReader = webSerialPort.readable.getReader();
    while (receiving) {
      const { value, done } = await webSerialReader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() || "";
      for (const line of lines) addBrowserMessage(line.trim());
    }
  } catch (error) {
    if (receiving) showNotice(`Receiver serial connection failed: ${error.message}`, "error");
  } finally {
    receiving = false;
    if (webSerialReader) {
      try { webSerialReader.releaseLock(); } catch {}
      webSerialReader = null;
    }
    if (webSerialPort) {
      try { await webSerialPort.close(); } catch {}
      webSerialPort = null;
    }
    $("#connectReceiver").textContent = "Connect receiver with Web Serial";
    setBadge($("#receiverBadge"), "Waiting", "");
  }
}

async function disconnectReceiver() {
  receiving = false;
  if (webSerialReader) {
    try { await webSerialReader.cancel(); } catch {}
  }
}

$("#connectReceiver").addEventListener("click", () => {
  if (receiving) disconnectReceiver();
  else connectReceiver();
});

$("#savePort").addEventListener("click", async () => {
  const custom = $("#customPort").value.trim();
  const port = custom || $("#portSelect").value || null;
  try {
    await api("/lora/settings", {
      method: "POST",
      body: JSON.stringify({ port, baud_rate: 9600 }),
    });
    $("#customPort").value = "";
    showNotice(port ? `Saved ${port}; reconnecting if available.` : "Simulation mode selected.", "success");
    await refreshStatus();
  } catch (error) {
    showNotice(error.message, "error");
  }
});

$("#broadcastMessage").addEventListener("input", (event) => {
  const message = event.currentTarget.value;
  const prefix = "[Sajag-LORA] ";
  const full = message.startsWith("[Sajag-LORA]") ? message : prefix + message;
  $("#byteCount").textContent = `${new TextEncoder().encode(full).length} / 240 bytes`;
});

$("#broadcastForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await api("/lora/broadcast", {
      method: "POST",
      body: JSON.stringify({ message: $("#broadcastMessage").value }),
    });
    showNotice(
      result.mode === "simulation"
        ? "SIMULATION: message recorded locally; no radio transmission occurred."
        : "LoRa message sent to the connected sender.",
      result.mode === "simulation" ? "error" : "success",
    );
    $("#broadcastMessage").value = "";
    $("#byteCount").textContent = "0 / 240 bytes";
    await refreshStatus();
  } catch (error) {
    showNotice(error.message, "error");
  }
});

$("#sendTest").addEventListener("click", async () => {
  try {
    const result = await api("/lora/test", { method: "POST" });
    showNotice(
      result.mode === "simulation" ? "SIMULATION: test was not transmitted." : "Test message sent.",
      result.mode === "simulation" ? "error" : "success",
    );
    await refreshStatus();
  } catch (error) {
    showNotice(error.message, "error");
  }
});

document.querySelectorAll("[data-device]").forEach((button) => {
  button.addEventListener("click", async () => {
    const route = button.dataset.device === "speaker" ? "/hardware/speaker" : "/hardware/flashlight";
    try {
      const result = await api(route, {
        method: "POST",
        body: JSON.stringify({ command: button.dataset.command }),
      });
      showNotice(
        result.mode === "simulation" ? "SIMULATION: no hardware command was sent." : "Hardware command sent.",
        result.mode === "simulation" ? "error" : "success",
      );
    } catch (error) {
      showNotice(error.message, "error");
    }
  });
});

$("#clearReceiver").addEventListener("click", async () => {
  try {
    await api("/lora/receiver/messages", { method: "DELETE" });
    browserMessages.splice(0);
    $("#latestRssi").textContent = "--";
    $("#latestSnr").textContent = "--";
    await refreshReceiver();
  } catch (error) {
    showNotice(error.message, "error");
  }
});

$("#serialSupport").textContent = "Use USB access only after connecting the receiver board. Serial access may be unavailable in some browsers.";
loadPortSettings();
refreshStatus();
refreshReceiver();
window.setInterval(() => {
  refreshStatus();
  refreshReceiver();
}, 3000);
