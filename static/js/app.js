/* Europass CV Builder — small progressive enhancements. */
(function () {
  "use strict";

  function onReady(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  /* ---------------------------------------------------------------- toasts */
  function toast(message, variant) {
    var container = document.getElementById("toast-container");
    if (!container) return;
    var el = document.createElement("div");
    el.className = "toast align-items-center text-bg-" + (variant || "dark") + " border-0";
    el.setAttribute("role", "alert");
    el.setAttribute("aria-live", "assertive");
    el.setAttribute("aria-atomic", "true");
    el.innerHTML =
      '<div class="d-flex"><div class="toast-body"></div>' +
      '<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>';
    el.querySelector(".toast-body").textContent = message;
    container.appendChild(el);
    var instance = window.bootstrap ? new window.bootstrap.Toast(el, { delay: 5000 }) : null;
    if (instance) instance.show();
    else el.classList.add("show");
    el.addEventListener("hidden.bs.toast", function () { el.remove(); });
  }

  /* ------------------------------------------------------- password toggle */
  function initPasswordToggles(root) {
    root.querySelectorAll("[data-toggle-password]").forEach(function (button) {
      if (button.dataset.bound === "1") return;
      button.dataset.bound = "1";
      button.addEventListener("click", function () {
        var input = document.getElementById(button.getAttribute("data-toggle-password"));
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        button.textContent = show ? "Hide" : "Show";
        button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });
  }

  /* ------------------------------------------------------ password strength */
  function scorePassword(value) {
    var score = 0;
    if (!value) return 0;
    if (value.length >= 10) score++;
    if (value.length >= 14) score++;
    if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score++;
    if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) score++;
    return Math.min(score, 4);
  }

  function initStrengthMeters(root) {
    root.querySelectorAll("[data-strength-for]").forEach(function (meter) {
      var input = document.getElementById(meter.getAttribute("data-strength-for"));
      if (!input || meter.dataset.bound === "1") return;
      meter.dataset.bound = "1";
      var bar = meter.querySelector(".ep-strength-bar span");
      var label = meter.querySelector(".ep-strength-label");
      var labels = ["Password strength", "Weak", "Fair", "Good", "Strong"];
      function update() {
        var score = scorePassword(input.value);
        meter.hidden = input.value.length === 0;
        meter.setAttribute("data-score", String(score));
        if (bar) bar.style.width = score === 0 ? "0%" : (score * 25) + "%";
        if (label) label.textContent = labels[score];
      }
      input.addEventListener("input", update);
      update();
    });
  }

  /* ------------------------------------------------------- avatar preview */
  function initAvatarPreview(root) {
    root.querySelectorAll('input[type="file"][accept*="image"], #id_avatar').forEach(function (input) {
      if (input.dataset.bound === "1") return;
      input.dataset.bound = "1";
      input.addEventListener("change", function () {
        var file = input.files && input.files[0];
        if (!file) return;
        if (file.size > 5 * 1024 * 1024) {
          toast("That image is larger than 5 MB.", "danger");
          return;
        }
        var preview = document.querySelector("[data-avatar-preview]");
        if (!preview) return;
        var reader = new FileReader();
        reader.onload = function (event) {
          preview.innerHTML = "";
          var img = document.createElement("img");
          img.src = event.target.result;
          img.alt = "";
          preview.appendChild(img);
        };
        reader.readAsDataURL(file);
      });
    });
  }

  /* --------------------------------------------------------- auto-dismiss */
  function initAlerts(root) {
    root.querySelectorAll(".alert-dismissible").forEach(function (alert) {
      if (alert.dataset.bound === "1") return;
      alert.dataset.bound = "1";
      window.setTimeout(function () {
        if (!alert.isConnected || !window.bootstrap) return;
        var instance = window.bootstrap.Alert.getOrCreateInstance(alert);
        instance.close();
      }, 7000);
    });
  }

  /* ------------------------------------------------------ CV editor preview */
  var CV_SUMMARY_PLACEHOLDER =
    "Your professional summary will appear here — two to four lines about your experience, strengths and what you want next.";

  function syncCvPreview() {
    if (!document.getElementById("cv-preview")) return;

    var role = document.getElementById("id_target_role");
    var summary = document.getElementById("id_summary");
    var template = document.getElementById("id_template");

    var roleOut = document.querySelector("[data-preview-role]");
    if (roleOut) roleOut.textContent = ((role && role.value) || "").trim() || "Your target role";

    if (summary) {
      var summaryOut = document.querySelector("[data-preview-summary]");
      var counter = document.querySelector("[data-summary-count]");
      var value = summary.value || "";
      if (summaryOut) summaryOut.textContent = value.trim() || CV_SUMMARY_PLACEHOLDER;
      if (counter) counter.textContent = String(value.length);
    }

    if (template) {
      var preview = document.getElementById("cv-preview");
      preview.className = preview.className.replace(/ep-cv-preview-\S+/g, "").trim();
      preview.className += " ep-cv-preview-" + template.value;
      var templateOut = document.querySelector("[data-preview-template]");
      if (templateOut && template.selectedIndex >= 0) {
        templateOut.textContent = template.options[template.selectedIndex].text;
      }
    }
  }

  function refreshCvPreview() {
    var preview = document.getElementById("cv-preview");
    if (!preview || !window.htmx || !preview.dataset.previewUrl) {
      syncCvPreview();
      return;
    }
    window.htmx
      .ajax("GET", preview.dataset.previewUrl, { target: "#cv-preview", swap: "outerHTML" })
      .then(function () {
        syncCvPreview();
      });
  }

  function initTextQuality(root) {
    root.querySelectorAll("textarea").forEach(function (textarea) {
      if (!textarea.hasAttribute("spellcheck")) textarea.setAttribute("spellcheck", "true");
      textarea.setAttribute("lang", document.documentElement.lang || "en");
    });

    root.querySelectorAll("textarea[name='responsibilities']").forEach(function (textarea) {
      if (textarea.dataset.qualityPrompt === "1") return;
      textarea.dataset.qualityPrompt = "1";
      var help = document.createElement("p");
      help.className = "form-text small ep-content-prompt";
      help.textContent =
        "Use a strong action verb and measurable evidence: “Created a dashboard that cut reporting time by 30%.”";
      textarea.insertAdjacentElement("afterend", help);
    });
  }

  function initCoverLetterProofreading(root) {
    root.querySelectorAll("[data-cover-letter-proofread]").forEach(function (button) {
      if (button.dataset.proofreadBound === "1") return;
      button.dataset.proofreadBound = "1";
      button.addEventListener("click", function () {
        var form = button.closest("form");
        var results = form && form.querySelector("[data-proofreading-results]");
        var csrfInput = form && form.querySelector('input[name="csrfmiddlewaretoken"]');
        if (!form || !results || !csrfInput) return;

        var labels = {
          motivation: "Motivation",
          skills_evidence: "Skills and evidence",
          employer_fit: "Employer fit"
        };
        var body = new URLSearchParams();
        body.set("csrfmiddlewaretoken", csrfInput.value);
        ["motivation", "skills_evidence", "employer_fit"].forEach(function (name) {
          var field = form.querySelector('[name="' + name + '"]');
          body.set(name, field ? field.value : "");
        });

        var originalText = button.textContent;
        button.disabled = true;
        button.textContent = "Checking text…";
        results.hidden = false;
        results.classList.remove("text-danger");
        results.textContent = "Sending only these section texts for proofreading…";

        window.fetch(button.dataset.url, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "X-CSRFToken": csrfInput.value
          },
          body: body.toString()
        }).then(function (response) {
          return response.json().then(function (payload) {
            if (!response.ok) throw new Error(payload.error || "Proofreading failed.");
            results.textContent = "";
            if (!payload.suggestions.length) {
              results.textContent = "No clear corrections found. Review the letter manually as well.";
              return;
            }

            var list = document.createElement("ul");
            list.className = "mb-0 ps-3";
            payload.suggestions.forEach(function (suggestion) {
              var item = document.createElement("li");
              var section = document.createElement("strong");
              section.textContent = labels[suggestion.section] || "Section";
              var detail = document.createElement("span");
              detail.textContent =
                ": " + suggestion.issue + " Suggested change: " + suggestion.suggestion;
              item.appendChild(section);
              item.appendChild(detail);
              list.appendChild(item);
            });
            results.appendChild(list);
          });
        }).catch(function (error) {
          results.classList.add("text-danger");
          results.textContent = error.message || "Proofreading failed. Please try again.";
        }).finally(function () {
          button.disabled = false;
          button.textContent = originalText;
        });
      });
    });
  }

  function initCvEditor() {
    if (!document.getElementById("cv-preview")) return;

    ["id_target_role", "id_summary", "id_template"].forEach(function (id) {
      var input = document.getElementById(id);
      if (!input) return;
      input.addEventListener("input", syncCvPreview);
      input.addEventListener("change", syncCvPreview);
    });

    syncCvPreview();
  }

  /* ------------------------------------------------------- live builder */
  function initBuilder(root) {
    var builder = root.querySelector("[data-builder]");
    if (!builder) return;

    var nav = builder.querySelector("[data-builder-nav]");
    var panels = builder.querySelectorAll("[data-builder-panel]");
    window.activateBuilderStep = activate;

    function activate(name, updateUrl) {
      if (!name) return;

      Array.prototype.forEach.call(panels, function (panel) {
        if (panel.getAttribute("data-builder-panel") === name) {
          panel.removeAttribute("hidden");
        } else {
          panel.setAttribute("hidden", "hidden");
        }
      });

      if (nav) {
        Array.prototype.forEach.call(nav.querySelectorAll("[data-step]"), function (link) {
          var active = link.getAttribute("data-step") === name;
          link.classList.toggle("is-active", active);
          link.setAttribute("aria-selected", active ? "true" : "false");
          link.tabIndex = active ? 0 : -1;
          if (active) link.setAttribute("aria-current", "step");
          else link.removeAttribute("aria-current");
        });
      }

      if (updateUrl && window.history && window.history.replaceState) {
        var url = new URL(window.location.href);
        url.searchParams.set("step", name);
        window.history.replaceState(null, "", url.pathname + url.search + url.hash);
      }
    }

    var initial = nav && nav.querySelector("[aria-current='step']");
    activate(initial ? initial.getAttribute("data-step") : "basics", false);

    if (nav) {
      nav.addEventListener("keydown", function (event) {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        var links = Array.prototype.slice.call(nav.querySelectorAll("[data-step]"));
        var current = links.indexOf(document.activeElement);
        if (current < 0) return;
        event.preventDefault();
        var nextIndex = current;
        if (event.key === "ArrowLeft") nextIndex = Math.max(0, current - 1);
        if (event.key === "ArrowRight") nextIndex = Math.min(links.length - 1, current + 1);
        if (event.key === "Home") nextIndex = 0;
        if (event.key === "End") nextIndex = links.length - 1;
        links[nextIndex].focus();
        links[nextIndex].click();
      });
    }

    builder.addEventListener("click", function (event) {
      if (!(event.target instanceof Element)) return;
      var trigger = event.target.closest("[data-step], [data-step-go]");
      if (!trigger || !builder.contains(trigger)) return;
      var name = trigger.getAttribute("data-step-go") || trigger.getAttribute("data-step");
      if (!name) return;
      event.preventDefault();

      if (trigger.hasAttribute("data-step-go")) {
        var activePanel = builder.querySelector("[data-builder-panel]:not([hidden])");
        var form = activePanel && activePanel.querySelector("form[data-autosave-form]");
        if (form && window.htmx) {
          window.__pendingBuilderTarget = name;
          form.addEventListener("invalid", function () {
            window.__pendingBuilderTarget = null;
          }, true);
          if (typeof form.requestSubmit === "function") form.requestSubmit();
          else window.htmx.trigger(form, "submit");
          return;
        }
      }

      activate(name, true);
      if (nav) nav.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }

  function setSaveStatus(text, state) {
    var elt = document.getElementById("builder-save-status");
    if (!elt) return;
    var label = elt.querySelector("[data-save-text]");
    if (label) label.textContent = text;
    elt.classList.toggle("is-error", state === "error");
    if (state === "saving") {
      elt.dataset.state = "saving";
    } else {
      delete elt.dataset.state;
    }
  }

  function initApplicationOrdering(root) {
    root.querySelectorAll("[data-section-order-list]").forEach(function (list) {
      if (list.dataset.bound === "1") return;
      list.dataset.bound = "1";
      var dragged = null;

      list.querySelectorAll("[data-section-id]").forEach(function (item) {
        item.addEventListener("dragstart", function () {
          dragged = item;
          item.classList.add("is-dragging");
        });
        item.addEventListener("dragend", function () {
          item.classList.remove("is-dragging");
          dragged = null;
          var form = list.closest("form");
          var order = Array.prototype.map.call(
            list.querySelectorAll("[data-section-id]"),
            function (entry) { return entry.dataset.sectionId; }
          );
          var field = form && form.querySelector("[name='section_order']");
          if (field) field.value = order.join(",");
        });
        item.addEventListener("dragover", function (event) {
          if (!dragged || dragged === item) return;
          event.preventDefault();
          var rect = item.getBoundingClientRect();
          var before = event.clientY < rect.top + rect.height / 2;
          list.insertBefore(dragged, before ? item : item.nextSibling);
        });
      });
    });

    root.querySelectorAll(".ep-entry-list").forEach(function (list) {
      if (list.dataset.orderBound === "1") return;
      list.dataset.orderBound = "1";
      var dragged = null;

      list.querySelectorAll("[data-entry-id]").forEach(function (item) {
        item.addEventListener("dragstart", function () {
          dragged = item;
          item.classList.add("is-dragging");
        });
        item.addEventListener("dragend", function () {
          item.classList.remove("is-dragging");
          var ids = Array.prototype.map.call(
            list.querySelectorAll("[data-entry-id]"),
            function (entry) { return entry.dataset.entryId; }
          );
          var section = item.dataset.entrySection;
          var action = document.querySelector(
            '[data-builder-panel="' + section + '"] form[action*="application-settings"]'
          );
          var url = action ? action.action : null;
          var builder = document.querySelector("[data-builder]");
          var cvPreview = builder && builder.querySelector("[data-preview-card]");
          if (!section || !ids.length) return;
          var pageUrl = window.location.pathname;
          var parts = pageUrl.split("/").filter(Boolean);
          var pk = parts[1];
          var postUrl = "/cvs/" + pk + "/application-settings/";
          var formData = new FormData();
          formData.append("action", "entry_order");
          formData.append("section", section);
          formData.append("order", ids.join(","));
          fetch(postUrl, {
            method: "POST",
            body: formData,
            headers: { "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value }
          }).catch(function () {});
          dragged = null;
        });
        item.addEventListener("dragover", function (event) {
          if (!dragged || dragged === item) return;
          event.preventDefault();
          var rect = item.getBoundingClientRect();
          var before = event.clientY < rect.top + rect.height / 2;
          list.insertBefore(dragged, before ? item : item.nextSibling);
        });
      });
    });
  }

  function initBuilderAutosave() {
    if (document.body.dataset.builderAutosave === "1") return;
    document.body.dataset.builderAutosave = "1";

    document.body.addEventListener("htmx:beforeRequest", function (event) {
      var elt = event.detail.elt;
      if (!elt || !elt.hasAttribute || !elt.hasAttribute("data-autosave-form")) return;
      setSaveStatus("Saving…", "saving");
    });

    document.body.addEventListener("htmx:afterRequest", function (event) {
      var elt = event.detail.elt;
      if (!elt || !elt.hasAttribute || !elt.hasAttribute("data-autosave-form")) return;

      if (event.detail.successful) {
        if (elt.hasAttribute("data-section-autosave")) {
          var result = event.detail.xhr
            ? event.detail.xhr.getResponseHeader("X-Builder-Autosave")
            : null;
          if (result === "saved") setSaveStatus("Saved automatically", "saved");
          if (result === "invalid") {
            setSaveStatus("Not saved — check this entry", "error");
          }
        }
        if (window.__pendingBuilderTarget) {
          var pendingTarget = window.__pendingBuilderTarget;
          window.__pendingBuilderTarget = null;
          window.setTimeout(function () {
            var status = document.getElementById("builder-save-status");
            if (status && status.classList.contains("is-error")) return;
            if (typeof window.activateBuilderStep === "function") {
              window.activateBuilderStep(pendingTarget, true);
              var nav = document.querySelector("[data-builder-nav]");
              if (nav) nav.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
          }, 50);
        }
        // Drop any picked file so a later keystroke does not re-upload the same photo.
        var file = elt.querySelector('input[type="file"]');
        if (file && file.value) file.value = "";
        return;
      }

      var status = event.detail.xhr ? event.detail.xhr.status : 0;
      if (status === 0) return;
      if (window.__pendingBuilderTarget) window.__pendingBuilderTarget = null;
      setSaveStatus("Couldn't save — try again", "error");
    });
  }

  /* ------------------------------------------------------ CV delete modal */
  function initCvDelete(root) {
    var modalEl = document.getElementById("deleteCvModal");
    if (!modalEl || !window.bootstrap) return;

    var modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
    var form = modalEl.querySelector("[data-delete-form]");
    var title = modalEl.querySelector("[data-delete-title]");

    root.querySelectorAll("[data-cv-delete]").forEach(function (link) {
      if (link.dataset.bound === "1") return;
      link.dataset.bound = "1";
      link.addEventListener("click", function (event) {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
        event.preventDefault();
        if (form) form.action = link.getAttribute("data-cv-action") || "#";
        if (title) title.textContent = link.getAttribute("data-cv-title") || "This CV";
        modal.show();
      });
    });
  }

  /* -------------------------------------------------------------- htmx UX */
  function initHtmx() {
    if (!window.htmx) return;

    document.body.addEventListener("click", function (event) {
      if (!(event.target instanceof Element)) return;
      var button = event.target.closest("[data-apply-ai-summary]");
      if (!button) return;

      var result = button.closest("[data-ai-result]");
      var draft = result && result.querySelector("[data-ai-summary-draft]");
      var summary = document.getElementById("id_summary");
      if (!draft || !summary) return;

      summary.value = draft.textContent.trim();
      summary.dispatchEvent(new Event("input", { bubbles: true }));
      button.disabled = true;
      button.textContent = "Draft added";
      toast("Summary draft added to your editor. Review it before saving.", "success");
    });

    document.body.addEventListener("htmx:responseError", function (event) {
      var status = event.detail.xhr ? event.detail.xhr.status : 0;
      if (status === 429) {
        toast("Too many requests. Please slow down and try again shortly.", "warning");
      } else if (status >= 500) {
        toast("Something went wrong on our side. Please try again.", "danger");
      } else {
        toast("We couldn't process that request. Please check the form and try again.", "danger");
      }
    });

    document.body.addEventListener("htmx:sendError", function () {
      toast("Network error — check your connection and try again.", "danger");
    });

    document.body.addEventListener("htmx:afterSettle", function (event) {
      var target = event.detail.target || document;
      initPasswordToggles(target);
      initStrengthMeters(target);
      initAvatarPreview(target);
      initAlerts(target);
      initCvDelete(target);
      initApplicationOrdering(target);
      initTextQuality(target);
      initCoverLetterProofreading(target);
    });

    document.body.addEventListener("cv-updated", refreshCvPreview);
    initBuilderAutosave();
  }

  function init(root) {
    initPasswordToggles(root);
    initStrengthMeters(root);
    initAvatarPreview(root);
    initAlerts(root);
    initCvDelete(root);
    initBuilder(root);
    initTemplateGallery(root);
    initApplicationOrdering(root);
    initTextQuality(root);
    initCoverLetterProofreading(root);
    initCvPrint(root);
  }

  function initTemplateGallery(root) {
    (root || document).querySelectorAll('[data-template-gallery]').forEach(function (gallery) {
      if (gallery.dataset.bound === '1') return;
      gallery.dataset.bound = '1';
      var selectId = gallery.getAttribute('data-template-select-id') || 'id_template';
      var select = document.getElementById(selectId);
      if (!select) return;
      var cards = gallery.querySelectorAll('[data-template-choice]');
      function sync() {
        var value = select.value;
        cards.forEach(function (card) {
          var active = card.getAttribute('data-template-choice') === value;
          card.classList.toggle('is-selected', active);
          card.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
      }
      cards.forEach(function (card) {
        card.addEventListener('click', function () {
          var value = card.getAttribute('data-template-choice');
          if (!value) return;
          if (card.getAttribute('data-template-locked') === '1') {
            toast('This template requires an active Premium subscription. You can still preview it here.', 'warning');
          }
          select.value = value;
          select.dispatchEvent(new Event('change', { bubbles: true }));
          sync();
        });
      });
      select.addEventListener('change', sync);
      sync();
    });
  }

  function initCvPrint(root) {
    var printPage = root.querySelector("[data-cv-print]");
    if (!printPage || printPage.dataset.printInitialized === "1") return;
    printPage.dataset.printInitialized = "1";

    root.querySelectorAll("[data-print-cv]").forEach(function (button) {
      button.addEventListener("click", function () {
        window.print();
      });
    });

    if (printPage.hasAttribute("data-auto-print")) {
      var printWhenReady = function () {
        window.setTimeout(function () { window.print(); }, 250);
      };
      if (document.readyState === "complete") printWhenReady();
      else window.addEventListener("load", printWhenReady, { once: true });
    }
  }

  onReady(function () {
    init(document);
    initCvEditor();
    initHtmx();
  });

  window.epToast = toast;
})();
