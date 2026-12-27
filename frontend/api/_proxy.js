const https = require('node:https');
const { URL } = require('node:url');

function apiOrigin() {
  const raw = process.env.API_ORIGIN || 'https://okoktinent.duckdns.org';
  const url = new URL(raw);
  // Le certificat Let’s Encrypt est émis pour ce nom, pas pour l’adresse IP.
  if (url.hostname === '13.61.200.36') url.hostname = 'okoktinent.duckdns.org';
  return url.origin;
}

const TARGET = apiOrigin();
const HOP_BY_HOP = new Set([
  'connection',
  'keep-alive',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailers',
  'transfer-encoding',
  'upgrade',
  'host',
  'content-length',
]);

function readBody(req) {
  if (req.body !== undefined && req.body !== null) {
    if (Buffer.isBuffer(req.body)) return Promise.resolve(req.body);
    if (typeof req.body === 'string') return Promise.resolve(Buffer.from(req.body));
    return Promise.resolve(Buffer.from(JSON.stringify(req.body)));
  }
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function proxy(req, res, targetPath, search) {
  const incoming = new URL(req.url, 'http://localhost');
  const query = search !== undefined ? search : incoming.search;
  const dest = new URL(targetPath + query, TARGET);

  const headers = {};
  for (const [key, value] of Object.entries(req.headers)) {
    if (!value || HOP_BY_HOP.has(key.toLowerCase())) continue;
    headers[key] = value;
  }
  headers.host = dest.host;

  const send = (body) => {
    const upstream = https.request(
      dest,
      {
        method: req.method,
        headers,
        rejectUnauthorized: true,
      },
      (up) => {
        res.statusCode = up.statusCode || 502;
        for (const [key, value] of Object.entries(up.headers)) {
          if (!value || HOP_BY_HOP.has(key.toLowerCase())) continue;
          res.setHeader(key, value);
        }
        up.pipe(res);
      },
    );
    upstream.on('error', () => {
      res.statusCode = 502;
      res.setHeader('Content-Type', 'application/json; charset=utf-8');
      res.end(JSON.stringify({ detail: 'API indisponible.' }));
    });
    if (body && body.length) upstream.write(body);
    upstream.end();
  };

  if (req.method === 'GET' || req.method === 'HEAD' || req.method === 'OPTIONS') {
    send();
    return;
  }

  readBody(req).then(send).catch(() => {
    res.statusCode = 400;
    res.end();
  });
}

module.exports = { proxy };
