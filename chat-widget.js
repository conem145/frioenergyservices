/**
 * Frio Energy Services — Grok chat widget
 * Talks to the site API. The Grok key stays on the server.
 * window.FRIO_CHAT_API overrides the host for staging. Default is production.
 */
(function () {
  var history = [];
  var open = false;
  var busy = false;
  var API = (window.FRIO_CHAT_API || "https://app.frioenergyservices.com").replace(/\/$/, "");

  function el(tag, className, html) {
    var n = document.createElement(tag);
    if (className) n.className = className;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function addBubble(container, role, text) {
    var b = el("div", "frio-chat-bubble " + role);
    b.textContent = text;
    container.appendChild(b);
    container.scrollTop = container.scrollHeight;
    return b;
  }

  function build() {
    var btn = el(
      "button",
      "frio-chat-btn",
      '<svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg><span>Ask Frio</span>'
    );
    btn.type = "button";
    btn.id = "frio-chat-btn";
    btn.setAttribute("aria-label", "Ask Frio");
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-controls", "frio-chat-panel");

    var panel = el("div", "frio-chat-panel");
    panel.id = "frio-chat-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    panel.setAttribute("aria-labelledby", "frio-chat-title");
    panel.setAttribute("aria-hidden", "true");

    var header = el("div", "frio-chat-header");
    var titles = el("div", "");
    var title = el("p", "frio-chat-title", "Frio Energy Assistant");
    title.id = "frio-chat-title";
    titles.appendChild(title);
    titles.appendChild(
      el("p", "", "Superintelligence · your units, live")
    );
    var close = el("button", "frio-chat-close", '<span aria-hidden="true">×</span><span class="frio-visually-hidden">Close</span>');
    close.type = "button";
    header.appendChild(titles);
    header.appendChild(close);

    var messages = el("div", "frio-chat-messages");
    messages.setAttribute("role", "log");
    messages.setAttribute("aria-label", "Chat messages");
    addBubble(
      messages,
      "bot",
      "Hi — generator rental powered by superintelligence. Ask about natural gas rentals, your customer login, or coverage. I can't quote a price or promise a unit. Leave your name and phone below. Sales: (830) 346-1222. 24/7 Service: call or text (830) 483-9575."
    );

    var lead = el("form", "frio-lead-form");
    lead.innerHTML =
      '<p class="frio-lead-title" id="frio-lead-title">Have someone call you</p>' +
      '<label class="frio-visually-hidden" for="frio-lead-name">Name</label>' +
      '<input id="frio-lead-name" name="name" autocomplete="name" maxlength="80" placeholder="Name" required aria-required="true">' +
      '<label class="frio-visually-hidden" for="frio-lead-phone">Phone</label>' +
      '<input id="frio-lead-phone" name="phone" type="tel" autocomplete="tel" maxlength="32" placeholder="Phone" required aria-required="true">' +
      '<label class="frio-visually-hidden" for="frio-lead-company">Company</label>' +
      '<input id="frio-lead-company" name="company" autocomplete="organization" maxlength="80" placeholder="Company">' +
      '<label class="frio-visually-hidden" for="frio-lead-location">Location</label>' +
      '<input id="frio-lead-location" name="location" maxlength="120" placeholder="Location (pad, town, or county)">' +
      '<label class="frio-visually-hidden" for="frio-lead-details">Job details</label>' +
      '<textarea id="frio-lead-details" name="details" maxlength="1000" placeholder="Job details (kW, wellhead gas, timing)"></textarea>' +
      '<button type="submit">Send lead</button>';
    lead.setAttribute("aria-labelledby", "frio-lead-title");

    var form = el("form", "frio-chat-form");
    var inputLabel = document.createElement("label");
    inputLabel.className = "frio-visually-hidden";
    inputLabel.htmlFor = "frio-chat-input";
    inputLabel.textContent = "Ask Frio";
    var input = document.createElement("input");
    input.id = "frio-chat-input";
    input.type = "text";
    input.placeholder = "Ask about gensets, service, coverage…";
    input.autocomplete = "off";
    input.maxLength = 1000;
    input.setAttribute("aria-label", "Ask Frio");
    var send = document.createElement("button");
    send.type = "submit";
    send.textContent = "Send";
    form.appendChild(inputLabel);
    form.appendChild(input);
    form.appendChild(send);

    var hint = el(
      "div",
      "frio-chat-hint",
      'Sales: <a href="tel:+18303461222">(830) 346-1222</a> · 24/7 Service: <a href="tel:+18304839575">(830) 483-9575</a>'
    );

    panel.appendChild(header);
    panel.appendChild(messages);
    panel.appendChild(lead);
    panel.appendChild(form);
    panel.appendChild(hint);

    document.body.appendChild(btn);
    document.body.appendChild(panel);

    function setOpen(v) {
      open = v;
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      panel.setAttribute("aria-hidden", open ? "false" : "true");
      document.documentElement.classList.toggle("frio-chat-open", open);
      if (open) {
        panel.classList.add("open");
        input.focus();
      } else {
        panel.classList.remove("open");
        if (document.activeElement !== btn) btn.focus();
      }
    }

    panel.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        e.preventDefault();
        setOpen(false);
        return;
      }
      if (e.key !== "Tab") return;
      var items = panel.querySelectorAll("button, input, textarea, a[href]");
      if (!items.length) return;
      var first = items[0];
      var last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    });

    btn.addEventListener("click", function () {
      setOpen(!open);
    });
    close.addEventListener("click", function () {
      setOpen(false);
    });

    lead.addEventListener("submit", function (e) {
      e.preventDefault();
      if (busy) return;
      var data = {
        name: (lead.name.value || "").trim(),
        phone: (lead.phone.value || "").trim(),
        company: (lead.company.value || "").trim(),
        location: (lead.location.value || "").trim(),
        details: (lead.details.value || "").trim(),
      };
      if (!data.name || !data.phone) return;
      busy = true;
      var btn = lead.querySelector("button");
      btn.disabled = true;
      fetch(API + "/api/lead", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      })
        .then(function (r) {
          return r.json().then(function (j) {
            return { ok: r.ok, body: j };
          });
        })
        .then(function (res) {
          if (!res.ok) {
            var err =
              (res.body && (res.body.detail || res.body.message)) ||
              "Could not save that. Call (830) 346-1222.";
            if (typeof err !== "string") err = JSON.stringify(err);
            addBubble(messages, "err", err);
            btn.disabled = false;
            return;
          }
          addBubble(
            messages,
            "bot",
            "Got it. A Frio person has your name and phone and will follow up. For urgent power call (830) 346-1222."
          );
          lead.reset();
          btn.disabled = false;
        })
        .catch(function () {
          addBubble(messages, "err", "Network error. Call (830) 346-1222.");
          btn.disabled = false;
        })
        .finally(function () {
          busy = false;
        });
    });

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      if (busy) return;
      var text = (input.value || "").trim();
      if (!text) return;
      input.value = "";
      addBubble(messages, "user", text);
      history.push({ role: "user", content: text });
      if (history.length > 12) history = history.slice(-12);

      busy = true;
      send.disabled = true;
      var thinking = addBubble(messages, "bot", "Thinking…");

      fetch(API + "/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history: history.slice(0, -1) }),
      })
        .then(function (r) {
          return r.json().then(function (j) {
            return { ok: r.ok, status: r.status, body: j };
          });
        })
        .then(function (res) {
          thinking.remove();
          if (!res.ok) {
            var err =
              (res.body && (res.body.detail || res.body.message)) ||
              "Chat unavailable. Please call (830) 346-1222.";
            if (typeof err !== "string") err = JSON.stringify(err);
            addBubble(messages, "err", err);
            return;
          }
          var reply = (res.body && res.body.reply) || "";
          addBubble(messages, "bot", reply);
          history.push({ role: "assistant", content: reply });
        })
        .catch(function () {
          thinking.remove();
          addBubble(
            messages,
            "err",
            "Network error. Call (830) 346-1222 or use the quote form."
          );
        })
        .finally(function () {
          busy = false;
          send.disabled = false;
          input.focus();
        });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", build);
  } else {
    build();
  }
})();
