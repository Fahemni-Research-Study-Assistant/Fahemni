
"use client";

import { useEffect, useRef, useState } from "react";

type Progress = {
  total: number;
  processed: number;
  imported: number;
  duplicates: number;
  failed: number;
  rejected: number;
  pending: number;
  progress_percent: number;
};

export default function FolderImport() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [importId, setImportId] = useState<string | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [fileStatuses, setFileStatuses] = useState<{file_id: string; status: string; paper_id: string | null}[]>([]);
  const [fileNames, setFileNames] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [pollError, setPollError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    inputRef.current?.setAttribute("webkitdirectory", "");
    inputRef.current?.setAttribute("directory", "");
  }, []);

  useEffect(() => {
    if (!importId) return;

    const controller = new AbortController();

    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;

    async function poll() {
      let complete = false;
      attempts += 1;
      try {
        const response = await fetch(
          `/backend/papers/imports/${importId}`,
          {
            cache: "no-store",
            signal: controller.signal,
          }
        );

        if (!response.ok) {
          throw new Error("Unable to retrieve import progress.");
        }

        const data: Progress = await response.json();
        if (controller.signal.aborted) return;
        setProgress(data);
        const details = await fetch(`/backend/papers/imports/${importId}/files`, {signal: controller.signal, cache: "no-store"});
        if (!details.ok) throw new Error("Unable to retrieve per-file results.");
        const results: typeof fileStatuses = (await details.json()).files;
        if (controller.signal.aborted) return;
        setFileStatuses(results);
        setPollError("");

        if (data.processed >= results.length &&
            results.every(file => ["imported", "duplicates", "failed", "rejected"].includes(file.status))) {
          complete = true;
          if (results.length !== data.total || data.processed !== data.total) {
            setNotice("Import incomplete: some submissions were not registered. Registered results are shown; retry only missing files.");
          }
          setBusy(false);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          console.error("Progress check failed:", err);
          setPollError(
            err instanceof Error
              ? err.message
              : "Progress check failed."
          );
        }
      } finally {
        if (!complete && !controller.signal.aborted && attempts >= 120) {
          setNotice("Monitoring paused after repeated checks. Server jobs may still be running.");
          setBusy(false);
        } else if (!complete && !controller.signal.aborted) {
          timer = setTimeout(() => { void poll(); }, 1500);
        }
      }
    }

    void poll();

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [importId]);

  function selectFiles(
    event: React.ChangeEvent<HTMLInputElement>
  ) {
    const selected = Array.from(
      event.target.files ?? []
    ).filter((file) =>
      file.name.toLowerCase().endsWith(".pdf")
    );

    const eligible = selected.filter(file => file.size <= 25 * 1024 * 1024);
    setFiles(eligible);
    setFileStatuses([]);
    setFileNames({});
    setImportId(null);
    setProgress(null);
    setPollError("");
    setNotice("");
    setError(selected.length > eligible.length ? `${selected.length - eligible.length} PDF(s) exceed 25 MB and were excluded.` : "");
  }

  async function startImport() {
    if (!files.length || busy) return;

    setBusy(true);
    setError("");
    setPollError("");
    setNotice("");
    setFileStatuses([]);
    setFileNames({});
    setProgress(null);
    setImportId(null);

    try {
      const response = await fetch(
        "/backend/papers/imports",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            total: files.length,
          }),
        }
      );

      if (!response.ok) {
        throw new Error(
          `Unable to create import session (HTTP ${response.status}).`
        );
      }

      const session: { import_id: string } =
        await response.json();


      let uploadFailures = 0;
      const failureMessages: string[] = [];

       for (const file of files) {
        const form = new FormData();
        form.append("file", file, file.name);

        try {
          const upload = await fetch(
            `/backend/papers/imports/${session.import_id}/files`,
            {
              method: "POST",
              body: form,
            }
          );

          if (upload.ok) {
            const queued = await upload.json();
            setFileNames(previous => ({...previous, [queued.file_id]: file.webkitRelativePath || file.name}));
          }
          if (!upload.ok) {
            uploadFailures++;

            const raw = await upload.text();
            let reason = raw || "Unknown error";

            try {
              const body = JSON.parse(raw);
              if (body.detail) {
                reason =
                  typeof body.detail === "string"
                    ? body.detail
                    : JSON.stringify(body.detail);
              }
            } catch {
              // Keep the raw response.
            }

            const message =
              `${file.name}: HTTP ${upload.status} - ${reason}`;

            failureMessages.push(message);

            console.error("PDF upload failed:", {
              filename: file.name,
              status: upload.status,
              reason,
            });
          }
        } catch (err) {
          uploadFailures++;

          const reason =
            err instanceof Error
              ? err.message
              : "Network error";

          failureMessages.push(
            `${file.name}: ${reason}`
          );

          console.error("PDF upload network error:", {
            filename: file.name,
            error: err,
          });
        }
      }

      setImportId(session.import_id);
      if (uploadFailures > 0) {
        setError(
          `${uploadFailures} file submission(s) returned an error:\n` +
            failureMessages.join("\n")
        );
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Import failed."
      );

      setBusy(false);
    }
  }

  return (
    <section className="fa-panel p-4">
      <h2 className="text-2xl font-semibold">
        Import PDF folder
      </h2>

      <p className="mt-2 text-sm fa-muted">
        Select a folder containing research PDFs.
        Files in nested folders are included.
        Each PDF must be 25 MB or smaller.
      </p>


    <div className="mt-5">
    <input
        ref={inputRef}
        type="file"
        multiple
        accept=".pdf,application/pdf"
        onChange={selectFiles}
        disabled={busy}
        className="hidden"
    />

    <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={busy}
        className="fa-button fa-button-secondary disabled:opacity-50"
    >
        Choose PDF folder
    </button>
    </div>


      <p className="mt-3 text-sm fa-muted">
        {files.length} PDF file(s) selected
      </p>

      <button
        type="button"
        onClick={startImport}
        disabled={!files.length || busy}
        className="fa-button fa-button-secondary mt-4 disabled:opacity-50"
      >
        {busy ? "Importing..." : "Start import"}
      </button>

      {progress && (
        <div className="mt-6 space-y-2 text-sm">
          <p>
            Progress: {progress.progress_percent}%
          </p>

          <progress
            aria-label="Folder import progress"
            value={progress.processed}
            max={progress.total}
            className="w-full"
          />

          <p>
            Imported: {progress.imported} |
            Duplicates: {progress.duplicates} |
            Failed: {progress.failed} |
            Rejected: {progress.rejected ?? 0}
          </p>

          <p>
            Processed: {progress.processed} /{" "}
            {progress.total}
          </p>
        </div>
      )}

      <ul className="mt-4 space-y-2" aria-live="polite">
        {fileStatuses.map(file => <li key={file.file_id}>
          {fileNames[file.file_id] || file.file_id}: {file.status}
          {file.paper_id && <span> — Paper {file.paper_id}</span>}
        </li>)}
      </ul>
      {notice && <p role="status" className="mt-2 text-sm">{notice}</p>}
      {pollError && <p role="alert" className="mt-2 text-sm text-red-800">{pollError}</p>}
      {busy && importId && <button type="button" className="fa-button fa-button-secondary mt-2" onClick={() => { setImportId(null); setBusy(false); setNotice("Monitoring stopped. Server jobs may still be running."); }}>Stop monitoring</button>}
      {error && (
        <p
          role="alert"
          className="mt-4 whitespace-pre-wrap text-sm text-red-800"
        >
          {error}
        </p>
      )}
    </section>
  );
}
