"use strict";
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
let timer = null;

/* ---------- helpers ---------- */
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtKB = kb => kb < 1024 ? `${kb} KB` : kb < 1048576 ? `${(kb / 1024).toFixed(1)} MB` : `${(kb / 1048576).toFixed(2)} GB`;
const fmtBytes = b => fmtKB(Math.round(b / 1024));
const gb = kb => kb ? +(kb / 1048576).toFixed(2) : 0;
const fmtStamp = n => n ? n.replace("_", " ").replace(/-(\d\d)-(\d\d)$/, ":$1:$2") : "";

async function api(path, method = "GET", body) {
  // BusyBox httpd only knows GET and POST, so PUT/DELETE are sent as POST with ?_method=...
  const over = method === "GET" || method === "POST" ? "" : (path.includes("?") ? "&" : "?") + "_method=" + method;
  const r = await fetch("/cgi-bin/api.cgi" + path + over, {
    method: method === "GET" ? "GET" : "POST", credentials: "same-origin",
    headers: method === "GET" ? {} : { "Content-Type": "application/json" },
    body: method === "GET" ? undefined : JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await r.json(); } catch { /* empty body */ }
  if (!r.ok) throw new Error(data.error || "Request failed.");
  return data;
}

let toastTimer;
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), 4000);
}
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); } };
const formData = f => Object.fromEntries(new FormData(f));

