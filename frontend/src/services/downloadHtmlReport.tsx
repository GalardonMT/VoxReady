'use client';

import React from 'react';
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import type { FullVisumReport } from '../types/api';

type PdfDocument = {
  addPage(): PdfDocument;
  getNumberOfPages(): number;
  setPage(page: number): PdfDocument;
  setFont(name: string, style?: string): PdfDocument;
  setFontSize(size: number): PdfDocument;
  setTextColor(r: number, g: number, b: number): PdfDocument;
  setDrawColor(r: number, g: number, b: number): PdfDocument;
  line(x1: number, y1: number, x2: number, y2: number): PdfDocument;
  text(text: string, x: number, y: number, options?: { align?: 'right'; renderingMode?: 'invisible' }): PdfDocument;
  save(filename: string): void;
  addImage(imageData: string, format: string, x: number, y: number, width: number, height: number): PdfDocument;
};

interface TextPosition { text: string; x: number; y: number; page: number; size: number }

/** Preserve searchable text from the rendered HTML under the page images. */
function collectTextPositions(container: HTMLElement): TextPosition[] {
  const bounds = container.getBoundingClientRect();
  const pageHeight = bounds.width * (264 / 180);
  const mmPerPixel = 180 / bounds.width;
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const positions: TextPosition[] = [];
  while (walker.nextNode()) {
    const node = walker.currentNode as Text;
    const parent = node.parentElement;
    if (!parent || !node.data.trim() || getComputedStyle(parent).visibility === 'hidden') continue;
    const size = Number.parseFloat(getComputedStyle(parent).fontSize) * mmPerPixel * 72 / 25.4;
    for (const match of node.data.matchAll(/\S+/gu)) {
      const range = document.createRange();
      range.setStart(node, match.index!);
      range.setEnd(node, match.index! + match[0].length);
      const rect = range.getBoundingClientRect();
      if (!rect.width || !rect.height) continue;
      const top = rect.top - bounds.top;
      const page = Math.max(0, Math.floor(top / pageHeight));
      // Standard PDF fonts cover the report's Spanish text. Decorative emoji
      // remain visible in the rendered layer and are omitted from the text layer.
      const text = match[0].replace(/[^\x20-\xff\u2013\u2014\u2018\u2019\u201c\u201d\u2022]/gu, '');
      if (text) positions.push({ text, x: 15 + (rect.left - bounds.left) * mmPerPixel,
        y: 15 + (rect.bottom - bounds.top - page * pageHeight) * mmPerPixel - 0.5, page, size });
    }
  }
  return positions;
}

