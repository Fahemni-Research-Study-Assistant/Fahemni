"use client";

import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

import { useEffect, useRef, useState } from "react";

type Metadata = { title: string; authors: string[]; pdf_url: string | null };
type Result = { paper_id: string; page_count: number; status: "stored" | "duplicate" };

async function request<T>(path: string, signal: AbortSignal, body?: object): Promise<T> {
  const response = await fetch(`/backend${path}`, {
    signal, cache: "no-store",
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (HTTP ${response.status}).`);
  return data as T;
}

export default function RemoteImport() {
  const [kind, setKind] = useState<"doi" | "arxiv">("doi");
  const [identifier, setIdentifier] = useState("");
  const [metadata, setMetadata] = useState<Metadata | null>(null);
  const [access, setAccess] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  function reset() { setMetadata(null); setAccess(""); setResult(null); setError(""); }
  async function run(action: "lookup" | "import") {
    if (active.current || !identifier.trim()) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true); setError(""); setResult(null);
    const id = identifier.trim();
    try {
      if (action === "lookup") {
        setMetadata(null); setAccess("");
        const data = await request<Metadata>(`/papers/lookup/${kind}/${id.split("/").map(encodeURIComponent).join("/")}`, controller.signal);
        if (controller.signal.aborted) return;
        setMetadata(data);
        if (!data.pdf_url) { setAccess("No PDF link available"); return; }
        const check = await request<{status: string}>("/papers/fulltext/check", controller.signal, {url: data.pdf_url});
        if (!controller.signal.aborted) setAccess(check.status);
      } else {
        const data = await request<Result>("/papers/import", controller.signal, kind === "doi" ? {doi: id} : {arxiv_id: id});
        if (!controller.signal.aborted) setResult(data);
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Request failed.");
    } finally {
      if (active.current === controller) { active.current = null; if (!controller.signal.aborted) setBusy(false); }
    }
  }
  return <section className="fa-panel p-4">
    <h2 className="fa-heading text-lg">Import by identifier</h2>
    <p className="fa-muted text-sm">Imported text is stored for research processing. This does not replace the PDF currently open in the reader.</p>
    <form className="mt-3 grid gap-2" onSubmit={event => { event.preventDefault(); void run("lookup"); }}>
      <Label htmlFor="remote-kind">Identifier type</Label>
      <select id="remote-kind" disabled={busy} value={kind} onChange={event => { setKind(event.target.value as "doi" | "arxiv"); setIdentifier(""); reset(); }}>
        <option value="doi">DOI</option><option value="arxiv">arXiv ID</option>
      </select>
      <Label htmlFor="remote-id">{kind === "doi" ? "DOI" : "arXiv ID"}</Label>
      <Input id="remote-id" className="min-h-11 bg-white" required disabled={busy} value={identifier} onChange={event => { setIdentifier(event.target.value); reset(); }} placeholder={kind === "doi" ? "10.21105/joss.03021" : "1706.03762"} />
      <Button variant="secondary" className="min-h-11 whitespace-normal" disabled={busy || !identifier.trim()} type="submit">Look up paper</Button>
      <Button variant="secondary" className="min-h-11 whitespace-normal" disabled={busy || !identifier.trim()} type="button" onClick={() => void run("import")}>Import paper</Button>
    </form>
    {busy && <p role="status">Request in progress...</p>}
    {metadata && <div className="mt-3"><p className="font-semibold">{metadata.title}</p><p>{metadata.authors.join(", ")}</p></div>}
    {access && <p role="status">Full-text availability: {access}</p>}
    {result && <p role="status" className="break-all">{result.status === "duplicate" ? "Already imported" : "Paper imported"}: {result.paper_id} ({result.page_count} pages)</p>}
    {error && <p role="alert" className="text-red-800">{error}</p>}
  </section>;
}
