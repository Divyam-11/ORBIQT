"use client";

import { AlertTriangle, CircleHelp, CloudLightning, Info, Play, RefreshCw, Satellite, ShieldCheck, Wifi } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import MissionContextBar from "@/components/mission/MissionContextBar";
import SpotlightCard from "@/components/SpotlightCard";
import { fetchCurrentPlan, fetchPlanExplanations, fetchPlanTimeline, fetchProducts, replayPass, whatIf, whyNot, buildPlanStreamUrl, solvePlan } from "@/lib/api/client";
import type { ExplanationFact, PlanTimelineContact, Product, ReplayResult } from "@/lib/api/types";
import { formatNumber, formatUtc } from "@/lib/analytics/formatters";

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The planning service could not complete the request.";
}

function mb(value: number) {
  return `${formatNumber(value / 1e6, 2)} MB`;
}

function factText(fact: ExplanationFact) {
  return fact.text ?? fact.rendered ?? `${fact.type} recorded by the solver.`;
}

function jsonValue(value: unknown) {
  if (typeof value === "string") return value;
  try { return JSON.stringify(value); } catch { return "—"; }
}

function TimelineContact({ contact, startMs, endMs, selected, onSelect }: { contact: PlanTimelineContact; startMs: number; endMs: number; selected: boolean; onSelect: () => void }) {
  const total = Math.max(1, endMs - startMs);
  const left = Math.max(0, Math.min(99.5, ((new Date(contact.aos).getTime() - startMs) / total) * 100));
  const width = Math.max(1.1, Math.min(100 - left, ((new Date(contact.los).getTime() - new Date(contact.aos).getTime()) / total) * 100));
  const p50 = Math.max(1, contact.capacity.p50_mb);
  const primaryCommitted = contact.playlist.filter((item) => item.role === "primary").reduce((sum, item) => sum + item.committed_mb, 0);
  const primaryFlex = contact.playlist.filter((item) => item.role === "primary").reduce((sum, item) => sum + item.flex_mb, 0);
  const backup = contact.playlist.filter((item) => item.role === "backup").reduce((sum, item) => sum + item.committed_mb + item.flex_mb, 0);
  const committed = Math.min(100, primaryCommitted / p50 * 100);
  const flex = Math.min(Math.max(0, 100 - committed), primaryFlex / p50 * 100);
  const backupWidth = Math.min(Math.max(0, 100 - committed - flex), backup / p50 * 100);
  return <button className={`timeline-contact${selected ? " is-selected" : ""}`} type="button" style={{ left: `${left}%`, width: `${width}%` }} onClick={onSelect} title={`${contact.station_id} · ${formatUtc(contact.aos)} – ${formatUtc(contact.los)} · ${backup ? "backup reserved" : "primary only"}`}><span className="committed-segment" style={{ width: `${committed}%` }} /><span className="flex-segment" style={{ width: `${flex}%` }} /><span className="backup-segment" style={{ width: `${backupWidth}%` }} /></button>;
}

function PlanTimeline({ contacts, horizonStart, horizonEnd, selectedContactId, onSelect }: { contacts: PlanTimelineContact[]; horizonStart: string; horizonEnd: string; selectedContactId: string | null; onSelect: (contactId: string) => void }) {
  const startMs = new Date(horizonStart).getTime();
  const endMs = new Date(horizonEnd).getTime();
  const stationGroups = useMemo(() => {
    const grouped = new Map<string, PlanTimelineContact[]>();
    contacts.forEach((contact) => grouped.set(contact.station_id, [...(grouped.get(contact.station_id) ?? []), contact]));
    return [...grouped.entries()];
  }, [contacts]);
  if (!stationGroups.length) return <div className="operations-empty"><Satellite size={19} /><span>No contacts were allocated in this plan.</span></div>;
  return <div className="plan-timeline-card operations-card"><div className="timeline-scale"><span>GROUND STATION</span><div className="timeline-scale-track"><span>{formatUtc(horizonStart)}</span><span>{formatUtc(new Date((startMs + endMs) / 2).toISOString())}</span><span>{formatUtc(horizonEnd)}</span></div></div><div className="timeline-legend"><span><i className="legend-committed" />Committed</span><span><i className="legend-flex" />Flex</span><span><i className="legend-backup" />Backup</span></div>{stationGroups.map(([station, stationContacts]) => <div className="timeline-row" key={station}><div className="timeline-station"><strong>{station}</strong><small>{stationContacts.length} contact{stationContacts.length === 1 ? "" : "s"}</small></div><div className="timeline-track">{stationContacts.map((contact) => <TimelineContact key={contact.contact_id} contact={contact} startMs={startMs} endMs={endMs} selected={contact.contact_id === selectedContactId} onSelect={() => onSelect(contact.contact_id)} />)}</div></div>)}</div>;
}

