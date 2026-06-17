const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const port = Number(process.env.PORT || 3000);
const publicDir = path.join(__dirname, 'public');
const dataDir = path.join(__dirname, 'data');

const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml; charset=utf-8'
};

function safeResolve(baseDir, requestPath) {
  const resolved = path.resolve(baseDir, `.${requestPath}`);
  return resolved.startsWith(baseDir) ? resolved : null;
}

function sendFile(response, filePath) {
  fs.readFile(filePath, (error, content) => {
    if (error) {
      response.writeHead(error.code === 'ENOENT' ? 404 : 500, { 'Content-Type': 'text/plain; charset=utf-8' });
      response.end(error.code === 'ENOENT' ? 'Súbor sa nenašiel.' : 'Chyba servera.');
      return;
    }

    const ext = path.extname(filePath);
    response.writeHead(200, { 'Content-Type': mimeTypes[ext] || 'application/octet-stream' });
    response.end(content);
  });
}

const server = http.createServer((request, response) => {
  const url = new URL(request.url, `http://${request.headers.host}`);

  if (url.pathname.startsWith('/data/')) {
    const filePath = safeResolve(dataDir, url.pathname.replace('/data', ''));
    if (!filePath) {
      response.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
      response.end('Zakázaná cesta.');
      return;
    }
    sendFile(response, filePath);
    return;
  }

  const pathname = url.pathname === '/' ? '/index.html' : url.pathname;
  const filePath = safeResolve(publicDir, pathname);
  if (!filePath) {
    response.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
    response.end('Zakázaná cesta.');
    return;
  }

  sendFile(response, filePath);
});

server.listen(port, () => {
  console.log(`Táborový dashboard beží na http://localhost:${port}`);
});
