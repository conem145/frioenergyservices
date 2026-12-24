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
    btn.setAttribute("aria-label", "Open Frio chat");

    var panel = el("div", "frio-chat-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Frio Energy chat");

    var header = el("div", "frio-chat-header");
    var titles = el("div", "");
    titles.appendChild(el("h3", "", "Frio Energy Assistant"));
    titles.appendChild(
      el("p", "", "Superintelligence · your units, live")
    );
    var close = el("button", "frio-chat-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Close chat");
    header.appendChild(titles);
    header.appendChild(close);

    var messages = el("div", "frio-chat-messages");
    addBubble(
      messages,
      "bot",
      "Hi — generator rental powered by superintelligence. Ask about natural gas rentals, your customer login, or coverage. I can't quote a price or promise a unit. Leave your name and phone below. Sales: (830) 346-1222. 24/7 Service: call or text (830) 483-9575."
    );

    var lead = el("form", "frio-lead-form");
    lead.innerHTML =
      '<p class="frio-lead-title">Have someone call you</p>' +
      '<input name="name" autocomplete="name" maxlength="80" placeholder="Name" required>' +
      '<input name="phone" type="tel" autocomplete="tel" maxlength="32" placeholder="Phone" required>' +
      '<input name="company" autocomplete="organization" maxlength="80" placeholder="Company">' +
      '<input name="location" maxlength="120" placeholder="Location (pad, town, or county)">' +
      '<textarea name="details" maxlength="1000" placeholder="Job details (kW, wellhead gas, timing)"></textarea>' +
      '<button type="submit">Send lead</button>';

    var form = el("form", "frio-chat-form");
    var input = document.createElement("input");
    input.type = "text";
    input.placeholder = "Ask about gensets, service, coverage…";
    input.autocomplete = "off";
    input.maxLength = 1000;
    var send = document.createElement("button");
    send.type = "submit";
    send.textContent = "Send";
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
      if (open) {
        panel.classList.add("open");
        input.focus();
      } else {
        panel.classList.remove("open");
      }
    }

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