function ContactDetail({ contact }: { contact: PlanTimelineContact | null }) {
  if (!contact) return <SpotlightCard className="operations-card timeline-detail-card"><div className="operations-empty"><Info size={18} /><span>Select a contact to inspect its playlist.</span></div></SpotlightCard>;
  return <SpotlightCard className="operations-card timeline-detail-card" spotlightColor="rgba(242, 121, 27, 0.08)"><div className="eyebrow">SELECTED CONTACT</div><h2>{contact.station_id} · NORAD {contact.satellite_norad}</h2><p>{formatUtc(contact.aos)} → {formatUtc(contact.los)} · outage probability {Math.round(contact.outage_probability * 100)}%</p><div className="commitment-meta"><div><span>P10 capacity</span><b>{formatNumber(contact.capacity.p10_mb, 2)} MB</b></div><div><span>P50 capacity</span><b>{formatNumber(contact.capacity.p50_mb, 2)} MB</b></div><div><span>Committed cut</span><b>{formatNumber(contact.cut_lines?.committed_mb ?? 0, 2)} MB</b></div><div><span>Flex cut</span><b>{formatNumber(contact.cut_lines?.flex_mb ?? 0, 2)} MB</b></div></div><div className="operations-section-heading"><h3>Playlist and cut lines</h3><span className="section-aside">{contact.playlist.length} item{contact.playlist.length === 1 ? "" : "s"}</span></div>{contact.playlist.length ? <div className="playlist-list">{contact.playlist.map((item) => <div className="playlist-item" key={`${item.product_id}-${item.order_index}`}><span className="playlist-index">{item.order_index + 1}</span><div><strong>{item.product_name}</strong><small>{item.role} · {item.drops_below_capacity_fraction === null ? "within capacity" : `${Math.round(item.drops_below_capacity_fraction * 100)}% of P50 used`}</small></div><div className="playlist-amount"><b>{formatNumber(item.committed_mb + item.flex_mb, 2)} MB</b><small>{formatNumber(item.committed_mb, 2)} committed</small></div></div>)}</div> : <div className="operations-empty"><span>Contact reserved as capacity without a playlist item.</span></div>}</SpotlightCard>;
}

function ReplayCard({ planId, contact, onResult }: { planId: string; contact: PlanTimelineContact | null; onResult: (result: ReplayResult) => void }) {
  const [scenario, setScenario] = useState<"nominal" | "degraded" | "outage">("nominal");
  const replay = useMutation({
    mutationFn: () => {
      if (!contact) throw new Error("Select a contact before replaying it.");
      return replayPass(contact.contact_id, { plan_id: planId, factor: scenario === "degraded" ? 0.7 : undefined, outage: scenario === "outage" });
    },
    onSuccess: onResult,
  });
  return <SpotlightCard className="operations-card replay-card" spotlightColor="rgba(101, 214, 146, 0.08)"><div className="eyebrow">COUNTERFACTUAL REPLAY</div><h3>Test the contact before flight</h3><p>Replay a nominal, 70% capacity, or outage realisation. The backend updates delivery and records whether re-planning is required.</p><label className="operations-form">Scenario<select value={scenario} onChange={(event) => setScenario(event.target.value as typeof scenario)}><option value="nominal">Nominal P50</option><option value="degraded">70% capacity</option><option value="outage">Complete outage</option></select></label><div className="operations-action-row"><button className="primary" type="button" disabled={replay.isPending || !contact} onClick={() => replay.mutate()}><Play size={14} /> {replay.isPending ? "Replaying…" : "Replay contact"}</button>{replay.isError && <span className="section-aside">{errorMessage(replay.error)}</span>}</div></SpotlightCard>;
}

