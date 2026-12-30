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
  return <section className="fa-panel p-4">
    <h2 className="fa-heading text-lg">Import by identifier</h2>
    <p className="fa-muted text-sm">Imported text is stored for research processing. It does not replace the PDF currently open in the reader: open it from My papers.</p>
    <form className="mt-3 grid gap-2" onSubmit={event => { event.preventDefault(); void run("lookup"); }}>
      <label htmlFor="remote-kind">Identifier type</label>
      <select id="remote-kind" disabled={busy} value={kind} onChange={event => { setKind(event.target.value as "doi" | "arxiv"); setIdentifier(""); reset(); }}>
        <option value="doi">DOI</option><option value="arxiv">arXiv ID</option>
      </select>
      <label htmlFor="remote-id">{kind === "doi" ? "DOI" : "arXiv ID"}</label>
      <input id="remote-id" className="border rounded p-2" required disabled={busy} value={identifier} onChange={event => { setIdentifier(event.target.value); reset(); }} placeholder={kind === "doi" ? "10.21105/joss.03021" : "1706.03762"} />
      <button className="fa-button fa-button-secondary" disabled={busy || !identifier.trim()} type="submit">Look up paper</button>
      <button className="fa-button fa-button-secondary" disabled={busy || !identifier.trim()} type="button" onClick={() => void run("import")}>Import paper</button>
    </form>
    {busy && <p role="status">Request in progress...</p>}
    {metadata && <div className="mt-3"><p className="font-semibold">{metadata.title}</p><p>{(metadata.authors ?? []).join(", ")}</p></div>}
    {access && <p role="status">Full-text availability: {access}</p>}
    {result && <p role="status" className="break-all">{result.status === "duplicate" ? "Already imported" : "Paper imported"}: {result.paper_id} ({result.page_count} pages)</p>}
    {error && <p role="alert" className="text-red-800">{error}</p>}
  </section>;
}
