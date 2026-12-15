import { Page, Section, Text, Segmented, Button, ConfirmButton, definePage, useState, useMemo, useGrokTheme } from "grok/canvas";

// TEMPLATE. pages/push_data.py copies this file and replaces everything from the DATA-BEGIN line to the end with the
// current data (DATA_META, DATA_EV), then the push cell publishes the result with one WriteCanvas. The row layout
// (positional) is FIELDS in pages/push_data.py; dec() below decodes it. The double-underscore placeholders are filled from config/settings.json by push_data.py.
export const page = definePage({
  tools: {
    overrides: { tool: "__SHEETS_TOOL__" },
  },
});

const OVERRIDES_SHEET = "__OVERRIDES_SHEET__";
const TZL = "__TZ__";

type Ev = { x: string; i: string; d: string; k: string; s: number; e: number; t: string; o: string; v: string; n: string; r: number; f: string; dc: string; st: string; why: string; u: string; c: string; sm: string; pg: string; ev: string; cf: string; hb: string; na: string; fb: string; src: string; h: string[]; hl: string[] };
type St = { label: string; meaning: string; bg: string; fg: string; rank: number; strike?: boolean; border?: string };
type Row = (string | number | string[])[];
type Pack = { rows: Row[] };
type Meta = {
  asof: string;
  today: string;
  window: string[];
  weeks: string[];
  months: string[];
  modes: { seat: string; cal: string };
  caps: { city: number; free: number };
  busy: (string | number)[][];
  plan: (string | number)[][];
};
type Busy = { d: string; s: number; e: number; t: string };

const DC = ["", "recommend", "request", "candidate", "ask_owner", "pass", "reject"];
const ST = ["discovered", "pending", "waitlisted", "confirmed", "declined", "full", "withdrawn", "attended", "skipped", "access_failed"];
const GMAIL = "https://mail.google.com/mail/u/0/#all/";

function link(u: string): string {
  if (!u) return "";
  if (u.indexOf("g:") === 0) return GMAIL + u.slice(2);
  return u.indexOf("http") === 0 ? u : "https://" + u;
}

function dec(r: Row): Ev {
  const s = (i: number): string => {
    const v = r[i];
    return typeof v === "string" ? v : "";
  };
  const n = (i: number, d: number): number => {
    const v = r[i];
    return typeof v === "number" ? v : d;
  };
  const m = (i: number, list: string[]): string => {
    const v = r[i];
    if (typeof v === "number") return list[v] || "";
    return typeof v === "string" ? v : "";
  };
  const a = (i: number): string[] => {
    const v = r[i];
    return Array.isArray(v) ? v : [];
  };
  const x = s(0);
  return {
    x,
    i: x.slice(0, 8),
    d: s(1),
    k: s(2),
    s: n(3, -1),
    e: n(4, -1),
    t: s(5),
    o: s(6),
    v: s(7),
    n: s(8),
    r: n(9, 0),
    f: s(10),
    dc: m(11, DC),
    st: m(12, ST),
    why: s(13),
    u: link(s(14)),
    c: s(15),
    sm: s(16),
    pg: s(17),
    ev: s(18),
    cf: s(19),
    hb: s(20),
    na: s(21),
    fb: s(22),
    src: s(23),
    h: a(24),
    hl: a(25).map(link),
  };
}

