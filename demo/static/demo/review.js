import {comparePeople, comparison, lifts, matchesFlag, reason, season, signed, trend, types, weekCount} from "./metrics.js";
import {badge, bars, chart, date, deltaBar, icon, range, weekday} from "./visuals.js";

const el = id => document.getElementById(id);
const sample = JSON.parse(el("fixture").textContent);
const dialog = el("dialog");
const mobile = matchMedia("(max-width: 899px)");
const initial = () => ({
    index:weekCount-1, athlete:null, lift:0, table:false, filter:"pending", kind:"", query:"", sort:"",
    reviewed:new Set(), page:"review", open:false, imported:false, logQuery:""
});
let state = initial();
let weeks = season(sample, sample);
const current = () => weeks[state.index];
const reviewed = person => state.reviewed.has(state.index + person.id);
const pending = person => person.flags.length && !reviewed(person);
const normalize = value => value.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().trim();
const searched = (person, query) => normalize(person.name).includes(normalize(query));
function roster() {
    return current().athletes.filter(a => {
        if (state.filter === "pending" && !pending(a)) return false;
        if (state.filter === "reviewed" && !reviewed(a)) return false;
        if (!searched(a, state.query)) return false;
        if (state.kind === "complete") return a.due > 0 && a.complete === a.due;
        return !state.kind || a.flags.some(f => matchesFlag(f, state.kind));
    }).sort((a,b) => comparePeople(state.sort, a,b));
}
function modal(title, body) {
    el("modal-title").textContent = title;
    el("content").innerHTML = body;
    dialog.showModal();
    dialog.scrollTop = 0;
}
let timer;
function notify(message) {
    clearTimeout(timer);
    el("toast").textContent = message;
    timer = setTimeout(() => el("toast").textContent = "", 2000);
}
function renderHeader() {
    const w = current();
    el("dates").textContent = range(w);
    el("week").value = state.index;
    el("earlier").disabled = state.index === 0;
    el("later").disabled = state.index === weekCount - 1;
    el("period").textContent = `Week ${state.index+1} of ${weekCount}`;
    el("rate").innerHTML = w.total ?
        `<span><b>${w.complete}</b> / ${w.total} sessions complete</span>
        <span class="meter"><i style="width:${100*w.complete/w.total}%"></i></span><b>${w.rate}%</b>` :
        "No sessions due";
    document.querySelectorAll("[data-nav]").forEach(b =>
        b.setAttribute("aria-current", state.page === b.dataset.nav ? "page" : "false"));
    el("workspace").hidden = state.page === "log";
    el("log").hidden = state.page !== "log";
    el("origin").textContent = `${state.imported ? "Imported sample CSV" : "Fictional athletes"} · Simulated Google Sheets · CSV stays in this tab`;
    el("sheet").classList.toggle("active",state.imported);
    el("sheet").querySelector("span").textContent = state.imported ? "CSV loaded" : "Sheets CSV";
}

function renderRoster(list) {
    const people = current().athletes;
    const counts = {all:people.length, pending:people.filter(pending).length, reviewed:people.filter(reviewed).length};
    document.querySelectorAll("[data-filter]").forEach(b => {
        b.setAttribute("aria-pressed", state.filter === b.dataset.filter);
        b.querySelector("b").textContent = counts[b.dataset.filter];
    });
    el("find").value = state.query;
    el("active-filter").innerHTML = ["kind","sort"].map(key => {
        el(key).value = state[key];
        el(key).parentNode.classList.toggle("active",!!state[key]);
        return state[key] ? `<button data-remove="${key}">${el(key).selectedOptions[0].textContent}${icon("close")}</button>` : "";
    }).join("");
    const empty = state.query || state.kind ? "No athletes match these filters." :
        state.filter === "reviewed" ? "No athletes reviewed yet." : "No pending reviews this week.";
    el("roster").innerHTML = list.map(a => {
        const f = reason(a, state.kind);
        return `<button data-athlete="${a.id}" class="athlete" aria-pressed="${state.athlete===a.id}">
        <span class="who"><strong>${a.name}${reviewed(a) ? `<span class="done">${icon("check")} Reviewed</span>` : ""}</strong>
        <span class="why">${badge(f)}${f ? `<span>·</span> ${f.lift}` : ""}
            ${a.flags.length>1 ? `<span class="more">+${a.flags.length-1} more</span>` : ""}</span></span>
        ${bars(a)}${icon("right")}</button>`;
    }).join("") || `<div class="empty">${empty}<button data-clear class="outline">Show all athletes</button></div>`;
    el("announce").textContent = `${list.length} athletes in view, ${counts.pending} pending this week`;
}

