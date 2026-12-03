// Masala Markt registration form: client-side validation + JSON submit with loading state.
// The form also works without JavaScript (classic POST to /register).
(function () {
  "use strict";

  var form = document.getElementById("register-form");
  if (!form || !window.fetch) return;

  var nameInput = document.getElementById("full_name");
  var phoneInput = document.getElementById("whatsapp_number");
  var consentInput = document.getElementById("privacy_consent");
  var alertBox = document.getElementById("form-alert");
  var button = document.getElementById("submit-btn");
  var spinner = document.getElementById("submit-spinner");
  var label = document.getElementById("submit-label");

  var PHONE_CHARS = /^\+?[0-9\s\-()\/.]+$/;
  var NAME_OK = /^[\p{L}\p{M}\s.'’-]+$/u;

  function setFieldError(field, message) {
    var input = document.getElementById(field);
    var el = document.getElementById(field + "-error");
    if (!el) return;
    if (message) {
      el.textContent = message;
      el.classList.remove("hidden");
      if (input && input.type !== "checkbox") input.classList.add("input-invalid");
      if (input) input.setAttribute("aria-invalid", "true");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
      if (input) {
        input.classList.remove("input-invalid");
        input.removeAttribute("aria-invalid");
      }
    }
  }

  function showAlert(kind, message) {
    alertBox.textContent = message || "";
    alertBox.className = message ? "alert " + (kind === "info" ? "alert-info" : "alert-error") : "hidden";
  }

  function validateName() {
    var v = nameInput.value.trim().replace(/\s+/g, " ");
    if (!v) return "Please enter your full name.";
    if (v.length < 2) return "Your name must be at least 2 characters long.";
    if (v.length > 100) return "Your name must be at most 100 characters long.";
    try {
      if (!NAME_OK.test(v)) return "Please use letters only in your name (spaces, - and ' are fine).";
    } catch (e) { /* very old browsers without \p support: server validates */ }
    return "";
  }

  function validatePhone() {
    var v = phoneInput.value.trim();
    if (!v) return "Please enter your WhatsApp number.";
    var digits = v.replace(/\D/g, "");
    if (!PHONE_CHARS.test(v) || digits.length < 6 || digits.length > 17) {
      return "Please enter a valid WhatsApp number including the country code, e.g. +49 151 23456789 or +92 300 1234567.";
    }
    return "";
  }

  function validateConsent() {
    return consentInput.checked ? "" : "Please tick the box to agree to be contacted via WhatsApp.";
  }

  var validators = { full_name: validateName, whatsapp_number: validatePhone, privacy_consent: validateConsent };

  function validateAll() {
    var firstInvalid = null;
    Object.keys(validators).forEach(function (field) {
      var msg = validators[field]();
      setFieldError(field, msg);
      if (msg && !firstInvalid) firstInvalid = document.getElementById(field);
    });
    return firstInvalid;
  }

  // Re-validate a field once the user leaves it / changes it, so errors clear as they fix them.
  nameInput.addEventListener("blur", function () { if (nameInput.value) setFieldError("full_name", validateName()); });
  phoneInput.addEventListener("blur", function () { if (phoneInput.value) setFieldError("whatsapp_number", validatePhone()); });
  nameInput.addEventListener("input", function () { if (nameInput.getAttribute("aria-invalid")) setFieldError("full_name", validateName()); });
  phoneInput.addEventListener("input", function () { if (phoneInput.getAttribute("aria-invalid")) setFieldError("whatsapp_number", validatePhone()); });
  consentInput.addEventListener("change", function () { setFieldError("privacy_consent", validateConsent()); });

  function setLoading(loading) {
    button.disabled = loading;
    spinner.classList.toggle("hidden", !loading);
    label.textContent = loading ? "Submitting…" : "Submit";
    form.setAttribute("aria-busy", loading ? "true" : "false");
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    showAlert(null, "");
    var firstInvalid = validateAll();
    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }

    setLoading(true);
    fetch("/api/register", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({
        full_name: nameInput.value,
        whatsapp_number: phoneInput.value,
        privacy_consent: consentInput.checked,
      }),
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          return { status: res.status, data: data };
        });
      })
      .then(function (r) {
        if (r.status === 201) {
          window.location.assign((r.data && r.data.redirect) || "/success");
          return;
        }
        setLoading(false);
        var err = (r.data && r.data.error) || {};
        if (r.status === 409) {
          showAlert("info", err.message);
        } else if (r.status === 422 && err.fields) {
          var first = null;
          Object.keys(err.fields).forEach(function (field) {
            setFieldError(field, err.fields[field]);
            if (!first) first = document.getElementById(field);
          });
          showAlert("error", "Please check the highlighted fields.");
          if (first) first.focus();
        } else {
          showAlert("error", err.message || "Something went wrong. Please try again.");
        }
        alertBox.scrollIntoView({ behavior: "smooth", block: "center" });
      })
      .catch(function () {
        setLoading(false);
        showAlert("error", "No connection. Please check your internet and try again.");
      });
  });

  // If the user navigates back from the success page, reset the button state.
  window.addEventListener("pageshow", function () { setLoading(false); });
})();
