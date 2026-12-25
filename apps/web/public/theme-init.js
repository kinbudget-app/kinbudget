// Applies a saved theme before the page paints. A separate file, as the CSP forbids inline scripts.
try {
  // "homepulse-theme" is the key from before the rename.
  var t = localStorage.getItem("kinbudget-theme") || localStorage.getItem("homepulse-theme");
  if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
} catch (e) {}
