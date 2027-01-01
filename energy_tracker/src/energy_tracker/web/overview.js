// The Overview: the first page, with how everything stands at a glance. Each panel opens the
// page with its detail. Loaded before app.js, which calls overviewNow, overviewToday,
// overviewRates and overviewStart, and whose helpers (money, getJson, renderTiles...) are used
// here.
const ov = id => document.getElementById("ov-" + id);
const HALF_HOUR_MS = 30 * 60 * 1000;
const SVG_NS = "http://www.w3.org/2000/svg";

function ovSvg(width, height, label) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  if (label) { svg.setAttribute("role", "img"); svg.setAttribute("aria-label", label); }
  svg.classList.add("bars");
  svg.style.height = height + "px";
  svg.add = (tag, attrs) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    svg.append(node);
    return node;
  };
  return svg;
}

// Pointing at a chart says what the nearest column is. `describe(i)` gives the heading and the
// lines (label, text, colour) of column i, or null for none.
function ovTip(box, svg, columns, describe) {
  const tip = Object.assign(document.createElement("div"), { className: "chart-tip", hidden: true });
  box.append(tip);
  const show = event => {
    const area = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(columns - 1, Math.floor((event.clientX - area.left) / area.width * columns)));
    const found = describe(i);
    tip.hidden = !found;
    if (!found) return;
    tip.replaceChildren(
      Object.assign(document.createElement("div"), { className: "when", textContent: found.heading }),
      ...found.lines.map(line => {
        const row = Object.assign(document.createElement("div"), { className: "row" });
        row.style.setProperty("--c", line.colour ?? "transparent");
        row.append(Object.assign(document.createElement("span"), { textContent: line.label }),
                   Object.assign(document.createElement("strong"), { textContent: line.text }));
        return row;
      }));
    const left = area.left - box.getBoundingClientRect().left + (i + 0.5) / columns * area.width;
    const flip = (i + 0.5) / columns > 0.5;
    tip.style.left = flip ? "" : left + 12 + "px";
    tip.style.right = flip ? box.clientWidth - left + 12 + "px" : "";
    tip.style.top = "0";
  };
  svg.style.touchAction = "pan-y";
  for (const name of ["pointerenter", "pointermove", "pointerdown"]) svg.addEventListener(name, show);
  for (const name of ["pointerleave", "pointercancel"]) svg.addEventListener(name, () => { tip.hidden = true; });
}

const ovWhole = value => (value < 0 ? "-" : "") + CUR + Math.round(Math.abs(value)).toLocaleString();
const ovDate = (day, options) => new Date(day + "T00:00").toLocaleDateString([], options);

// --- Right now ---------------------------------------------------------------------------

// Where the house's electricity is coming from, shared out as the charts do: solar first, then
// the battery, and the grid for what is left.
function ovSources(solar, load, battery) {
  const fromSolar = Math.min(Math.max(0, solar), load);
  const fromBattery = Math.min(Math.max(0, -battery), load - fromSolar);
  return { solar: fromSolar, battery: fromBattery, grid: Math.max(0, load - fromSolar - fromBattery) };
}

function ovRunning(sources) {
  const total = sources.solar + sources.battery + sources.grid;
  if (total < 0.02) return "";
  const names = { solar: "Solar", battery: "The battery", grid: "The grid" };
  const within = { solar: "solar", battery: "battery", grid: "grid power" };
  const [first, second] = Object.entries(sources).sort((a, b) => b[1] - a[1]);
  const share = second[1] / total;
  return names[first[0]] + " is running the house" +
    (share >= 0.35 ? ", with a lot of help from " + (second[0] === "solar" ? "solar" : "the " + second[0])
      : share >= 0.08 ? ", with a little " + within[second[0]] : "");
}

