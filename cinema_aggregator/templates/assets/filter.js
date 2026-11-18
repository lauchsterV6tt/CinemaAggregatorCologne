/* "Show All Films" / "Show only older Films" toggle for the day grid.
   Films from 2010 on carry the .film-new class (set at build time) and are
   hidden in older mode; films with an unknown release year stay visible.
   Rows left without a visible film are dropped as well. */
(function () {
  var buttons = document.querySelectorAll(".film-filter .filter-btn");
  if (!buttons.length) return;

  function apply(mode) {
    var onlyOld = mode === "old";
    document.body.classList.toggle("only-old", onlyOld);
    document.querySelectorAll("table.grid tbody tr").forEach(function (tr) {
      var keep = !onlyOld || tr.querySelector(".film:not(.film-new)");
      tr.style.display = keep ? "" : "none";
    });
    buttons.forEach(function (btn) {
      btn.setAttribute("aria-pressed", String(btn.dataset.mode === mode));
    });
  }

  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      apply(btn.dataset.mode);
    });
  });
})();