/* ---------- pages ---------- */
const pages = {
  overview: ["Overview", async () => {
    const [s, c] = await Promise.all([api("/status"), api("/config")]);
    const b = s.schedule;
    const near = s.quota_near;
    const rows = [
      [s.users ? "ok" : "warn", "Users and access", `${s.users} users, ${s.shares} shares`, "users"],
      [s.last_backup ? "ok" : "warn", "Backups", s.last_backup ? `Last backup ${fmtStamp(s.last_backup)}. ${b.enabled ? `Runs ${b.frequency} at ${b.time}.` : "No schedule set."}` : "No backup yet. Run one from the Backups page.", "backups"],
      [!s.quota_enabled ? "warn" : near ? "warn" : "ok", "Storage quotas", !s.quota_enabled ? "Quota support is not active on the data volume." : `${s.quota_users} users with limits${near ? `, ${near} near the limit` : ""}`, "quotas"],
      ["ok", "Activity log", `${s.audit_recent} file events in the last 24 hours`, "audit"],
      [s.network.enabled ? "ok" : "off", "Network access", s.network.enabled ? `Only ${s.network.hosts.length} approved address${s.network.hosts.length === 1 ? "" : "es"} can connect${s.network.firewall ? ", also enforced by the firewall" : ""}.` : "Any computer on the network can try to connect.", "network"],
    ];
    const pct = s.disk.total ? Math.round(s.disk.used / s.disk.total * 100) : 0;
    return `
    <div class="panel"><div class="stats">
      <div><b>${s.smbd ? '<span class="chip ok">Running</span>' : '<span class="chip bad">Stopped</span>'}</b><span>Samba service</span></div>
      <div><b>${s.sessions}</b><span>Connected clients</span></div>
      <div><b>${fmtBytes(s.disk.used)} of ${fmtBytes(s.disk.total)}</b><span>Data volume (${pct}% used)</span></div>
      <div><b>${s.ufw ? "Active" : "Off"}</b><span>Firewall (UFW)</span></div>
    </div></div>
    <div class="panel"><h2>The five controls</h2><ul class="controls">
      ${rows.map(r => `<li><span class="dot ${r[0]}"></span><strong>${r[1]}</strong><span class="muted">${esc(r[2])}</span><a href="#${r[3]}">Open</a></li>`).join("")}
    </ul></div>
    <div class="panel"><details><summary>Generated Samba configuration</summary>
      <p class="hint">The panel writes these files from your settings and checks them with <code>testparm</code> before Samba reloads.</p>
      <pre class="config">${esc(c.text)}</pre></details></div>`;
  }],

  users: ["Users and access", async () => {
    const d = await api("/users");
    const shares = Object.keys(d.shares);
    const cell = (u, s) => {
      const sh = d.shares[s];
      const lvl = sh.write.includes(u) ? "write" : sh.read.includes(u) ? "read" : "none";
      return `<td><select class="perm ${lvl}" data-access data-user="${esc(u)}" data-share="${esc(s)}" aria-label="${esc(u)} on ${esc(s)}">
        <option value="none" ${lvl === "none" ? "selected" : ""}>No access</option>
        <option value="read" ${lvl === "read" ? "selected" : ""}>Read only</option>
        <option value="write" ${lvl === "write" ? "selected" : ""}>Read and write</option></select></td>`;
    };
    return `
    <div class="panel"><h2>Add a user</h2>
      <p class="hint">Creates a Linux account (no shell login) and a separate Samba password.</p>
      <form data-form="addUser" class="row">
        <label>Username<input type="text" name="username" pattern="[a-z_][a-z0-9_\\-]{1,30}" placeholder="rahim" required></label>
        <label>Password<input type="password" name="password" minlength="8" autocomplete="new-password" required></label>
        <button class="btn primary">Add user</button></form></div>
    <div class="panel"><h2>Create a shared folder</h2>
      <form data-form="addShare" class="row">
        <label>Share name<input type="text" name="name" placeholder="Research" required></label>
        <button class="btn primary">Create share</button></form></div>
    <div class="panel"><h2>Who can open what</h2>
      ${!d.users.length ? '<div class="empty">No users yet. Add one above.</div>' : !shares.length ? '<div class="empty">No shares yet. Create a share to set permissions.</div>' : `
      <div class="table-wrap"><table><thead><tr><th>User</th>
        ${shares.map(s => `<th>${esc(s)} <button class="btn danger small" data-act="delShare" data-share="${esc(s)}">Remove</button></th>`).join("")}
        <th></th></tr></thead><tbody>
        ${d.users.map(u => `<tr><td><strong>${esc(u)}</strong></td>${shares.map(s => cell(u, s)).join("")}
          <td class="actions"><button class="btn small" data-act="setPw" data-user="${esc(u)}">Change password</button>
          <button class="btn danger small" data-act="delUser" data-user="${esc(u)}">Delete</button></td></tr>`).join("")}
        </tbody></table></div>`}
      <p class="hint" style="margin-top:.75rem">Removing a share stops sharing it; the files stay on disk.</p></div>`;
  }],

  backups: ["Backups", async () => {
    const d = await api("/backups");
    const s = d.schedule;
    return `
    <div class="panel"><h2>Schedule</h2>
      <form data-form="schedule">
        <label class="check"><input type="checkbox" name="enabled" ${s.enabled ? "checked" : ""}> Run backups automatically</label>
        <div class="row">
          <label>How often<select name="frequency"><option value="daily" ${s.frequency === "daily" ? "selected" : ""}>Every day</option><option value="weekly" ${s.frequency === "weekly" ? "selected" : ""}>Every week</option></select></label>
          <label>Day (weekly only)<select name="weekday">${["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map((n, i) => `<option value="${i}" ${+s.weekday === i ? "selected" : ""}>${n}</option>`).join("")}</select></label>
          <label>Time<input type="time" name="time" value="${esc(s.time)}" required></label>
          <label>Backups to keep<input type="number" name="keep" min="1" max="60" value="${esc(s.keep)}" required></label>
          <button class="btn primary">Save schedule</button></div></form></div>
    <div class="panel"><div class="row" style="justify-content:space-between;align-items:center">
      <div><h2>Restore points</h2><p class="hint" style="margin:0">Stored in <code>${esc(d.destination)}</code>. Use a separate disk in production, and test a restore.</p></div>
      <button class="btn primary" data-act="runBackup">Back up now</button></div>
      ${!d.backups.length ? '<div class="empty" style="margin-top:1rem">No backups yet.</div>' : `
      <div class="table-wrap"><table><thead><tr><th>Created</th><th>Size</th><th></th></tr></thead><tbody>
      ${d.backups.map(b => `<tr><td class="mono">${esc(fmtStamp(b.name))}</td><td>${fmtKB(b.size_kb)}</td>
        <td class="actions"><button class="btn small" data-act="restore" data-name="${esc(b.name)}">Restore to a safe folder</button></td></tr>`).join("")}
      </tbody></table></div>`}</div>`;
  }],

  quotas: ["Storage quotas", async () => {
    const d = await api("/quotas");
    return `
    ${d.enabled ? "" : '<div class="banner">Quota support is not active on the data volume, so limits cannot be read or enforced. See the Troubleshooting section of the README.</div>'}
    <div class="panel"><p class="hint">The soft limit is a warning level that can be exceeded during the grace period. The hard limit blocks new writes. Use 0 for no limit.</p>
      ${!d.rows.length ? '<div class="empty">Add users first.</div>' : `
      <div class="table-wrap"><table><thead><tr><th>User</th><th>Used</th><th>Usage</th><th>Soft limit (GB)</th><th>Hard limit (GB)</th><th></th></tr></thead><tbody>
      ${d.rows.map(r => {
        const ref = r.hard_kb || r.soft_kb, p = ref ? Math.min(100, Math.round(r.used_kb / ref * 100)) : 0;
        const cls = r.hard_kb && r.used_kb >= r.hard_kb ? "bad" : r.soft_kb && r.used_kb >= r.soft_kb ? "warn" : "";
        return `<tr data-user="${esc(r.user)}"><td><strong>${esc(r.user)}</strong></td><td>${fmtKB(r.used_kb)}</td>
          <td><div class="bar ${cls}" title="${p}%"><i style="width:${p}%"></i></div></td>
          <td><input type="number" min="0" step="0.1" name="soft" value="${gb(r.soft_kb)}" aria-label="Soft limit for ${esc(r.user)}"></td>
          <td><input type="number" min="0" step="0.1" name="hard" value="${gb(r.hard_kb)}" aria-label="Hard limit for ${esc(r.user)}"></td>
          <td class="actions"><button class="btn small primary" data-act="saveQuota">Save</button></td></tr>`;
      }).join("")}</tbody></table></div>`}</div>`;
  }],

  audit: ["Activity log", async () => {
    setTimeout(loadAudit, 0);
    return `
    <div class="panel"><form data-form="auditFilter" class="row">
      <label>User<input type="text" name="user" placeholder="rahim"></label>
      <label>Action<select name="op"><option value="">All</option>${["openat", "pwrite", "unlinkat", "renameat", "mkdirat", "connect", "disconnect"].map(o => `<option>${o}</option>`).join("")}</select></label>
      <label>Result<select name="result"><option value="">All</option><option value="ok">Succeeded</option><option value="fail">Failed</option></select></label>
      <label>File or share<input type="text" name="q"></label>
      <button class="btn primary">Apply filters</button></form>
      <label class="check"><input type="checkbox" id="auto"> Refresh every 5 seconds</label></div>
    <div class="panel"><div id="audit-out" class="table-wrap"><div class="empty">Loading...</div></div></div>`;
  }],

  network: ["Network access", async () => {
    const n = await api("/network");
    return `
    <div class="panel"><h2>Allowed clients</h2>
      <form data-form="network">
        <label class="check"><input type="checkbox" name="enabled" ${n.enabled ? "checked" : ""}> Only allow the addresses below to connect to Samba</label>
        <label>One IP address or subnet per line
          <textarea name="hosts" placeholder="192.168.1.10&#10;192.168.1.20&#10;192.168.50.0/24">${esc(n.hosts.join("\n"))}</textarea></label>
        <label class="check"><input type="checkbox" name="firewall" ${n.firewall ? "checked" : ""}> Also enforce with the firewall (UFW, port 445)</label>
        <p class="hint">Port 22 (SSH) stays open so you cannot lock yourself out. Users must still sign in with a password.</p>
        <button class="btn primary">Apply</button></form></div>
    <div class="panel"><h2>Test an address</h2>
      <form data-form="checkIp" class="row"><label>Client IP<input type="text" name="ip" placeholder="192.168.1.50" required></label>
        <button class="btn">Check</button></form><div id="ip-result"></div></div>`;
  }],
};