function renderTrend(a) {
    const series = trend(weeks, state.index, a.id, lifts[state.lift]);
    el("trend").innerHTML = `<div class="trend-top">
        <h3>Top set trend</h3>
        <div class="switch" role="group" aria-label="Select lift">${lifts.map((lift,i) =>
            `<button data-lift="${i}" aria-pressed="${state.lift===i}">${lift}</button>`).join("")}</div>
        <button id="values" aria-label="Show values as a list" title="Show values as a list" aria-pressed="${state.table}">${icon("table")}</button></div>
        <p>Set 1 · 3 reps at RPE 8 · ${series.length} week${series.length===1?"":"s"}</p>
        ${chart(series,state.table)}`;
}

function logged(s) {
    if (s.status === "missing") return "No report";
    if (s.status === "skipped" || s.status === "missed") return types[s.status];
    return `${s.done}/${s.total} sets logged`;
}

function sessionLine(s, extent) {
    const f = reason(s,state.kind);
    const set = comparison(s,state.kind);
    const pair = set ? `<span>Set ${set.set}</span> ${set.target ?? "—"} ${icon("enter")} ${set.rpe ?? "—"}` : "—";
    const note = f?.kind === "reps" ? `${set.actualReps}/${set.reps} reps` : "";
    const extra = s.flags.length > 1 ? `${note ? " · " : ""}${s.flags.length} flags` : "";
    return `<button class="session" data-row="${f?.row ?? set?.row ?? s.row}">
        <span class="day">${weekday(s.date)} <span>${date(s.date)}</span></span>
        <span class="exercise"><strong>${s.lift}</strong><span class="short-day"> · ${weekday(s.date)}</span>${note || extra ? `<small>${note}${extra}</small>` : ""}</span>
        <span class="sets ${s.status}">${s.status === "complete" ? `${icon("check")} ${s.done}/${s.total} sets` :
            types[s.status] + (["unknown","partial"].includes(s.status) ? ` · ${s.done}/${s.total}` : "")}</span>
        <span class="pair"><span class="sr">RPE plan to actual </span>${pair}</span>
        <span class="delta">${deltaBar(set?.delta,extent)}</span>${icon("right")}
        <span class="sr">Open source rows</span></button>`;
}

function renderProfile(person, list) {
    const profile = el("profile");
    if (!person) {
        profile.innerHTML = '<div class="empty">Choose another view to inspect a training week.</div>';
        return;
    }
    const index = list.indexOf(person);
    const flagged = person.flags.length > 0;
    const action = reviewed(person) ? "Reopen" : list.length > 1 && state.filter === "pending" ? "Review &amp; next" : "Mark reviewed";
    const extent = Math.max(2,...person.sessions.flatMap(s => s.sets.map(set => Math.abs(set.delta ?? 0))));
    const count = person.flags.length;
    const status = flagged ? (reviewed(person) ? "Reviewed" : "To review") : "No flags";
    const completion = person.due ? `${person.complete}/${person.due} sessions complete` : "No sessions due";
    profile.innerHTML = `<button id="back">${icon("back")} Review queue</button>
        <div class="identity">
            <div class="name"><span class="status ${pending(person)?"pending":""}">${status}</span>
            <h2 tabindex="-1" id="athlete-title">${person.name}</h2>
            <p>${completion}${count ? `<span>·</span>${count} flag${count>1?"s":""}` : ""}</p></div>
            <div class="actions">
                <button data-step="-1" aria-label="Previous athlete" ${index===0?"disabled":""}>${icon("left")}</button>
                <span>${index+1} / ${list.length}</span>
                <button data-step="1" aria-label="Next athlete" ${index===list.length-1?"disabled":""}>${icon("right")}</button>
                ${flagged ? `<button id="reviewed" class="${reviewed(person)?"outline":"solid"}">${icon(reviewed(person)?"reset":"check")}${action}</button>` : ""}
            </div>
        </div>
        <div class="line session-head"><h3>Sessions</h3><span>Open a row for source sets</span><span class="short-day">RPE plan → actual</span></div>
        <div class="session headings" aria-hidden="true"><span>Day</span><span>Lift</span><span>Logged</span>
            <span>RPE plan → actual</span><span>Δ RPE</span></div>
        ${person.sessions.map(s => sessionLine(s,extent)).join("")}
        <section id="trend" aria-label="Lift history"></section>`;
    renderTrend(person);
}

