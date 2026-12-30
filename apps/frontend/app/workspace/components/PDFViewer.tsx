"use client";

import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

import { equationBox, type EquationPicture, type TextItem } from "../equation";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url
).toString();

// Validate outside React-PDF's Document component so expected upload
// failures are caught without its development-mode error logging.
export async function validatePDF(fileUrl: string): Promise<number> {
  const task = pdfjs.getDocument({ url: fileUrl, verbosity: 0 });
  try {
    const pdf = await task.promise;
    if (pdf.numPages < 1) throw new Error("PDF has no pages");
    const page = await pdf.getPage(1);
    const original = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({
      scale: Math.min(1, 200 / Math.max(original.width, original.height)),
    });
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.ceil(viewport.width));
    canvas.height = Math.max(1, Math.ceil(viewport.height));
    const canvasContext = canvas.getContext("2d");
    if (!canvasContext) throw new Error("Canvas unavailable");
    const renderParameters = { canvas, canvasContext, viewport };
    await page.render(renderParameters).promise;
    return pdf.numPages;
  } finally {
    await task.destroy();
  }
}

interface PDFViewerProps {
  fileUrl: string;
  pageNumber: number;
  scale: number;
  onLoadSuccess: (data: { numPages: number }) => void;
  onLoadError: (error: Error) => void;
}
// Wide enough for the page to grow when the side panels are shrunk.
const MAX_PAGE_WIDTH = 1000;

export default function PDFViewer({ fileUrl, pageNumber, scale, onLoadSuccess, onLoadError }: PDFViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerWidth, setContainerWidth] = useState(MAX_PAGE_WIDTH);
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let measured = false;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const { width } = entry.contentRect;
      clearTimeout(timer);
      // Redraw once a resize settles; redrawing on every frame flickers.
      if (measured) timer = setTimeout(() => setContainerWidth(width), 120);
      else setContainerWidth(width);
      measured = true;
    });
    observer.observe(container);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, []);
  const pageWidth = Math.max(1, Math.min(MAX_PAGE_WIDTH, Math.floor(containerWidth - 24)));
  return (
    <div ref={containerRef} className="w-full min-w-0">
      <div className="w-max min-w-full">
        <div className="mx-auto w-max">
          <Document file={fileUrl}
            onLoadSuccess={onLoadSuccess}
            onLoadError={onLoadError}
            onSourceError={onLoadError}
            onPassword={() => onLoadError(new Error("Password-protected PDF"))}
            loading={<p className="py-10 text-center text-sm text-slate-400">Loading PDF...</p>}>
            <Page pageNumber={pageNumber} width={pageWidth} scale={scale}
              renderTextLayer={true} renderAnnotationLayer={true}
              onLoadError={onLoadError} onRenderError={onLoadError} />
          </Document>
        </div>
      </div>
    </div>
  );
}

/** Cuts a numbered equation out of the PDF; null if the PDF has no equation with this number. */
export async function cutEquation(fileUrl: string, label: string): Promise<EquationPicture | null> {
  const task = pdfjs.getDocument({ url: fileUrl, verbosity: 0 });
  try {
    const pdf = await task.promise;
    for (let number = 1; number <= pdf.numPages; number++) {
      const page = await pdf.getPage(number);
      const { items } = await page.getTextContent();
      const width = page.getViewport({ scale: 1 }).width;
      const box = equationBox(items.filter((item): item is typeof item & TextItem => "str" in item), label, width);
      if (!box) continue;
      const scale = 2;
      const viewport = page.getViewport({ scale });
      const [x1, y1, x2, y2] = viewport.convertToViewportRectangle([box.left, box.bottom, box.right, box.top]);
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(Math.abs(x2 - x1));
      canvas.height = Math.ceil(Math.abs(y2 - y1));
      const canvasContext = canvas.getContext("2d");
      if (!canvasContext) return null;
      const transform = [1, 0, 0, 1, -Math.min(x1, x2), -Math.min(y1, y2)];
      await page.render({ canvas, canvasContext, viewport, transform }).promise;
      return { label, page: number, url: canvas.toDataURL("image/png") };
    }
    return null;
  } finally {
    await task.destroy();
  }
}