function ExplanationPanel({ planId, facts, products }: { planId: string; facts: ExplanationFact[]; products: Product[] }) {
  const [productId, setProductId] = useState("");
  const why = useMutation({ mutationFn: () => whyNot(planId, productId) });
  const whatif = useMutation({ mutationFn: () => whatIf(planId, { product_id: productId, required_confidence: 0.9 }) });
  return <div className="explanation-grid"><SpotlightCard className="operations-card facts-card" spotlightColor="rgba(242, 121, 27, 0.06)"><div className="operations-section-heading"><div><div className="eyebrow">SOLVER RECEIPT</div><h3>Facts before narrative</h3></div><ShieldCheck size={18} color="#65d692" /></div>{facts.length ? <div className="facts-list">{facts.map((fact) => <div className="fact-item" key={fact.fact_id}><strong>{fact.type}</strong><p>{factText(fact)}{fact.values && <span className="fact-values"> · {jsonValue(fact.values)}</span>}</p></div>)}</div> : <div className="operations-empty"><Info size={17} /><span>No binding facts were emitted for this plan.</span></div>}</SpotlightCard><SpotlightCard className="operations-card why-not-card" spotlightColor="rgba(101, 214, 146, 0.06)"><div className="eyebrow">COUNTERFACTUALS</div><h3>Why not / what if?</h3><p>Choose a product to inspect exclusion facts or test a lower confidence requirement without publishing the alternative.</p><select value={productId} onChange={(event) => { setProductId(event.target.value); why.reset(); whatif.reset(); }}><option value="">Select a product</option>{products.map((product) => <option value={product.id} key={product.id}>{product.name}</option>)}</select><div className="operations-action-row"><button type="button" disabled={!productId || why.isPending} onClick={() => why.mutate()}><CircleHelp size={14} /> Why not</button><button type="button" disabled={!productId || whatif.isPending} onClick={() => whatif.mutate()}><CloudLightning size={14} /> What if 90%</button></div>{(why.data || whatif.data) && <div className="counterfactual-list"><div className="counterfactual-item"><strong>{why.data ? "Why not" : "What if"}</strong><br />{jsonValue(why.data ?? whatif.data)}</div></div>}{(why.isError || whatif.isError) && <div className="operations-inline-error" role="alert"><AlertTriangle size={14} /><span>{errorMessage(why.error ?? whatif.error)}</span></div>}</SpotlightCard></div>;
}

