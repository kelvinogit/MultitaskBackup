(function () {
  "use strict";

  document.querySelectorAll("[data-publication-form]").forEach(function (form) {
    const type = form.querySelector('[name="tipo"]');
    const fileInput = form.querySelector('[name="arquivo"]');
    const urlInput = form.querySelector('[name="url"]');
    const contentInput = form.querySelector('[name="conteudo"]');
    const fileField = form.querySelector("[data-publication-file-field]");
    const urlField = form.querySelector("[data-publication-url-field]");
    if (!type) return;

    function updatePublicationFields() {
      const fileType = ["slide", "pdf", "documento"].includes(type.value);
      const linkType = type.value === "link";
      if (fileField) fileField.hidden = !fileType;
      if (urlField) urlField.hidden = !linkType;
      if (fileInput) fileInput.required = fileType && form.dataset.hasFile !== "true";
      if (urlInput) urlInput.required = linkType;
      if (contentInput) {
        contentInput.required = !fileType && !linkType;
      }
    }

    type.addEventListener("change", updatePublicationFields);
    updatePublicationFields();
  });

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
