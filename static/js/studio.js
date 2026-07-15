// Template studio: debounce the JSON editor into a live HTML preview and
// keep the hidden PDF form in sync.
(function () {
  const editor = document.getElementById("spec-editor");
  const frame = document.getElementById("preview-frame");
  const errorsBox = document.getElementById("spec-errors");
  const sectionSelect = document.getElementById("preview-section");
  if (!editor || !frame) return;

  let timer = null;

  async function refresh() {
    const body = new URLSearchParams({
      spec: editor.value,
      section: sectionSelect.value,
      csrfmiddlewaretoken: window.STUDIO.csrf,
    });
    let payload;
    try {
      const response = await fetch(window.STUDIO.previewUrl, {
        method: "POST",
        headers: { "X-CSRFToken": window.STUDIO.csrf },
        body,
      });
      payload = await response.json();
    } catch (err) {
      errorsBox.textContent = "Preview request failed: " + err;
      errorsBox.hidden = false;
      return;
    }
    if (payload.ok) {
      errorsBox.hidden = true;
      frame.srcdoc = payload.html;
    } else {
      errorsBox.innerHTML = payload.errors.map((e) => "• " + e).join("<br>");
      errorsBox.hidden = false;
    }
  }

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 400);
  }

  editor.addEventListener("input", schedule);
  sectionSelect.addEventListener("change", refresh);

  document.getElementById("btn-pdf").addEventListener("click", () => {
    const form = document.getElementById("pdf-form");
    form.querySelector("input[name=spec]").value = editor.value;
    form.querySelector("input[name=section]").value = sectionSelect.value;
    form.hidden = false;
    form.submit();
    form.hidden = true;
  });

  // Tab inserts two spaces inside the editor instead of leaving the field.
  editor.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    event.preventDefault();
    const { selectionStart, selectionEnd, value } = editor;
    editor.value = value.slice(0, selectionStart) + "  " + value.slice(selectionEnd);
    editor.selectionStart = editor.selectionEnd = selectionStart + 2;
  });

  refresh();
})();