function renderLog() {
    const records = current().all.filter(s => searched(s, state.logQuery));
    el("log-search").value = state.logQuery;
    el("records").innerHTML = `<div class="log-row headings"><span>Athlete</span><span>Date</span><span>Lift</span>
        <span>Logged</span><span>Finding</span><span>Rows</span></div>` + (records.map(s =>
        `<button class="log-row" data-row="${s.flags[0]?.row ?? s.row}"><strong>${s.name}</strong>
        <span>${date(s.date)}</span><span>${s.lift}</span>
        <span>${logged(s)}</span>
        <span>${badge(s.flags[0])}${s.flags.length>1 ? ` +${s.flags.length-1}` : ""}</span>
        <span class="ref">${s.row}–${s.row+2}</span>${icon("right")}</button>`
    ).join("") || '<p class="empty">No matching records.</p>');
}

function render() {
    renderHeader();
    if (state.page === "log") return renderLog();
    const list = roster();
    const person = list.find(a => a.id === state.athlete) ?? list[0];
    state.athlete = person?.id;
    if (!person) state.open = false;
    el("workspace").classList.toggle("show-detail", state.open);
    renderRoster(list);
    renderProfile(person, list);
}

function showSource(row) {
    const s = weeks.flatMap(w => w.all).find(item => item.sets.some(set => set.row === row));
    const text = s.flags.map(f => `<p>${badge(f)} ${f.detail}</p>`).join("") ||
        `<p>${s.due ? "All prescribed sets are logged." : "Marked skipped and excluded from completion."}</p>`;
    const value = n => n ?? "—";
    const rows = s.sets.map(set => {
        const actual = set.status === "done" ? `${set.actualKg} × ${set.actualReps}` :
            ({unfinished:"Unfinished",missed:"Missed",skipped:"Skipped"})[set.status] ?? "No log";
        return `<tr class="${set.row === row ? "focus" : ""}"><td data-label="Row">${set.row}</td><th data-label="Set" scope="row">${set.set}</th>
            <td data-label="Plan · kg × reps">${set.kg} × ${set.reps}</td><td data-label="Actual · kg × reps">${actual}</td>
            <td data-label="RPE plan → actual">${value(set.target)} → ${value(set.rpe)}</td><td data-label="Δ RPE">${set.delta === null ? "—" : signed(set.delta)}</td></tr>`;
    }).join("");
    modal("Session record", `<div class="source-name"><div><h3>${s.name} · ${s.lift}</h3>
        <p>${weekday(s.date)}, ${date(s.date)} 2026 · ${logged(s)}</p></div></div>
        <div class="observations">${text}</div>
        <div class="lineage">${icon("sheet")} Training!A${s.row}:L${s.row+2} <span>${state.imported ? "Imported CSV" : "Sample CSV"}</span></div>
        <div class="table-wrap"><table aria-label="Source set comparison">
        <thead><tr><th>Row</th><th>Set</th><th>Plan<br>kg × reps</th><th>Actual<br>kg × reps</th>
        <th>RPE<br>plan → actual</th><th>Δ RPE</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="quiet">Δ RPE = actual − planned. A dash means the value is unavailable. Row numbers match the CSV, including its header.</p>
        <button id="open-athlete" class="solid">${state.page === "review" && current().all.includes(s) ? "Back to athlete" : "View athlete in this week"} ${icon("right")}</button>`);
    el("open-athlete").onclick = () => {
        dialog.close();
        if (state.page === "review" && current().all.includes(s)) return;
        state.index = weeks.findIndex(w => w.all.includes(s));
        state.page = "review";
        clearFilters();
        selectAthlete(s.id);
    };
}
function showSummary() {
    const w = current();
    const flags = w.athletes.filter(a => a.flags.length);
    const copy = ["SetPrism · Synthetic demo · " + range(w), w.summary, ...flags.map(a =>
        a.name + " — " + a.flags.map(f => `${date(f.date)} ${f.lift} (${f.label})`).join(", "))].join("\n");
    modal("Week summary", `<h3>${range(w)} · ${w.rate === null ? "No sessions due" : w.rate+"% complete"}</h3><p class="summary">${w.summary}</p>
        <p class="quiet">${flags.filter(pending).length} pending · ${flags.filter(reviewed).length} reviewed in this tab. The summary includes all flags.</p>
        <button class="solid" id="copy">${icon("copy")}Copy summary</button>
        <h3 class="subhead">Flagged athletes</h3>${flags.map(a =>
            `<button class="summary-row" data-summary="${a.id}">${a.name}
                <span>${reviewed(a) ? "Reviewed · " : ""}${a.flags.map(f => f.label).join(" · ")}</span>${icon("right")}</button>`).join("")}`);
    el("copy").onclick = async () => {
        try {
            await navigator.clipboard.writeText(copy);
            el("copy").textContent = "Copied";
        } catch {
            el("copy").outerHTML = '<textarea aria-label="Summary to copy" id="manual"></textarea>';
            el("manual").value = copy;
            el("manual").select();
        }
    };
}

