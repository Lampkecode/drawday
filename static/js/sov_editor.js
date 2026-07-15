// SOV spreadsheet editor: integer-cent math mirroring core/money.py.
// Client-side is a convenience preview — the server re-validates everything.
(function () {
  const grid = document.getElementById("sov-grid");
  if (!grid) return;

  const parseCents = (raw) => {
    const cleaned = String(raw || "").replace(/[$,\s]/g, "");
    if (cleaned === "") return 0;
    const value = Number(cleaned);
    return Number.isFinite(value) ? Math.round(value * 100) : 0;
  };
  const parseBps = (raw) => {
    const cleaned = String(raw || "").replace(/[%\s]/g, "");
    if (cleaned === "") return 0;
    const value = Number(cleaned);
    return Number.isFinite(value) ? Math.round(value * 100) : 0;
  };
  const fmt = (cents) =>
    "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const cell = (row, cls) => row.querySelector(cls);
  const rowValues = (row) => ({
    budget: parseCents(cell(row, ".js-budget")?.value),
    pct: parseBps(cell(row, ".js-pct")?.value),
    drawn: parseCents(cell(row, ".js-drawn")?.value),
    request: parseCents(cell(row, ".js-request")?.value),
  });

  function recomputeRow(row) {
    const v = rowValues(row);
    const balance = v.budget - v.drawn - v.request;
    const balanceCell = cell(row, ".js-balance");
    if (balanceCell) {
      balanceCell.textContent = v.budget || v.drawn || v.request ? fmt(balance) : "";
      balanceCell.style.color = balance < 0 ? "#c62828" : "";
    }
  }

  function autoRequest(row) {
    // request = budget × %complete − drawn to date (clamped at 0) — F1 rule
    const v = rowValues(row);
    const completed = Math.round((v.budget * v.pct) / 10000);
    const request = Math.max(0, completed - v.drawn);
    const requestInput = cell(row, ".js-request");
    if (requestInput) requestInput.value = request ? (request / 100).toFixed(2) : "";
  }

  function recomputeTotals() {
    let budget = 0, drawn = 0, request = 0, completed = 0;
    grid.querySelectorAll("tr.sov-row").forEach((row) => {
      const v = rowValues(row);
      budget += v.budget;
      drawn += v.drawn;
      request += v.request;
      completed += Math.round((v.budget * v.pct) / 10000);
    });
    const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
    set("total-budget", budget ? fmt(budget) : "");
    set("total-drawn", drawn ? fmt(drawn) : "");
    set("total-request", request ? fmt(request) : "");
    set("total-balance", budget ? fmt(budget - drawn - request) : "");
    set("total-pct", budget ? ((completed / budget) * 100).toFixed(1) + "%" : "");
  }

  grid.addEventListener("input", (event) => {
    const row = event.target.closest("tr.sov-row");
    if (!row) return;
    if (event.target.classList.contains("js-pct")) autoRequest(row);
    recomputeRow(row);
    recomputeTotals();
    row.classList.add("dirty");
  });

  // Enter = move down within the same column (spreadsheet muscle memory).
  grid.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.target.tagName !== "INPUT") return;
    event.preventDefault();
    const currentCell = event.target.closest("td");
    const row = currentCell.parentElement;
    const columnIndex = Array.prototype.indexOf.call(row.children, currentCell);
    let next = row.nextElementSibling;
    while (next && !next.classList.contains("sov-row")) next = next.nextElementSibling;
    const target = next && next.children[columnIndex]?.querySelector("input");
    if (target) target.focus({ preventScroll: false });
  });

  // Add more blank rows (names continue the new-N sequence).
  const addButton = document.getElementById("add-rows");
  if (addButton) {
    addButton.addEventListener("click", () => {
      const newRows = grid.querySelectorAll("tr.sov-new");
      const template = newRows[newRows.length - 1];
      let index = newRows.length;
      for (let i = 0; i < 5; i++, index++) {
        const clone = template.cloneNode(true);
        clone.dataset.prefix = `new-${index}`;
        clone.querySelectorAll("input").forEach((input) => {
          input.value = "";
          input.name = input.name.replace(/^new-\d+/, `new-${index}`);
        });
        template.parentElement.appendChild(clone);
      }
    });
  }

  grid.querySelectorAll("tr.sov-row").forEach(recomputeRow);
  recomputeTotals();
})();
