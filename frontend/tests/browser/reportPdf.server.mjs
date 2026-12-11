import { build } from 'esbuild';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';

const { outputFiles } = await build({
  entryPoints: ['tests/browser/reportPdf.fixture.tsx'], outfile: 'fixture.js', bundle: true,
  write: false, platform: 'browser', format: 'iife', jsx: 'automatic',
  define: { 'process.env.NODE_ENV': '"development"', 'process.env.NEXT_PUBLIC_API_URL': 'window.location.origin', 'process.env': '{}' },
  plugins: [{ name: 'local-fonts-only', setup(builder) {
    builder.onLoad({ filter: /[\\/]app[\\/]globals\.css$/ }, async args => ({
      contents: (await readFile(args.path, 'utf8')).replace(/^@import url\('https:\/\/fonts\.googleapis\.com[^\n]*\n/m, ''), loader: 'css',
    }));
  } }],
});
const js = outputFiles.find(file => file.path.endsWith('.js')).contents;
const css = outputFiles.find(file => file.path.endsWith('.css')).contents;
const logo = await readFile('public/VoxReady_logo.png');
const server = createServer((request, response) => {
  const path = new URL(request.url, 'http://127.0.0.1:4321').pathname;
  if (path === '/fixture.js' || path === '/fixture.css') {
    response.writeHead(200, { 'Content-Type': path.endsWith('.js') ? 'text/javascript' : 'text/css' });
    response.end(path.endsWith('.js') ? js : css);
  } else if (path === '/VoxReady_logo.png') {
    response.writeHead(200, { 'Content-Type': 'image/png' }); response.end(logo);
  } else if (path === '/') {
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    response.end('<!doctype html><html lang="es"><head><meta charset="utf-8"><link rel="stylesheet" href="/fixture.css"></head><body><div id="root"></div><script src="/fixture.js"></script></body></html>');
  } else { response.writeHead(404); response.end(); }
});
server.listen(4321, '127.0.0.1');
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close(() => process.exit(0)));
