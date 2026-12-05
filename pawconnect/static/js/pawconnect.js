// PawConnect: small progressive enhancements. Every page also works without JavaScript.
document.addEventListener("DOMContentLoaded", () => {
  // Show/hide password buttons (hidden until JS runs, so they never appear broken).
  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.dataset.passwordToggle);
    if (!input) return;
    button.hidden = false;
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  // After a failed submit, move focus to the error summary so keyboard and screen reader users hear it.
  const summary = document.querySelector("[data-error-summary]");
  if (summary) summary.focus();

  // Prevent double submits: disable the button and show a loading label.
  document.querySelectorAll("form[data-submit-once]").forEach((form) => {
    form.addEventListener("submit", () => {
      const button = form.querySelector("button[type=submit]");
      if (!button) return;
      // Re-show the password as hidden so the browser doesn't offer to save a plain-text field.
      form.querySelectorAll("[data-password-toggle]").forEach((toggle) => {
        const input = document.getElementById(toggle.dataset.passwordToggle);
        if (input) input.type = "password";
      });
      button.setAttribute("aria-disabled", "true");
      if (button.dataset.loadingText) button.textContent = button.dataset.loadingText;
      form.addEventListener("submit", (event) => event.preventDefault());
    });
  });

  // Close the mobile menu with Escape.
  const menu = document.querySelector(".nav-mobile");
  if (menu) {
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        menu.querySelector("summary").focus();
      }
    });
  }
});