function overviewNow(latest) {
  const value = name => latest[name]?.value;
  const load = value("load_power"), solar = value("pv_power"), battery = value("battery_power"), grid = value("grid_power");
  ov("running").textContent = load == null ? "" : ovRunning(ovSources(solar ?? 0, load, battery ?? 0));
  const soc = value("battery_soc"), made = value("pv_energy_today");
  // What most of it is going on, when one device takes over half.
  const parts = { [setup.smart_load_label.toLowerCase()]: setup.smart_load ? value("heat_pump_power") : 0,
                  car: setup.ev_charger ? value("ev_charger_power") : 0 };
  const most = Object.entries(parts).find(([, kw]) => load > 0.3 && kw > load / 2);
  const idle = kw => Math.abs(kw) < 0.02;
  const tile = (metric, label, color, note) => ({ metric, label, unit: "kW", abs: true, color, note: () => note });
  renderTiles(ov("flows"), [
    tile("load_power", "House", "var(--load)", most ? "Mostly the " + most[0] : "Using now"),
    tile("pv_power", "Solar", "var(--solar)", made == null ? "" : made.toFixed(1) + " kWh today"),
    tile("battery_power", "Battery", "var(--battery)", (soc == null ? "" : Math.round(soc) + "%, ") +
      (battery == null || idle(battery) ? "idle" : battery > 0 ? "charging" : "in use")),
    tile("grid_power", "Grid", "var(--grid)", grid == null || idle(grid) ? "Idle" : grid > 0 ? "Importing" : "Exporting"),
  ], latest);
}

// --- Today -------------------------------------------------------------------------------

let ovToday = null;
function overviewToday(today) {
  if (!today) return;  // not answering this time: what is shown stands
  ovToday = today;
  const { cost, income } = today;
  if (!cost) {
    ov("cost").textContent = "–";
    ov("cost-note").textContent = "No readings yet today.";
  } else {
    const after = income?.extra_income_gbp > 0 && income.net_after_income_gbp != null;
    ov("cost").textContent = money(after ? income.net_after_income_gbp : cost.net_gbp);
    ov("cost-note").textContent = [
      after ? "After " + money(income.extra_income_gbp) + " of extra income." : "",
      cost.saved_gbp >= 0.01 ? money(cost.saved_gbp) + " less than at the day rate." : "",
      cost.standing_charge_gbp ? "Includes the " + money(cost.standing_charge_gbp) + " standing charge." : "",
    ].filter(Boolean).join(" ");
  }
  drawScopNote();
}

let ovRates = null, ovPower = null;
function overviewRates(data) {
  ovRates = data;
  drawStrip();
}
async function refreshStrip() {
  try {
    const now = new Date(), midnight = new Date(now);
    midnight.setHours(0, 0, 0, 0);
    knownMetrics ??= new Set((await getJson("api/metrics")).map(m => m.name));
    const names = ["pv_power", "load_power", "battery_power"].filter(m => knownMetrics.has(m));
    const hours = Math.max(1, Math.ceil((now - midnight) / 3600000));
    ovPower = await getJson("api/series?hours=" + hours + "&" + names.map(m => "metric=" + m).join("&"));
    drawStrip();
  } catch { /* the ten-second refresh reports a lost connection */ }
}

// The parts of today at each price: [{ from, to, price, cheap }], times in ms. Empty where the
// price changes through the day (published prices) or never does.
function ovBands(midnight, end) {
  const rates = ovRates?.periods.find(p => p.effective_from === ovRates.current_from);
  if (!rates || rates.dynamic) return [];
  const prices = rates.import_bands.map(b => b.p_per_kwh);
  const cheapest = Math.min(...prices);
  if (Math.max(...prices) === cheapest) return [];
  const at = clock => {
    const [h, m] = clock.split(":").map(Number);
    if (h === 24) return end;
    const time = new Date(midnight);
    time.setHours(h, m, 0, 0);
    return time.getTime();
  };
  const bands = rates.import_bands.map(b => ({ from: at(b.start), to: at(b.end), price: b.p_per_kwh,
    name: b.p_per_kwh === cheapest ? "Cheap rate" : new Set(prices).size === 2 ? "Day rate" : "", cheap: b.p_per_kwh === cheapest }));
  // Extra cheap slots given today, outside the usual hours (their price includes VAT).
  const dear = Math.max(...prices) * (1 + (rates.vat_percent ?? 0) / 100);
  for (const [start, price] of ovRates.recorded ?? []) {
    const from = start * 1000;
    if (from < midnight || from >= end || price > dear * 0.6) continue;
    if (bands.some(b => b.cheap && from >= b.from && from < b.to)) continue;
    bands.push({ from, to: from + HALF_HOUR_MS, cheap: true, extra: true });
  }
  return bands;
}

