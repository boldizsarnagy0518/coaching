import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {comparePeople, comparison, readSheet, reason, season, session, trend} from "./static/demo/metrics.js";
import {chart, deltaBar, range, scale} from "./static/demo/visuals.js";

const sample = readFileSync(new URL("./sample.csv", import.meta.url), "utf8");
const weeks = season(sample, sample);
const latest = weeks.at(-1);
const [nora, liam, emma, adam] = latest.athletes;

test("dates, completion denominator, review counts and automatic summary", () => {
    assert.equal(weeks.length, 8);
    assert.equal(range(weeks[1]), "26 Oct – 1 Nov 2026");
    assert.equal(range(latest), "7 – 13 Dec 2026");
    for (const w of weeks) {
        assert.equal(w.athletes.length, 25);
        assert.equal(w.all.length, 100);
        assert.equal(w.total, w.complete + w.missed + w.missing + w.partial + w.unknown);
    }
    const {rate, total, complete, missing, missed, partial, unknown, effort, flagged} = latest;
    assert.deepEqual({rate,total,complete,missing,missed,partial,unknown,effort,flagged},
        {rate:94,total:99,complete:93,missing:2,missed:1,partial:2,unknown:1,effort:5,flagged:10});
    assert.match(latest.summary, /93 of 99 due sessions completed\. 10 of 25/);
    assert.equal(latest.athletes[14].due, 3);
    assert.equal(latest.athletes[14].flags.length, 0);
});

test("unknown attendance, explicit miss, partial completion and incomplete data are distinct", () => {
    assert.equal(liam.flags[0].kind, "missing");
    assert.match(liam.flags[0].detail, /unknown/);
    assert.equal(liam.flags[0].row, 2120);
    assert.equal(adam.flags[0].kind, "missed");
    assert.equal(emma.flags[0].kind, "partial");
    assert.equal(emma.sessions[1].done, 2);
    assert.equal(emma.flags[0].row, 2131);
    assert.equal(latest.athletes[8].flags[0].kind, "unknown");
    assert.equal(latest.athletes[8].flags[0].row, 2209);
});

test("one-point threshold in either direction and exact set lineage", () => {
    assert.deepEqual(nora.flags.map(f => [f.row,f.set.delta]), [[2103,1.5],[2112,-1]]);
    const sets = structuredClone(nora.sessions[0].sets);
    sets[0].delta = 1;
    sets[2].delta = -0.99;
    assert.equal(session(sets).flags.length, 2);
    sets[0].actualReps = 0;
    assert.equal(session(sets).flags[0].kind, "reps");
    assert.equal(session(sets).done, 3);
});

test("trend uses only comparable triples with no future data or interpolated missing values", () => {
    const points = trend(weeks, 7, nora.id, "Squat");
    assert.deepEqual(points.map(p => p.kg), [125,127.5,127.5,132.5,130,135,132.5,137.5]);
    assert.match(chart(points), /\+12.5 kg since 19 Oct/);
    assert.equal(trend(weeks, 0, nora.id, "Squat").length, 1);
    assert.equal(trend(weeks, 7, liam.id, "Deadlift").at(-1).kg, null);
    const changed = structuredClone(weeks);
    changed[1].athletes[0].sessions[0].sets[0].actualReps = 4;
    changed[2].athletes[0].sessions[0].sets[0].rpe = 9;
    const series = trend(changed, 7, nora.id, "Squat");
    assert.equal(series[1].kg, null);
    assert.equal(series[2].kg, null);
    assert.match(chart(series), /No match/);
    assert.match(chart(series.slice(1,3)), /No matching/);
});

