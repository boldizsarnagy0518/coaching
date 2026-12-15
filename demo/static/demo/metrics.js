// One closed training block. Sheet rows supply the expected sessions as well as the actuals.
export const lifts = ["Squat", "Bench press", "Deadlift"];
export const weekCount = 8;
export const deltaLimit = 1;
export const signed = n => (n > 0 ? "+" : "") + String(n).replace("-", "−");
export const types = {
    complete: "Complete", missing: "Missing log", partial: "Partial session", unknown: "Partial log",
    missed: "Confirmed miss", skipped: "Skipped", effort: "RPE deviation", reps: "Reps below target"
};

function fail(row, message) {
    throw new Error(`Row ${row} · ${message}`);
}

function number(value, row, min, max, integer = false) {
    const n = Number(value);
    if (!/^\d+(\.\d{1,2})?$/.test(value) || n < min || n > max || (integer && !Number.isInteger(n))) {
        fail(row, `Expected ${integer ? "a whole number" : "a number"} from ${min} to ${max}.`);
    }
    return n;
}

// This fixed sheet contains no embedded commas or line breaks. Accept individually quoted cells.
function lines(csv) {
    return csv.replace(/^\uFEFF/, "").replace(/[\r\n]+$/, "").split(/\r?\n/).map(line =>
        line.split(",").map(cell => cell.trim().replace(/^"([^"]*)"$/, "$1")));
}

export function readSheet(csv, reference) {
    const source = lines(reference);
    const input = lines(csv);
    if (source.length !== input.length || input[0].join(",") !== source[0].join(",")) {
        throw new Error("Use the complete sample CSV with its original header and all 2,400 set rows.");
    }
    return input.slice(1).map((cells, i) => {
        const row = i + 2;
        const expected = source[i + 1];
        if (cells.length !== 12 || expected.slice(0, 7).some((value, j) =>
            j === 6 ? Number(value) !== Number(cells[j]) : value !== cells[j])) {
            fail(row, "Keep columns A–G and the original row order. Use the sample template.");
        }
        // Only use immutable text from the built-in fixture. Imported fields are numeric or enums.
        const [id, name, date, lift, set, reps, kg] = expected;
        const [goal, status, done, load, effort] = cells.slice(7);
        if (!["done", "", "unfinished", "missed", "skipped"].includes(status)) {
            fail(row, "Use done, unfinished, missed, skipped or a blank status.");
        }
        if (status !== "done" && (done || load || effort)) {
            fail(row, "Enter actuals only for a done set.");
        }
        const target = goal ? number(goal, row, 1, 10) : null;
        const rpe = effort ? number(effort, row, 1, 10) : null;
        return {
            id, name, date, lift, row, set: +set, reps: +reps, kg: +kg, target, status, rpe,
            actualReps: status === "done" ? number(done, row, 0, 100, true) : null,
            actualKg: status === "done" ? number(load, row, 0, 600) : null,
            delta: rpe !== null && target !== null ? +(rpe - target).toFixed(2) : null,
        };
    });
}

const plural = (n, singular, multiple = singular + "s") => `${n} ${n === 1 ? singular : multiple}`;

export function matchesFlag(flag, kind) {
    if (kind === "high" || kind === "low") {
        return flag.kind === "effort" && (flag.set.delta > 0) === (kind === "high");
    }
    return flag.kind === kind;
}

// Keep event order unless a filter points to another event. Compare only observed pairs.
export function reason(item, kind) {
    return item.flags.find(f => matchesFlag(f, kind)) ?? item.flags[0];
}

export function comparison(record, kind) {
    const flagged = reason(record, kind)?.set;
    if (flagged) return flagged;
    return record.sets.filter(s => s.delta !== null)
        .sort((a,b) => Math.abs(b.delta) - Math.abs(a.delta))[0];
}

export function comparePeople(order, a, b) {
    const direction = order.startsWith("-") ? -1 : 1;
    switch (order.replace("-", "")) {
        case "name": return direction * a.name.localeCompare(b.name, "en");
        case "flags": return direction * (a.flags.length - b.flags.length);
        case "complete":
            if (!a.due || !b.due) return Number(!a.due) - Number(!b.due);
            return direction * (a.complete/a.due - b.complete/b.due);
        default: return Number(!!b.flags.length) - Number(!!a.flags.length);
    }
}

export function session(sets) {
    const {id, name, date, lift, row} = sets[0];
    const total = sets.length;
    const count = status => sets.filter(s => s.status === status).length;
    const done = count("done");
    const blank = count("");
    for (const status of ["skipped", "missed"]) {
        if (count(status) && count(status) !== total) fail(row, `Use ${status} for the entire session.`);
    }
    let status = "complete";
    if (count("skipped")) status = "skipped";
    else if (count("missed")) status = "missed";
    else if (blank === total) status = "missing";
    else if (blank) status = "unknown";
    else if (done !== total) status = "partial";

    const flags = [];
    function flag(kind, label, detail, set) {
        const evidence = kind === "unknown" ? sets.find(s => !s.status) :
            kind === "partial" ? sets.find(s => s.status === "unfinished") : set;
        flags.push({kind, label, detail, set, date, lift, row: evidence?.row ?? row});
    }
    if (status === "missing") flag(status, types[status], `No sets logged for ${lift.toLowerCase()}. Attendance is unknown.`);
    if (status === "unknown") flag(status, types[status], `${done} of ${total} sets done. ${blank} unreported. Check the remaining entries.`);
    if (status === "partial") flag(status, types[status], `${done} of ${total} sets done. ${total - done} marked unfinished.`);
    if (status === "missed") flag(status, types[status], `${lift} was explicitly marked missed in the log.`);
    for (const set of sets) {
        if (set.status === "done" && set.actualReps < set.reps) {
            flag("reps", "Reps short", `Set ${set.set} recorded ${set.actualReps} of ${set.reps} reps.`, set);
        }
        if (set.delta !== null && Math.abs(set.delta) >= deltaLimit) {
            flag("effort", `RPE ${signed(set.delta)}`,
                `${lift} set ${set.set} reached RPE ${set.rpe} against a target of ${set.target}.`, set);
        }
    }
    return {id, name, date, lift, sets, status, flags, done, row, total, due: status !== "skipped"};
}

export function season(csv, reference) {
    const rows = readSheet(csv, reference);
    const weeks = Array.from({length: weekCount}, () => new Map());
    const start = Date.parse(rows[0].date);
    for (let i = 0; i < rows.length; i += 3) {
        const record = session(rows.slice(i, i + 3));
        const week = weeks[Math.floor((Date.parse(record.date) - start) / 604800000)];
        if (!week.has(record.id)) week.set(record.id, []);
        week.get(record.id).push(record);
    }
    return weeks.map(week => {
        const athletes = Array.from(week, ([id, sessions]) => {
            const due = sessions.filter(s => s.due);
            const complete = due.filter(s => s.status === "complete").length;
            const flags = sessions.flatMap(s => s.flags);
            return {id, name: sessions[0].name, sessions, due: due.length, complete, flags};
        });
        const all = athletes.flatMap(a => a.sessions);
        const count = status => all.filter(s => s.status === status).length;
        const total = all.filter(s => s.due).length;
        const complete = count("complete");
        const missing = count("missing");
        const partial = count("partial");
        const unknown = count("unknown");
        const missed = count("missed");
        const effort = all.filter(s => s.flags.some(f => f.kind === "effort")).length;
        const flagged = athletes.filter(a => a.flags.length).length;
        const rate = total ? Math.round(100 * complete / total) : null;
        const summary = [
            `${complete} of ${total} due sessions completed. ${flagged} of ${athletes.length} athletes flagged for review.`,
            `${plural(missing, "missing log")}, ${plural(unknown, "incomplete log")}, ${plural(partial, "partial session")} and ${plural(missed, "confirmed miss", "confirmed misses")}.`,
            `${plural(effort, "session")} with an RPE difference of at least one point.`,
        ].join(" ");
        return {athletes, all, total, complete, rate, missing, partial, unknown, missed, effort, flagged, summary};
    });
}

// Never compare unlike sets. Keep gaps in the series instead of interpolating missing efforts.
export function trend(weeks, until, id, lift) {
    return weeks.slice(0, until + 1).map(week => {
        const {sets, date} = week.athletes.find(a => a.id === id).sessions.find(s => s.lift === lift);
        const ref = sets[0];
        const kg = ref.status === "done" && ref.actualReps === 3 && ref.rpe === 8 ? ref.actualKg : null;
        return {date, kg, ref};
    });
}
