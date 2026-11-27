"""HTML-dashboard voor de watervoorraad-dienst (alles inline, geen externe bestanden).

De pagina haalt elke meting (5 s) /data, /historie en /meldingen op en tekent ze.
Alle tekst uit de dienst gaat via esc() of textContent: namen in berichten komen van buiten.
"""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Watervoorraad</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cpath d='M16 3C11 10 7 15 7 20a9 9 0 0 0 18 0c0-5-4-10-9-17z' fill='%232a78d6'/%3E%3C/svg%3E">
<style>
:root {
  color-scheme: light;
  --bg: #f3f4f1; --surface: #fcfcfb; --surface-2: #f0efec; --line: #e2e1dc;
  --text: #0b0b0b; --text-2: #52514e; --text-3: #7a7974;
  --water: #2a78d6; --water-soft: #cde2fb; --water-deep: #1c5cab;
  --s1: #2a78d6; --s2: #eb6834;
  --good: #0ca30c; --warning: #fab219; --serious: #ec835a; --critical: #d03b3b; --info: #6d6c66;
  --shadow: 0 1px 2px rgba(0,0,0,.05), 0 4px 16px rgba(0,0,0,.04);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #121211; --surface: #1a1a19; --surface-2: #242422; --line: #2f2f2c;
    --text: #f0efec; --text-2: #c3c2b7; --text-3: #8f8e86;
    --water: #3987e5; --water-soft: #1c3352; --water-deep: #86b6ef;
    --s1: #3987e5; --s2: #d95926; --info: #a3a29a;
    --shadow: none;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1200px; margin: 0 auto; padding: 20px 16px 48px; }
header { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px 24px; margin-bottom: 16px; }
.eyebrow { font-size: 12px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; color: var(--water); }
h1 { margin: 2px 0 0; font-size: 32px; letter-spacing: -.02em; line-height: 1.1; }
.sub { color: var(--text-2); font-size: 14px; margin-top: 4px; }
.live { text-align: right; font-size: 13px; color: var(--text-2); }
.live b { color: var(--text); font-variant-numeric: tabular-nums; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--good); margin-right: 6px; vertical-align: middle; }
.dot.weg { background: var(--critical); }
.puls { animation: puls 1.6s ease-out; }
@keyframes puls { 0% { box-shadow: 0 0 0 0 rgba(12,163,12,.55); } 100% { box-shadow: 0 0 0 10px rgba(12,163,12,0); } }
.aftel { height: 3px; background: var(--line); border-radius: 2px; margin-top: 6px; overflow: hidden; width: 180px; margin-left: auto; }
.aftel i { display: block; height: 100%; background: var(--water); width: 0; }

.meldingen { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; min-height: 34px; }
.melding { display: inline-flex; align-items: center; gap: 8px; padding: 6px 12px 6px 8px; border-radius: 999px;
  background: var(--surface); border: 1px solid var(--line); font-size: 13px; box-shadow: var(--shadow); }
