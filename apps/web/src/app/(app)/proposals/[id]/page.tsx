"use client";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { ErrorBox, Loading, StateBadge, useLoad } from "@/components/ui";

export default function ProposalPrint() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading } = useLoad(() => api(`/proposals/${id}`), [id]);
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const p = data as any;
  return (
    <>
      <div className="row no-print" style={{ marginBottom: 12 }}>
        <StateBadge state={p.status} /> <span className="muted">Immutable version · hash {p.content_hash.slice(0, 12)}…</span>
        <button className="btn primary" onClick={() => window.print()}>Print / save as PDF</button>
      </div>
      {/* Rendered server-side from the frozen snapshot with every value HTML-escaped. */}
      <div dangerouslySetInnerHTML={{ __html: p.rendered_html }} />
    </>
  );
}
