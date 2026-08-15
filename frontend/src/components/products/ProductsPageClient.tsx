"use client";

import { AlertTriangle, Check, Edit3, PackagePlus, RefreshCw, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import MissionContextBar from "@/components/mission/MissionContextBar";
import SpotlightCard from "@/components/SpotlightCard";
import { createProduct, deleteProduct, fetchProducts, updateProduct } from "@/lib/api/client";
import type { Product, ProductInput } from "@/lib/api/types";
import { formatNumber, formatUtc } from "@/lib/analytics/formatters";

type Draft = {
  id: string;
  name: string;
  satellite_norad: string;
  size_mb: string;
  deadline: string;
  priority: Product["priority"];
  required_confidence: string;
  splittable: boolean;
  progressive: boolean;
  min_useful_fraction: string;
};

function defaultDeadline() {
  const value = new Date(Date.now() + 24 * 60 * 60 * 1000);
  return value.toISOString().slice(0, 16);
}

function emptyDraft(): Draft {
  return {
    id: "",
    name: "",
    satellite_norad: "25544",
    size_mb: "25",
    deadline: defaultDeadline(),
    priority: "routine",
    required_confidence: "0.95",
    splittable: true,
    progressive: true,
    min_useful_fraction: "1",
  };
}

function localInput(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value.slice(0, 16) : date.toISOString().slice(0, 16);
}

function isoInput(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toISOString();
}

function bytes(value: number) {
  if (value >= 1e9) return `${formatNumber(value / 1e9, 2)} GB`;
  return `${formatNumber(value / 1e6, 2)} MB`;
}

function progress(product: Product) {
  return Math.min(100, Math.max(0, (product.delivered_bytes / Math.max(1, product.size_bytes)) * 100));
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The product request could not be completed.";
}

function toPayload(draft: Draft): ProductInput {
  return {
    ...(draft.id.trim() ? { id: draft.id.trim() } : {}),
    name: draft.name.trim(),
    satellite_norad: Number(draft.satellite_norad),
    size_bytes: Math.round(Number(draft.size_mb) * 1e6),
    deadline: isoInput(draft.deadline),
    priority: draft.priority,
    required_confidence: Number(draft.required_confidence),
    splittable: draft.splittable,
    progressive: draft.progressive,
    min_useful_fraction: Number(draft.min_useful_fraction),
  };
}

export default function ProductsPageClient() {
  const queryClient = useQueryClient();
  const products = useQuery({ queryKey: ["products"], queryFn: ({ signal }) => fetchProducts(undefined, signal), staleTime: 10_000 });
  const [draft, setDraft] = useState<Draft>(() => emptyDraft());
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () => {
      const input = toPayload(draft);
      if (!input.name || !Number.isFinite(input.satellite_norad) || input.satellite_norad <= 0 || !Number.isFinite(input.size_bytes) || input.size_bytes <= 0) {
        throw new Error("Name, satellite NORAD ID, and a positive size are required.");
      }
      if (!Number.isFinite(Number(input.required_confidence)) || Number(input.required_confidence) < 0 || Number(input.required_confidence) > 1) {
        throw new Error("Required confidence must be between 0 and 1.");
      }
      return editingId ? updateProduct(editingId, input) : createProduct(input);
    },
    onSuccess: () => {
      setFormError(null);
      setEditingId(null);
      setDraft(emptyDraft());
      void queryClient.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (error) => setFormError(errorMessage(error)),
  });

  const remove = useMutation({
    mutationFn: (productId: string) => deleteProduct(productId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["products"] }),
    onError: (error) => setFormError(errorMessage(error)),
  });

  const sortedProducts = useMemo(() => [...(products.data ?? [])].sort((a, b) => new Date(a.deadline).getTime() - new Date(b.deadline).getTime()), [products.data]);
  const isEditing = Boolean(editingId);

  const edit = (product: Product) => {
    setEditingId(product.id);
    setFormError(null);
    setDraft({
      id: product.id,
      name: product.name,
      satellite_norad: String(product.satellite_norad),
      size_mb: String(product.size_bytes / 1e6),
      deadline: localInput(product.deadline),
      priority: product.priority,
      required_confidence: String(product.required_confidence),
      splittable: product.splittable,
      progressive: product.progressive,
      min_useful_fraction: String(product.min_useful_fraction),
    });
  };

  return (
    <main className="orbiqt-page operations-page">
      <MissionContextBar />
      <div className="site-shell operations-main">
        <header className="operations-heading">
          <div className="operations-heading-copy"><div className="eyebrow">MISSION INPUTS</div><h1 className="display">Products become promises<span className="dot">.</span></h1><p>Register the data products the mission must deliver. The planner uses their size, deadline, priority, and confidence requirement to build an auditable contact chain.</p></div>
          <div className="operations-heading-status"><span><i /> {sortedProducts.length} registered product{sortedProducts.length === 1 ? "" : "s"}</span><small>Server-backed mission state</small></div>
        </header>

        <div className="operations-content">
          {products.isError && <div className="operations-inline-error" role="alert"><AlertTriangle size={17} /><span>{errorMessage(products.error)}</span><button type="button" onClick={() => void products.refetch()}><RefreshCw size={14} /> Retry</button></div>}
          <div className="product-layout">
            <section aria-labelledby="product-list-title">
              <div className="operations-section-heading"><div><div className="eyebrow">DELIVERY QUEUE</div><h2 id="product-list-title">Payload inventory<span className="dot">.</span></h2></div><span className="section-aside">{products.isFetching ? <RefreshCw className="spin" size={14} /> : <Check size={14} />} Live API state</span></div>
              <SpotlightCard className="operations-card product-table-card" spotlightColor="rgba(242, 121, 27, 0.08)">
                {products.isLoading ? <div className="operations-loading"><RefreshCw className="spin" size={18} /> Loading product inventory</div> : sortedProducts.length === 0 ? <div className="operations-empty"><PackagePlus size={21} /><span>No products yet. Add the first delivery target beside this table.</span></div> : <table className="operations-table"><thead><tr><th>Product</th><th>Delivery</th><th>Requirement</th><th>Progress</th><th aria-label="Actions" /></tr></thead><tbody>{sortedProducts.map((product) => <tr key={product.id}><td><div className="product-name"><strong>{product.name}</strong><small>{product.id} · NORAD {product.satellite_norad}</small></div></td><td><span className={`priority-chip is-${product.priority}`}>{product.priority}</span><small className="table-subline">by {formatUtc(product.deadline)}</small></td><td><strong>{Math.round(product.required_confidence * 100)}%</strong><small className="table-subline">{bytes(product.size_bytes)}</small></td><td><div className="product-progress" aria-label={`${Math.round(progress(product))}% delivered`}><span style={{ width: `${progress(product)}%` }} /></div><small className="table-subline">{Math.round(progress(product))}% · {product.state.replace("_", " ")}</small></td><td><div className="product-actions"><button type="button" aria-label={`Edit ${product.name}`} onClick={() => edit(product)}><Edit3 size={13} /></button><button type="button" aria-label={`Delete ${product.name}`} onClick={() => { if (window.confirm(`Delete ${product.name}?`)) remove.mutate(product.id); }} disabled={remove.isPending}><Trash2 size={13} /></button></div></td></tr>)}</tbody></table>}
              </SpotlightCard>
            </section>

            <SpotlightCard className="operations-card product-form-card" spotlightColor="rgba(101, 214, 146, 0.08)">
              <h2>{isEditing ? "Edit product" : "Add product"}</h2><p>{isEditing ? `Updating ${editingId}. Changes are written to the backend immediately.` : "Create a durable delivery target for the next plan solve."}</p>
              <form className="operations-form" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
                <label>Product name<input required value={draft.name} onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))} placeholder="e.g. Coastal SAR strip 07" /></label>
                <div className="form-grid-2"><label>NORAD ID<input required inputMode="numeric" value={draft.satellite_norad} onChange={(event) => setDraft((current) => ({ ...current, satellite_norad: event.target.value.replace(/[^0-9]/g, "") }))} /></label><label>Size (MB)<input required inputMode="decimal" value={draft.size_mb} onChange={(event) => setDraft((current) => ({ ...current, size_mb: event.target.value }))} /></label></div>
                <label>Deadline UTC<input required type="datetime-local" value={draft.deadline} onChange={(event) => setDraft((current) => ({ ...current, deadline: event.target.value }))} /></label>
                <div className="form-grid-2"><label>Priority<select value={draft.priority} onChange={(event) => setDraft((current) => ({ ...current, priority: event.target.value as Product["priority"] }))}><option value="critical">Critical</option><option value="high">High</option><option value="routine">Routine</option><option value="bulk">Bulk</option></select></label><label>Min useful fraction<input inputMode="decimal" value={draft.min_useful_fraction} onChange={(event) => setDraft((current) => ({ ...current, min_useful_fraction: event.target.value }))} /></label></div>
                <label>Required confidence<div className="confidence-presets">{[0.9, 0.95, 0.99].map((value) => <button className={Number(draft.required_confidence) === value ? "active" : undefined} key={value} type="button" onClick={() => setDraft((current) => ({ ...current, required_confidence: String(value) }))}>{Math.round(value * 100)}%</button>)}</div></label>
                <div className="form-checks"><label><input type="checkbox" checked={draft.splittable} onChange={(event) => setDraft((current) => ({ ...current, splittable: event.target.checked }))} /> Splittable</label><label><input type="checkbox" checked={draft.progressive} onChange={(event) => setDraft((current) => ({ ...current, progressive: event.target.checked }))} /> Progressive</label></div>
                {formError && <div className="operations-inline-error" role="alert"><AlertTriangle size={15} /><span>{formError}</span></div>}
                <div className="operations-action-row"><button className="primary" type="submit" disabled={save.isPending}><PackagePlus size={14} /> {save.isPending ? "Saving…" : isEditing ? "Save changes" : "Register product"}</button>{isEditing && <button type="button" onClick={() => { setEditingId(null); setDraft(emptyDraft()); setFormError(null); }}>Cancel</button>}</div>
              </form>
            </SpotlightCard>
          </div>
        </div>
      </div>
    </main>
  );
}