export default function PlanPageClient() {
  const queryClient = useQueryClient();
  const [fallbackHorizon] = useState(() => { const start = Date.now(); return { start: new Date(start).toISOString(), end: new Date(start + 86_400_000).toISOString() }; });
  const plan = useQuery({ queryKey: ["plan", "current"], queryFn: ({ signal }) => fetchCurrentPlan(signal), staleTime: 5_000 });
  const planId = plan.data?.plan_id ?? plan.data?.id;
  const timeline = useQuery({ queryKey: ["plan", planId, "timeline"], queryFn: ({ signal }) => fetchPlanTimeline(planId as string, signal), enabled: Boolean(planId), staleTime: 5_000 });
  const explanations = useQuery({ queryKey: ["plan", planId, "explanations"], queryFn: ({ signal }) => fetchPlanExplanations(planId as string, signal), enabled: Boolean(planId), staleTime: 30_000 });
  const products = useQuery({ queryKey: ["products"], queryFn: ({ signal }) => fetchProducts(undefined, signal), staleTime: 10_000 });
  const [selectedContactId, setSelectedContactId] = useState<string | null>(null);
  const [streamConnected, setStreamConnected] = useState(false);
  const [replayResult, setReplayResult] = useState<ReplayResult | null>(null);
  const solve = useMutation({ mutationFn: () => solvePlan({ publish: true, mode: "p10" }), onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["plan", "current"] }); void queryClient.invalidateQueries({ queryKey: ["commitments"] }); } });
  const streamUrl = buildPlanStreamUrl();

  useEffect(() => {
    if (!streamUrl) return;
    const source = new EventSource(streamUrl);
    const refresh = () => { setStreamConnected(true); void queryClient.invalidateQueries({ queryKey: ["plan"] }); void queryClient.invalidateQueries({ queryKey: ["commitments"] }); void queryClient.invalidateQueries({ queryKey: ["products"] }); };
    source.onopen = () => setStreamConnected(true);
    source.onerror = () => setStreamConnected(false);
    ["plan.snapshot", "plan.published", "plan.replan_requested", "commitment.published", "commitment.at_risk", "commitment.met", "commitment.missed", "commitment.released", "pass.progress", "message"].forEach((eventName) => source.addEventListener(eventName, refresh));
    return () => source.close();
  }, [queryClient, streamUrl]);

  const contacts = timeline.data?.contacts ?? [];
  const selected = contacts.find((contact) => contact.contact_id === selectedContactId) ?? contacts[0] ?? null;
  const start = timeline.data?.horizon_start ?? plan.data?.horizon_start ?? fallbackHorizon.start;
  const end = timeline.data?.horizon_end ?? plan.data?.horizon_end ?? fallbackHorizon.end;
  const facts = explanations.data?.facts ?? plan.data?.explanations ?? [];
  const planError = plan.isError && !plan.data ? errorMessage(plan.error) : null;

  return <main className="orbiqt-page operations-page"><MissionContextBar /><div className="site-shell operations-main"><header className="operations-heading"><div className="operations-heading-copy"><div className="eyebrow">MISSION PLANNING</div><h1 className="display">Make the next contact count<span className="dot">.</span></h1><p>Turn delivery targets into a confidence-aware 24-hour plan, inspect every playlist cut line, and replay the fragile contacts before they become incidents.</p></div><div className="operations-heading-status"><span className={streamConnected ? undefined : "is-warn"}><i /> {streamConnected ? "Plan stream live" : "Stream reconnecting"}</span><small>{plan.data ? `Plan ${plan.data.plan_id}` : "No published plan"}</small></div></header><div className="operations-content">
    {planError && <div className="operations-inline-error" role="alert"><AlertTriangle size={17} /><span>{planError}</span><button type="button" onClick={() => void plan.refetch()}><RefreshCw size={14} /> Retry</button></div>}
    <SpotlightCard className="operations-card plan-toolbar" spotlightColor="rgba(242, 121, 27, 0.08)"><div className="plan-toolbar-copy"><strong>{plan.data ? `Plan ${plan.data.plan_id}` : "Planning workspace ready"}</strong><small>{plan.data ? `${formatUtc(plan.data.horizon_start)} → ${formatUtc(plan.data.horizon_end)} · ${plan.data.solver_status}` : "Solve from the current product inventory to publish a plan."}</small></div><div className="operations-action-row"><span className="plan-live-status"><i /> {plan.isFetching ? "Refreshing" : "Server state"}</span><button className="primary" type="button" disabled={solve.isPending} onClick={() => solve.mutate()}><Wifi size={14} /> {solve.isPending ? "Solving…" : plan.data ? "Re-solve plan" : "Solve 24-hour plan"}</button></div></SpotlightCard>
    {solve.isError && <div className="operations-inline-error" role="alert"><AlertTriangle size={17} /><span>{errorMessage(solve.error)}</span><button type="button" onClick={() => solve.mutate()}><RefreshCw size={14} /> Retry solve</button></div>}
    {!plan.data && !plan.isLoading && !planError && <div className="operations-empty"><Info size={20} /><span>No plan has been published yet. Add products, then solve the first 24-hour plan.</span></div>}
    {plan.isLoading && <div className="operations-loading"><RefreshCw className="spin" size={18} /> Loading current plan</div>}
    {plan.data && <><section aria-labelledby="timeline-title"><div className="operations-section-heading"><div><div className="eyebrow">24-HOUR CONTACT MAP</div><h2 id="timeline-title">Committed, flex, backup<span className="dot">.</span></h2></div><span className="section-aside">{contacts.length} allocated contact{contacts.length === 1 ? "" : "s"}</span></div>{timeline.isLoading ? <div className="operations-loading"><RefreshCw className="spin" size={18} /> Building contact timeline</div> : timeline.isError ? <div className="operations-inline-error" role="alert"><AlertTriangle size={17} /><span>{errorMessage(timeline.error)}</span></div> : <PlanTimeline contacts={contacts} horizonStart={start} horizonEnd={end} selectedContactId={selected?.contact_id ?? null} onSelect={setSelectedContactId} />}</section><div className="timeline-detail-layout"><ContactDetail contact={selected} /><ReplayCard planId={plan.data.plan_id} contact={selected} onResult={(result) => { setReplayResult(result); void queryClient.invalidateQueries({ queryKey: ["products"] }); void queryClient.invalidateQueries({ queryKey: ["commitments"] }); void queryClient.invalidateQueries({ queryKey: ["plan"] }); }} /></div>{replayResult && <div className="replay-result"><strong>Replay recorded.</strong> {mb(replayResult.actual_bytes)} realised on {replayResult.contact_id}; {replayResult.replan_requested ? "re-plan requested." : "the current plan remains within its confidence envelope."}</div>}<section aria-labelledby="explanations-title"><div className="operations-section-heading"><div><div className="eyebrow">EXPLAINABLE SCHEDULE</div><h2 id="explanations-title">Evidence you can challenge<span className="dot">.</span></h2></div><span className="section-aside">{explanations.data?.source ?? "solver artifacts"}</span></div>{explanations.isLoading ? <div className="operations-loading"><RefreshCw className="spin" size={18} /> Loading explanation facts</div> : <ExplanationPanel planId={plan.data.plan_id} facts={facts} products={products.data ?? []} />}</section></>}
  </div></div></main>;
}
