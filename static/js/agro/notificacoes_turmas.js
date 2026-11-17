(function () {
  "use strict";

  const socketConfig = document.querySelector("[data-notification-socket]");
  const toast = document.querySelector("[data-notification-toast]");
  const toastLink = document.querySelector("[data-notification-toast-link]");
  const toastTitle = document.querySelector("[data-notification-toast-title]");
  const toastMessage = document.querySelector("[data-notification-toast-message]");
  const toastClose = document.querySelector("[data-notification-toast-close]");
  const badge = document.querySelector("[data-unread-count]");
  let toastTimeout = null;
  let receivedSocketNotification = false;

  function csrfToken(form) {
    const field = form && form.querySelector("[name='csrfmiddlewaretoken']");
    if (field && field.value) return field.value;
    const cookie = document.cookie.split(";").map((part) => part.trim())
      .find((part) => part.startsWith("csrftoken="));
    if (cookie) return decodeURIComponent(cookie.slice("csrftoken=".length));
    const source = document.querySelector("[data-csrf-source] input[name='csrfmiddlewaretoken']");
    return source ? source.value : "";
  }

  function updateUnreadCount(value) {
    if (!badge) return;
    const count = Math.max(0, Number(value) || 0);
    badge.textContent = String(count);
    badge.hidden = count === 0;
    if (socketConfig) socketConfig.dataset.unreadCount = String(count);
  }

  async function loadUnreadCount() {
    if (!socketConfig || !socketConfig.dataset.unreadUrl) return;
    try {
      const response = await fetch(socketConfig.dataset.unreadUrl, {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) return;
      const data = await response.json();
      if (data.ok && !receivedSocketNotification) updateUnreadCount(data.nao_lidas);
    } catch (error) {
      // A contagem não deve bloquear a navegação quando a rede falhar.
    }
  }

  function markCurrentListRead() {
    document.querySelectorAll(".notificacao-item.is-unread").forEach((item) => {
      item.classList.remove("is-unread");
      const form = item.querySelector("form[action*='/lida/']");
      if (form) {
        const label = document.createElement("span");
        label.className = "notificacao-read-label";
        label.textContent = "Lida";
        form.replaceWith(label);
      }
    });
  }

  function showFeedback(message, isError) {
    const feedback = document.querySelector("[data-notification-feedback]");
    if (!feedback) return;
    feedback.textContent = message;
    feedback.hidden = false;
    feedback.dataset.state = isError ? "error" : "success";
  }

  function hideToast() {
    if (toast) toast.hidden = true;
    window.clearTimeout(toastTimeout);
  }

  if (toastClose) toastClose.addEventListener("click", hideToast);
  if (toastLink) {
    toastLink.addEventListener("click", (event) => {
      const postUrl = toastLink.dataset.openPostUrl;
      if (!postUrl) return;
      event.preventDefault();
      const destination = new URL(postUrl, window.location.origin);
      if (destination.origin !== window.location.origin) return;
      const form = document.createElement("form");
      form.method = "post";
      form.action = destination.pathname + destination.search;
      const csrf = document.createElement("input");
      csrf.type = "hidden";
      csrf.name = "csrfmiddlewaretoken";
      csrf.value = csrfToken(null);
      form.appendChild(csrf);
      document.body.appendChild(form);
      form.submit();
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && toast && !toast.hidden) hideToast();
  });

  document.querySelectorAll("[data-mark-all-notifications]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = form.querySelector("button[type='submit']");
      if (!button || button.disabled) return;
      const originalText = button.textContent;
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "Aguarde…";
      try {
        const response = await fetch(form.action, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            Accept: "application/json",
            "X-CSRFToken": csrfToken(form),
          },
          body: new FormData(form),
        });
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error("Não foi possível atualizar as notificações.");
        updateUnreadCount(0);
        markCurrentListRead();
        form.remove();
        hideToast();
        showFeedback("Todas as notificações foram marcadas como lidas.", false);
      } catch (error) {
        showFeedback("Falha ao atualizar. Tente novamente.", true);
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = originalText;
      }
    });
  });

  // Ações tradicionais continuam funcionando com redirecionamento e feedback.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.matches("[data-mark-all-notifications]")) return;
    const confirmation = form.dataset.confirm;
    if (confirmation && !window.confirm(confirmation)) {
      event.preventDefault();
      return;
    }
    const button = event.submitter;
    if (button && button.matches("[data-disable-submit]") && !button.disabled) {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "Aguarde…";
    }
  });

  function seenBefore(id) {
    const key = "turma-notification-seen:" + (socketConfig.dataset.userId || "user");
    try {
      const seen = JSON.parse(sessionStorage.getItem(key) || "[]");
      if (seen.includes(String(id))) return true;
      seen.push(String(id));
      sessionStorage.setItem(key, JSON.stringify(seen.slice(-60)));
    } catch (error) {
      // O aviso ainda funciona se o navegador bloquear sessionStorage.
    }
    return false;
  }

  function showNotification(notification) {
    if (!notification || !notification.id || seenBefore(notification.id)) return;
    receivedSocketNotification = true;
    if (toast && toastLink && toastTitle && toastMessage) {
      toastLink.href = notification.url || socketConfig.dataset.notificationsUrl;
      toastLink.dataset.openPostUrl = notification.url || "";
      toastTitle.textContent = notification.title || "Nova notificação";
      toastMessage.textContent = notification.message || "Você recebeu uma atualização.";
      toast.hidden = false;
      window.clearTimeout(toastTimeout);
      toastTimeout = window.setTimeout(hideToast, 9000);
    }
    if (notification.unread_count !== undefined) updateUnreadCount(notification.unread_count);
  }

  function connectWebSocket() {
    if (!socketConfig || socketConfig.dataset.enabled !== "true" || !window.WebSocket) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = protocol + "//" + window.location.host + socketConfig.dataset.socketPath;
    let retryDelay = 1000;
    let stopped = false;
    let keepalive = null;

    function open() {
      if (stopped) return;
      const socket = new WebSocket(url);
      socket.addEventListener("open", () => {
        retryDelay = 1000;
        keepalive = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "keepalive" }));
        }, 25000);
      });
      socket.addEventListener("message", (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload.type === "notification") showNotification(payload);
        } catch (error) {
          // Mensagens malformadas não devem interromper a conexão.
        }
      });
      socket.addEventListener("close", (event) => {
        window.clearInterval(keepalive);
        if (stopped || event.code === 4401 || event.code === 4403) return;
        window.setTimeout(open, retryDelay);
        retryDelay = Math.min(retryDelay * 2, 30000);
      });
    }

    open();
    window.addEventListener("beforeunload", () => {
      stopped = true;
      window.clearInterval(keepalive);
    }, { once: true });
  }

  connectWebSocket();
  loadUnreadCount();
})();
