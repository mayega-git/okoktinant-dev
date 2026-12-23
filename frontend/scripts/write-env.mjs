import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const envFile = path.join(root, '.env');
const appKeyFile = path.join(root, 'src', 'environments', 'app-key.ts');

function loadDotEnv() {
  if (!fs.existsSync(envFile)) return;
  for (const raw of fs.readFileSync(envFile, 'utf8').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq < 0) continue;
    const key = line.slice(0, eq).trim();
    let value = line.slice(eq + 1).trim();
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    if (!(key in process.env) || process.env[key] === '') process.env[key] = value;
  }
}

function readExistingAppKey() {
  if (!fs.existsSync(appKeyFile)) return '';
  const match = fs.readFileSync(appKeyFile, 'utf8').match(/APP_KEY\s*=\s*['"]([^'"]*)['"]/);
  return match?.[1] ?? '';
}

loadDotEnv();

const appKey = (process.env.APP_KEY || process.env.FRONTEND_APP_KEY || readExistingAppKey()).trim();
const apiBase = (process.env.API_BASE || '/api/v1').trim();

if (!appKey) {
  console.error('APP_KEY manquante. Créez frontend/.env ou ajoutez APP_KEY dans les variables Vercel.');
  process.exit(1);
}

const contents = `/** Généré par scripts/write-env.mjs. Ne pas committer. */
export const APP_KEY = ${JSON.stringify(appKey)};
export const API_BASE = ${JSON.stringify(apiBase)};
`;

fs.writeFileSync(appKeyFile, contents, 'utf8');
console.log(`Environnement écrit : API_BASE=${apiBase}`);