const STATES: Record<string, St> = {
  G: { label: "Going", meaning: "Confirmed by organizer approval or a valid ticket", bg: "#17803A", fg: "#FFFFFF", rank: 0 },
  A: { label: "Applied", meaning: "Requested or registered, not yet approved", bg: "#F5C518", fg: "#1A1A1A", rank: 1 },
  W: { label: "Waitlisted", meaning: "Organizer put the request on a waitlist", bg: "#F28C28", fg: "#1A1A1A", rank: 2 },
  R: { label: "Recommended", meaning: "Worth requesting, nothing sent yet", bg: "#1A73E8", fg: "#FFFFFF", rank: 3 },
  M: { label: "Maybe", meaning: "Candidate or waiting on your yes/no", bg: "#7B4FD0", fg: "#FFFFFF", rank: 4 },
  F: { label: "Full / sold out", meaning: "Organizer says full or sold out", bg: "#8D5A3B", fg: "#FFFFFF", rank: 5 },
  D: { label: "Could not check", meaning: "Source blocked or unreadable", bg: "#3C4A5C", fg: "#FFFFFF", rank: 6, border: "1px dashed #B8C0CC" },
  C: { label: "Canceled / declined", meaning: "Declined by organizer or withdrawn", bg: "#D93025", fg: "#FFFFFF", rank: 7 },
  E: { label: "Attended", meaning: "Already went", bg: "#0B4F24", fg: "#FFFFFF", rank: 8 },
  X: { label: "Passed / rejected", meaning: "Skipped, passed or rejected, with a reason on file", bg: "#E3E5E8", fg: "#5F6368", rank: 9, strike: true, border: "1px solid #C9CDD2" },
};
const ORDER = ["G", "A", "W", "R", "M", "F", "D", "C", "E", "X"];

const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function fmt(h: number): string {
  if (h < 0) return "time unknown";
  const hh = Math.floor(h);
  const mm = Math.round((h - hh) * 60);
  const h12 = hh % 12 === 0 ? 12 : hh % 12;
  return h12 + ":" + (mm < 10 ? "0" : "") + mm + (hh >= 12 && hh < 24 ? " PM" : " AM");
}
function short(h: number): string {
  if (h < 0) return "";
  const hh = Math.floor(h);
  const mm = Math.round((h - hh) * 60);
  const h12 = hh % 12 === 0 ? 12 : hh % 12;
  return h12 + (mm ? ":" + (mm < 10 ? "0" : "") + mm : "") + (hh >= 12 && hh < 24 ? "p" : "a");
}
function utc(d: string): Date {
  return new Date(d + "T00:00:00Z");
}
function iso(dt: Date): string {
  return dt.toISOString().slice(0, 10);
}
function addDays(d: string, n: number): string {
  const dt = utc(d);
  dt.setUTCDate(dt.getUTCDate() + n);
  return iso(dt);
}
function longDate(d: string): string {
  const dt = utc(d);
  const dow = DOW[(dt.getUTCDay() + 6) % 7];
  return dow + ", " + MONTHS[dt.getUTCMonth()] + " " + dt.getUTCDate() + ", " + dt.getUTCFullYear();
}
function sDate(d: string): string {
  const dt = utc(d);
  return DOW[(dt.getUTCDay() + 6) % 7] + " " + MONTHS[dt.getUTCMonth()].slice(0, 3) + " " + dt.getUTCDate() + ", " + dt.getUTCFullYear();
}
function unk(v: string): string {
  return v && v.trim() ? v : "unknown";
}
function sortEv(a: Ev, b: Ev): number {
  return STATES[a.k].rank - STATES[b.k].rank || a.s - b.s;
}
function sortTime(a: Ev, b: Ev): number {
  return a.s - b.s || STATES[a.k].rank - STATES[b.k].rank;
}

type Filter = "active" | "all" | "G" | "A" | "R" | "M" | "X";

function Chip({ ev, onOpen, showTime }: { ev: Ev; onOpen: (e: Ev) => void; showTime: boolean }) {
  const m = STATES[ev.k];
  const tm = short(ev.s);
  return (
    <button
      type="button"
      onClick={() => onOpen(ev)}
      title={m.label + ": " + ev.t + " (click for details)"}
      style={{ display: "block", width: "100%", textAlign: "left", background: m.bg, color: m.fg, border: m.border || "1px solid transparent", borderRadius: 6, padding: "2px 6px", marginBottom: 3, fontSize: 11, lineHeight: "16px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", cursor: "pointer", textDecoration: m.strike ? "line-through" : "none", fontFamily: "inherit", fontWeight: ev.k === "G" || ev.k === "A" ? 700 : 500 }}
    >
      {showTime && tm ? <span style={{ opacity: 0.85 }}>{tm + " "}</span> : null}
      {ev.t}
    </button>
  );
}