function drawStrip() {
  if (!ovPower) return;
  const box = document.getElementById("ov-strip");
  if (box.querySelector(".chart-tip:not([hidden])")) return;  // being read: leave it for now
  const midnight = new Date();
  midnight.setHours(0, 0, 0, 0);
  const next = new Date(midnight);
  next.setDate(next.getDate() + 1);  // 23 or 25 hours on when the clocks change
  const start = midnight.getTime(), end = next.getTime();
  const slots = Math.round((end - start) / HALF_HOUR_MS);
  const across = t => (t - start) / (end - start) * 100;

  // Average power in each half hour, by where it came from.
  const lookup = name => new Map((ovPower[name] ?? []).map(([t, v]) => [t, v]));
  const solar = lookup("pv_power"), battery = lookup("battery_power");
  const sums = Array.from({ length: slots }, () => ({ n: 0, solar: 0, battery: 0, grid: 0 }));
  for (const [time, load] of ovPower.load_power ?? []) {
    const slot = sums[Math.floor((new Date(time).getTime() - start) / HALF_HOUR_MS)];
    if (!slot) continue;
    const from = ovSources(solar.get(time) ?? 0, load, battery.get(time) ?? 0);
    slot.n += 1;
    for (const key of ["solar", "battery", "grid"]) slot[key] += from[key];
  }
  const rows = sums.map(s => s.n ? { solar: s.solar / s.n, battery: s.battery / s.n, grid: s.grid / s.n } : null);
  const total = row => row ? row.solar + row.battery + row.grid : 0;
  const highest = Math.max(...rows.map(total));
  const clock = i => new Date(start + i * HALF_HOUR_MS).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  const bands = ovBands(start, end).map(b => {
    const div = Object.assign(document.createElement("div"), { className: "band" + (b.cheap ? " cheap" : "") });
    div.style.left = across(b.from) + "%";
    div.style.width = across(b.to) - across(b.from) + "%";
    if (b.extra) div.title = "Extra cheap slot";
    else {
      if (b.name) div.append(Object.assign(document.createElement("b"), { textContent: b.name + ", " }));
      div.append(b.price + MINOR);
    }
    return div;
  });
  const height = 176, room = 140;
  const svg = ovSvg(slots * 20, height);
  const scale = room / Math.max(1, highest);
  rows.forEach((row, i) => {
    if (!row) return;
    let y = height;
    for (const key of ["solar", "battery", "grid"]) {
      const h = row[key] * scale;
      if (h < 0.7) continue;
      y -= h;
      svg.add("rect", { x: i * 20 + 2.5, y, width: 15, height: Math.max(0.7, h - (y + h < height ? 1.5 : 0)), fill: `var(--${key})` });
    }
  });
  svg.add("rect", { x: 0, y: 0, width: slots * 20, height, fill: "transparent" });
  const now = Object.assign(document.createElement("div"), { className: "now" + (across(Date.now()) > 90 ? " late" : "") });
  now.style.left = across(Date.now()) + "%";
  now.append(Object.assign(document.createElement("span"), { textContent: "Now" }));
  box.replaceChildren(...bands, svg, now);
  ovTip(box, svg, slots, i => rows[i] && {
    heading: clock(i) + " to " + clock(i + 1),
    lines: [["Solar", "solar"], ["Battery", "battery"], ["Grid", "grid"]].filter(([, k]) => rows[i][k] >= 0.005)
      .map(([label, k]) => ({ label, text: rows[i][k].toFixed(2) + " kW", colour: `var(--${k})` })),
  });
  const peak = rows.findIndex(row => row && total(row) === highest);
  ov("peak").textContent = highest > 0 ? "Highest " + highest.toFixed(1) + " kW at " + clock(peak) : "";
  const sum = key => rows.reduce((all, row) => all + (row?.[key] ?? 0) / 2, 0).toFixed(1) + " kWh";
  box.setAttribute("aria-label", "Power used each half hour today, by where it came from: " + sum("grid") + " from the grid, " +
    sum("battery") + " from the battery and " + sum("solar") + " straight from solar");
}

