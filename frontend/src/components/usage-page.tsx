"use client";

import { useEffect, useState } from "react";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { ApiError, createApi } from "@/lib/api";
import {
  formatSeconds,
  formatUsd,
  spendLine,
  type Group,
  type Totals,
  type UsageReport,
} from "@/lib/usage";

const SHEET = "rounded-sm border border-foreground bg-card shadow-sheet p-4";
const CELL =
  "whitespace-nowrap px-2 py-1 text-right tabular-nums first:text-left";
const isScript = (id: string) =>
  id.startsWith("eval-") || id.startsWith("dev-");
const shortId = (id: string) =>
  id.length > 12 && !isScript(id) ? `${id.slice(0, 8)}…` : id;

type State =
  | { kind: "loading" }
  | { kind: "off" }
  | { kind: "error"; message: string }
  | { kind: "ok"; report: UsageReport };

export function UsagePage() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let live = true;
    createApi()
      .getUsage()
      .then((report) => live && setState({ kind: "ok", report }))
      .catch((error: unknown) => {
        if (!live) return;
        if (error instanceof ApiError && error.status === 404)
          setState({ kind: "off" });
        else
          setState({
            kind: "error",
            message: error instanceof Error ? error.message : "request failed",
          });
      });
    return () => {
      live = false;
    };
  }, []);

  return (
    <>
      <SiteHeader />
      <main className="mx-auto flex max-w-5xl flex-col gap-5 px-4 py-6">
        <h1 className="font-heading text-2xl">Model usage</h1>
        {state.kind === "loading" && <p>Loading…</p>}
        {state.kind === "off" && (
          <Alert>
            <AlertTitle>The usage page is off</AlertTitle>
            <AlertDescription>
              Set USAGE_DASHBOARD=on in .env and restart the backend.
            </AlertDescription>
          </Alert>
        )}
        {state.kind === "error" && (
          <Alert variant="destructive">
            <AlertTitle>Could not load the usage</AlertTitle>
            <AlertDescription>{state.message}</AlertDescription>
          </Alert>
        )}
        {state.kind === "ok" && <Report report={state.report} />}
      </main>
    </>
  );
}

function Report({ report }: { report: UsageReport }) {
  const { totals } = report;
  return (
    <>
      <section
        aria-label="Totals"
        className="grid grid-cols-2 gap-3 sm:grid-cols-4"
      >
        <Stat label="Calls" value={String(totals.calls)} />
        <Stat label="Spent" value={formatUsd(totals.cost_usd)} />
        <Stat
          label="Input tokens"
          value={totals.prompt_tokens.toLocaleString("en")}
        />
        <Stat
          label="Output tokens"
          value={totals.completion_tokens.toLocaleString("en")}
        />
        <Stat label="Time" value={formatSeconds(totals.seconds)} />
        <Stat label="Failed" value={String(totals.failed)} />
        <Stat label="Refused" value={String(totals.refused)} />
      </section>
      <Panel title="Spend per day (UTC)">
        <SpendLine days={report.by_day} />
        <GroupTable first="Day" rows={report.by_day} />
      </Panel>
      <Panel title="App runs and scripts">
        <GroupTable first="Source" rows={report.by_source} />
      </Panel>
      <Panel title="Per model">
        <GroupTable first="Model" rows={report.by_model} />
      </Panel>
      <Panel title="Per run and tag">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border">
              <th className={CELL}>Run</th>
              <th className={CELL}>Tag</th>
              <th className={CELL}>Source</th>
              {NUMBERS.map((n) => (
                <th key={n} className={CELL}>
                  {n}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {report.by_run.map((r) => (
              <tr
                key={`${r.run_id}/${r.tag ?? ""}`}
                className="border-b border-border/50"
              >
                <td className={`${CELL} font-mono`} title={r.run_id}>
                  {shortId(r.run_id)}
                </td>
                <td className={`${CELL} text-left`}>{r.tag ?? "-"}</td>
                <td className={`${CELL} text-left`}>{r.source}</td>
                <NumberCells row={r} />
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <Panel title="Failed and refused calls">
        {report.by_error.length === 0 ? (
          <p className="text-sm">None.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                <th className={CELL}>Error</th>
                <th className={CELL}>Calls</th>
                <th className={CELL}>USD</th>
              </tr>
            </thead>
            <tbody>
              {report.by_error.map((e) => (
                <tr key={e.error} className="border-b border-border/50">
                  <td className={CELL}>
                    {e.error}
                    {e.refused ? " (refused)" : ""}
                  </td>
                  <td className={CELL}>{e.calls}</td>
                  <td className={CELL}>{formatUsd(e.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Panel title="Latest calls">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border">
              {[
                "When (UTC)",
                "Run",
                "Tag",
                "Model",
                "In",
                "Out",
                "USD",
                "Seconds",
                "Error",
              ].map((h) => (
                <th key={h} className={CELL}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {report.latest.map((c, i) => (
              <tr key={i} className="border-b border-border/50">
                <td className={CELL}>
                  {c.at.replace("T", " ").replace("Z", "")}
                </td>
                <td className={`${CELL} font-mono`} title={c.run_id}>
                  {shortId(c.run_id)}
                </td>
                <td className={`${CELL} text-left`}>{c.tag ?? "-"}</td>
                <td className={`${CELL} text-left`}>{c.model}</td>
                <td className={CELL}>{c.prompt_tokens}</td>
                <td className={CELL}>{c.completion_tokens}</td>
                <td className={CELL}>{formatUsd(c.cost_usd)}</td>
                <td className={CELL}>{c.seconds.toFixed(1)}</td>
                <td className={`${CELL} text-left`}>{c.error ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}

const NUMBERS = ["Calls", "In", "Out", "USD", "Time", "Failed", "Refused"];

function NumberCells({ row }: { row: Totals }) {
  return (
    <>
      <td className={CELL}>{row.calls}</td>
      <td className={CELL}>{row.prompt_tokens.toLocaleString("en")}</td>
      <td className={CELL}>{row.completion_tokens.toLocaleString("en")}</td>
      <td className={CELL}>{formatUsd(row.cost_usd)}</td>
      <td className={CELL}>{formatSeconds(row.seconds)}</td>
      <td className={CELL}>{row.failed}</td>
      <td className={CELL}>{row.refused}</td>
    </>
  );
}

function GroupTable({ first, rows }: { first: string; rows: Group[] }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="border-b border-border">
          <th className={CELL}>{first}</th>
          {NUMBERS.map((n) => (
            <th key={n} className={CELL}>
              {n}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="border-b border-border/50">
            <td className={CELL}>{r.key}</td>
            <NumberCells row={r} />
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SpendLine({ days }: { days: Group[] }) {
  if (days.length === 0) return null;
  const points = spendLine(days, 600, 80);
  return (
    <svg
      role="img"
      aria-label="Spend per day"
      viewBox="-6 -6 612 92"
      className="mb-3 h-24 w-full"
    >
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        points={points.map((p) => p.join(",")).join(" ")}
      />
      {points.map(([x, y], i) => (
        <circle key={days[i].key} cx={x} cy={y} r={3} fill="currentColor" />
      ))}
    </svg>
  );
}

function Panel({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className={`${SHEET} max-h-[30rem] overflow-auto`}>
      <h2 className="mb-2 font-heading text-lg">{title}</h2>
      {children}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className={SHEET}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-xl tabular-nums">{value}</div>
    </div>
  );
}