function Legend({ counts }: { counts: Record<string, number> }) {
  const theme = useGrokTheme();
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: "8px 16px", padding: "12px 0" }}>
      {ORDER.map((k) => {
        const m = STATES[k];
        return (
          <div key={k} style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
            <span style={{ display: "inline-block", width: 22, height: 22, borderRadius: 6, background: m.bg, border: m.border || "1px solid transparent", flex: "none", marginTop: 1 }} />
            <div>
              <div style={{ color: theme.text.primary, fontSize: 13, fontWeight: 600, lineHeight: "18px" }}>{m.label + " (" + (counts[k] || 0) + ")"}</div>
              <div style={{ color: theme.text.secondary, fontSize: 12, lineHeight: "16px" }}>{m.meaning}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function MonthGrid({ month, today, events, onOpen, open, setOpen }: { month: string; today: string; events: Ev[]; onOpen: (e: Ev) => void; open: string; setOpen: (d: string) => void }) {
  const theme = useGrokTheme();
  const y = Number(month.slice(0, 4));
  const mo = Number(month.slice(5, 7)) - 1;
  const first = new Date(Date.UTC(y, mo, 1));
  const lead = (first.getUTCDay() + 6) % 7;
  const dim = new Date(Date.UTC(y, mo + 1, 0)).getUTCDate();
  const cells: (string | null)[] = [];
  for (let i = 0; i < lead; i++) cells.push(null);
  for (let d = 1; d <= dim; d++) cells.push(month + "-" + (d < 10 ? "0" : "") + d);
  while (cells.length % 7 !== 0) cells.push(null);
  const by: Record<string, Ev[]> = {};
  for (const e of events) {
    if (!by[e.d]) by[e.d] = [];
    by[e.d].push(e);
  }
  return (
    <div style={{ overflowX: "auto", marginBottom: 24 }}>
      <div style={{ minWidth: 820 }}>
        <div style={{ color: theme.text.primary, fontSize: 16, fontWeight: 600, margin: "8px 0" }}>{MONTHS[mo] + " " + y}</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", border: "1px solid " + theme.border.default, borderRadius: 12, overflow: "hidden" }}>
          {DOW.map((w) => (
            <div key={w} style={{ padding: "6px 8px", fontSize: 12, color: theme.text.secondary, borderBottom: "1px solid " + theme.border.weak, background: theme.bg.subtle }}>{w}</div>
          ))}
          {cells.map((d, idx) => {
            const list = d && by[d] ? by[d].slice().sort(sortEv) : [];
            const expanded = d !== null && open === d;
            const shown = expanded ? list : list.slice(0, 4);
            const more = list.length - shown.length;
            return (
              <div key={idx} style={{ minHeight: 112, padding: 4, borderTop: "1px solid " + theme.border.subtle, borderLeft: idx % 7 === 0 ? "none" : "1px solid " + theme.border.subtle, background: d ? "transparent" : theme.bg.subtle, minWidth: 0 }}>
                {d ? (
                  <div>
                    <div style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", minWidth: 22, height: 22, borderRadius: 11, marginBottom: 3, fontSize: 12, background: d === today ? theme.fill.primary : "transparent", color: d === today ? theme.text.onPrimary : theme.text.secondary }}>{Number(d.slice(8))}</div>
                    {shown.map((e) => (
                      <Chip key={e.x + e.d + e.t} ev={e} onOpen={onOpen} showTime={false} />
                    ))}
                    {more > 0 ? (
                      <button type="button" onClick={() => setOpen(d)} style={{ background: "transparent", border: "none", color: theme.text.secondary, fontSize: 11, cursor: "pointer", padding: "0 4px", fontFamily: "inherit" }}>{"+" + more + " more"}</button>
                    ) : null}
                    {expanded && list.length > 4 ? (
                      <button type="button" onClick={() => setOpen("")} style={{ background: "transparent", border: "none", color: theme.text.secondary, fontSize: 11, cursor: "pointer", padding: "0 4px", fontFamily: "inherit" }}>show less</button>
                    ) : null}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function WeekGrid({ week, today, busyAll, events, onOpen }: { week: string; today: string; busyAll: Busy[]; events: Ev[]; onOpen: (e: Ev) => void }) {
  const theme = useGrokTheme();
  const days: string[] = [];
  for (let i = 0; i < 7; i++) days.push(addDays(week, i));
  return (
    <div style={{ overflowX: "auto" }}>
      <div style={{ minWidth: 1000, display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", border: "1px solid " + theme.border.default, borderRadius: 12, overflow: "hidden" }}>
        {days.map((d, idx) => {
          const list = events.filter((e) => e.d === d).sort(sortTime);
          const busy = busyAll.filter((b) => b.d === d);
          return (
            <div key={d} style={{ padding: 6, minHeight: 160, borderLeft: idx === 0 ? "none" : "1px solid " + theme.border.subtle, minWidth: 0 }}>
              <div style={{ fontSize: 12, marginBottom: 6, color: d === today ? theme.text.primary : theme.text.secondary, fontWeight: d === today ? 700 : 500 }}>{DOW[idx] + " " + Number(d.slice(8)) + (d === today ? " (today)" : "")}</div>
              {busy.map((b) => (
                <div key={b.t + b.s} style={{ border: "1px dashed " + theme.border.strong, borderRadius: 6, padding: "2px 6px", marginBottom: 3, fontSize: 11, lineHeight: "16px", color: theme.text.secondary }}>{short(b.s) + "-" + short(b.e) + " Busy: " + b.t}</div>
              ))}
              {list.map((e) => (
                <Chip key={e.x + e.d + e.t} ev={e} onOpen={onOpen} showTime={true} />
              ))}
              {list.length === 0 && busy.length === 0 ? <div style={{ fontSize: 11, color: theme.text.tertiary }}>Nothing shown</div> : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Detail({ ev, seatMode, onClose }: { ev: Ev; seatMode: string; onClose: () => void }) {
  const theme = useGrokTheme();
  const m = STATES[ev.k];
  const gray = ev.k === "X";
  const rows: [string, string][] = [
    ["What it is", unk(ev.sm)],
    ["Hosted by", unk(ev.o)],
    ["Where", ev.r ? "Remote" + (ev.v ? " (" + ev.v + ")" : "") : unk(ev.v) + (ev.n ? " (" + ev.n + ")" : "")],
    ["When (" + TZL + ")", longDate(ev.d) + ", " + (ev.s < 0 ? "time unknown" : fmt(ev.s) + (ev.e >= 0 ? " to " + fmt(ev.e) : ", end time unknown"))],
    ["Fit / decision", "Fit " + unk(ev.f) + ", decision " + ev.dc.replace("_", " ")],
    ["Why", unk(ev.why)],
    ["Cost", unk(ev.c)],
    ["Page check", ev.pg ? ev.pg : "Approval, capacity and going count: unknown (not read from the event page)"],
    ["Evidence", unk(ev.ev)],
  ];
  if (ev.cf) rows.push(["Conflicts", ev.cf]);
  if (ev.hb) rows.push(["Home-by check", ev.hb]);
  if (ev.na) rows.push(["Next action", ev.na]);
  if (ev.fb) rows.push(["Your feedback", ev.fb]);
  rows.push(["Found via", ev.src.replace("_", " ")]);
  const shownRows = rows.filter((r) => !(gray && (r[1] === "unknown" || r[0] === "Page check")));
  const overrides = page.tools.overrides.useMutation();
  const registered = ev.st === "pending" || ev.st === "waitlisted" || ev.st === "confirmed";
  const press = (choice: string) =>
    overrides.mutateAsync({
      spreadsheetId: OVERRIDES_SHEET,
      range: "Overrides!A:F",
      values: [[new Date().toISOString(), ev.x, ev.t, ev.d, choice, ev.st]],
    });
  return (
    <div style={{ position: "fixed", top: 0, right: 0, bottom: 0, width: "min(480px, 100vw)", zIndex: 1000, background: theme.bg.elevated, borderLeft: "1px solid " + theme.border.default, overflowY: "auto", padding: 20, boxSizing: "border-box" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, background: m.bg, color: m.fg, border: m.border || "1px solid transparent", borderRadius: 999, padding: "3px 12px", fontSize: 12, fontWeight: 700 }}>{m.label}</span>
        <Button label="Close" variant="quiet" onClick={onClose} />
      </div>
      <div style={{ color: theme.text.primary, fontSize: 18, fontWeight: 600, lineHeight: "24px", margin: "12px 0 4px" }}>{ev.t}</div>
      <div style={{ color: theme.text.secondary, fontSize: 12, marginBottom: 12 }}>{"Database status: " + ev.st + ". Decision: " + ev.dc.replace("_", " ") + "."}</div>
      {ev.u ? (
        <div style={{ marginBottom: 12, fontSize: 13 }}>
          <a href={ev.u} target="_blank" rel="noreferrer" style={{ color: theme.text.accent }}>Open the event page</a>
        </div>
      ) : (
        <div style={{ marginBottom: 12, fontSize: 13, color: theme.text.secondary }}>Event link: unknown</div>
      )}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 6 }}>
        <Button label="Let's go" variant="primary" onClick={() => press("go")} />
        {registered ? (
          <ConfirmButton
            label="Not interested"
            intent="destructive"
            description="If you're registered, I'll cancel through the organizer once live."
            details={[
              { label: "Event", value: ev.t },
              { label: "Date", value: longDate(ev.d) },
              { label: "Current status", value: ev.st },
            ]}
            confirmLabel="Not interested"
            doneText="Marked not interested"
            onConfirm={() => press("not_interested")}
          />
        ) : (
          <Button label="Not interested" variant="quiet" onClick={() => press("not_interested")} />
        )}
      </div>
      <div style={{ color: theme.text.secondary, fontSize: 12, lineHeight: "16px", marginBottom: 12 }}>
        {seatMode === "live" ? "Seat requests are live: Let's go queues a registration through the organizer." : "Dry run: Let's go marks it as a pick. Nothing is registered until go live."}
      </div>
      {shownRows.map((r) => (
        <div key={r[0]} style={{ borderTop: "1px solid " + theme.border.subtle, padding: "8px 0" }}>
          <div style={{ color: theme.text.secondary, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em" }}>{r[0]}</div>
          <div style={{ color: theme.text.primary, fontSize: 13, lineHeight: "19px" }}>{r[1]}</div>
        </div>
      ))}
      {ev.h.length ? (
        <div style={{ borderTop: "1px solid " + theme.border.subtle, padding: "8px 0" }}>
          <div style={{ color: theme.text.secondary, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 4 }}>{"History, oldest to newest (" + TZL + ")"}</div>
          {ev.h.map((l, n) => (
            <div key={n} style={{ color: theme.text.primary, fontSize: 13, lineHeight: "19px", padding: "2px 0" }}>
              {l}
              {ev.hl[n] ? (
                <>
                  {" "}
                  <a href={ev.hl[n]} target="_blank" rel="noreferrer" style={{ color: theme.text.accent }}>{ev.hl[n].indexOf("mail.google.com") >= 0 ? "email" : "page"}</a>
                </>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function WeekPlan({ meta, week }: { meta: Meta; week: string }) {
  const theme = useGrokTheme();
  const p = meta.plan.find((r) => r[0] === week);
  if (!p) return null;
  const used = Number(p[3]);
  const free = Number(p[4]);
  const over = Number(p[5]) === 1;
  const line =
    "This week: " + used + (used === 1 ? " city day" : " city days") + " with confirmed or pending events (cap " + meta.caps.city + "), " + free + " weekdays without one (at least " + meta.caps.free + " wanted)." + (over ? " Over the limit." : "");
  return <div style={{ color: over ? theme.text.primary : theme.text.secondary, fontSize: 13, fontWeight: over ? 700 : 400, margin: "8px 0" }}>{line}</div>;
}

export default function App() {
  const meta: Meta = DATA_META;
  const EVENTS: Ev[] = useMemo(() => {
    const out: Ev[] = [];
    for (const p of [DATA_EV]) {
      if (p && p.rows) for (const r of p.rows) out.push(dec(r));
    }
    return out;
  }, []);
  const busyAll: Busy[] = useMemo(() => meta.busy.map((b) => ({ d: String(b[0]), s: Number(b[1]), e: Number(b[2]), t: String(b[3]) })), [meta]);
  const [filter, setFilter] = useState<Filter>("active");
  const [weekSel, setWeek] = useState<string>("");
  const [sel, setSel] = useState<Ev | null>(null);
  const [openDay, setOpenDay] = useState<string>("");
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const e of EVENTS) c[e.k] = (c[e.k] || 0) + 1;
    return c;
  }, [EVENTS]);
  const shown = useMemo(
    () =>
      EVENTS.filter((e) => {
        if (filter === "all") return true;
        if (filter === "active") return e.k !== "X";
        if (filter === "A") return e.k === "A" || e.k === "W";
        return e.k === filter;
      }),
    [EVENTS, filter],
  );
  const week = weekSel || meta.weeks[0] || "";
  const summary = meta.window.length
    ? "Every __CITY__ event (__INTERESTS__) in the database from " + sDate(meta.window[0]) + " through " + sDate(meta.window[1]) + ", color-coded by status. Click any event for its details and history. Modes: seat requests " + meta.modes.seat.replace("_", " ") + ", calendar adds " + meta.modes.cal.replace("_", " ") + ". Updated " + meta.asof + "."
    : "Every __CITY__ event (__INTERESTS__) in the database, color-coded by status.";
  return (
    <Page title="__BOT_NAME__: master calendar" summary={summary} width="wide">
      <Section heading="Color key" caption="Every status the database can hold has a color. The count in brackets is events in this window.">
        <Legend counts={counts} />
        <Text>Database status confirmed shows green, pending shows yellow, waitlisted orange, full brown, declined or withdrawn red, access_failed slate, attended dark green, skipped gray. A discovered event takes its color from its decision: recommend or request is blue, candidate or ask_owner is purple, pass or reject is gray with a strike through it.</Text>
      </Section>

      <Section heading="Calendar" caption="Going and applied show first in each day. Gray events are hidden until you pick Passed or All.">
        <Segmented<Filter>
          options={[
            { value: "active", label: "Active", count: EVENTS.length - (counts.X || 0) },
            { value: "all", label: "All", count: EVENTS.length },
            { value: "G", label: "Going", count: counts.G || 0 },
            { value: "A", label: "Applied / waitlisted", count: (counts.A || 0) + (counts.W || 0) },
            { value: "R", label: "Recommended", count: counts.R || 0 },
            { value: "M", label: "Maybe", count: counts.M || 0 },
            { value: "X", label: "Passed", count: counts.X || 0 },
          ]}
          value={filter}
          onChange={setFilter}
        />
        {meta.months.map((mo) => (
          <MonthGrid key={mo} month={mo} today={meta.today} events={shown} onOpen={setSel} open={openDay} setOpen={setOpenDay} />
        ))}
      </Section>

      <Section heading="Week view" caption="Dashed boxes are busy time on your calendars, not events. Pick a week.">
        <Segmented<string>
          options={meta.weeks.map((w) => ({ value: w, label: "Wk of " + MONTHS[utc(w).getUTCMonth()].slice(0, 3) + " " + Number(w.slice(8)) }))}
          value={week}
          onChange={setWeek}
        />
        <WeekPlan meta={meta} week={week} />
        <WeekGrid week={week} today={meta.today} busyAll={busyAll} events={shown} onOpen={setSel} />
      </Section>

      {sel ? <Detail ev={sel} seatMode={meta.modes.seat} onClose={() => setSel(null)} /> : null}
    </Page>
  );
}

// DATA-BEGIN
const DATA_META = {} as unknown as Meta;
const DATA_EV: Pack = { rows: [] };
