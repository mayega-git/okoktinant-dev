/** Retire espaces, points, tirets et parenthèses saisis dans un numéro. */
export function cleanPhone(raw: string): string {
  return raw.replace(/[\s.\-()]/g, '');
}

/** Même règle que le serveur : 8 à 15 chiffres, + facultatif. */
export function isValidPhone(phone: string): boolean {
  return /^\+?[0-9]{8,15}$/.test(phone);
}

export const PHONE_HINT = 'Numéro de téléphone invalide. Exemple : 690 00 01 11.';

/** Format international camerounais : 6XXXXXXXX et 2376XXXXXXXX deviennent +2376XXXXXXXX. */
export function normalizePhone(raw: string): string {
  const tel = cleanPhone(raw);
  if (/^6\d{8}$/.test(tel)) return `+237${tel}`;
  if (/^2376\d{8}$/.test(tel)) return `+${tel}`;
  if (/^00237\d{9}$/.test(tel)) return `+${tel.slice(2)}`;
  return tel;
}
