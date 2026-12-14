import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';

const report = {
  status: 'completed', sessionId: 'test-session', scenarioTitle: 'Conferencia de prensa',
  spokespersonName: 'María Pérez', sessionStartedAt: '2026-12-09T01:30:00Z', sessionCompletedAt: '2026-12-09T02:00:00Z',
  generatedAt: '2026-12-10T10:00:00Z', overallScore: 76,
  areaScores: [{ area: 'voice', value: 76 }, { area: 'expression', value: 84 }],
  narrative: { strengths: ['Comunica con claridad y mantiene la calma.'], improvements: ['Resumir la respuesta.'], crossSignal: 'La voz mantiene un tono claro.' },
  visumExecutive: { sintesisEjecutiva: { diagnosticoGeneral: 'Se observa un desempeño sólido en el escenario.', fortalezaPrincipal: 'Claridad del mensaje.', focoDesarrollo: 'Ser más conciso.', continuidadRecomendada: 'Practicar con preguntas difíciles.' }, formulaRecomendada: 'Reconocer, explicar y actuar.', hallazgosTransversales: 'La postura es estable.' },
  metrics: { vision: { eyeContactPct: 84, shoulderStabilityScore: 77, handsVisiblePct: 32 }, audio: { wpmGlobal: 135, ratioFonacion: 0.5, pausasProlongadas: 2, densidadMuletillasPct: 0, palabrasTotales: 240 }, judge: { puntajeGlobal100: 76, dimensiones: { claridadMensaje: { score: 80, nivel: 4, criterio: 'Mensaje claro y preciso.' } } } },
  dialogueTurns: Array.from({ length: 12 }, (_, index) => ({ turnIndex: index + 1, turnKind: 'base', baseSequenceNo: index + 1,
    questionText: `Pregunta ${index + 1}: ¿qué medidas tomará la empresa?`, transcript: `Respuesta ${index + 1}: Hemos activado nuestros protocolos y comunicaremos los avances con transparencia.`,
    evaluation: { impact: 'positivo', pertinenceStatus: 'responde', briefObservation: `Observación ${index + 1}: La respuesta es directa.`, redLineRisk: 'ninguno', controlTechnique: 'ninguna' } })),
};

test('history retries a missing endpoint and downloads with the selected spokesperson metadata on older APIs', async ({ page }) => {
  let retry = false;
  await page.route('**/api/clients/client-1/spokespersons/person-1/reports?page=1', route => retry
    ? route.fulfill({ json: { page: 1, total: 1, totalPages: 1, items: [{ sessionId: 'test-session', scenarioTitle: 'Conferencia',
      startedAt: '2026-12-14T01:30:00Z', completedAt: '2026-12-15T12:00:00Z', reportGeneratedAt: '2026-12-16T12:00:00Z', overallScore: 76 }] } })
    : route.fulfill({ status: 404, json: { detail: 'Not Found' } }));
  await page.route('**/api/sessions/test-session/report', route => route.fulfill({ json: {
    ...report, spokespersonName: undefined, sessionStartedAt: undefined, sessionCompletedAt: undefined,
  } }));
  await page.goto('/?history');
  await expect(page.getByRole('alert')).toContainText('Not Found');
  retry = true;
  await page.getByRole('button', { name: 'Reintentar' }).click();
  await expect(page.getByRole('cell', { name: '13-12-2026' })).toBeVisible();
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar PDF' }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('reporte-voxready-2026-12-13-Ana-Torres.pdf');
  expect(await download.failure()).toBeNull();
});

test('downloads the report from the same HTML including every section and handles errors', async ({ page }, testInfo) => {
  await page.addInitScript(() => {
    const observer = new MutationObserver(() => {
      const sections = document.querySelectorAll('[data-pdf-section]');
      if (sections.length === 5) window.__reportExportText = Array.from(sections, item => item.textContent).join(' ');
    });
    observer.observe(document, { childList: true, subtree: true });
  });
  await page.route('**/api/sessions/test-session/report', async route => {
    expect(route.request().headers().authorization).toBe('Bearer test-token');
    await route.fulfill({ json: report });
  });
  await page.goto('/');
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar PDF' }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('reporte-voxready-2026-12-08-María-Pérez.pdf');
  const htmlText = await page.evaluate(() => window.__reportExportText);
  for (const expected of ['Síntesis y recomendaciones', 'Métricas de comunicación', 'Evaluación de contenidos', 'Respuestas y transcripción', 'Pregunta 1:', 'Pregunta 12:']) {
    expect(htmlText).toContain(expected);
  }
  const output = testInfo.outputPath('report.pdf');
  await download.saveAs(output);
  const pdf = await readFile(output);
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-');
  expect(pdf.includes(Buffer.from('Pregunta'))).toBe(true);
  expect(await download.failure()).toBeNull();
  await expect(page.getByRole('button', { name: 'Descargar PDF' })).toBeEnabled();
  await page.unrouteAll();
  await page.route('**/api/sessions/test-session/report', route => route.fulfill({ status: 403, json: { detail: 'No autorizado' } }));
  await page.getByRole('button', { name: 'Descargar PDF' }).click();
  await expect(page.getByRole('alert')).toContainText('No autorizado');
});

test('downloads a report with missing metrics and partial turn data', async ({ page }, testInfo) => {
  const partial = { ...report, metrics: {}, dialogueTurns: [{ turnIndex: 1, turnKind: 'base', baseSequenceNo: 1,
    questionText: 'Pregunta sin métricas', transcript: 'Respuesta disponible.', voiceMetrics: {}, visionMetrics: {} }] };
  await page.route('**/api/sessions/test-session/report', route => route.fulfill({ json: partial }));
  await page.goto('/');
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar PDF' }).click();
  const download = await downloadPromise;
  await download.saveAs(testInfo.outputPath('partial.pdf'));
  expect(await download.failure()).toBeNull();
});

test('keeps long answers when they span multiple pages', async ({ page }, testInfo) => {
  const longText = Array.from({ length: 250 }, (_, i) => `Palabra${i} mensaje de prueba.`).join(' ');
  const longReport = { ...report, dialogueTurns: [{ turnIndex: 1, turnKind: 'base', baseSequenceNo: 1, questionText: 'Pregunta extensa', transcript: longText }] };
  await page.addInitScript(() => {
    const observer = new MutationObserver(() => {
      const turn = document.querySelector('.report-export-turn');
      if (turn) window.__longAnswer = turn.textContent;
    });
    observer.observe(document, { childList: true, subtree: true });
  });
  await page.route('**/api/sessions/test-session/report', route => route.fulfill({ json: longReport }));
  await page.goto('/');
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar PDF' }).click();
  const download = await downloadPromise;
  const output = testInfo.outputPath('long.pdf');
  await download.saveAs(output);
  expect((await readFile(output)).includes(Buffer.from('Palabra249'))).toBe(true);
  expect(await download.failure()).toBeNull();
  const htmlText = await page.evaluate(() => window.__longAnswer);
  expect(htmlText).toContain('Palabra0');
  expect(htmlText).toContain('Palabra249');
});