// --- A month or a year at a time ------------------------------------------------------------

// The arrows that change the month or year a panel shows. It opens on the latest, and moves on
// to the next one by itself when that begins unless an earlier one was chosen. Hidden while
// there is only one to show.
function ovPicker(box, redraw) {
  const [earlier, later] = box.querySelectorAll("button");
  let all = [], chosen = null;
  const shown = () => (all.includes(chosen) ? chosen : all.at(-1));
  const step = by => {
    const next = all[all.indexOf(shown()) + by];
    if (next === undefined) return;
    chosen = next === all.at(-1) ? null : next;
    redraw();
  };
  earlier.addEventListener("click", () => step(-1));
  later.addEventListener("click", () => step(1));
  // Give it what there is, oldest first; it returns the one to show.
  return found => {
    all = found;
    const one = shown();
    box.hidden = all.length < 2;
    earlier.disabled = one === all[0];
    later.disabled = one === all.at(-1);
    return one;
  };
}

// --- A month: what it cost, and what its electricity went on -----------------------------------

let ovYears = null;
const ovMonths = () => (ovYears?.years ?? []).flatMap(y => y.months).filter(m => m.cost);

let ovMonth = null;       // the month drawn
let ovThisMonth = null;   // the current month, as the server has it
let ovMonthAsked = 0;
const ovMonthPick = ovPicker(ov("month-pick"), () => {
  nameOvMonth();
  if (ovMonthChosen() === ovMonth?.key) drawMonth(ovMonth);  // back before another month arrived
  refreshOvMonth();
});
const ovMonthChosen = () =>
  ovMonthPick([...new Set([...ovMonths().map(m => m.key), ovThisMonth])].filter(Boolean).sort());
const ovMonthWaiting = on => {
  for (const id of ["month", "devices"]) document.getElementById("ov-" + id).setAttribute("aria-busy", String(on));
};

// The headings change at once; the figures are dimmed until the month's own arrive.
function nameOvMonth() {
  const key = ovMonthChosen();
  if (!key) return;
  const lastYear = key.slice(0, 4) !== (ovThisMonth ?? key).slice(0, 4);
  const name = ovDate(key + "-01", { month: "long", ...(lastYear ? { year: "numeric" } : {}) });
  ov("month-name").textContent = name;
  ov("month-name").href = "history" + (key === ovThisMonth ? "" : "?month=" + key) + "#month-title";
  ov("devices-title").textContent = "What " + name + "’s electricity went on";
  ovMonthWaiting(key !== ovMonth?.key);
}

async function refreshOvMonth() {
  const asked = ++ovMonthAsked, chosen = ovMonthChosen();
  const past = chosen && chosen !== ovThisMonth ? chosen : null;  // otherwise the server says which
  const [month, days] = await Promise.all([
    getJson("api/month" + (past ? "?month=" + past : "")).catch(() => null),
    getJson("api/history?period=month" + (past ? "&day=" + past + "-01" : "")).catch(() => null)]);
  if (asked !== ovMonthAsked) return;  // another month was chosen meanwhile
  if (!month) {
    // What is drawn stands, unless it is another month's: then say so, and the next refresh tries again.
    if (past !== null && ovMonth?.key !== past) ov("month-note").textContent = "Not answering. Trying again within a minute.";
    return;
  }
  if (month.is_current) ovThisMonth = month.key;
  const another = month.key !== ovMonth?.key;
  ovMonth = month;
  nameOvMonth();
  drawMonth(month);
  if (month.cost && days) drawDays(month, days);
  else if (another) clearDays();
}