function showRules() {
    modal("How flags work", `<dl>
        <dt>Completion</dt><dd>All three sets recorded as done. Divide complete sessions by all due sessions in this finished week. Exclude skipped sessions. A logged zero counts as a report and a rep shortfall is flagged separately.</dd>
        <dt>Missing log · Partial log</dt><dd>All statuses blank, or only some blank. Both mean missing information. Neither confirms a missed workout.</dd>
        <dt>Partial · Missed</dt><dd>An explicitly unfinished set means partial completion. A confirmed miss requires “missed” on every set.</dd>
        <dt>RPE deviations</dt><dd>Actual rating of perceived exertion minus target. Each row shows the first flagged set or the largest absolute difference with both values. Filtering prioritises that finding. Bars share a centred scale across the four sessions. Flag each difference of at least one point in either direction. Count each affected session once. Missing values are never treated as zero.</dd>
        <dt>Top set trend</dt><dd>First set of the selected lift, exactly three reps at reported RPE 8. Gaps are unmatched records. Select any point to check the source.</dd>
        <dt>Review marks</dt><dd>Marking an athlete reviewed clears their pending task for this week. It never changes the source. Reload or reset to clear all marks.</dd></dl>`);
}
function showSheet() {
    modal("Google Sheets CSV", `<p class="quiet">Simulated Sheets workflow · No account connection</p>
        <p>Only edits to the synthetic sample below are supported. Keep your own training sheets private.</p>
        <ol><li>Download the synthetic template. Open it in Sheets and name the tab <b>Training</b>.</li>
        <li>Keep columns A–G and all rows in order. Keep dates in YYYY-MM-DD format. Change H (target RPE), I (status), or J–L (reps, kg, RPE). Use decimal points.</li>
        <li>Use <b>done</b> with reps and kg, or <b>unfinished</b> with no actuals. Leave I–L blank for unknown. Use <b>missed</b> or <b>skipped</b> across an entire session.</li>
        <li>Download the tab as comma-separated CSV and open it below. Try changing L2103 from 9 to 7.5.</li></ol>
        <p>Use invented data only. Files are read in this tab and never uploaded. Import replaces review marks.</p>
        <div class="file-actions"><button class="outline" id="download">${icon("download")}Sample CSV</button>
        <button class="solid" id="import">${icon("upload")}Open CSV</button></div>
        <input type="file" id="csv" accept=".csv,text/csv" hidden>
        <p id="file-error" role="alert"></p>`);
    el("download").onclick = () => {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([sample], {type:"text/csv;charset=utf-8"}));
        link.download = "setprism-training.csv";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    };
    const input = el("csv");
    el("import").onclick = () => input.click();
    input.onchange = async () => {
        const file = input.files[0];
        if (!file) return;
        try {
            if (file.size > 500000) throw new Error("Use a sample CSV under 500 KB.");
            input.disabled = true;
            const parsed = season(await file.text(), sample);
            if (!dialog.open || input !== el("csv")) return;
            weeks = parsed;
            state = {...initial(), imported:true};
            dialog.close();
            render();
            resetScroll();
            notify("CSV opened · 2,400 sets checked");
        } catch (error) {
            input.disabled = false;
            input.value = "";
            if (input === el("csv")) el("file-error").textContent = error.message;
        }
    };
}