async function loadAudit() {
  const out = $("#audit-out");
  if (!out) return;
  try {
    const f = $("[data-form=auditFilter]");
    const q = new URLSearchParams(f ? formData(f) : {});
    const d = await api("/audit?" + q);
    out.innerHTML = !d.events.length ? '<div class="empty">No events match. Open, edit or delete a file from a client to generate some.</div>' : `
      <table><thead><tr><th>Time</th><th>User</th><th>Client</th><th>Share</th><th>Action</th><th>Result</th><th>File</th></tr></thead><tbody>
      ${d.events.map(e => `<tr><td class="mono">${esc(e.time)}</td><td>${esc(e.user)}</td><td class="mono">${esc(e.ip)}</td><td>${esc(e.share)}</td>
        <td class="mono">${esc(e.op)}</td><td><span class="chip ${e.result === "ok" ? "ok" : "bad"}">${e.result === "ok" ? "Succeeded" : "Failed"}</span></td>
        <td class="mono">${esc(e.detail)}</td></tr>`).join("")}</tbody></table>`;
  } catch (e) { toast(e.message, true); }
}

/* ---------- routing ---------- */
async function route() {
  clearInterval(timer);
  const name = (location.hash.slice(1) in pages) ? location.hash.slice(1) : "overview";
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.hash === "#" + name));
  $("#page-title").textContent = pages[name][0];
  try { view.innerHTML = await pages[name][1](); }
  catch (e) { view.innerHTML = `<div class="panel"><div class="result bad">${esc(e.message)}</div></div>`; }
}