function drawMonth(month) {
  const { cost, income } = month;
  const after = income?.extra_income_gbp > 0 && income.net_after_income_gbp != null;
  ov("month-cost").textContent = cost ? money(after ? income.net_after_income_gbp : cost.net_gbp) : "–";
  const before = ovMonths().find(m => m.key === month.previous);
  const net = "Net cost" + (month.is_current ? " so far" : "");
  // The first month of readings usually starts part-way through.
  const began = !month.previous && cost && new Date(cost.since).getDate() > 1
    ? new Date(cost.since).toLocaleDateString([], { day: "numeric", month: "long" }) : "";
  ov("month-note").textContent = !cost ? "No readings " + (month.is_current ? "yet this month." : "for this month.") : [
    after ? net + ", after " + money(income.extra_income_gbp) + " of extra income." : net + ".",
    before ? ovDate(before.key + "-01", { month: "long" }) + " was " + money(before.total_gbp) + "." : "",
    began ? "Readings began on " + began + "." : "",
  ].filter(Boolean).join(" ");

  const split = month.by_device;
  // Left out where no device is followed. A month from before they were keeps the panel, so that
  // the page doesn't jump about from month to month.
  if (split || month.is_current) ov("devices").hidden = !split;
  ov("devices-note").textContent = !split ? "Not split by device: their readings don’t go back this far."
    : split.from ? "From " + ovDate(split.from, { day: "numeric", month: "long" }) + ", when the device readings begin." : "";
  const names = split && { ...deviceNames(split), ev_charger: "Car", rest: "House" };
  const kWh = part => part.kwh.toFixed(part.kwh < 100 ? 1 : 0) + " kWh";
  const bars = Object.entries(split?.parts ?? {}).sort((a, b) => b[1].gbp - a[1].gbp).map(([key, part]) =>
    deviceBar(names[key], DEVICE_COLOURS[key], money(part.gbp), part.share_percent, kWh(part) + ", " + part.share_percent + "%"));
  // Electricity stored in the battery and sold back to the grid: no device used it, but it
  // was paid for, and the shares only add up with it.
  const sold = split?.battery_export;
  if (sold) bars.push(deviceBar("Battery export", "var(--battery)", money(sold.gbp), sold.share_percent,
    kWh(sold) + " sold from the battery, " + sold.share_percent + "%",
    "What it cost to store the electricity that was sold back to the grid. The payment for it is in the net cost."));
  ov("devices-bars").replaceChildren(...bars);
}

function clearDays() {
  ov("days").replaceChildren();
  for (const id of ["first", "last", "note"]) document.getElementById("ov-days-" + id).textContent = "";
}

// Each day's net cost: import less export, and the day's standing charge.
function drawDays(month, data) {
  const standing = month.cost.standing_charge_days ? month.cost.standing_charge_gbp / month.cost.standing_charge_days : 0;
  const now = Date.now();
  const days = data.rows.map(r => ({
    day: r.start, net: new Date(r.start) > now || r.import_cost_gbp == null ? null
      : r.import_cost_gbp - (r.export_credit_gbp ?? 0) + standing }));
  const known = days.filter(d => d.net !== null);
  const box = ov("days");
  if (!known.length) { clearDays(); return; }
  const top = Math.max(0, ...known.map(d => d.net)), low = Math.min(0, ...known.map(d => d.net));
  const height = 84, scale = height / Math.max(0.01, top - low);
  const label = (d, options = { day: "numeric", month: "short" }) => new Date(d.day).toLocaleDateString([], options);
  const over = known.filter(d => !sameDay(new Date(d.day), new Date()));  // days that are over
  const dearest = over.length > 1 ? over.reduce((a, b) => (b.net > a.net ? b : a)) : null;
  const svg = ovSvg(days.length * 12, height, "Net cost each day" +
    (dearest ? ", dearest on " + label(dearest) + " at " + money(dearest.net) : ""));
  days.forEach((d, i) => {
    if (d.net === null) return;
    const h = Math.max(1, Math.abs(d.net) * scale);
    svg.add("rect", { x: i * 12 + 1.5, width: 9, y: d.net >= 0 ? top * scale - h : top * scale, height: h, rx: 1.5,
                      fill: d === dearest ? "var(--text)" : d.net < 0 ? "var(--export)" : "var(--bar)" });
  });
  svg.add("rect", { x: 0, y: 0, width: days.length * 12, height, fill: "transparent" });
  box.replaceChildren(svg);
  ovTip(box, svg, days.length, i => days[i].net === null ? null : {
    heading: label(days[i], { weekday: "short", day: "numeric", month: "short" }), lines: [{ label: "Net cost", text: money(days[i].net) }] });
  ov("days-first").textContent = label(days[0]);
  ov("days-last").textContent = label(days[days.length - 1], { day: "numeric" });
  ov("days-note").textContent = dearest ? "Dearest " + money(dearest.net) + " on " + label(dearest) : "";
}

