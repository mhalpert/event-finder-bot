import { Page, Section, Text, Callout, Table, Rows, useGrokTheme } from "grok/canvas";

// TEMPLATE for the "how this bot works" Page. pages/ops_page.py fills the D constant below with the current settings, rules and runs.

type Tone = "success" | "warning" | "danger";
type Cell = string | { text: string; tone?: Tone };
interface Pref { dim: string; value: string; weight: number; source: string; note: string }
interface Data {
  asof: string; bot: string; city: string; tz: string; interests: string; commute: string; priority: string[]; offLimits: string[]; busyCals: number; assistant: boolean;
  calUrl: string; runlogUrl: string;
  modes: { capability: string; mode: string; note: string; updated: string }[];
  sources: { name: string; kind: string; what: string; status: string; tone: string }[];
  aggregators: string[];
  prefs: { want: Pref[]; neutral: Pref[]; avoid: Pref[] };
  plan: { key: string; value: string; note: string }[];
  weeks: { week: string; confirmed: number; pending: number; city: number; free: number; over: number }[];
  runs: { id: number; started: string; mode: string; found: string; requested: string; note: string }[];
  status: [string, number][];
  total: number;
  rules: { key: string; category: string; rule: string }[];
  answersSet: string[];
}

const D: Data = __DATA__;

function tone(t: string): Tone | undefined {
  return t === "success" || t === "warning" || t === "danger" ? t : undefined;
}

function Link({ href, children }: { href: string; children: string }) {
  const theme = useGrokTheme();
  if (!href) return <span>{children}</span>;
  return <a href={href} target="_blank" rel="noreferrer" style={{ color: theme.text.accent }}>{children}</a>;
}

function prefRows(list: Pref[]): Cell[][] {
  return list.map((p) => [p.dim, p.value, String(p.weight), p.source === "owner_feedback" ? { text: "your feedback", tone: "success" as Tone } : p.source, p.note]);
}

