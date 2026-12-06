// Light or dark theme. Loaded in <head> so the page never flashes in the wrong colours.
// The choice stays in this browser (dark is the default: photos read better on it).
(function () {
  var KEY = "studio-theme";
  function set(v) {
    document.documentElement.dataset.theme = v;
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.content = v === "light" ? "#FFFFFF" : "#0F0E0B";
  }
  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) { /* private mode */ }
  set(saved === "light" ? "light" : "dark");
  window.studioTheme = {
    get: function () { return document.documentElement.dataset.theme; },
    toggle: function () {
      var v = this.get() === "light" ? "dark" : "light";
      set(v);
      try { localStorage.setItem(KEY, v); } catch (e) { /* stays for this page only */ }
      return v;
    },
  };
})();