// --- What each month of the year cost --------------------------------------------------------

async function refreshOvYear() {
  const years = await getJson("api/years").catch(() => null);
  if (!years) return;
  ovYears = years;
  if (ovMonthChosen() === ovMonth?.key && ovMonth) drawMonth(ovMonth);  // it names the month before
  drawOvYear();
}
const ovCostYear = ovPicker(ov("year-pick"), drawOvYear);
function drawOvYear() {
  const counted = ovYears.years.filter(y => y.months.some(m => m.cost));
  const year = ovCostYear(counted.map(y => y.year));
  if (year === undefined) {
    ov("year-note").textContent = "No readings yet.";
    return;
  }
  const shown = counted.find(y => y.year === year), months = shown.months;  // all twelve, January first
  const net = months.map(m => m.cost ? m.total_gbp ?? m.cost.net_gbp : null);
  const known = net.filter(v => v !== null);
  const income = months.some(m => m.extra_income_gbp > 0);
  const earning = known.filter(v => v < 0).length;
  const current = year === new Date().getFullYear();
  // The first year of readings usually starts part-way through.
  const since = new Date(months.find(m => m.cost).cost.since);
  const began = since - new Date(year, 0, 1) > 36 * 60 * 60 * 1000  // not 1 January, wherever this is read
    ? since.toLocaleDateString([], { day: "numeric", month: "long" }) : "";
  ov("year-title").textContent = "Cost in " + year;
  ov("year-cost").textContent = money(known.reduce((a, b) => a + b, 0));
  // How the net cost is made up, as in Costs by year on the History page. With a battery that
  // sells some back, more can be imported than was used.
  const kWh = v => Math.round(v).toLocaleString() + " kWh", { cost } = shown;
  ov("year-sum").replaceChildren(...[
    ["Imported", kWh(cost.import_kwh), cost.import_gbp, true],
    ["Exported", kWh(cost.export_kwh), -cost.export_credit_gbp, cost.export_kwh >= 0.5],
    ["Standing charge", "", cost.standing_charge_gbp, cost.standing_charge_gbp > 0],
    ["Extra income", "", -shown.extra_income_gbp, shown.extra_income_gbp > 0],
  ].filter(([, , , any]) => any).flatMap(([name, amount, gbp]) =>
    [["name" + (amount ? "" : " alone"), name], ...(amount ? [["kwh", amount]] : []), ["gbp", money(gbp)]])
    .map(([className, textContent]) => Object.assign(document.createElement("span"), { className, textContent })));
  ov("year-note").textContent = [
    "Net cost" + (current ? " so far" : "") + (income ? " after extra income." : "."),
    began ? "Readings began on " + began + "." : "",
    earning === 1 ? "One month earned more than it cost." : earning ? earning + " months earned more than they cost." : "",
  ].filter(Boolean).join(" ");
  const height = 120, top = Math.max(0, ...known), low = Math.min(0, ...known);
  const scale = height / Math.max(0.01, top - low), zero = top * scale;
  const name = (m, options) => ovDate(m.key + "-01", options);
  const svg = ovSvg(480, height, "Net cost by month in " + year + ": " +
    months.flatMap((m, i) => net[i] === null ? [] : name(m, { month: "short" }) + " " + money(net[i])).join(", "));
  net.forEach((v, i) => {
    if (v === null) return;
    const h = Math.max(1, Math.abs(v) * scale);
    svg.add("rect", { x: i * 40 + 5, width: 30, y: v >= 0 ? zero - h : zero, height: h, rx: 2,
                      fill: v < 0 ? "var(--export)" : "var(--bar-strong)" });
  });
  svg.add("line", { x1: 0, x2: 480, y1: zero, y2: zero, stroke: "var(--bar)", "stroke-width": 1 });
  svg.add("rect", { x: 0, y: 0, width: 480, height, fill: "transparent" });
  ov("months").replaceChildren(svg);
  ovTip(ov("months"), svg, 12, i => net[i] === null ? null : {
    heading: name(months[i], { month: "long", year: "numeric" }), lines: [{ label: "Net cost", text: money(net[i]) }] });
  ov("months-names").replaceChildren(...months.map(m =>
    Object.assign(document.createElement("span"), { textContent: name(m, { month: "narrow" }) })));
}

