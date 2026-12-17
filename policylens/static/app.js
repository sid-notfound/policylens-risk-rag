const form = document.getElementById("ask-form");
const userSelect = document.getElementById("user_id");
const statusEl = document.getElementById("status");
const answerEl = document.getElementById("answer");
const passagesEl = document.getElementById("passages");

async function loadUsers() {
  const response = await fetch("/users");
  const data = await response.json();
  userSelect.innerHTML = "";
  for (const user of data.users) {
    const option = document.createElement("option");
    option.value = user.id;
    option.textContent = `${user.display_name} (${user.roles.join(", ")})`;
    if (user.id === "credit_officer") option.selected = true;
    userSelect.appendChild(option);
  }
}

function show(el, html) {
  el.hidden = false;
  el.innerHTML = html;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  show(statusEl, "<p class='meta'>Searching and checking citations…</p>");
  answerEl.hidden = true;
  passagesEl.hidden = true;
  const payload = {
    question: document.getElementById("question").value,
    user_id: userSelect.value,
    as_of: document.getElementById("as_of").value,
  };
  const response = await fetch("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    show(statusEl, `<p class="refused">${data.detail || "Request failed"}</p>`);
    return;
  }
  const klass = data.status === "answered" ? "answered" : "refused";
  show(statusEl, `<p class="${klass}"><strong>${data.status}</strong> · ${Math.round(data.latency_ms)} ms</p>`);
  if (data.status === "answered") {
    const claims = (data.claims || [])
      .map((claim) => `<li>${claim.text} <span class="meta">[${claim.chunk_id}]</span></li>`)
      .join("");
    show(answerEl, `<h2>Answer</h2><p>${data.answer}</p><ul>${claims}</ul>`);
  } else {
    show(answerEl, `<h2>No answer released</h2><p>${data.reason}</p>`);
  }
  const passages = (data.retrieved || [])
    .map(
      (item) => `<article class="passage">
        <p class="meta">${item.chunk_id} · ${item.title} v${item.version} · ${item.heading}</p>
        <pre>${item.text}</pre>
      </article>`
    )
    .join("");
  show(passagesEl, `<h2>Retrieved passages</h2>${passages || "<p>No passages were retrieved.</p>"}`);
});

loadUsers();
