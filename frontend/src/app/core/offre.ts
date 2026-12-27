/** Offre OkokTinent : uniquement l’okok sucré et l’okok salé, avec bâton ou manioc. */

export const MENUS_OKOK = ['Okok sucré', 'Okok salé'] as const;

export function normalise(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function estMenuAutorise(nom: string): boolean {
  const n = normalise(nom);
  return n === 'okok sucre' || n === 'okok sale';
}

export function menusPourSaisie<T extends { nom: string; statut?: string }>(menus: T[]): T[] {
  return menus.filter((m) => estMenuAutorise(m.nom) && m.statut !== 'RETIRE');
}

export function estAccompagnementAutorise(nom: string): boolean {
  const n = normalise(nom);
  return n.includes('baton') || n.includes('manioc');
}

export function estSupplementAutorise(nom: string): boolean {
  const n = normalise(nom);
  if (n.includes('plantain') || n.includes('frite') || n.includes('frit')) return false;
  return n.includes('sucre') || n.includes('baton') || n.includes('manioc');
}

export function commentaireVisible(value: string | null | undefined): string {
  const text = (value ?? '').trim();
  if (!text || text === 'None' || text === 'null' || text === 'undefined') return '';
  return text;
}

export function familleOkok(nom: string): 'sucre' | 'sale' | '' {
  const n = normalise(nom);
  if (n.includes('sale') || n.includes('naturel')) return 'sale';
  if (n.includes('sucre') || n.includes('sucré')) return 'sucre';
  return '';
}