.melding .ic { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; color: #fff; font-size: 12px; font-weight: 800; }
.melding.ok { color: var(--text-2); }

.grid { display: grid; gap: 16px; grid-template-columns: repeat(12, 1fr); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px; box-shadow: var(--shadow); min-width: 0; }
.c4 { grid-column: span 4; } .c8 { grid-column: span 8; } .c5 { grid-column: span 5; } .c7 { grid-column: span 7; } .c6 { grid-column: span 6; } .c12 { grid-column: span 12; }
@media (max-width: 980px) { .c4, .c5, .c7, .c6 { grid-column: span 6; } .c8 { grid-column: span 12; } }
@media (max-width: 680px) { .c4, .c5, .c7, .c6, .c8 { grid-column: span 12; } h1 { font-size: 26px; } .live { text-align: left; } .aftel { margin-left: 0; } }
.card h2 { margin: 0 0 2px; font-size: 15px; font-weight: 650; }
.card .bron { font-size: 12px; color: var(--text-3); margin-bottom: 12px; }

.tank-wrap { display: flex; gap: 16px; align-items: stretch; }
.tank { flex: 0 0 96px; }
.tank svg { width: 96px; height: 190px; display: block; }
.feiten { flex: 1; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.hero { font-size: 34px; font-weight: 700; letter-spacing: -.02em; line-height: 1; font-variant-numeric: tabular-nums; }
.hero small { font-size: 15px; font-weight: 500; color: var(--text-2); margin-left: 4px; }
.rij { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; border-top: 1px solid var(--line); padding-top: 6px; }
.rij span:first-child { color: var(--text-2); }
.rij span:last-child { font-variant-numeric: tabular-nums; text-align: right; }
.badge { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 650; padding: 3px 9px; border-radius: 999px; background: var(--surface-2); color: var(--text); width: fit-content; }
.badge i { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }

.pomp { display: flex; align-items: center; gap: 14px; margin-bottom: 10px; }
.pomp svg { width: 56px; height: 56px; flex: none; }
.pomp .draai { transform-origin: 28px 28px; animation: draai 1.2s linear infinite; }
@keyframes draai { to { transform: rotate(360deg); } }
.reden { font-size: 13px; color: var(--text-2); }

.chart { position: relative; }
.chart svg { width: 100%; height: auto; display: block; overflow: visible; }
.chart { min-height: 150px; }
.legenda { display: flex; gap: 16px; font-size: 12px; color: var(--text-2); margin: 0 0 6px; flex-wrap: wrap; }
.legenda i { display: inline-block; width: 14px; height: 3px; border-radius: 2px; vertical-align: middle; margin-right: 6px; }
.tip { position: absolute; pointer-events: none; background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 6px 9px; font-size: 12px; box-shadow: 0 4px 14px rgba(0,0,0,.12); white-space: nowrap; display: none; z-index: 5; }
.tip b { font-variant-numeric: tabular-nums; }
.as text { fill: var(--text-3); font-size: 11px; }
.as line { stroke: var(--line); }

.tegels { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }
.tegel { background: var(--surface-2); border-radius: 10px; padding: 10px 12px; }
.tegel .n { font-size: 12px; color: var(--text-2); }
.tegel .w { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
.tegel .w small { font-size: 13px; font-weight: 500; color: var(--text-2); margin-left: 2px; }

.verg { display: grid; gap: 12px; }
.verg .kop { display: flex; justify-content: space-between; font-size: 13px; color: var(--text-2); margin-bottom: 4px; }
.verg .kop b { color: var(--text); font-variant-numeric: tabular-nums; }
.balk { height: 10px; border-radius: 5px; background: var(--surface-2); position: relative; overflow: hidden; margin-bottom: 3px; }
.balk i { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 5px; }

.koppel { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px; }
.kop-item { border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
.kop-item .t { display: flex; align-items: center; gap: 8px; font-weight: 650; font-size: 14px; }
.kop-item .g { font-size: 12px; color: var(--text-2); margin-top: 2px; }
.kop-item .m { font-size: 12px; color: var(--text-3); margin-top: 4px; }

.feed { list-style: none; margin: 0; padding: 0; max-height: 280px; overflow: auto; }
.feed li { display: grid; grid-template-columns: 92px 1fr; gap: 10px; padding: 6px 0; border-top: 1px solid var(--line); font-size: 13px; }
.feed li:first-child { border-top: 0; }
.feed time { color: var(--text-3); font-variant-numeric: tabular-nums; }
footer { margin-top: 20px; font-size: 13px; color: var(--text-2); }
footer a { color: var(--water); text-decoration: none; margin-right: 12px; }
footer a:hover { text-decoration: underline; }
.leeg { color: var(--text-3); font-size: 13px; }
.kaartkop { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: wrap; }
.knoppen { display: inline-flex; background: var(--surface-2); border-radius: 8px; padding: 2px; }
.knoppen button { border: 0; background: transparent; color: var(--text-2); font: inherit; font-size: 12px; padding: 4px 10px; border-radius: 6px; cursor: pointer; }
.knoppen button[aria-pressed="true"] { background: var(--surface); color: var(--text); font-weight: 650; box-shadow: 0 1px 2px rgba(0,0,0,.12); }
.tabel { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.tabel th { text-align: right; font-weight: 600; color: var(--text-2); font-size: 12px; padding: 6px 8px; border-bottom: 1px solid var(--line); white-space: nowrap; }
.tabel td { text-align: right; padding: 7px 8px; border-bottom: 1px solid var(--line); white-space: nowrap; }
.tabel th:first-child, .tabel td:first-child { text-align: left; }
.tabel tr.lopend td { color: var(--text-2); font-style: italic; }
.tabel .mini { display: inline-block; height: 6px; border-radius: 3px; background: var(--water); vertical-align: middle; margin-right: 6px; opacity: .8; }
.scroll { overflow-x: auto; }
</style>
</head>
<body>
<main>
  <header>
    <div>
      <div class="eyebrow">Groep watervoorraad</div>
      <h1>Watervoorraad</h1>
      <div class="sub">Fictief tuinbouwbedrijf · alle waarden zijn nepdata · gekoppeld aan de andere groepen</div>
    </div>
    <div class="live">
      <div><span class="dot" id="dot"></span><span id="livetekst">verbinden…</span></div>
      <div>meting <b id="nr">–</b> · simulatie <b id="simtijd">–</b></div>
      <div class="aftel"><i id="aftel"></i></div>
    </div>
  </header>

  <div class="meldingen" id="meldingen"></div>

  <div class="grid">
    <section class="card c4">
      <h2>Regenwaterbassin</h2><div class="bron" id="bassin-bron">watermeter</div>
      <div class="tank-wrap"><div class="tank" id="bassin-tank"></div><div class="feiten" id="bassin-feiten"></div></div>
    </section>
    <section class="card c4">
      <h2>Voorraadsilo osmosewater</h2><div class="bron" id="silo-bron">meterstand</div>
      <div class="tank-wrap"><div class="tank" id="silo-tank"></div><div class="feiten" id="silo-feiten"></div></div>
    </section>
    <section class="card c4">
      <h2>Osmose-installatie</h2><div class="bron" id="osmose-bron">pomp</div>
      <div id="osmose"></div>
    </section>

    <section class="card c7">
      <div class="kaartkop"><div><h2>Verloop bassin en silo</h2><div class="bron" id="verloop-bron">laatste 24 simulatie-uren · vulgraad in %</div></div>
        <div class="knoppen" role="group" aria-label="periode"><button data-b="1" aria-pressed="true">24 uur</button><button data-b="3" aria-pressed="false">3 dagen</button><button data-b="7" aria-pressed="false">7 dagen</button><button data-b="14" aria-pressed="false">14 dagen</button></div></div>
      <div class="legenda"><span><i style="background:var(--s1)"></i>Bassin</span><span><i style="background:var(--s2)"></i>Silo</span></div>
      <div class="chart" id="verloop"><div class="tip" id="verloop-tip"></div></div>
    </section>
    <section class="card c5">
      <h2>Neerslag komende 24 uur</h2><div class="bron" id="weer-bron">weerbericht</div>
      <div id="weer-nu" style="margin-bottom:8px"></div>
      <div class="chart" id="regen"><div class="tip" id="regen-tip"></div></div>
    </section>

    <section class="card c4">
      <h2>Kasklimaat</h2><div class="bron" id="klimaat-bron">klimaatsensoren</div>
      <div class="tegels" id="klimaat"></div>
    </section>
    <section class="card c4">
      <h2>Plaagdetectie</h2><div class="bron">groep 5 · vangsten per vangplaat en risicoscore</div>
      <div id="plaag"></div>
    </section>
    <section class="card c4">
      <h2>Nevelinstallatie</h2><div class="bron" id="nevel-bron">plaagdetectie</div>
      <div id="nevel"></div>
    </section>
    <section class="card c4">
      <h2>Vergelijking met groep 6</h2><div class="bron">waterdienst van groep 6 · vulgraad in %</div>
      <div class="verg" id="groep6"></div>
    </section>

    <section class="card c8">
      <h2>Koppelingen</h2><div class="bron">data van de andere groepen · alleen getallen worden overgenomen, met een eigen reserve bij uitval</div>
      <div class="koppel" id="koppelingen"></div>
    </section>

    <section class="card c12">
      <h2>Dagoverzicht</h2><div class="bron">per simulatiedag · de bovenste regel is vandaag (loopt nog)</div>
      <div class="scroll"><table class="tabel" id="dagen"></table></div>
    </section>

    <section class="card c12">
      <h2>Gebeurtenissen</h2><div class="bron">pomp, regen, nevel, meldingen en water geven door groepen</div>
      <ul class="feed" id="feed"></ul>
    </section>
  </div>

  <footer>
    Voor verzamelapps (JSON):
    <a href="/data">/data</a><a href="/status">/status</a><a href="/koppelingen">/koppelingen</a>
    <a href="/weerbericht">/weerbericht</a><a href="/meldingen">/meldingen</a><a href="/historie">/historie</a><a href="/dagoverzicht">/dagoverzicht</a><a href="/?format=json">overzicht</a>
  </footer>
</main>

<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nl = (n, d = 1) => n == null || isNaN(n) ? "–" : Number(n).toLocaleString("nl-NL", { maximumFractionDigits: d, minimumFractionDigits: 0 });
const tijd = (iso) => iso ? iso.slice(11, 16) : "–";
const datumTijd = (iso) => {
  if (!iso) return "–";
  const d = new Date(iso.slice(0, 16) + ":00");
  return d.toLocaleDateString("nl-NL", { day: "numeric", month: "short" }) + " " + iso.slice(11, 16);
};
const STATUS = {
  good: ["var(--good)", "✓"], warning: ["var(--warning)", "!"], serious: ["var(--serious)", "!"],
  critical: ["var(--critical)", "×"], info: ["var(--info)", "i"],
};
const MELDING_SOORT = { bassin_te_laag: "warning", bassin_te_hoog: "warning", silo_laag: "serious",
  silo_hoog: "info", suppletie_leidingwater: "info", vorst: "warning" };
const badge = (soort, tekst) => `<span class="badge"><i style="background:${STATUS[soort][0]}"></i>${esc(tekst)}</span>`;
const rij = (a, b) => `<div class="rij"><span>${esc(a)}</span><span>${b}</span></div>`;

// ---------- tank ----------
function tank(pct, lijnen) {
  const H = 170, top = 10, x = 8, w = 80, y = top + H * (1 - pct / 100);
  const lijnSvg = lijnen.map(([p, label]) => {
    const ly = top + H * (1 - p / 100);
    return `<line x1="${x}" x2="${x + w}" y1="${ly}" y2="${ly}" stroke="var(--text-3)" stroke-width="1" stroke-dasharray="3 3"/>
            <text x="${x + w - 5}" y="${ly - 3}" text-anchor="end" font-size="10" font-weight="600" fill="var(--text-2)" paint-order="stroke" stroke="var(--surface)" stroke-width="3">${label}</text>`;
  }).join("");
  return `<svg viewBox="0 0 100 190" role="img" aria-label="vulgraad ${nl(pct)} procent">
    <defs><clipPath id="c${lijnen.length}${Math.round(pct)}"><rect x="${x}" y="${top}" width="${w}" height="${H}" rx="10"/></clipPath></defs>
    <rect x="${x}" y="${top}" width="${w}" height="${H}" rx="10" fill="var(--surface-2)" stroke="var(--line)"/>
    <g clip-path="url(#c${lijnen.length}${Math.round(pct)})">
      <rect x="${x}" y="${y}" width="${w}" height="${H}" fill="var(--water)" style="transition:y .8s"/>
      <rect x="${x}" y="${y}" width="${w}" height="4" fill="var(--water-deep)" opacity=".35"/>
    </g>${lijnSvg}
  </svg>`;
}

// ---------- verloop (lijngrafiek, 2 reeksen, 1 as) ----------
let historie = [], uurHistorie = [], bereik = 1;
const DAG = (iso) => new Date(iso.slice(0, 10) + "T12:00:00").toLocaleDateString("nl-NL", { weekday: "short", day: "numeric" });
function tekenVerloop() {
  const el = $("verloop"), tip = $("verloop-tip");
  const data = bereik === 1 ? historie : uurHistorie.slice(-bereik * 24);
  $("verloop-bron").textContent = (bereik === 1 ? "laatste 24 simulatie-uren" : `laatste ${bereik} simulatiedagen (per uur)`) + " · vulgraad in %";
  el.querySelector("svg")?.remove();
  if (data.length < 2) { if (!el.querySelector(".leeg")) el.insertAdjacentHTML("beforeend", `<div class="leeg">Nog te weinig metingen…</div>`); return; }
  el.querySelector(".leeg")?.remove();
  const W = Math.max(280, el.clientWidth), H = 220, L = 34, R = 50, T = 8, B = 22;
  const n = data.length, sx = (i) => L + (W - L - R) * i / (n - 1), sy = (v) => T + (H - T - B) * (1 - v / 100);
  const pad = (k) => data.map((p, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(p[k]).toFixed(1)}`).join("");
  let as = "";
  for (const v of [0, 25, 50, 75, 100]) as += `<line x1="${L}" x2="${W - R}" y1="${sy(v)}" y2="${sy(v)}"/><text x="${L - 6}" y="${sy(v) + 4}" text-anchor="end">${v}%</text>`;
  if (bereik === 1) {
    const stappen = Math.max(1, Math.floor(n / 6));
    for (let i = 0; i < n; i += stappen) as += `<text x="${sx(i)}" y="${H - 4}" text-anchor="middle">${tijd(data[i].t)}</text>`;
  } else {
    const elke = bereik > 7 ? 2 : 1; let k = 0;
    data.forEach((p, i) => { if (p.t.slice(11, 13) === "00" && i > 0) { as += `<line x1="${sx(i)}" x2="${sx(i)}" y1="${T}" y2="${H - B}" stroke-dasharray="2 4"/>`; if (k++ % elke === 0) as += `<text x="${sx(i)}" y="${H - 4}" text-anchor="middle">${DAG(p.t)}</text>`; } });
  }
  const laatste = data[n - 1];
  const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="verloop bassin en silo">
    <g class="as">${as}</g>
    <path d="${pad("b")}" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linejoin="round"/>
    <path d="${pad("s")}" fill="none" stroke="var(--s2)" stroke-width="2" stroke-linejoin="round"/>
    <circle cx="${sx(n - 1)}" cy="${sy(laatste.b)}" r="4" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/>
    <circle cx="${sx(n - 1)}" cy="${sy(laatste.s)}" r="4" fill="var(--s2)" stroke="var(--surface)" stroke-width="2"/>
    <text x="${sx(n - 1) + 8}" y="${sy(laatste.b) + 4}" font-size="11" fill="var(--text-2)">Bassin</text>
    <text x="${sx(n - 1) + 8}" y="${sy(laatste.s) + 4}" font-size="11" fill="var(--text-2)">Silo</text>
    <line id="kruis" y1="${T}" y2="${H - B}" stroke="var(--text-3)" stroke-width="1" visibility="hidden"/>
    <rect x="${L}" y="0" width="${W - L - R}" height="${H}" fill="transparent" id="raak"/>
  </svg>`;
  el.insertAdjacentHTML("afterbegin", svg);
  const s = el.querySelector("svg"), raak = s.querySelector("#raak"), kruis = s.querySelector("#kruis");
  raak.addEventListener("mousemove", (e) => {
    const box = s.getBoundingClientRect(), x = (e.clientX - box.left) * W / box.width;
    const i = Math.max(0, Math.min(n - 1, Math.round((x - L) / (W - L - R) * (n - 1))));
    const p = data[i];
    kruis.setAttribute("x1", sx(i)); kruis.setAttribute("x2", sx(i)); kruis.setAttribute("visibility", "visible");
    tip.innerHTML = `${esc(datumTijd(p.t))}<br><span style="color:var(--s1)">●</span> Bassin <b>${nl(p.b)}%</b><br><span style="color:var(--s2)">●</span> Silo <b>${nl(p.s)}%</b>${p.r > 0 ? `<br>Regen <b>${nl(p.r)} mm/u</b>` : ""}`;
    tip.style.display = "block";
    const px = sx(i) / W * box.width;
    tip.style.left = Math.min(box.width - tip.offsetWidth, Math.max(0, px + 12)) + "px"; tip.style.top = "8px";
  });
  raak.addEventListener("mouseleave", () => { tip.style.display = "none"; kruis.setAttribute("visibility", "hidden"); });
}

// ---------- neerslag (staafgrafiek, 1 reeks) ----------
function tekenRegen(uren) {
  const el = $("regen"), tip = $("regen-tip");
  el.querySelector("svg")?.remove();
  const W = Math.max(260, el.clientWidth), H = 150, L = 30, R = 4, T = 8, B = 22, n = uren.length;
  const max = Math.max(1, ...uren.map((u) => u.verwachte_neerslag_mm || 0));
  const bw = (W - L - R) / n, sy = (v) => T + (H - T - B) * (1 - v / max);
  let as = "";
  for (const v of [0, max / 2, max]) as += `<line x1="${L}" x2="${W - R}" y1="${sy(v)}" y2="${sy(v)}"/><text x="${L - 5}" y="${sy(v) + 4}" text-anchor="end">${nl(v)}</text>`;
  for (let i = 0; i < n; i += 6) as += `<text x="${L + bw * i + bw / 2}" y="${H - 4}" text-anchor="middle">${tijd(uren[i].tijd)}</text>`;
  const staven = uren.map((u, i) => {
    const mm = u.verwachte_neerslag_mm || 0, y = sy(mm), h = Math.max(0, H - B - y);
    return `<g data-i="${i}"><rect x="${L + bw * i}" y="${T}" width="${bw}" height="${H - T - B}" fill="transparent"/>
      ${h > 0 ? `<path d="M${L + bw * i + 1},${H - B} V${y + 3} q0,-3 3,-3 h${bw - 8} q3,0 3,3 V${H - B} z" fill="var(--water)"/>` : `<rect x="${L + bw * i + 1}" y="${H - B - 1}" width="${bw - 2}" height="1" fill="var(--line)"/>`}</g>`;
  }).join("");
  el.insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="neerslag per uur"><g class="as">${as}</g>${staven}</svg>`);
  el.querySelectorAll("g[data-i]").forEach((g) => {
    g.addEventListener("mousemove", (e) => {
      const u = uren[+g.dataset.i], box = el.getBoundingClientRect();
      tip.innerHTML = `${esc(tijd(u.tijd))} uur<br>Neerslag <b>${nl(u.verwachte_neerslag_mm)} mm</b><br>Kans <b>${nl(u.neerslagkans_procent, 0)}%</b><br><span style="color:var(--text-3)">${esc(u.bron)}</span>`;
      tip.style.display = "block";
      tip.style.left = Math.min(box.width - tip.offsetWidth, Math.max(0, e.clientX - box.left + 12)) + "px"; tip.style.top = "0px";
    });
    g.addEventListener("mouseleave", () => { tip.style.display = "none"; });
  });
}

// ---------- kaarten ----------
function toon(d, meld, weerbericht, koppel) {
  $("nr").textContent = d.meting_nr;
  $("simtijd").textContent = datumTijd(d.simulatie_tijd);

  // meldingen
  const m = d.meldingen || [];
  $("meldingen").innerHTML = m.length
    ? m.map((x) => { const s = MELDING_SOORT[x.code] || "info"; return `<span class="melding"><span class="ic" style="background:${STATUS[s][0]}">${STATUS[s][1]}</span>${esc(x.tekst)}</span>`; }).join("")
    : `<span class="melding ok"><span class="ic" style="background:var(--good)">✓</span>Geen meldingen: alles binnen de grenzen</span>`;

  // bassin
  const b = d.bassin;
  $("bassin-tank").innerHTML = tank(b.stand_procent, [[b.grenzen.max_procent, "max"], [b.grenzen.min_procent, "min"]]);
  $("bassin-bron").textContent = `watermeter · regen: ${d.weer.bron}`;
  $("bassin-feiten").innerHTML =
    `<div class="hero">${nl(b.stand_procent)}<small>%</small></div>` +
    badge(b.melding ? "warning" : "good", b.melding ? `Te ${b.melding.replace("te ", "")}` : "Normaal") +
    rij("Inhoud", `${nl(b.stand_m3, 0)} / ${nl(b.capaciteit_m3, 0)} m³`) +
    rij("Peil", `${nl(b.niveau_cm, 0)} cm`) +
    rij("Regen nu", d.weer.regent ? `${nl(d.weer.neerslag_mm_per_uur)} mm/u` : "droog") +
    rij("Suppletie", b.suppletie.leidingwater_aan ? `aan · ${nl(b.suppletie.vandaag_m3)} m³ vandaag` : "uit");

  // silo
  const s = d.silo;
  $("silo-tank").innerHTML = tank(s.stand_procent, [[s.grenzen.vol_procent, "vol"], [s.grenzen.laag_procent, "laag"]]);
  $("silo-bron").textContent = `meterstand · gift: ${s.gieten_bron}`;
  $("silo-feiten").innerHTML =
    `<div class="hero">${nl(s.stand_procent)}<small>%</small></div>` +
    badge(s.melding === "laag" ? "serious" : s.melding === "hoog" ? "info" : "good", s.melding === "laag" ? "Laag" : s.melding === "hoog" ? "Vol" : "Normaal") +
    rij("Inhoud", `${nl(s.stand_m3)} / ${nl(s.capaciteit_m3, 0)} m³`) +
    rij("Gift nu", `${nl(s.verbruik_gieten_m3_per_uur)} m³/u`) +
    rij("Gift vandaag", `${nl(s.gift_vandaag_m3)} m³`) +
    rij("Gegeven door groepen", `${nl(s.water_gegeven_door_groepen_liter, 0)} l`);

  // osmose
  const o = d.osmose, aan = o.pomp_status === "aan";
  $("osmose-bron").textContent = `stroomprijs: ${o.stroomprijs_bron}`;
  $("osmose").innerHTML =
    `<div class="pomp"><svg viewBox="0 0 56 56" aria-hidden="true">
       <circle cx="28" cy="28" r="26" fill="var(--surface-2)" stroke="${aan ? "var(--good)" : "var(--line)"}" stroke-width="2"/>
       <g class="${aan ? "draai" : ""}"><path d="M28 28 L28 8 A20 20 0 0 1 45 18 Z M28 28 L45 38 A20 20 0 0 1 28 48 Z M28 28 L11 38 A20 20 0 0 1 11 18 Z" fill="${aan ? "var(--water)" : "var(--text-3)"}" opacity=".85"/></g>
       <circle cx="28" cy="28" r="4" fill="var(--surface)"/></svg>
     <div><div class="hero" style="font-size:24px">${aan ? "Pomp aan" : "Pomp uit"}</div><div class="reden">${esc(o.reden)}</div></div></div>` +
    rij("Debiet", `${nl(o.debiet_liter_per_uur, 0)} l/u`) +
    rij("Verwerkt vandaag", `${nl(o.verwerkt_liter_vandaag, 0)} l`) +
    rij("Vermogen", `${nl(o.vermogen_kw)} kW`) +
    rij("Stroomprijs", `€ ${nl(o.stroomprijs_eur_mwh)} /MWh`) +
    rij("Stroom vandaag", `${nl(o.stroom_vandaag_kwh)} kWh · € ${nl(o.stroomkosten_vandaag_eur, 2)}`);

  // weer
  const w = d.weer;
  $("weer-bron").textContent = `bron: ${w.bron}`;
  $("weer-nu").innerHTML = badge(w.regent ? "info" : "good", w.regent ? `Regent nu: ${nl(w.neerslag_mm_per_uur)} mm/u → ${nl(w.regen_naar_bassin_m3_per_uur)} m³/u naar bassin` : "Nu droog") +
    (w.vorstwaarschuwing ? " " + badge("warning", `Vorst, code ${w.vorstwaarschuwing}`) : "");
  if (weerbericht) { laatsteWb = weerbericht; tekenRegen(weerbericht.komende_24_uur); }

  // klimaat
  const k = d.kasklimaat;
  $("klimaat-bron").textContent = k ? `${k.bron} · uur ${k.uur}:00` : "geen actuele klimaatdata";
  $("klimaat").innerHTML = k
    ? [["Kastemperatuur", k.kastemperatuur_c, "°C"], ["Luchtvochtigheid", k.rv_procent, "%"], ["CO₂", k.co2_ppm, "ppm"], ["Bladtemperatuur", k.bladtemperatuur_c, "°C"]]
        .map(([n, v, e]) => `<div class="tegel"><div class="n">${n}</div><div class="w">${nl(v, e === "ppm" ? 0 : 1)}<small>${e}</small></div></div>`).join("")
    : `<div class="leeg">Klimaatsensoren niet bereikbaar.</div>`;

  // nevel
  const nv = d.nevel, nevelAan = nv.status === "aan";
  $("nevel-bron").textContent = `RV: ${nv.kas_rv_bron || "–"} · risico: ${nv.bron}`;
  $("nevel").innerHTML =
    `<div class="hero" style="font-size:24px;margin-bottom:6px">${nevelAan ? "Nevel aan" : "Nevel uit"}</div>` +
    `<div class="reden" style="margin-bottom:8px">${esc(nv.reden)}</div>` +
    rij("Kas-RV", `${nl(nv.kas_rv_procent, 0)}% <span style="color:var(--text-3)">(aan onder ${nv.regeling.aan_als_rv_onder_procent}%)</span>`) +
    rij("Plaagrisico", `${nl(nv.plaag_risicoscore, 0)} <span style="color:var(--text-3)">(vanaf ${nv.regeling.en_risicoscore_vanaf})</span>`) +
    rij("Vandaag", `${nl(nv.vandaag_liter, 0)} l osmosewater`);

  // groep 5: plaagdetectie
  const p = d.plaagdetectie;
  if (p) {
    const r = p.risicoscore, rs = r >= 75 ? "critical" : r >= 50 ? "serious" : "good";
    const vang = Object.entries(p.vangsten_per_vangplaat || {});
    const maxV = Math.max(1, ...vang.map(([, a]) => a));
    const mooi = (n) => n.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
    $("plaag").innerHTML =
      `<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:6px"><div class="hero">${nl(r, 0)}<small>/ 100 risico</small></div></div>` +
      `<div class="balk" style="height:12px;margin-bottom:4px"><i style="width:${r}%;background:${STATUS[rs][0]}"></i>
         <span style="position:absolute;left:50%;top:-2px;bottom:-2px;width:2px;background:var(--text-3)" title="nevel vanaf 50"></span></div>` +
      `<div style="margin:8px 0 10px">${p.alarm ? badge("critical", "Alarm" + (p.alarm_plaag ? ": " + mooi(p.alarm_plaag) : "")) : badge("good", "Geen alarm")}</div>` +
      (vang.length ? vang.map(([n, a]) => `<div class="kop" style="display:flex;justify-content:space-between;font-size:13px;color:var(--text-2);margin-top:6px"><span>${esc(mooi(n))}</span><b style="color:var(--text)">${nl(a, 0)}</b></div>
        <div class="balk"><i style="width:${a / maxV * 100}%;background:var(--s1)"></i></div>`).join("") : `<div class="leeg">Geen vangsten doorgegeven.</div>`) +
      rij("Kas volgens groep 5", `${nl(p.kastemperatuur_c)} °C · RV ${nl(p.rv_procent, 0)}%`);
  } else {
    $("plaag").innerHTML = `<div class="leeg">Plaagdetectie (groep 5) niet bereikbaar.</div>`;
  }

  // groep 6
  const g = d.groep6_waterdienst;
  const vbalk = (naam, wij, zij) => `<div><div class="kop"><span>${naam}</span><span>wij <b>${nl(wij)}%</b> · groep 6 <b>${nl(zij)}%</b></span></div>
     <div class="balk" title="wij ${nl(wij)}%"><i style="width:${wij}%;background:var(--s1)"></i></div>
     <div class="balk" title="groep 6 ${nl(zij)}%"><i style="width:${zij}%;background:var(--text-3)"></i></div></div>`;
  $("groep6").innerHTML = g
    ? vbalk("Bassin", b.stand_procent, g.bassin_procent) + vbalk("Silo", s.stand_procent, g.silo_procent) +
      `<div class="legenda" style="margin:0"><span><i style="background:var(--s1)"></i>Wij</span><span><i style="background:var(--text-3)"></i>Groep 6</span></div>` +
      rij("Pomp groep 6", esc(g.silo_pomp || "–")) + rij("Bassin groep 6", `${nl(g.bassin_inhoud_m3, 0)} / ${nl(g.bassin_capaciteit_m3, 0)} m³`)
    : `<div class="leeg">Groep 6 niet bereikbaar.</div>`;

  // koppelingen
  if (koppel) {
    $("koppelingen").innerHTML = Object.values(koppel.koppelingen).map((x) => {
      const st = x.status === "ok" ? "good" : x.status === "uit" ? "info" : x.status === "wacht" ? "warning" : "critical";
      const label = { ok: "verbonden", uit: "uitgezet", wacht: "wacht", fout: "niet bereikbaar" }[x.status] || x.status;
      return `<div class="kop-item"><div class="t"><i class="dot" style="background:${STATUS[st][0]};margin:0"></i>${esc(x.dienst)}</div>
        <div class="g">${esc(x.gebruik)}</div>
        <div class="m">${esc(label)} · ${esc(x.bron_nu)}${x.laatste_succes ? " · " + esc(x.laatste_succes.slice(11, 19)) : ""}</div></div>`;
    }).join("");
  }

  // gebeurtenissen
  if (meld) {
    const ev = meld.gebeurtenissen || [];
    $("feed").innerHTML = ev.length ? ev.map((e) => `<li><time>${esc(datumTijd(e.simulatie_tijd))}</time><span>${esc(e.tekst)}</span></li>`).join("")
      : `<li><span></span><span class="leeg">Nog geen gebeurtenissen.</span></li>`;
  }
}

// ---------- ophalen ----------
let teller = 0, volgende = Date.now() + 5000;
async function haal(pad) { const r = await fetch(pad, { headers: { Accept: "application/json" }, cache: "no-store" }); if (!r.ok) throw new Error(r.status); return r.json(); }
async function ververs() {
  try {
    const metExtra = teller % 6 === 0;  // weerbericht en koppelingen elke 30 s
    const [d, h, meld, wb, kp, dg] = await Promise.all([haal("/data"), haal("/historie"), haal("/meldingen"),
      metExtra ? haal("/weerbericht") : null, metExtra ? haal("/koppelingen") : null, metExtra ? haal("/dagoverzicht") : null]);
    historie = h.metingen || []; uurHistorie = h.uren || [];
    if (dg) tekenDagen(dg.dagen || []);
    toon(d, meld, wb, kp);
    tekenVerloop();
    $("dot").className = "dot"; void $("dot").offsetWidth; $("dot").className = "dot puls";
    $("livetekst").textContent = "live · elke 5 seconden nieuwe data";
    volgende = Date.now() + Math.max(500, (d.volgende_meting_over_seconden ?? 5) * 1000 + 300);
    teller++;
  } catch (e) {
    $("dot").className = "dot weg"; $("livetekst").textContent = "geen verbinding, opnieuw proberen…";
    volgende = Date.now() + 5000;
  }
  setTimeout(ververs, Math.max(300, volgende - Date.now()));
}
setInterval(() => { const rest = Math.max(0, volgende - Date.now()); $("aftel").style.width = (100 - rest / 50) + "%"; }, 100);
function tekenDagen(dagen) {
  const rijen = dagen.slice().reverse();
  const maxR = Math.max(1, ...rijen.map((x) => x.regen_mm)), maxG = Math.max(1, ...rijen.map((x) => x.gift_m3));
  const mini = (v, m) => `<span class="mini" style="width:${Math.round(v / m * 40)}px"></span>`;
  $("dagen").innerHTML = `<thead><tr><th>Dag</th><th>Regen</th><th>Gift uit silo</th><th>Osmosewater</th><th>Suppletie</th><th>Nevel</th><th>Stroom</th><th>Bassin min–max</th><th>Silo min–max</th></tr></thead><tbody>` +
    rijen.map((x) => `<tr class="${x.lopend ? "lopend" : ""}"><td>${esc(DAG(x.datum))}${x.lopend ? " (loopt)" : ""}</td>
      <td>${mini(x.regen_mm, maxR)}${nl(x.regen_mm)} mm</td><td>${mini(x.gift_m3, maxG)}${nl(x.gift_m3)} m³</td>
      <td>${nl(x.osmosewater_m3)} m³</td><td>${nl(x.suppletie_m3)} m³</td><td>${nl(x.nevel_liter, 0)} l</td>
      <td>${nl(x.stroom_kwh, 0)} kWh · € ${nl(x.stroomkosten_eur, 2)}</td>
      <td>${nl(x.bassin_min_procent, 0)}–${nl(x.bassin_max_procent, 0)}%</td><td>${nl(x.silo_min_procent, 0)}–${nl(x.silo_max_procent, 0)}%</td></tr>`).join("") + "</tbody>";
}
document.querySelectorAll(".knoppen button").forEach((k) => k.addEventListener("click", () => {
  bereik = +k.dataset.b;
  document.querySelectorAll(".knoppen button").forEach((x) => x.setAttribute("aria-pressed", String(x === k)));
  tekenVerloop();
}));
let laatsteWb = null;
window.addEventListener("resize", () => { tekenVerloop(); if (laatsteWb) tekenRegen(laatsteWb.komende_24_uur); });
ververs();
</script>
</body>
</html>
"""
