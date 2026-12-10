function addPasswordToggle(buttonId, inputId, slashId, label) {
  const eye = document.getElementById(buttonId);
  if (!eye) return;

  eye.onclick = function () {
    const password = document.getElementById(inputId);
    const slash = document.getElementById(slashId);
    const show = password.type === "password";

    password.type = show ? "text" : "password";
    this.setAttribute("aria-pressed", show);
    this.setAttribute("aria-label", `${show ? "Hide" : "Show"} ${label}`);
    slash.setAttribute("visibility", show ? "visible" : "hidden");
  };
}

addPasswordToggle("eye", "pw", "slash", "password");
addPasswordToggle("confirm-eye", "confirm-pw", "confirm-slash", "confirm password");
