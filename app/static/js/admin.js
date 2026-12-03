// Admin dashboard: change membership status, save notes, delete registrations.
(function () {
  "use strict";

  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrf = meta ? meta.getAttribute("content") : "";
  var toastEl = document.getElementById("toast");
  var toastTimer = null;

  function toast(message, isError) {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = isError
      ? "rounded-lg bg-red-50 px-3 py-1 text-sm font-semibold text-brand-darkred"
      : "rounded-lg bg-green-50 px-3 py-1 text-sm font-semibold text-green-800";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.className = "hidden"; }, 3500);
  }

  function api(method, url, body) {
    return fetch(url, {
      method: method,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF-Token": csrf },
      body: body ? JSON.stringify(body) : undefined,
    }).then(function (res) {
      if (res.status === 401) {
        window.location.assign("/admin/login");
        throw new Error("Please log in again.");
      }
      if (res.status === 204) return null;
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw new Error((data.error && data.error.message) || "Request failed.");
        return data;
      });
    });
  }

  function bumpStat(name, delta) {
    var el = document.querySelector('[data-stat="' + name + '"]');
    if (el) el.textContent = String(Math.max(0, parseInt(el.textContent, 10) + delta));
  }

  function formatBerlin(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    try {
      return d.toLocaleString("de-DE", {
        timeZone: "Europe/Berlin", day: "2-digit", month: "2-digit", year: "numeric",
        hour: "2-digit", minute: "2-digit",
      }).replace(",", "");
    } catch (e) { return d.toLocaleString(); }
  }

  function applyStatus(row, customer) {
    var previous = row.dataset.status;
    var current = customer.membership_status;
    row.dataset.status = current;
    var badge = row.querySelector('[data-role="badge"]');
    badge.textContent = customer.membership_status_label;
    badge.className = current === "added" ? "badge badge-added" : "badge badge-pending";
    row.querySelector('[data-action="toggle-status"]').textContent =
      current === "added" ? "Set back to Pending" : "Mark as added to group";
    row.querySelector('[data-role="added-at"]').textContent =
      customer.added_to_group_at ? "since " + formatBerlin(customer.added_to_group_at) : "";
    if (previous !== current) {
      bumpStat(previous, -1);
      bumpStat(current, 1);
    }
  }

  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-action]");
    if (!btn) return;
    var row = btn.closest("[data-customer-id]");
    if (!row) return;
    var id = row.dataset.customerId;
    var name = row.dataset.name;
    var action = btn.dataset.action;

    if (action === "toggle-status") {
      var next = row.dataset.status === "added" ? "pending" : "added";
      btn.disabled = true;
      api("PATCH", "/api/admin/customers/" + id + "/status", { status: next })
        .then(function (c) {
          applyStatus(row, c);
          toast(next === "added" ? name + " marked as added to the WhatsApp group." : name + " set back to Pending.");
        })
        .catch(function (err) { toast(err.message, true); })
        .finally(function () { btn.disabled = false; });
    }

    if (action === "save-notes") {
      var textarea = row.querySelector('[data-role="notes"]');
      btn.disabled = true;
      api("PATCH", "/api/admin/customers/" + id + "/notes", { admin_notes: textarea.value })
        .then(function (c) {
          textarea.value = c.admin_notes || "";
          toast("Note saved for " + name + ".");
        })
        .catch(function (err) { toast(err.message, true); })
        .finally(function () { btn.disabled = false; });
    }

    if (action === "delete") {
      if (!window.confirm("Permanently delete the registration of " + name + "?\n\nUse this when a customer asks to be removed. This cannot be undone.")) return;
      btn.disabled = true;
      api("DELETE", "/api/admin/customers/" + id)
        .then(function () {
          bumpStat("total", -1);
          bumpStat(row.dataset.status, -1);
          row.remove();
          toast("Registration of " + name + " deleted.");
        })
        .catch(function (err) {
          btn.disabled = false;
          toast(err.message, true);
        });
    }
  });
})();