async function boot() {
  $("#app").hidden = false;
  route();
}

/* ---------- actions ---------- */
const act = {
  delUser: async b => { if (confirm(`Delete ${b.dataset.user}? Their Linux and Samba accounts are removed.`)) { await api("/users/" + b.dataset.user, "DELETE"); toast("User deleted."); route(); } },
  setPw: async b => { const pw = prompt(`New password for ${b.dataset.user} (min 8 characters):`); if (pw) { await api(`/users/${b.dataset.user}/password`, "POST", { password: pw }); toast("Password changed."); } },
  delShare: async b => { if (confirm(`Stop sharing ${b.dataset.share}? The files stay on disk.`)) { await api("/shares/" + b.dataset.share, "DELETE"); toast("Share removed."); route(); } },
  runBackup: async b => { b.disabled = true; b.textContent = "Backing up..."; try { await api("/backups/run", "POST"); toast("Backup finished."); } finally { route(); } },
  restore: async b => { if (confirm("Restore this backup into a separate folder? Live files are not overwritten.")) { const r = await api("/backups/restore", "POST", { name: b.dataset.name }); toast("Restored to " + r.path); } },
  saveQuota: async b => {
    const tr = b.closest("tr");
    await api("/quotas", "PUT", { user: tr.dataset.user, soft_gb: tr.querySelector("[name=soft]").value, hard_gb: tr.querySelector("[name=hard]").value });
    toast("Quota saved."); route();
  },
};
const forms = {
  addUser: async f => { await api("/users", "POST", formData(f)); toast("User added."); route(); },
  addShare: async f => { await api("/shares", "POST", formData(f)); toast("Share created."); route(); },
  schedule: async f => { const d = formData(f); d.enabled = f.enabled.checked; await api("/backups/schedule", "PUT", d); toast("Schedule saved."); route(); },
  auditFilter: async () => loadAudit(),
  network: async f => {
    const hosts = f.hosts.value.split(/[\s,]+/).filter(Boolean);
    await api("/network", "PUT", { enabled: f.enabled.checked, firewall: f.firewall.checked, hosts });
    toast("Network rules applied."); route();
  },
  checkIp: async f => {
    const r = await api("/network/check", "POST", formData(f));
    $("#ip-result").innerHTML = `<div class="result ${r.allowed ? "ok" : "bad"}"><strong>${r.allowed ? "Allowed." : "Blocked."}</strong> ${esc(r.reason)}</div>`;
  },
};

document.addEventListener("click", e => { const b = e.target.closest("[data-act]"); if (b) guard(act[b.dataset.act])(b); });
document.addEventListener("submit", e => { e.preventDefault(); const h = forms[e.target.dataset.form]; if (h) guard(h)(e.target); });
document.addEventListener("change", e => {
  const t = e.target;
  if (t.dataset.access !== undefined) {
    api("/access", "PUT", { user: t.dataset.user, share: t.dataset.share, level: t.value })
      .then(() => { t.className = "perm " + t.value; toast("Permission updated."); })
      .catch(err => { toast(err.message, true); route(); });
  }
  if (t.id === "auto") { clearInterval(timer); if (t.checked) timer = setInterval(loadAudit, 5000); }
});
window.addEventListener("hashchange", route);
boot().catch(e => toast(e.message, true));