let listPosition = 0;
function resetScroll() {
    listPosition = 0;
    el("roster").scrollTop = 0;
    window.scrollTo(0,0);
}
function clearFilters() {
    Object.assign(state, {filter:"all", kind:"", query:"", sort:"", open:false});
    resetScroll();
}
function changeWeek(index) {
    if (index < 0 || index >= weeks.length) return;
    state.index = index;
    listPosition = el("roster").scrollTop = 0;
    render();
    if (state.page === "review" && !mobile.matches) selectedRow()?.scrollIntoView({block:"nearest"});
}
const selectedRow = () => el("roster").querySelector('[aria-pressed="true"]');
function selectAthlete(id, target = "") {
    if (!state.open && mobile.matches) listPosition = window.scrollY;
    state.athlete = id;
    state.open = true;
    render();
    const row = selectedRow();
    if (!row) {
        window.scrollTo(0,0);
        document.querySelector("[data-clear]").focus({preventScroll:true});
        return;
    }
    if (mobile.matches || window.scrollY > el("workspace").offsetTop) window.scrollTo(0,0);
    if (!mobile.matches) row.scrollIntoView({block:"nearest"});
    const destination = mobile.matches ? el("athlete-title") :
        (target && document.querySelector(target+":not(:disabled)")) || row;
    destination.focus({preventScroll:true});
    el("announce").textContent = el("athlete-title").textContent + " · " + el("athlete-title").nextElementSibling.textContent;
}
function backToList() {
    state.open = false;
    el("workspace").classList.remove("show-detail");
    window.scrollTo(0,listPosition);
    selectedRow()?.focus({preventScroll:true});
    selectedRow()?.scrollIntoView({block:"nearest"});
}
function step(n, fromControl = false) {
    const list = roster();
    const next = list[list.findIndex(a => a.id === state.athlete)+n];
    if (next) selectAthlete(next.id, fromControl ? `[data-step="${n}"]` : "");
}
function mark() {
    const list = roster();
    const i = list.findIndex(a => a.id === state.athlete);
    const person = list[i];
    const key = state.index + person.id;
    const reopen = reviewed(person);
    if (reopen) state.reviewed.delete(key);
    else state.reviewed.add(key);
    const next = state.filter === "all" ? person : list[i+1] ?? list[i-1];
    selectAthlete(next?.id,"#reviewed");
    notify(`${person.name} · ${reopen ? "Reopened" : "Reviewed"}`);
}
function refreshFilters() {
    state.open = false;
    state.athlete = null;
    el("roster").scrollTop = 0;
    render();
}