function edit(row, edits) {
    const lines = sample.split("\n");
    const cells = lines[row-1].split(",");
    for (const [column, value] of Object.entries(edits)) cells[column-1] = value;
    lines[row-1] = cells.join(",");
    return lines.join("\n");
}
test("template updates recalculate, missing RPE stays unknown, zero is reported", () => {
    const input = "\uFEFF" + edit(2103,{12:"7.5"}).replaceAll("\n","\r\n");
    assert.equal(season(input,sample)[7].effort,4);
    for (const edits of [{8:""},{12:""}]) {
        const row = readSheet(edit(2103,edits),sample)[2101];
        assert.equal(row.delta,null);
    }
    assert.equal(readSheet(edit(2103,{10:"0",11:"0"}),sample)[2101].actualReps,0);
    assert.equal(readSheet(edit(2103,{9:'"done"'}),sample)[2101].status,"done");
});

test("a filtered reason points at the matching set even with two directions in one session", () => {
    assert.equal(reason(nora,"low").row,2112);
    assert.equal(reason(nora,"high").row,2103);
    const sets = structuredClone(nora.sessions[0].sets);
    sets[2].delta = -1;
    const record = session(sets);
    assert.equal(comparison(record,"low").row,2104);
    assert.equal(comparison(record,"high").row,2103);
    assert.equal(comparison(nora.sessions[1],"").delta,0.5);
    assert.equal(comparison(liam.sessions[2],""),undefined);
    assert.equal(deltaBar(null,2),"—");
    assert.match(deltaBar(-1,2),/width:25%;left:25%/);
    assert.match(deltaBar(9,9),/width:50%;left:50%/);
});

test("completion sorting excludes skipped sessions and places no denominator last", () => {
    const excluded = {...nora,due:0,complete:0};
    for (const order of ["complete","-complete"]) {
        assert.ok(comparePeople(order,excluded,liam)>0);
        assert.ok(comparePeople(order,nora,latest.athletes[14]) === 0);
    }
    assert.ok(comparePeople("-flags",nora,emma)<0);
    assert.ok(comparePeople("name",nora,emma)>0);
    const rows = sample.trimEnd().split("\n");
    for (let i=2101;i<rows.length;i++) {
        rows[i] = rows[i].split(",").slice(0,8).concat(["skipped","","",""]).join(",");
    }
    const skipped = season(rows.join("\n"),sample).at(-1);
    assert.equal(skipped.rate,null);
    assert.equal(skipped.flagged,0);
});

test("chart preserves zero, edges, constant series and missing observations in both views", () => {
    for (const weights of [[0],[600],[0,600],[499.99,500.01],[156.25,156.25],[0.01,499.99]]) {
        const ticks = scale(weights);
        assert.ok(ticks[0]>=0 && ticks[0]<=Math.min(...weights));
        assert.ok(ticks.at(-1)>=Math.max(...weights));
        assert.ok(ticks.at(-1)>ticks[0]);
    }
    const series = trend(weeks,7,nora.id,"Squat").slice(0,3);
    series[0].kg=0;
    series[1].kg=null;
    series[2].kg=600;
    assert.match(chart(series),/d="M[^"]*M[^"]*"/);
    for (const table of [true,false]) {
        const html = chart(series,table);
        assert.match(html,/\+600 kg since/);
        assert.match(html,/No match/);
        assert.match(html,/data-row="302"/);
        assert.doesNotMatch(html,/NaN|Infinity/);
    }
    assert.match(chart(series.slice(0,2)),/Last match · 19 Oct/);
    assert.match(chart(series.slice(1,2)),/data-row="302"/);
});

test("reject malformed or rearranged templates, incomplete statuses and invalid numbers", () => {
    assert.throws(() => season("",sample),/template|sample/);
    assert.throws(() => season(sample.replace("athlete_id","name"), sample), /header/);
    for (const changes of [{1:"A02"}, {2:"<script>"}, {9:"other"}, {9:"missed"}, {11:"-2"}, {11:""},
        {12:"10.1"},{8:"0"},{10:"2.5"},{9:"skipped",10:"",11:"",12:""}]) {
        assert.throws(() => season(edit(2,changes),sample),/Row 2/);
    }
});