/** Render the same report component as the screen, with all five tabs expanded. */
export async function downloadHtmlReport(report: FullVisumReport, sessionId: string): Promise<void> {
  const [{ FullVisumReportView }, { default: html2pdf }] = await Promise.all([
    import('../components/spokesperson/FullVisumReportView'),
    import('html2pdf.js'),
  ]);
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;left:-10000px;top:0;width:680px;pointer-events:none;';
  host.setAttribute('aria-hidden', 'true');
  document.body.appendChild(host);
  const root = createRoot(host);

  try {
    flushSync(() => root.render(<FullVisumReportView sessionId={sessionId} exportReport={report} onNavigate={() => {}} />));
    if (document.fonts) await document.fonts.ready;
    await Promise.all(Array.from(host.querySelectorAll('img')).map(img => img.decode().catch(() => undefined)));
    // Inline the local logo so the cloned HTML does not depend on a second image load.
    let logoData = '';
    for (const img of host.querySelectorAll('img')) {
      if (!img.naturalWidth || !img.naturalHeight) throw new Error('No se pudo cargar el logo de VoxReady.');
      const canvas = document.createElement('canvas');
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const context = canvas.getContext('2d');
      if (!context) throw new Error('No se pudo preparar el logo de VoxReady.');
      context.drawImage(img, 0, 0);
      logoData = canvas.toDataURL('image/png');
      img.src = logoData;
      await img.decode();
    }
    const sections = Array.from(host.querySelectorAll<HTMLElement>('[data-pdf-section]'));
    if (sections.length !== 6) throw new Error('No se pudo preparar el informe completo.');

    // Batch sections and turns by their rendered height to avoid browser canvas size limits.
    const parts: HTMLElement[][] = [
      sections.slice(0, 2).map(section => section.cloneNode(true) as HTMLElement),
      sections.slice(2, 3).map(section => section.cloneNode(true) as HTMLElement),
      sections.slice(3, 5).map(section => section.cloneNode(true) as HTMLElement),
    ];
    for (const section of sections.slice(5)) {
      const turns = Array.from(section.querySelectorAll<HTMLElement>('.report-export-turn'));
      const ranges: Array<[number, number]> = [];
      let start = 0;
      let height = 0;
      turns.forEach((turn, index) => {
        const next = turn.getBoundingClientRect().height + 20;
        if (index > start && height + next > 6000) {
          ranges.push([start, index]);
          start = index;
          height = 0;
        }
        height += next;
      });
      ranges.push([start, turns.length]);
      for (const [from, to] of ranges) {
        const copy = section.cloneNode(true) as HTMLElement;
        copy.querySelectorAll('.report-export-turn').forEach((turn, index) => {
          if (index < from || index >= to) turn.remove();
        });
        parts.push([copy]);
      }
    }

    let pdf: PdfDocument | null = null;
    for (const part of parts) {
      const wrapper = document.createElement('div');
      wrapper.className = 'report-export';
      wrapper.append(...part);
      host.appendChild(wrapper);
      try {
        // A tall individual response may exceed browser canvas limits; fail visibly
        // instead of silently returning a truncated PDF.
        if (wrapper.getBoundingClientRect().height > 14000) {
          throw new Error('El informe contiene una sección demasiado extensa para generar el PDF en este navegador.');
        }
        if (pdf) pdf.addPage();
        const firstPage = pdf ? pdf.getNumberOfPages() : 1;
        const options = {
          margin: [15, 15, 18, 15] as [number, number, number, number],
          image: { type: 'jpeg' as const, quality: 0.96 },
          html2canvas: { scale: 2, useCORS: true, backgroundColor: '#ffffff', logging: false },
          jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' as const },
          pagebreak: { mode: ['css', 'legacy'] },
          ...(pdf ? { pdf } : {}),
        };
        const worker = html2pdf().set(options).from(wrapper).toContainer();
        const container = await worker.get('container') as HTMLElement;
        const textPositions = collectTextPositions(container);
        pdf = await worker.toPdf().get('pdf') as PdfDocument;
        pdf.setFont('helvetica', 'normal');
        for (const item of textPositions) {
          const target = firstPage + item.page;
          if (target > pdf.getNumberOfPages()) continue;
          pdf.setPage(target).setFontSize(item.size).text(item.text, item.x, item.y, { renderingMode: 'invisible' });
        }
        pdf.setPage(pdf.getNumberOfPages());
      } finally {
        wrapper.remove();
      }
    }
    if (!pdf) throw new Error('No se pudo generar el PDF.');
    // Place the brand explicitly as well: some browser canvas implementations
    // omit cloned images even when they were decoded successfully.
    if (logoData) pdf.setPage(1).addImage(logoData, 'PNG', 25, 24, 29, 21.5);
    const pages = pdf.getNumberOfPages();
    for (let page = 1; page <= pages; page += 1) {
      pdf.setPage(page);
      pdf.setDrawColor(219, 226, 232);
      pdf.line(15, 282, 195, 282);
      pdf.setFont('helvetica', 'normal');
      pdf.setFontSize(8);
      pdf.setTextColor(89, 109, 124);
      pdf.text('VOXREADY  |  INFORME DE ENTRENAMIENTO', 15, 287);
      pdf.text(`${page} / ${pages}`, 195, 287, { align: 'right' });
    }
    pdf.save(`reporte-voxready-${sessionId.replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 100)}.pdf`);
  } finally {
    root.unmount();
    host.remove();
  }
}