function setTheme(dark) {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    const toggle = el("theme");
    toggle.title = `Switch to ${dark?"light":"dark"} theme`;
    toggle.setAttribute("aria-label",toggle.title);
    toggle.innerHTML = icon(dark?"sun":"moon");
}
document.querySelectorAll("[data-icon]").forEach(node => node.outerHTML = icon(node.dataset.icon));
setTheme(matchMedia("(prefers-color-scheme: dark)").matches);
el("theme").onclick = () => setTheme(document.documentElement.dataset.theme !== "dark");
el("week").innerHTML = weeks.map((w,i) => `<option value="${i}">${range(w)}</option>`).join("");
el("week").onchange = e => changeWeek(+e.target.value);
el("earlier").onclick = () => changeWeek(state.index-1);
el("later").onclick = () => changeWeek(state.index+1);
el("close").onclick = () => dialog.close();
el("find").oninput = e => {
    state.query = e.target.value;
    refreshFilters();
};
for (const key of ["kind","sort"]) {
    el(key).onchange = e => {
        state[key] = e.target.value;
        refreshFilters();
    };
}
el("log-search").oninput = e => { state.logQuery = e.target.value; renderLog(); };
el("sheet").onclick = showSheet;
el("rules").onclick = showRules;
el("summary").onclick = showSummary;
el("about").onclick = () => modal("About SetPrism", `<h3>Training analytics for strength coaches</h3>
    <p>Review a week of training, find missing logs and compare planned effort with what athletes reported. Select a chart point to see the original set.</p>
    <p>Try Nora’s squat in week 8. She completed all four sessions. Which set felt harder than planned?</p>
    <p>This interactive demo uses 25 fictional lifters and 2,400 synthetic sets.</p>
    <p>Google Sheets is simulated. Sample CSV edits and review marks stay in this tab until reset or reload.</p>
    <button class="outline" data-rules>How flags work ${icon("right")}</button>`);
el("reset").onclick = () => {
    weeks = season(sample, sample);
    state = initial();
    render();
    resetScroll();
    notify("Demo reset · Original sample restored");
};
document.addEventListener("pointerdown", () => { el("toast").textContent = ""; });
document.addEventListener("click", event => {
    const b = event.target.closest("button");
    if (!b) return;
    const d = b.dataset;
    if (d.nav) {
        state.page = d.nav;
        if (d.nav === "review") state.open = false;
        render();
        window.scrollTo(0,0);
    } else if (d.filter) {
        state.filter = d.filter;
        refreshFilters();
    } else if ("clear" in d) {
        clearFilters();
        refreshFilters();
        el("find").focus();
    } else if (d.remove) {
        state[d.remove] = "";
        refreshFilters();
        el(d.remove).focus();
    } else if ("rules" in d) showRules();
    else if (d.athlete) selectAthlete(d.athlete);
    else if (d.summary) {
        dialog.close();
        state.page = "review";
        if (!roster().some(a => a.id === d.summary)) clearFilters();
        selectAthlete(d.summary);
    } else if (d.step) step(+d.step,true);
    else if (d.row) showSource(+d.row);
    else if (d.lift || b.id === "values") {
        if (d.lift) state.lift = +d.lift;
        else state.table = !state.table;
        renderTrend(roster().find(a => a.id === state.athlete));
        document.querySelector(d.lift ? `[data-lift="${state.lift}"]` : "#values").focus({preventScroll:true});
    } else if (b.id === "back") backToList();
    else if (b.id === "reviewed") mark();
});
el("roster").onkeydown = event => {
    if (!mobile.matches && event.target.matches(".athlete") && ["ArrowDown","ArrowUp"].includes(event.key)) {
        event.preventDefault();
        step(event.key === "ArrowDown" ? 1 : -1);
    }
};
document.addEventListener("keydown", event => {
    if (dialog.open || state.page !== "review" || event.target.matches("input,select")) return;
    if (event.key === "Escape" && state.open && mobile.matches) backToList();
    if (event.key === "Enter" && event.target.matches(".athlete") && !mobile.matches) {
        event.preventDefault();
        selectAthlete(event.target.dataset.athlete,"button.session");
    }
});
render();
