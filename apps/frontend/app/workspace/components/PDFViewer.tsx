
"use client";

import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";

import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

interface PDFViewerProps {
  fileUrl: string;
  pageNumber: number;
  scale: number;
  onLoadSuccess: (data: { numPages: number }) => void;
  onLoadError: (error: Error) => void;
}

const MAX_PAGE_WIDTH = 700;
const MIN_PAGE_WIDTH = 200;

export default function PDFViewer({
  fileUrl,
  pageNumber,
  scale,
  onLoadSuccess,
  onLoadError,
}: PDFViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerWidth, setContainerWidth] = useState(MAX_PAGE_WIDTH);

  useEffect(() => {
    const container = containerRef.current;

    if (!container) return;

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];

      if (!entry) return;

      setContainerWidth(entry.contentRect.width);
    });

    observer.observe(container);

    return () => observer.disconnect();
  }, []);

const pageWidth = Math.max(
  1,
  Math.min(MAX_PAGE_WIDTH, Math.floor(containerWidth - 24))
);

  return (
    <div
      ref={containerRef}
      className="flex w-full min-w-0 justify-center"
    >
      <Document
        file={fileUrl}
        onLoadSuccess={onLoadSuccess}
        onLoadError={onLoadError}
        loading={
          <p className="py-10 text-center text-sm text-slate-400">
            Loading PDF...
          </p>
        }
      >
        <Page
          pageNumber={pageNumber}
          width={pageWidth}
          scale={scale}
          renderTextLayer={true}
          renderAnnotationLayer={true}
        />
      </Document>
    </div>
  );
}
