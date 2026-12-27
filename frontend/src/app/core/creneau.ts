import { Creneau } from './models';

/** jour_semaine suit datetime.weekday() : 0 = lundi, 1 = mardi, 3 = jeudi. */
const JOURS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'];

export function labelJour(jour: number | null | undefined, court = false): string {
  if (jour == null || jour < 0 || jour > 6) return '';
  return court ? JOURS[jour].slice(0, 3) + '.' : JOURS[jour];
}

export function labelCreneau(c: Creneau): string {
  const jour = c.date_specifique || labelJour(c.jour_semaine);
  return `${jour} ${c.heure_debut.slice(0, 5)}–${c.heure_fin.slice(0, 5)}`.trim();
}

export function indisponible(statut: string, stock: number): boolean {
  return statut !== 'PUBLIE' || stock <= 0;
}

export function motifIndispo(statut: string, stock: number): string {
  if (statut !== 'PUBLIE') return 'Indisponible';
  if (stock <= 0) return 'Épuisé';
  return '';
}
