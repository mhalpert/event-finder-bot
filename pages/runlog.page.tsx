import { Page, Section, Text, Table, Rows, Metrics, Properties, useGrokTheme } from "grok/canvas";

// TEMPLATE. pages/push_data.py copies this file and replaces everything from the DATA-BEGIN line to the end with the current
// data, then the push cell publishes the result with one WriteCanvas.

type Tone = "success" | "warning" | "danger";
interface SrcRow { name: string; status: string; note: string }
interface RunB { id: number; mode: string; started: string; finished: string; seen: string; new: string; skipped: string; requested: string; summary: string; imported: boolean; sources: SrcRow[] }
interface DayB { label: string; counts: string; rows: { lead: string; title: string; detail: string }[] }
interface RunsSlot { asof: string; totals: { seen: number; skipped: number; latest_id: number; latest_new: string; latest_seen: string; latest_skipped: string }; runs: RunB[] }
interface DaysSlot { days: DayB[] }

const OPS = "__OPS_URL__";
const CAL = "__CAL_URL__";
const TZL = "__TZ__";

function tone(s: string): Tone | undefined {
  if (s === "ok") return "success";
  if (s === "incomplete" || s === "stale") return "warning";
  if (s === "inaccessible") return "danger";
  return undefined;
}

function Link({ href, children }: { href: string; children: string }) {
  const theme = useGrokTheme();
  return <a href={href} target="_blank" rel="noreferrer" style={{ color: theme.text.accent }}>{children}</a>;
}

export default function App() {
  const R = DATA_RUNS;
  const days = DATA_DAYS.days;
  const T = R.totals;
  return (
    <Page
      title="__BOT_NAME__: run log"
      summary={"One block per sweep run, newest first, then what the bot did each day. Times are " + TZL + ". As of " + R.asof + "."}
      width="wide"
    >
      <Text>{"A blank or blocked source is a gap, never 'no events'. Related pages: "}<Link href={OPS}>how the bot works</Link>{" and the "}<Link href={CAL}>master calendar</Link>{"."}</Text>
      <Metrics
        metrics={[
          { value: String(T.seen), label: "Events seen", detail: "All rows in the database" },
          { value: T.latest_new, label: "New in run " + T.latest_id, detail: T.latest_seen + " listings read" },
          { value: String(T.skipped), label: "Skipped or rejected", detail: T.latest_skipped + " of the new rows in run " + T.latest_id },
        ]}
      />
      {R.runs.map((r, i) => (
        <Section
          key={r.id}
          heading={"Run " + r.id + ", " + r.mode.replace("_", " ") + ", " + r.started + " " + TZL}
          caption={r.summary}
          collapsible
          defaultOpen={i === 0}
        >
          <Properties
            items={[
              { label: "Started (" + TZL + ")", value: r.started },
              { label: "Finished (" + TZL + ")", value: r.finished },
              { label: "Mode", value: r.mode.replace("_", " ") },
              { label: "Events seen", value: r.seen },
              { label: "New", value: r.new },
              { label: "Skipped", value: r.skipped },
              { label: "Seats requested", value: r.requested },
            ]}
          />
          {r.sources.length ? (
            <Table
              columns={["Source", "Status", "Note"]}
              emphasis={0}
              rows={r.sources.map((s) => [s.name, { text: s.status, tone: tone(s.status) }, s.note])}
            />
          ) : (
            <Text>No per-source status was logged for this run.</Text>
          )}
          {r.imported ? <Text>Imported from the log kept before this database. It shows mode live there; this bot has only run in dry run.</Text> : null}
        </Section>
      ))}
      <Section heading="Activity timeline" caption="Newest day first. Bulk updates and link fixes are counted, not listed.">
        {days.map((d, i) => (
          <Section key={d.label} heading={d.label} caption={d.counts} collapsible defaultOpen={i === 0}>
            <Rows rows={d.rows} />
          </Section>
        ))}
      </Section>
    </Page>
  );
}

// DATA-BEGIN
const DATA_RUNS = {} as unknown as RunsSlot;
const DATA_DAYS = { days: [] } as DaysSlot;