export default function App() {
  const overall = (D.modes.find((m) => m.capability === "overall") || { mode: "dry_run" }).mode;
  return (
    <Page
      title={D.bot + ": how this bot works"}
      summary={"What the bot checks in " + D.city + ", how it scores and plans, what runs when, and every rule it follows. Built from the database and config files. As of " + D.asof + "."}
      width="wide"
    >
      <Callout tone={overall === "live" ? "info" : "warning"} lead={"Overall mode: " + (overall === "live" ? "LIVE" : "DRY RUN")}>
        {"Each capability has its own switch. Only you flip a switch, in your own words in chat; every change is logged. A per-event \"register me\" from you always authorizes that one registration."}
      </Callout>

      <Section heading="1. Modes and guardrails" id="modes">
        <Table columns={["Capability", "Mode", "What it covers", "Last changed"]} emphasis={0}
          rows={D.modes.map((m): Cell[] => [m.capability.replace("_", " "), { text: m.mode.replace("_", " "), tone: m.mode === "live" ? "success" : "warning" }, m.note, m.updated])} />
        <Text>Anti-jobs. These hold in every mode, whoever asks:</Text>
        <Table columns={["Rule", "Detail"]} emphasis={0} rows={D.rules.filter((r) => r.category === "anti_job").map((r): Cell[] => [r.key.replace("anti.", ""), r.rule])} />
      </Section>

      <Section heading="2. Sources" id="sources" caption="Status from the latest finished sweep. A blank or blocked source is a gap, never 'no events'.">
        <Table columns={["Source", "Kind", "What is checked", "Status"]} emphasis={0}
          rows={D.sources.map((s): Cell[] => [s.name, s.kind, s.what, s.tone ? { text: s.status, tone: tone(s.tone) } : s.status])} />
        <Text>{"Aggregators are discovery only: every event found on one is followed to the organizer's own page, and that page is stored as the link. Aggregator hosts: " + (D.aggregators.join(", ") || "none yet") + ". A 404 or 410 on the organizer link means likely cancelled."}</Text>
      </Section>

      <Section heading="3. Taste and scoring" id="scoring">
        <Text>Weight 1 is mild, 3 is strong. Your own feedback beats the bot's taste and is added here as you give it.</Text>
        <Table columns={["Wants", "Value", "Weight", "Source", "Note"]} emphasis={1} rows={prefRows(D.prefs.want)} />
        <Table columns={["Neutral (needs evidence)", "Value", "Weight", "Source", "Note"]} emphasis={1} rows={prefRows(D.prefs.neutral)} />
        <Table columns={["Avoids", "Value", "Weight", "Source", "Note"]} emphasis={1} rows={prefRows(D.prefs.avoid)} />
        <Rows rows={[
          { lead: "Going", title: "confirmed", detail: "Only an explicit organizer approval, a registration-confirmed email or a valid ticket. A 'You're in' page while the host still approves is pending." },
          { lead: "Asked", title: "pending, waitlisted, full, declined, withdrawn", detail: "Only when seat_requests is live, or you said 'register me' for that event." },
          { lead: "Closed", title: "skipped, access_failed, attended", detail: "access_failed means the bot could not check; it is never a confirmed outcome." },
        ]} />
        <Table columns={["Status", "Rows"]} emphasis={0} rows={D.status.map((s): Cell[] => [s[0], String(s[1])])} />
      </Section>

      <Section heading="4. Planning" id="planning">
        <Table columns={["Rule", "Value", "What it means"]} emphasis={0} rows={D.plan.map((r): Cell[] => [r.key, r.value, r.note])} />
        <Rows rows={[
          { lead: "First", title: "Priority commitments beat events", detail: D.priority.join(", ") || "none set" },
          { lead: "Check", title: "Calendars read for conflicts (read-only)", detail: D.busyCals + " calendar(s). Off limits: " + (D.offLimits.join(", ") || "none listed") + ". An empty or unreadable calendar is never clearance." },
          { lead: "Clash", title: "Never hidden", detail: "Each clash is asked on one line with a suggested pick: A, B, both and go late or leave early, or hold both while one is pending." },
          { lead: "Home-by", title: "Trip home", detail: D.commute || "No commute note set; the home-by check is skipped." },
          { lead: "Assistant", title: "Evening blocks", detail: D.assistant ? "Configured; used only when assistant_blocks is live." : "Not configured (off)." },
        ]} />
        <Table columns={["Week of", "Confirmed", "Pending", "City days", "Free weekdays", "Over limit"]} emphasis={0}
          rows={D.weeks.map((w): Cell[] => [w.week, String(w.confirmed), String(w.pending), String(w.city), String(w.free), w.over ? { text: "Yes", tone: "warning" } : "No"])} />
      </Section>

      <Section heading="5. Routines" id="routines" caption={"Times are " + D.tz + ". Full prompts: grok-bot-export/routines/ in the repo."}>
        <Table columns={["Routine", "Trigger", "What it does", "May not"]} emphasis={0} rows={[
          ["Event sweep", "Every other day, 7:00 AM", "Script-first sweep: fetch, normalize, delta; the model judges only new or changed events; logs every event; plans the week; pushes the Pages; sends a short ranked batch only when something is new.", "Request seats unless seat_requests is live. Write calendars. Message anyone else."],
          ["Event invite email watch", "New Gmail message (event mail)", "Logs each organizer email with a Gmail link, updates status. Adds confirmed events to your calendar only when calendar_adds is live.", "Register, cancel, reply, or touch off-limits calendars."],
          ["Calendar override buttons", "New row in your Overrides sheet", "Applies Let's go / Not interested presses from the calendar Page.", "Register unless seat_requests is live (preflight first). Cancel without your say-so."],
          ["Next-day debrief", "Daily, 9:30 AM", "If you had a confirmed or attended event yesterday: up to 4 quick numbered questions; answers become feedback and preferences.", "Anything outside the database."],
        ]} />
        <Table columns={["Run", "Started", "Mode", "Listings", "Requested", "Notes"]} emphasis={0}
          rows={D.runs.map((r): Cell[] => [String(r.id), r.started, r.mode, r.found, r.requested, r.note])} />
      </Section>

      <Section heading="6. Every operating rule" id="rules" caption="bot_rules table, seeded from rules/defaults.json (readable copy: rules/bot_rules.md). Change one by telling the bot; it calls db.set_bot_rule and logs the change.">
        <Table columns={["Category", "Key", "Rule"]} emphasis={1} rows={D.rules.filter((r) => r.category !== "anti_job").map((r): Cell[] => [r.category, r.key, r.rule])} />
        <Text>{"Registration answers on file (values are private and not shown): " + (D.answersSet.join(", ") || "none yet") + ". Your phone number lives in the vault, never in files or the database."}</Text>
      </Section>

      <Section heading="7. Where things live" id="data">
        <Table columns={["What", "Where"]} emphasis={0} rows={[
          ["Database", "events.db next to db.py (SQLite). All writes go through db.py helpers."],
          ["Settings", "config/settings.json (city, time zone, calendars, email, Page ids), config/sources.json (sources and local guides), config/registration.json (form answers)."],
          ["Rules", "rules/defaults.json seeds the bot_rules, planning_rules, preferences and bot_mode tables; rules/bot_rules.md explains each one."],
          ["Code", "sweep/ (fetch_all, normalize, delta, run_sweep, judge, score, dedupe, aggregator follow-through, Luma preflight), pages/ (Page templates and push_data.py)."],
        ]} />
        <Text>{"Pages: "}<Link href={D.calUrl}>master calendar</Link>{" and "}<Link href={D.runlogUrl}>run log</Link>{". Total events tracked: " + D.total + "."}</Text>
      </Section>
    </Page>
  );
}