// --- Heat pump ---------------------------------------------------------------------------

let ovHeat = null;
function drawScopNote() {
  if (!ovHeat) return;
  const shown = ovHeat.this_month;
  const today = ovToday?.by_device?.parts?.heat_pump?.efficiency?.scop;
  const also = [today != null ? today.toFixed(2) + " so far today" : "",
                ovHeat.this_year?.scop != null ? ovHeat.this_year.scop.toFixed(2) + " for " + ovHeat.this_year.name : ""].filter(Boolean);
  ov("scop-note").textContent = "SCOP in " + ovDate(shown.name + "-01", { month: "long" }) + "." +
    (also.length ? " " + also.join(", ") + "." : "");
}
async function refreshOvHeat() {
  const data = await getJson("api/heating").catch(() => null);
  if (!data) return;
  const found = data.efficiency;
  const months = (found?.months ?? []).filter(m => m.scop != null).slice(-12);
  ov("heatpump").hidden = !found?.has_data || !months.length;
  if (ov("heatpump").hidden) return;
  ovHeat = { ...found, months };
  ov("heatpump-name").textContent = data.smart_load_label || "Heat pump";
  const shown = found.this_month?.scop != null ? found.this_month : months.at(-1);
  ovHeat.this_month = shown;
  ov("scop").textContent = shown.scop.toFixed(2);
  drawScopNote();
  const month = (m, options = { month: "short" }) => ovDate(m.name + "-01", options);
  const box = ov("scop-line");
  if (months.length < 2) { box.replaceChildren(); return; }
  const values = months.map(m => m.scop), top = Math.max(...values), low = Math.min(...values);
  const height = 84, y = v => 4 + (top - v) / Math.max(0.2, top - low) * (height - 8);
  const x = i => (i + 0.5) * 240 / months.length;
  const svg = ovSvg(240, height, "SCOP by month: " + months.map(m => month(m) + " " + m.scop.toFixed(2)).join(", "));
  svg.add("polyline", { points: values.map((v, i) => x(i).toFixed(1) + "," + y(v).toFixed(1)).join(" "), fill: "none",
                        stroke: "var(--heatpump)", "stroke-width": 2.5, "stroke-linejoin": "round", "stroke-linecap": "round",
                        "vector-effect": "non-scaling-stroke" });
  svg.add("rect", { x: 0, y: 0, width: 240, height, fill: "transparent" });
  box.replaceChildren(svg);
  ovTip(box, svg, months.length, i => ({
    heading: month(months[i], { month: "long", year: "numeric" }), lines: [{ label: "SCOP", text: months[i].scop.toFixed(2) }] }));
  ov("scop-first").textContent = month(months[0]) + " " + values[0].toFixed(2);
  ov("scop-last").textContent = month(months.at(-1)) + " " + values.at(-1).toFixed(2);
}

// --- Payback -----------------------------------------------------------------------------

