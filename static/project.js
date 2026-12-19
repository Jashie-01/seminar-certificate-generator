(() => {
  const themeButtons = document.querySelectorAll("[data-theme-toggle]");
  const historyBackLinks = document.querySelectorAll("[data-history-back]");
  const storageKey = "sertipy-project-theme";
  const root = document.documentElement;

  historyBackLinks.forEach((link) => {
    link.addEventListener("click", (event) => {
      if (window.history.length > 1) {
        event.preventDefault();
        window.history.back();
      }
    });
  });

  const updateThemeButtons = () => {
    const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
    const label = `Switch to ${nextTheme} mode`;

    themeButtons.forEach((button) => {
      button.textContent = label;
      button.setAttribute("aria-label", label);
    });
  };

  themeButtons.forEach((button) => {
    button.addEventListener("click", () => {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      window.localStorage.setItem(storageKey, root.dataset.theme);
      updateThemeButtons();
    });
  });

  updateThemeButtons();
})();
