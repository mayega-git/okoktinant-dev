/**
 * Liens secrets de suivi (R32). Un visiteur non connecté ne retrouve sa commande qu'avec le jeton
 * remis à sa création ; la référence et le téléphone ne suffisent plus.
 * Les jetons restent sur cet appareil (localStorage), par commande.
 */
const CLE = 'okok_suivis';

export interface SuiviConnu {
  id: string;
  reference: string;
  jeton: string;
  date: string;
}

function lire(): Record<string, SuiviConnu> {
  try {
    const brut = JSON.parse(localStorage.getItem(CLE) || '{}') as Record<string, SuiviConnu>;
    return brut && typeof brut === 'object' ? brut : {};
  } catch {
    return {};
  }
}

export function memoriserSuivi(id: string, reference: string, jeton: string | undefined | null): void {
  if (!id || !jeton) return;
  const tous = lire();
  tous[id] = { id, reference: reference || tous[id]?.reference || '', jeton, date: tous[id]?.date || new Date().toISOString() };
  localStorage.setItem(CLE, JSON.stringify(tous));
}

export function jetonSuivi(id: string): string {
  return lire()[id]?.jeton || '';
}

export function suivisConnus(): SuiviConnu[] {
  return Object.values(lire()).sort((a, b) => b.date.localeCompare(a.date));
}

export function oublierSuivi(id: string): void {
  const tous = lire();
  delete tous[id];
  localStorage.setItem(CLE, JSON.stringify(tous));
}

/** Lien à conserver ou partager : le jeton est dans le fragment (#), jamais envoyé au serveur ni journalisé. */
export function lienSuivi(id: string): string {
  const jeton = jetonSuivi(id);
  return jeton ? `${location.origin}/suivi/${id}#${jeton}` : '';
}

/** Lit un lien collé (ou le fragment de l'adresse courante) : renvoie l'identifiant de commande et le jeton. */
export function analyserLienSuivi(texte: string): { id: string; jeton: string } | null {
  const m = /\/suivi\/([0-9a-fA-F-]{36})#([A-Za-z0-9_-]{20,})/.exec(texte.trim());
  return m ? { id: m[1], jeton: m[2] } : null;
}