async function refreshOvPayback() {
  const data = await getJson("api/roi").catch(() => null);
  if (!data) return;
  const p = data.payback;
  const ready = data.configured && p?.has_data;
  ov("paid").hidden = !ready;
  if (!ready) {
    ov("saved").textContent = "–";
    ov("saved-note").textContent = data.configured ? "Works itself out after the first whole day of readings."
      : "Enter what the system cost, on the Money page, to see when it pays for itself.";
    return;
  }
  ov("saved").textContent = ovWhole(p.saved_gbp);
  ov("saved-note").textContent = "saved so far, of the " + ovWhole(data.total_cost_gbp) + " it cost";
  ov("paid").firstElementChild.style.width = Math.max(0, Math.min(100, p.percent)) + "%";
  ov("paid").setAttribute("aria-valuenow", String(Math.round(p.percent)));
  ov("paid-share").textContent = p.percent + "% paid back";
  const month = p.break_even && ovDate(p.break_even, { month: "long", year: "numeric" });
  ov("paid-when").textContent = p.already_reached ? "Paid off in " + month
    : month ? "Paid off about " + month : "";
}

// --- What the year's electricity went on ---------------------------------------------------

let ovUsed = null;
async function refreshOvUsed() {
  const data = await getJson("api/devices").catch(() => null);
  if (!data) return;
  ov("used").hidden = !data.has_data;
  if (!data.has_data) return;
  ovUsed = data;
  drawOvUsed();
}
const ovUsedYear = ovPicker(ov("used-pick"), drawOvUsed);
function drawOvUsed() {
  const data = ovUsed, before = data.before;
  const all = new Set([...(before?.years ?? []), ...data.years].map(y => y.year));
  const year = ovUsedYear([...all].sort());
  const row = data.years.find(y => y.year === year), whole = before?.years.find(y => y.year === year);
  const day = iso => ovDate(iso, { day: "numeric", month: "long" });
  const parts = !row ? [] : [["rest", "House", true], ["ev_charger", "Car", data.ev_charger],
                             ["heat_pump", data.smart_load_label || "Heat pump", data.heat_pump]]
    .filter(([, , fitted]) => fitted)
    .map(([key, name]) => ({ name, colour: DEVICE_COLOURS[key], kwh: row[key + "_kwh"] ?? 0, gbp: row[key + "_gbp"] ?? 0 }));
  // Before every device had a meter, only what the whole house used is known.
  if (whole) parts.push({ name: row ? "Whole house before " + day(data.from) : "Whole house", colour: "var(--bar-strong)",
                          kwh: whole.kwh, gbp: whole.gbp });
  const total = parts.reduce((sum, part) => sum + part.kwh, 0);
  const round = kwh => Math.round(kwh).toLocaleString();
  ov("used-title").textContent = "Used in " + year;
  ov("used-total").textContent = round(total);
  ov("used-cost").textContent = money(parts.reduce((sum, part) => sum + part.gbp, 0));
  const began = before?.from ?? data.from;
  ov("used-note").textContent = [
    began.startsWith(year) && !began.endsWith("-01-01") ? "Readings began on " + day(began) + "." : "",
    whole && row ? "Split by device from " + day(data.from) + "." : whole ? "Not split by device: that began in " +
      ovDate(data.from, { month: "long", year: "numeric" }) + "." : "",
  ].filter(Boolean).join(" ");
  ov("used-bars").replaceChildren(...parts.map(({ name, colour, kwh, gbp }) => {
    const share = total ? Math.round(kwh / total * 100) : 0;
    return deviceBar(name, colour, round(kwh) + " kWh", share, share + "%, cost " + money(gbp));
  }));
}

// --- Keeping it up to date ------------------------------------------------------------------

// The live figures and today's cost come with app.js's own refresh, every few seconds; the
// panels here change slowly. Each is drawn as it arrives, so one that is slow holds up nothing.
function overviewStart(every) {
  const MINUTE = 60 * 1000;
  const slow = () => { refreshRates(); refreshOvYear(); refreshOvHeat(); refreshOvPayback(); refreshOvUsed(); };
  refreshStrip();
  refreshOvMonth();
  slow();
  every(MINUTE, refreshStrip);
  every(MINUTE, refreshOvMonth);
  every(10 * MINUTE, slow);
  let last = Date.now();
  every(MINUTE, () => { last = Date.now(); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    refresh();
    refreshLive();
    refreshStrip();
    refreshOvMonth();
    if (Date.now() - last > 10 * MINUTE) slow();
    last = Date.now();
  });
}
