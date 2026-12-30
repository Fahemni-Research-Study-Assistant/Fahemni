"use client";

import { useEffect, useRef, useState } from "react";

import { previewImport, importRemote, type ImportPreview, type ImportedPaper } from "../../collections/importApi";

export default function RemoteImport() {
  const [kind, setKind] = useState<"doi" | "arxiv">("doi");
  const [identifier, setIdentifier] = useState("");
  const [metadata, setMetadata] = useState<ImportPreview | null>(null);
  const [access, setAccess] = useState("");
  const [result, setResult] = useState<ImportedPaper | null>(null);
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
        const data = await previewImport(kind === "doi" ? "doi" : "arxiv_id", id, controller.signal);
        if (controller.signal.aborted) return;
        setMetadata(data);
        setAccess(data.access ?? "");
      } else {
        const data = await importRemote(kind === "doi" ? "doi" : "arxiv_id", id, controller.signal);
        if (!controller.signal.aborted) setResult(data);
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Request failed.");
    } finally {
      if (active.current === controller) { active.current = null; if (!controller.signal.aborted) setBusy(false); }
    }
  }
  return <section>
    <h2 className="fa-heading text-lg">By DOI or arXiv ID</h2>
    <form className="mt-3 grid gap-2 text-sm" onSubmit={event => { event.preventDefault(); void run("lookup"); }}>
      <label htmlFor="remote-kind" className="sr-only">Identifier type</label>
      <select id="remote-kind" className="rounded-lg border border-[#91a4b9] bg-white p-2" disabled={busy} value={kind} onChange={event => { setKind(event.target.value as "doi" | "arxiv"); setIdentifier(""); reset(); }}>
        <option value="doi">DOI</option><option value="arxiv">arXiv ID</option>
      </select>
      <label htmlFor="remote-id" className="sr-only">{kind === "doi" ? "DOI" : "arXiv ID"}</label>
      <input id="remote-id" className="rounded-lg border border-[#91a4b9] bg-white p-2" required disabled={busy} value={identifier} onChange={event => { setIdentifier(event.target.value); reset(); }} placeholder={kind === "doi" ? "10.21105/joss.03021" : "1706.03762"} />
      <button className="fa-button fa-button-secondary" disabled={busy || !identifier.trim()} type="submit">Look up paper</button>
      <button className="fa-button fa-button-secondary" disabled={busy || !identifier.trim()} type="button" onClick={() => void run("import")}>Import paper</button>
    </form>
    {busy && <p role="status">Request in progress...</p>}
    {metadata && <div className="mt-3"><p className="font-semibold">{metadata.title}</p><p>{(metadata.authors ?? []).join(", ")}</p></div>}
    {access && <p role="status">Full text: {access}</p>}
    {result && <p role="status" className="mt-2 text-sm">{result.status === "duplicate" ? "You already have this paper" : "Paper imported"} ({result.page_count} pages). Open it from My papers.</p>}
    {error && <p role="alert" className="text-red-800">{error}</p>}
  </section>;
}
