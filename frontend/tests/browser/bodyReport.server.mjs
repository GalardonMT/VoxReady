import { build } from 'esbuild';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';

const { outputFiles } = await build({
  entryPoints: ['tests/browser/bodyReport.fixture.tsx'], outfile: 'fixture.js', bundle: true,
  write: false, platform: 'browser', format: 'iife', jsx: 'automatic',
  define: { 'process.env.NODE_ENV': '"development"',
    'process.env.NEXT_PUBLIC_API_URL': '"http://127.0.0.1:4319/v1"', 'process.env': '{}' },
  plugins: [{ name: 'local-fonts-only', setup(builder) {
    builder.onLoad({ filter: /[\\/]app[\\/]globals\.css$/ }, async args => ({
      contents: (await readFile(args.path, 'utf8')).replace(/^@import url\('https:\/\/fonts\.googleapis\.com[^\n]*\n/m, ''), loader: 'css',
    }));
  } }],
});
const js = outputFiles.find(file => file.path.endsWith('.js')).contents;
const css = outputFiles.find(file => file.path.endsWith('.css')).contents;
const server = createServer((request, response) => {
  if (request.url === '/fixture.js' || request.url === '/fixture.css') {
    response.writeHead(200, { 'Content-Type': request.url.endsWith('.js') ? 'text/javascript' : 'text/css' });
    response.end(request.url.endsWith('.js') ? js : css);
  } else if (request.url?.startsWith('/?') || request.url === '/') {
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    response.end('<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/fixture.css"></head><body><div id="root"></div><script src="/fixture.js"></script></body></html>');
  } else { response.writeHead(404); response.end('No test resource'); }
});
server.listen(4319, '127.0.0.1');
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close(() => process.exit(0)));
