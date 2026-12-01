"use strict";

const search = document.querySelector("#filter");
const results = document.querySelector("#results");
const status = document.querySelector("#status");
const counts = new Intl.NumberFormat("fr");
let catalogue = [];

function render() {
  const query = search.value.toLowerCase().trim();
  const matches = catalogue.filter(({title_id, build}) => title_id.includes(query) || build.includes(query));
  status.textContent = matches.length > 0
    ? `${counts.format(matches.length)} ${matches.length === 1 ? "index publié" : "index publiés"}`
    : catalogue.length > 0 ? "Aucun index ne correspond à cette recherche." : "Aucun index publié pour le moment.";
  const rows = matches.map(({title_id, build, key_count}) => {
    const row = document.createElement("li");
    const detail = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${title_id.toUpperCase()} · ${counts.format(key_count)} clés`;
    const hash = document.createElement("code");
    hash.textContent = build;
    detail.append(title, hash);
    const link = document.createElement("a");
    link.href = `v1/index/${title_id}/${build}.json`;
    link.download = `${title_id}-${build}.json`;
    link.textContent = "Télécharger";
    link.setAttribute("aria-label", `Télécharger l’index pour ${title_id}, version ${build}`);
    row.append(detail, link);
    return row;
  });
  results.replaceChildren(...rows);
}

search.addEventListener("input", render);
fetch("catalogue.json")
  .then((response) => {
    if (!response.ok) throw new Error("Catalogue indisponible");
    return response.json();
  })
  .then((entries) => {
    if (!Array.isArray(entries)) throw new Error("Catalogue invalide");
    catalogue = entries.filter((entry) => entry && typeof entry.title_id === "string"
      && entry.title_id.length === 8 && /^[0-9a-f]+$/.test(entry.title_id)
      && typeof entry.build === "string" && entry.build.length === 64 && /^[0-9a-f]+$/.test(entry.build)
      && Number.isInteger(entry.key_count) && entry.key_count >= 1 && entry.key_count <= 50000);
    search.disabled = catalogue.length === 0;
    render();
  })
  .catch(() => { status.textContent = "Le catalogue est indisponible. Réessayez dans quelques instants."; });
