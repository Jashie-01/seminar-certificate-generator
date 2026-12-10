const eye = document.getElementById("eye");

if (eye) {
  eye.onclick = function () {
    const password = document.getElementById("pw");
    const slash = document.getElementById("slash");
    const show = password.type === "password";

    password.type = show ? "text" : "password";
    this.setAttribute("aria-pressed", show);
    this.setAttribute("aria-label", show ? "Hide password" : "Show password");
    slash.setAttribute("visibility", show ? "visible" : "hidden");
  };
}
