import {signed, types} from "./metrics.js";

const paths = {
    filter: "M3 7h3m4 0h11M3 17h11m4 0h3M6 4h4v6H6zM14 14h4v6h-4z",
    sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
    moon: "M20 15A9 9 0 0 1 9 3a9.3 9.3 0 1 0 11 12Z",
    back: "M4 12h16M4 12l6-6m-6 6 6 6",
    enter: "M4 12h16m-6-6 6 6-6 6",
    table: "M3 4h18v16H3z M3 9h18M3 14h18M9 9v11",
    reset: "M4 10a8.3 8.3 0 1 1 1 7M4 4v6h6",
    sheet: "M5 2h10l4 4v16H5z M14 2v5h5 M8 11h8v7H8z M8 14.5h8 M12 11v7",
    calendar: "M4 5h16v16H4z M8 3v4m8-4v4M4 10h16",
    report: "M5 3h14v18H5z M9 8h6 M9 12h6 M9 16h3",
    left: "m14.5 6-6 6 6 6", right: "m9.5 6 6 6-6 6", down: "m6 9 6 6 6-6",
    info: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 11v5m0-9v.4",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6",
    check: "m4 12 5 5L20 6", close: "M6 6l12 12M18 6 6 18",
    arrow: "M5 19 19 5M6 5h13v13", lower: "M5 5l14 14M6 19h13V6",
    partial: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 3v18",
    missing: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5m0 4h.01",
    missed: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M6 6l12 12",
    flag: "M5 21V4h14l-3 5 3 5H5",
    copy: "M8 8h12v13H8zM15 5V3H4v13h1", upload: "M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5",
    download: "M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5",
    sort: "m4 9 4-4 4 4m-4-4v14m4-4 4 4 4-4m-4 4V5",
};
export const icon = key => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[key]}"/></svg>`;
export const date = d => new Date(d).toLocaleDateString("en-GB", {day:"numeric",month:"short",timeZone:"UTC"});
export const weekday = d => new Date(d).toLocaleDateString("en-GB", {weekday:"short",timeZone:"UTC"});
export function range(week) {
    const start = week.all[0].date;
    const end = new Date(Date.parse(start) + 6*86400000).toISOString().slice(0, 10);
    return `${start.slice(5,7) === end.slice(5,7) ? +start.slice(-2) : date(start)} – ${date(end)} ${end.slice(0,4)}`;
}

export function badge(flag) {
    if (!flag) return `<span class="clean">${icon("check")}No flags</span>`;
    const {kind, label, set} = flag;
    const direction = kind === "effort" ? (set.delta > 0 ? "high" : "low") : kind;
    const glyph = ({high:"arrow",low:"lower",unknown:"missing",reps:"flag"})[direction] ?? kind;
    return `<span class="badge ${direction}">${icon(glyph)}${label}</span>`;
}

export function bars(a) {
    const description = a.sessions.map(s => `${weekday(s.date)} · ${types[s.status]}`).join(", ");
    return `<span class="progress" title="${description}">
        <span>${a.due ? `${a.complete}/${a.due}` : "—"} <span class="sr">sessions complete</span></span>
        <span class="marks" aria-hidden="true">${a.sessions.map(s => `<b class="${s.status}"></b>`).join("")}</span></span>`;
}

export function deltaBar(delta, extent) {
    if (delta === null || delta === undefined) return "—";
    const direction = delta >= 1 ? "high" : delta <= -1 ? "low" : "";
    const width = Math.abs(delta) / extent * 50;
    return `<span class="difference ${direction}"><span class="track" aria-hidden="true">
        <i style="width:${width}%;left:${delta < 0 ? 50-width : 50}%"></i></span>${signed(delta)}</span>`;
}

// A fixed minimum span keeps a small change from filling the chart. Include genuine zeros.
export function scale(weights) {
    const lo = Math.min(...weights), hi = Math.max(...weights);
    const step = [2.5, 5, 10, 20, 25, 50, 100, 150, 200].find(n => Math.ceil(hi/n) - Math.floor(lo/n) <= 4);
    const base = Math.max(0, Math.floor(((lo+hi)/2)/step - 1.5) * step, (Math.ceil(hi/step)-4)*step);
    return Array.from({length:5}, (_,i) => base + i*step);
}

export function chart(series, table = false) {
    const valid = series.filter(p => p.kg !== null);
    const last = valid.at(-1);
    const gap = series.at(-1).kg === null;
    const delta = last && +(last.kg - valid[0].kg).toFixed(2);
    const change = !last ? "No matching triples" : gap ? `Last match · ${date(last.date)}` :
        valid.length === 1 ? "One matching set" : `${signed(delta)} kg since ${date(valid[0].date)}`;
    const summary = `<div class="trend-value"><strong>${last?.kg ?? "—"} <small>kg</small></strong>
        <span>${change}</span></div>`;
    const label = p => p.kg === null ? "No match" : p.kg + " kg";
    if (table || !last) {
        return summary + `<div class="values">${series.map(p => `<button data-row="${p.ref.row}">
            <span>${date(p.date)}</span><strong>${label(p)}</strong><span>Row ${p.ref.row}</span>${icon("right")}</button>`).join("")}</div>`;
    }

    const ticks = scale(valid.map(p => p.kg));
    const x = i => (i + 0.5) * 100 / series.length;
    const y = kg => 100 - (kg-ticks[0]) * 100 / (ticks[4] - ticks[0]);
    const axes = ticks.map((tick,i) =>
        `<span aria-hidden="true" class="axis" style="bottom:${i*25}%"><b>${tick}</b></span>`).join("");
    const commands = series.map(({kg}, i) => kg == null ? "" :
        `${series[i-1]?.kg == null ? "M" : "L"}${x(i)} ${y(kg)}`).join(" ");
    const points = series.map((p,i) => {
        const {date:day,kg,ref} = p;
        const adjacent = [series[i-1]?.kg,series[i+1]?.kg].filter(v => v != null);
        const below = kg !== null && y(kg) < 74 && Math.max(...adjacent) > kg && Math.min(...adjacent) >= kg;
        const align = x(i) < 33 ? "start" : x(i) > 67 ? "end" : "middle";
        const skip = series.length > 4 && i % 2 && i !== series.length-1 ||
            series.length > 5 && i === series.length-2 && series.length % 2 === 0;
        return `<button type="button" class="point ${kg===null?"gap":p===last?"last":""} ${align}"
            style="--height:${kg===null?50:y(kg)}%" data-row="${ref.row}"
            aria-label="${date(day)} ${kg === null ? "N/A · No match" : label(p)}, open row ${ref.row}">
            <span class="dot"></span>
            <span class="tick ${skip?"skip":""}">${date(day)}</span>
            <span class="load${below?" below":""}">${kg ?? "N/A"}</span>
            <span class="tip" aria-hidden="true">${date(day)} · ${label(p)}<small>Set 1 · Row ${ref.row}</small></span></button>`;
    }).join("");
    return summary + `<div class="plot">${axes}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <path vector-effect="non-scaling-stroke" d="${commands}"/>
        </svg><div class="points">${points}</div></div>` +
        (valid.length < series.length ? '<p class="gap-key">× No matching set. Select a gap to inspect the log.</p>' : "");
}
