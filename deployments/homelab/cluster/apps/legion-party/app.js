"use strict";
const el = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const human = (n) => (typeof n === "number" ? fmt.format(n) : "—");
const rate = (n) => (typeof n === "number" ? `${human(n / 1e6)}M` : "—");
const titles = {
  roster: "Party roster",
  skills: "Skills & buffs",
  supplies: "Supplies",
};
let tab = "roster",
  model,
  fetched = 0,
  reachable = false;
function tag(type, text, cls) {
  const element = document.createElement(type);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function pair(parent, title, value) {
  const row = tag("div", undefined, "pair");
  row.append(tag("span", title), tag("span", value ?? "—"));
  parent.append(row);
}
function bar(parent, title, value, max) {
  const line = tag("div", undefined, `barrow ${title.toLowerCase()}`);
  const gauge = tag("progress");
  gauge.max = 100;
  gauge.setAttribute("aria-label", title);
  const known = Number.isFinite(value) && max > 0;
  const percent = known ? Math.max(0, Math.min(100, (100 * value) / max)) : 0;
  gauge.value = percent;
  line.append(
    tag("span", title),
    gauge,
    tag("span", known ? `${human(percent)}%` : "—"),
  );
  parent.append(line);
}
function card(character, online) {
  const article = tag("article");
  const head = tag("div", undefined, "card-head");
  head.append(
    tag("h3", character.name),
    tag("span", `Lv. ${human(character.level)}`, "level"),
  );
  article.append(
    head,
    tag(
      "div",
      [character.role, character.server].filter(Boolean).join(" · "),
      "role",
    ),
  );
  if (!online)
    article.append(
      tag(
        "p",
        `Last seen ${new Date(character.received_at * 1000).toLocaleTimeString()}`,
        "bad",
      ),
    );
  if (online && character.dead) article.append(tag("p", "Fallen", "bad"));
  const info = tag("div", undefined, "info");
  if (tab === "roster") {
    bar(article, "HP", character.hp, character.hp_max);
    bar(article, "MP", character.mp, character.mp_max);
    bar(article, "XP", character.xp, character.max_xp);
    pair(info, "Experience / min", rate(character.xp_rate));
    pair(info, "Weapon", character.weapon);
    if (character.shield) pair(info, "Shield", character.shield);
    pair(info, "Profile", character.profile || "Default");
    pair(info, "Training area", character.camp);
    pair(info, "Radius", human(character.radius));
    pair(
      info,
      "Position",
      Number.isFinite(character.x)
        ? `${human(character.x)}, ${human(character.y)}`
        : null,
    );
    pair(info, "Party size", human(character.party_size));
  } else if (tab === "supplies") {
    pair(info, "HP potions", human(character.potions?.hp));
    pair(info, "MP potions", human(character.potions?.mp));
    pair(info, "Bag slots free", human(character.free_slots));
    pair(info, "Lowest durability", human(character.durability));
    pair(info, "Gold", human(character.gold));
    pair(info, "Storage gold", human(character.bank_gold));
  } else {
    for (const [skill, lv] of Object.entries(character.masteries || {}))
      pair(info, skill, `Lv. ${lv}`);
    pair(info, "Skill points", human(character.sp));
    const tags = tag("div", undefined, "tags");
    for (const buff of character.buffs || [])
      tags.append(tag("span", buff, "tag"));
    if (!tags.children.length)
      tags.append(tag("span", "No buffs reported", "muted"));
    info.append(tags);
  }
  article.append(info);
  return article;
}
function render() {
  const now = (model?.now || 0) + (performance.now() - fetched) / 1000,
    rows = model?.members || [];
  const fresh = (c) => reachable && c.online && now - c.received_at <= 90;
  const online = rows.filter(fresh),
    rates = online.map((c) => c.xp_rate).filter(Number.isFinite);
  const zones = [
    ...new Set(online.map((c) => c.zone || c.camp).filter(Boolean)),
  ];
  const mobs = online.flatMap((c) => c.mobs || []);
  const nearby = [...new Set(mobs)]
    .sort(
      (a, b) =>
        mobs.filter((x) => x === b).length - mobs.filter((x) => x === a).length,
    )
    .slice(0, 3);
  el("camp").textContent =
    zones.length === 1
      ? zones[0]
      : online.length
        ? "Active training areas"
        : "Waiting for characters";
  el("phase").textContent = online.length
    ? [
        zones.length > 1 ? zones.join(" · ") : "",
        nearby.length ? `Nearby: ${nearby.join(", ")}` : "",
      ]
        .filter(Boolean)
        .join("  ·  ")
    : "The monitor shows characters as they report.";
  el("count").textContent = `${online.length} / ${rows.length}`;
  el("rate").textContent =
    rates.length && rates.length === online.length
      ? rate(rates.reduce((a, b) => a + b, 0) / rates.length)
      : "—";
  el("connection").textContent = !reachable
    ? "Connection unavailable"
    : online.length
      ? "●  Live"
      : "Waiting for reports";
  el("connection").className = online.length ? "live" : "warn";
  el("viewtitle").textContent = titles[tab];
  el("updated").textContent = rows.length
    ? `Last report ${new Date(Math.max(...rows.map((c) => c.received_at)) * 1000).toLocaleTimeString()}`
    : "";
  el("cards").replaceChildren(...rows.map((c) => card(c, fresh(c))));
  el("range").textContent =
    tab === "roster" && online.length
      ? "XP rates use up to five minutes of reported experience."
      : "";
  document
    .querySelectorAll("nav button")
    .forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.tab === tab)),
    );
}
async function refresh() {
  try {
    const response = await fetch("/api/party", {
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw Error();
    model = await response.json();
    fetched = performance.now();
    reachable = true;
  } catch {
    reachable = false;
  }
  render();
  setTimeout(refresh, 10000);
}
document.querySelector("nav").addEventListener("click", (event) => {
  if (titles[event.target.dataset.tab]) {
    tab = event.target.dataset.tab;
    render();
  }
});
refresh();
