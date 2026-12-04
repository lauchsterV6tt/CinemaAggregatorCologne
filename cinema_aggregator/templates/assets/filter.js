/* Filter toggles for the day grid: "Nur ältere Filme" and
   "Nur Abendvorstellungen" can be combined; "Alle Filme" resets both.
   Films from 2010 on carry the .film-new class (set at build time) and are
   hidden in older mode; films with an unknown release year stay visible.
   Rows at 18:00 or later carry the .row-evening class (set at build time)
   and are the only rows kept in evening mode. Rows left without a visible
   film are dropped as well. */
(function () {
  var buttons = document.querySelectorAll(".film-filter .filter-btn");
  if (!buttons.length) return;

  var state = { old: false, evening: false };

  function apply() {
    document.body.classList.toggle("only-old", state.old);
    document.body.classList.toggle("only-evening", state.evening);
    document.querySelectorAll("table.grid tbody tr").forEach(function (tr) {
      var keep = true;
      if (state.old) keep = !!tr.querySelector(".film:not(.film-new)");
      if (keep && state.evening) keep = tr.classList.contains("row-evening");
      tr.style.display = keep ? "" : "none";
    });
    buttons.forEach(function (btn) {
      var mode = btn.dataset.mode;
      var pressed = mode === "all" ? !(state.old || state.evening) : state[mode];
      btn.setAttribute("aria-pressed", String(pressed));
    });
  }

  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var mode = btn.dataset.mode;
      if (mode === "all") {
        state.old = false;
        state.evening = false;
      } else if (mode in state) {
        state[mode] = !state[mode];
      }
      apply();
    });
  });
})();
