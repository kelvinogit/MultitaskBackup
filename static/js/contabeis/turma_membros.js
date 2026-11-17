(function () {
  "use strict";

  const searchBox = document.querySelector("[data-turma-search]");
  if (!searchBox) return;

  const form = searchBox.querySelector("[data-user-search-form]");
  const input = form && form.querySelector("input[type='search'], input[name='busca']");
  const feedback = searchBox.querySelector("[data-user-search-feedback]");
  const minChars = 2;
  let timer = null;
  let controller = null;
  let sequence = 0;
  let lastQuery = null;

  function csrfToken() {
    const cookie = document.cookie.split(";").map((part) => part.trim())
      .find((part) => part.startsWith("csrftoken="));
    if (cookie) return decodeURIComponent(cookie.slice("csrftoken=".length));
    const source = searchBox.querySelector("[data-csrf-source] input[name='csrfmiddlewaretoken']");
    return source ? source.value : "";
  }

  function clearResults() {
    const results = searchBox.querySelector("[data-user-search-results]");
    if (results) results.remove();
    const oldEmpty = searchBox.querySelector("[data-user-search-empty]");
    if (oldEmpty) oldEmpty.remove();
    const oldShortHint = searchBox.querySelector("[data-user-search-short]");
    if (oldShortHint) oldShortHint.remove();
  }

  function setFeedback(message, state) {
    if (!feedback) return;
    feedback.textContent = message;
    feedback.dataset.state = state || "";
    feedback.hidden = !message;
  }

  function cancelInFlightSearch() {
    if (controller) controller.abort();
    controller = null;
    sequence += 1;
  }

  function submitInvite(user) {
    const inviteForm = document.createElement("form");
    inviteForm.method = "post";
    inviteForm.action = searchBox.dataset.inviteUrl;
    inviteForm.className = "turma-invite-result-form";

    const csrf = document.createElement("input");
    csrf.type = "hidden";
    csrf.name = "csrfmiddlewaretoken";
    csrf.value = csrfToken();
    inviteForm.appendChild(csrf);

    const userId = document.createElement("input");
    userId.type = "hidden";
    userId.name = "convidado_id";
    userId.value = String(user.id);
    inviteForm.appendChild(userId);

    const button = document.createElement("button");
    button.type = "submit";
    button.className = user.pode_convidar
      ? "turmas-primary-button"
      : "turma-danger-button turma-state-button";
    button.textContent = user.pode_convidar ? "Enviar convite" : user.estado_rotulo;
    button.disabled = !user.pode_convidar;
    button.dataset.disableSubmit = "";
    inviteForm.appendChild(button);
    return inviteForm;
  }

  function renderResults(users) {
    clearResults();
    if (!users.length) {
      setFeedback("Nenhum usuário ativo encontrado.", "empty");
      return;
    }

    setFeedback("", "");
    const list = document.createElement("ul");
    list.className = "turma-search-results";
    list.dataset.userSearchResults = "";
    list.setAttribute("aria-label", "Resultados da busca");
    users.forEach((user) => {
      const item = document.createElement("li");
      const identity = document.createElement("span");
      identity.className = "turma-search-identity";
      const name = document.createElement("strong");
      name.textContent = user.nome;
      const state = document.createElement("small");
      const activeDot = document.createElement("span");
      activeDot.className = "turma-account-status";
      activeDot.setAttribute("aria-hidden", "true");
      state.append(activeDot, document.createTextNode("Conta ativa · " + user.estado_rotulo));
      identity.append(name, state);
      item.append(identity, submitInvite(user));
      list.appendChild(item);
    });
    searchBox.appendChild(list);
  }

  async function search(query) {
    const normalized = query.trim();
    if (normalized.length < minChars) {
      if (controller) controller.abort();
      lastQuery = null;
      clearResults();
      setFeedback(normalized ? "Digite pelo menos dois caracteres." : "", "");
      return;
    }
    if (normalized === lastQuery) {
      setFeedback("", "");
      return;
    }

    if (controller) controller.abort();
    controller = new AbortController();
    const thisSequence = ++sequence;
    clearResults();
    setFeedback("Buscando usuários…", "loading");

    try {
      const url = new URL(searchBox.dataset.searchUrl, window.location.origin);
      url.searchParams.set("busca", normalized);
      const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      const data = await response.json();
      if (thisSequence !== sequence) return;
      if (!response.ok || !data.ok) throw new Error("Não foi possível carregar os usuários.");
      lastQuery = normalized;
      renderResults(data.resultados || []);
    } catch (error) {
      if (error.name === "AbortError" || thisSequence !== sequence) return;
      clearResults();
      setFeedback("Falha ao buscar usuários. Verifique sua conexão e tente novamente.", "error");
      lastQuery = null;
    }
  }

  if (form && input) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      window.clearTimeout(timer);
      cancelInFlightSearch();
      search(input.value);
    });
    input.addEventListener("input", () => {
      window.clearTimeout(timer);
      cancelInFlightSearch();
      if (input.value.trim().length < minChars) {
        search(input.value);
        return;
      }
      timer = window.setTimeout(() => search(input.value), 350);
    });
    if (input.value.trim().length >= minChars) search(input.value);
  }

  document.addEventListener("submit", (event) => {
    const submittedForm = event.target;
    if (!(submittedForm instanceof HTMLFormElement)) return;
    const confirmation = submittedForm.dataset.confirm;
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
})();
