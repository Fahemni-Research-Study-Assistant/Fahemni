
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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    inputRef.current?.setAttribute("webkitdirectory", "");
    inputRef.current?.setAttribute("directory", "");
  }, []);

  useEffect(() => {
    if (!importId) return;

    const controller = new AbortController();

    async function poll() {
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
        setProgress(data);

        if (data.processed >= data.total) {
          setBusy(false);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          console.error("Progress check failed:", err);
          setError(
            err instanceof Error
              ? err.message
              : "Progress check failed."
          );
        }
      }
    }

    void poll();

    const timer = setInterval(() => {
      void poll();
    }, 1500);

    return () => {
      clearInterval(timer);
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

    setFiles(selected);
    setImportId(null);
    setProgress(null);
    setError("");
  }

  async function startImport() {
    if (!files.length || busy) return;

    setBusy(true);
    setError("");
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

      setImportId(session.import_id);

      let uploadFailures = 0;
      const failureMessages: string[] = [];

       for (const file of files) {
        const MAX_FILE_SIZE = 100 * 1024 * 1024;

        if (file.size > MAX_FILE_SIZE) {
            uploadFailures++;

            failureMessages.push(
            `${file.name}: File is ${(file.size / 1024 / 1024).toFixed(1)} MB. Maximum allowed is 100 MB.`
            );

            continue;
        }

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

      if (uploadFailures > 0) {
        setError(
          `${uploadFailures} file(s) could not be queued:\n` +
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
    <section className="mt-12 rounded-2xl border border-white/10 bg-white/5 p-6">
      <h2 className="text-2xl font-semibold">
        Import PDF folder
      </h2>

      <p className="mt-2 text-sm text-slate-300">
        Select a folder containing research PDFs.
        Files in nested folders are included.
        Each PDF must be 100 MB or smaller.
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
        className="rounded-xl border border-white/20 bg-white/10 px-5 py-3 font-medium text-white disabled:opacity-50"
    >
        Choose PDF folder
    </button>
    </div>


      <p className="mt-3 text-sm text-slate-300">
        {files.length} PDF file(s) selected
      </p>

      <button
        type="button"
        onClick={startImport}
        disabled={!files.length || busy}
        className="mt-4 rounded-xl bg-[#8B5CF6] px-5 py-3 font-medium disabled:opacity-50"
      >
        {busy ? "Importing..." : "Start import"}
      </button>

      {progress && (
        <div className="mt-6 space-y-2 text-sm">
          <p>
            Progress: {progress.progress_percent}%
          </p>

          <progress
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

      {error && (
        <p
          role="alert"
          className="mt-4 whitespace-pre-wrap text-sm text-red-300"
        >
          {error}
        </p>
      )}
    </section>
  );
}
