const LABELS: Record<string, string> = {
  EN_ATTENTE_PAIEMENT: 'En attente de paiement',
  CONFIRMEE: 'Confirmée',
  EN_PREPARATION: 'En préparation',
  PRETE: 'Prête',
  EN_LIVRAISON: 'En livraison',
  LIVREE: 'Livrée',
  ANNULEE: 'Annulée',

  EN_ATTENTE: 'En attente',
  PAYE: 'Payé',
  ECHOUE: 'Échoué',
  REMBOURSE: 'Remboursé',

  DISPONIBLE: 'Disponible',
  ASSIGNEE: 'Assignée',
  EN_COURS: 'En cours',
  INCIDENT: 'Incident',

  NON_ACTIVE: 'Non activé',
  ACTIF: 'Actif',
  INACTIF: 'Inactif',
  SUSPENDU: 'Suspendu',
  SUPPRIME: 'Supprimé',

  BROUILLON: 'Brouillon',
  PUBLIE: 'Publié',
  INDISPONIBLE: 'Indisponible',
  RETIRE: 'Retiré',

  APPROUVE: 'Approuvé',
  REJETE: 'Rejeté',
  ACTIVE: 'Active',
  EXPIREE: 'Expirée',
  COMPLETE: 'Complet',
  COMPLET: 'Complet',

  LIVRAISON: 'Livraison',
  RETRAIT: 'Retrait',
  EN_LIGNE: 'En ligne',
  VENTE_DIRECTE: 'Vente directe',

  MTN_MOMO: 'MTN MoMo',
  MOMO: 'MoMo',
  ORANGE_MONEY: 'Orange Money',
  ESPECES: 'Espèces',
  ESPECES_LIVRAISON: 'Espèces à la livraison',
  MOBILE_MONEY: 'Mobile money',
  SANDBOX: 'Sandbox',

  PLAT_CUISINE: 'Plat cuisiné',
  FEUILLES_CONDITIONNEES: 'Feuilles conditionnées',

  POURCENTAGE: 'Pourcentage',
  MONTANT: 'Montant fixe',
  MONTANT_FIXE: 'Montant fixe',

  CLIENT: 'Client',
  FOURNISSEUR: 'Fournisseur',
  LIVREUR: 'Livreur',
  ADMIN: 'Admin',
  SUPERVISEUR: 'Superviseur',

  RETARD: 'Retard',
  CLIENT_ABSENT: 'Client absent',
  COLIS_ENDOMMAGE: 'Colis endommagé',
  NON_CONFORMITE_CHAINE_CHAUD: 'Chaîne du chaud',
  CHAINE_CHAUD: 'Chaîne du chaud',
  ACCIDENT: 'Accident / panne',
  AUTRE: 'Autre',

  EN_ANALYSE: 'En analyse',
  REMPLACEMENT: 'Remplacement',
  REMBOURSEMENT: 'Remboursement',
  AVOIR: 'Avoir',
  CLOTURE: 'Clôture',
  SANS_SUITE: 'Sans suite',
};

export function hasLabel(value: string): boolean {
  return value in LABELS;
}

export function labelOf(value: string | null | undefined): string {
  if (!value) return '—';
  if (LABELS[value]) return LABELS[value];
  if (!/^[A-Z0-9_]+$/.test(value)) return value;
  const words = value.toLowerCase().replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
