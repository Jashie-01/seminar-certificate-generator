const menuToggle = document.getElementById("landing-menu-toggle");
const landingNav = document.getElementById("landing-nav");

if (menuToggle && landingNav) {
  menuToggle.addEventListener("click", () => {
    const expanded = menuToggle.getAttribute("aria-expanded") === "true";
    menuToggle.setAttribute("aria-expanded", String(!expanded));
    landingNav.classList.toggle("is-open", !expanded);
  });

  landingNav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      menuToggle.setAttribute("aria-expanded", "false");
      landingNav.classList.remove("is-open");
    });
  });
}
