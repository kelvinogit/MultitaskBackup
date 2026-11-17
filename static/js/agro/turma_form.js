(function () {
  "use strict";

  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;

    const confirmMessage = form.dataset.confirm;
    if (confirmMessage && !window.confirm(confirmMessage)) {
      event.preventDefault();
      return;
    }

    const submitter = event.submitter;
    if (submitter && submitter.matches("[data-disable-submit]")) {
      submitter.disabled = true;
      submitter.setAttribute("aria-busy", "true");
      if (submitter.textContent.trim()) submitter.textContent = "Aguarde...";
    }
  });
})();
