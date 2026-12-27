import { hasLabel, labelOf } from './labels';

const FIELD_LABELS: Record<string, string> = {
  telephone: 'Téléphone',
  motDePasse: 'Mot de passe',
  nouveauMotDePasse: 'Nouveau mot de passe',
  ancienMotDePasse: 'Mot de passe actuel',
  motDePasseActuel: 'Mot de passe actuel',
  confirmationMotDePasse: 'Confirmation du mot de passe',
  email: 'E-mail',
  nom: 'Nom',
  prenom: 'Prénom',
  adresse: 'Adresse',
  adresseLivraison: 'Adresse de livraison',
  codeOtp: 'Code',
  description: 'Description',
  prixFcfa: 'Prix',
  prix_fcfa: 'Prix',
  poidsNetG: 'Poids net',
  poids_net_g: 'Poids net',
  quantiteStock: 'Stock',
  quantite: 'Quantité',
  note: 'Note',
  commentaire: 'Commentaire',
  motif: 'Motif',
  motifAnnulation: "Motif d'annulation",
  nomZone: 'Nom de la zone',
  fraisLivraisonFcfa: 'Frais de livraison',
  nomEtablissement: "Nom de l'établissement",
  nomDestinataire: 'Nom du destinataire',
  telephoneDestinataire: 'Téléphone du destinataire',
  telDestinataire: 'Téléphone du destinataire',
  nomVisiteur: 'Nom',
  telVisiteur: 'Téléphone',
  repereLivraison: 'Repère',
  idCreneau: 'Créneau',
  idZone: 'Zone',
  idAccomp: 'Accompagnement',
  idAccompagnement: 'Accompagnement',
  modeRemise: 'Mode de remise',
  canalVente: 'Canal de vente',
  operateur: 'Moyen de paiement',
  montantFcfa: 'Montant',
  valeurReduction: 'Valeur de la réduction',
  typeReduction: 'Type de réduction',
  dateDebut: 'Date de début',
  dateFin: 'Date de fin',
  heureDebut: 'Heure de début',
  heureFin: 'Heure de fin',
  typeIncident: "Type d'incident",
  tempArriveeC: 'Température',
  codePin: 'Code PIN',
  pin: 'Code PIN',
  latitude: 'Latitude',
  longitude: 'Longitude',
  photo: 'Photo',
  image: 'Photo',
  fichier: 'Fichier',
  role: 'Rôle',
  categorie: 'Catégorie',
  menuId: 'Menu',
  produitId: 'Produit',
  idProduit: 'Produit',
  idMenu: 'Menu',
  zoneId: 'Zone',
  creneauId: 'Créneau',
  items: 'Articles',
  supplements: 'Suppléments',
  accompagnement: 'Accompagnement',
};

const NETWORK = 'Connexion impossible. Vérifiez votre accès à Internet puis réessayez.';
const SERVER = 'Le serveur a rencontré un problème. Réessayez dans un instant.';
const UNAVAILABLE = 'Le service est momentanément indisponible. Réessayez dans quelques minutes.';
const SESSION = 'Votre session a expiré. Reconnectez-vous.';
const INVALID_FORM = 'Certaines informations sont invalides. Vérifiez le formulaire.';

interface FieldError {
  field?: string;
  message?: string;
}

interface Problem {
  detail?: string;
  title?: string;
  errors?: FieldError[];
}

interface HttpLike {
  status?: number;
  message?: string;
  detail?: string;
  url?: string | null;
  error?: unknown;
  headers?: { get(name: string): string | null };
}

function fieldLabel(field: string): string {
  const last = field.split('.').filter((p) => !/^\d+$/.test(p)).pop() || field;
  if (FIELD_LABELS[last]) return FIELD_LABELS[last];
  const words = last.replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function waitText(seconds: number | null): string {
  if (!seconds || seconds <= 0) return 'quelques instants';
  if (seconds < 60) return `${seconds} secondes`;
  const min = Math.ceil(seconds / 60);
  return min === 1 ? '1 minute' : `${min} minutes`;
}

function status(label: string): string {
  return `« ${labelOf(label).toLowerCase()} »`;
}

/** Réécrit en clair les messages techniques renvoyés par l'API. */
const REWRITES: Array<[RegExp, string | ((m: RegExpMatchArray) => string)]> = [
  [/^Identifiants invalides/i, 'Numéro de téléphone ou mot de passe incorrect.'],
  [/^Identifiants provisoires expirés/i, 'Vos identifiants provisoires ont expiré (72 h). Demandez-en de nouveaux à un administrateur.'],
  [/compte NON_ACTIVE/i, "Votre compte n'est pas encore activé. Saisissez le code reçu par e-mail."],
  [/compte SUSPENDU/i, "Votre compte est suspendu. Contactez l'équipe okok."],
  [/compte SUPPRIME/i, 'Ce compte a été supprimé.'],
  [/^Compte temporairement bloqué/i, 'Trop de tentatives de connexion : votre compte est bloqué temporairement.'],
  [/^Trop d'échecs de connexion/i, 'Trop de tentatives de connexion. Réessayez dans 15 minutes.'],
  [/^(Session|Jeton|Type de jeton)/i, SESSION],
  [/^Authentification requise|informations d'authentification n'ont pas été fournies/i, 'Connectez-vous pour continuer.'],
  [/Clé d'application/i, "L'application n'arrive pas à s'identifier auprès du serveur. Rechargez la page ; si le problème continue, prévenez l'équipe okok."],
  [/^Limite de débit atteinte/i, 'Trop de demandes en peu de temps.'],
  [/^Erreur interne inattendue/i, SERVER],
  [/^Validation métier ou format invalide|^Paramètre ou format invalide/i, INVALID_FORM],
  [/^Accès refusé\.?$/i, "Vous n'avez pas accès à cette action."],
  [/^Compte déjà créé mais non activé/i, 'Ce numéro a déjà un compte non activé. Connectez-vous pour recevoir un nouveau code, ou validez le code reçu par e-mail.'],
  [/^Code OTP absent ou expiré/i, 'Code expiré ou incorrect. Demandez un nouveau code.'],
  [/^Code OTP déjà consommé/i, 'Ce code a déjà été utilisé. Connectez-vous.'],
  [/^Veuillez patienter 60 secondes/i, 'Un code vient déjà de partir. Patientez 60 secondes avant de redemander.'],
  [/^Mot de passe de confirmation incorrect/i, 'Mot de passe incorrect.'],
  [/^Action bloquée 15 minutes|^3 mots de passe incorrects/i, 'Trois mots de passe erronés : cette action est bloquée 15 minutes.'],
  [/Idempotency-Key requis/i, 'La demande est incomplète. Rechargez la page puis réessayez.'],
  [/^Paiement déjà initié/i, 'Ce paiement est déjà en cours de traitement.'],
  [/^Commande déjà créée/i, 'Cette commande a déjà été enregistrée.'],
  [/^Réservation de commande expirée/i, 'Le délai de 15 minutes pour payer est dépassé. Repassez la commande depuis le panier.'],
  [/^Opérateur invalide/i, 'Choisissez un moyen de paiement.'],
  [/^Passerelle de paiement/i, 'Le service de paiement est momentanément indisponible. Réessayez dans quelques minutes.'],
  [/^Boutique injoignable/i, 'Le paiement en espèces est momentanément impossible. Réessayez ou payez par mobile money.'],
  [/^Commande non payable au statut (\w+)/i, (m) => `Cette commande ne peut plus être payée (statut ${status(m[1])}).`],
  [/^Commande non annulable au statut (\w+)/i, (m) => `Cette commande ne peut plus être annulée (statut ${status(m[1])}).`],
  [/^Impossible de confirmer le paiement : commande (\w+)/i, (m) => `Paiement impossible à confirmer : la commande est ${status(m[1])}.`],
  [/^Transition impossible de (\w+) vers (\w+)/i, (m) => `Impossible de passer de ${status(m[1])} à ${status(m[2])}.`],
  [/^Transition interne refusée depuis (\w+)/i, (m) => `Changement de statut impossible depuis ${status(m[1])}.`],
  [/^Clôture impossible au statut (\w+)/i, (m) => `La livraison ne peut pas être clôturée (statut ${status(m[1])}).`],
  [/^Course non annulable au statut (\w+)/i, (m) => `Cette course ne peut plus être annulée (statut ${status(m[1])}).`],
  [/^Remboursement impossible au statut (\w+)/i, (m) => `Remboursement impossible : le paiement est ${status(m[1])}.`],
  [/^Remboursement d[eé]j[aà] clos \((\w+)\)/i, (m) => `Ce remboursement est déjà clos (${status(m[1])}).`],
  [/^Transaction déjà finalisée \((\w+)\)/i, (m) => `Ce paiement est déjà finalisé (${status(m[1])}).`],
  [/^Promotion (\w+) : modification impossible/i, (m) => `Cette promotion est ${status(m[1])} : elle ne peut plus être modifiée.`],
  [/^Une seule course active/i, 'Vous avez déjà une course en cours. Terminez-la avant d’en accepter une autre.'],
  [/^Course non assignée/i, 'Cette course est assignée à un autre livreur.'],
  [/^Course inactive/i, "Cette course n'est plus active."],
  [/^Cette course a déjà été acceptée/i, 'Un autre livreur a déjà pris cette course.'],
  [/^Livreur suspendu ou indisponible/i, 'Passez en « disponible » (ou contactez un administrateur si votre compte est suspendu).'],
  [/^Coordonnées GPS hors bornes|^latitude/i, 'Position GPS invalide. Réactivez la localisation puis réessayez.'],
  [/^Nombre maximal d'essais PIN/i, 'Cinq codes PIN erronés : la remise est bloquée 15 minutes.'],
  [/^Non-conformité chaîne du chaud/i, 'Température ou scellé non conforme : le repas est isolé et ne peut pas être remis.'],
  [/tempArriveeC/i, 'Indiquez la température du repas à l’arrivée (60 °C minimum).'],
  [/^Seul un achat livré vérifié/i, 'Vous pourrez noter cet okok une fois votre commande livrée.'],
  [/^Capacité maximale du créneau/i, 'Ce créneau est complet. Choisissez-en un autre.'],
  [/^Commandes fermées ou créneau indisponible/i, 'Les commandes sont fermées pour ce créneau. Choisissez-en un autre.'],
  [/^Chevauchement détecté/i, 'Ce créneau chevauche un créneau déjà actif.'],
  [/^Plage dateDebut\/dateFin invalide/i, 'La date de fin doit être après la date de début.'],
  [/^Une promotion cible des produits OU des menus/i, 'Une promotion cible soit des produits, soit des menus, pas les deux.'],
  [/^Modification concurrente/i, 'Ce produit vient d’être modifié ailleurs. Rechargez la page puis réessayez.'],
  [/^Produit indisponible ou stock insuffisant/i, 'Ce plat est épuisé ou le stock est insuffisant.'],
  [/^Quantité cumulée supérieure au stock/i, 'Vous avez déjà le maximum disponible de cet okok dans votre panier.'],
  [/^Stock disponible insuffisant/i, 'Stock insuffisant pour cette quantité.'],
  [/^Nom et téléphone du destinataire requis/i, 'Indiquez le nom et le téléphone de la personne qui reçoit la commande.'],
  [/^Le panier est vide/i, 'Votre panier est vide.'],
  [/(\w+ )?invalide \((YYYY-MM-DD|ISO 8601|date ISO 8601)[^)]*\)/i, 'Date invalide.'],
  [/Format d'heure invalide/i, 'Heure invalide (format HH:MM).'],
  [/Le champ '(\w+)' est requis/i, (m) => `${fieldLabel(m[1])} : information manquante.`],
  [/Le champ '(\w+)' doit être un UUID/i, () => 'Élément introuvable. Rechargez la page puis réessayez.'],
  [/^Le champ '(\w+)' doit être (.+)$/i, (m) => `${fieldLabel(m[1])} : doit être ${m[2]}`],
];

/** Retire les références internes (UC-xx, EF-xx, UUID) et traduit les statuts restants. */
function tidy(text: string): string {
  let out = text
    .replace(/\s*\((?:UC|EF|ENF|EX)-[\w/ -]+\)/g, '')
    .replace(/\s*[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi, '')
    .replace(/\b[A-Z][A-Z_]{3,}\b/g, (tok) => (hasLabel(tok) ? labelOf(tok).toLowerCase() : tok))
    .replace(/\s+([.,;:])/g, '$1')
    .trim();
  if (out && !/[.!?»)]$/.test(out)) out += '.';
  return out;
}

function humanize(text: string): string {
  const raw = text.trim();
  for (const [re, rep] of REWRITES) {
    const m = raw.match(re);
    if (m) return typeof rep === 'string' ? rep : rep(m);
  }
  return tidy(raw);
}

function fieldMessage(text: string): string {
  let m: RegExpMatchArray | null;
  if (/numéro de téléphone invalide/i.test(text)) return 'numéro invalide (exemple : 690 00 01 11).';
  if (/ne correspondent pas/i.test(text)) return 'les mots de passe ne correspondent pas.';
  if (/différent de l'ancien/i.test(text)) return "doit être différent de l'ancien.";
  if (/ne peut (pas )?être vide|est obligatoire|ne peut (pas )?être nul|est requis/i.test(text)) return 'à renseigner.';
  if ((m = text.match(/au plus (\d+) caract/i))) return `${m[1]} caractères maximum.`;
  if ((m = text.match(/au moins (\d+) caract/i))) return `${m[1]} caractères minimum.`;
  if ((m = text.match(/inférieure? ou égale? à (-?[\d.,]+)/i))) return `${m[1]} maximum.`;
  if ((m = text.match(/supérieure? ou égale? à (-?[\d.,]+)/i))) return `${m[1]} minimum.`;
  if (/adresse e-?mail/i.test(text)) return 'adresse e-mail invalide.';
  if (/nombre|entier|decimal|décimal/i.test(text)) return 'un nombre est attendu.';
  if (/choix valide|n'est pas un choix/i.test(text)) return 'choix invalide.';
  if (/(format|date).*(invalide|incorrect)/i.test(text)) return 'format invalide.';
  if (/existe déjà|already exists/i.test(text)) return 'déjà utilisé.';
  const out = humanize(text);
  return out.charAt(0).toLowerCase() + out.slice(1);
}

function byStatus(code: number | undefined, retryAfter: number | null, onLogin: boolean): string {
  switch (code) {
    case 0:
      return NETWORK;
    case 400:
      return 'Demande invalide. Vérifiez les informations saisies.';
    case 401:
      return onLogin ? 'Numéro de téléphone ou mot de passe incorrect.' : 'Connectez-vous pour continuer.';
    case 403:
      return "Vous n'avez pas accès à cette action.";
    case 404:
      return "Élément introuvable : il a peut-être été supprimé.";
    case 409:
      return 'Action impossible : la situation a changé entre-temps. Rechargez la page.';
    case 413:
      return 'Fichier trop volumineux.';
    case 415:
      return 'Format de fichier non accepté.';
    case 422:
      return INVALID_FORM;
    case 429:
      return `Trop de demandes. Réessayez dans ${waitText(retryAfter)}.`;
    case 502:
    case 503:
    case 504:
      return UNAVAILABLE;
    default:
      return code && code >= 500 ? SERVER : 'Une erreur est survenue. Réessayez.';
  }
}

function isGeneric(msg: string): boolean {
  return msg === NETWORK || msg === SERVER || msg === UNAVAILABLE || msg.startsWith('Une erreur est survenue');
}

/**
 * Message clair à afficher pour une erreur.
 * `contexte` (ex. « Impossible de charger vos commandes. ») précède les messages génériques
 * (réseau, serveur) pour dire à l'utilisateur ce qui a échoué.
 */
export function detailOf(err: unknown, contexte?: string): string {
  const msg = resolve(err);
  return contexte && isGeneric(msg) ? `${contexte} ${msg}` : msg;
}

function resolve(err: unknown): string {
  if (typeof err === 'string') return humanize(err);
  if (!err || typeof err !== 'object') return 'Une erreur est survenue. Réessayez.';

  const e = err as HttpLike;
  const isHttp = typeof e.status === 'number';
  const retryRaw = e.headers?.get?.('Retry-After');
  const retryAfter = retryRaw ? Number(retryRaw) || null : null;
  const onLogin = !!e.url && /\/auth\/login/.test(e.url);

  if (isHttp && e.status === 0) return NETWORK;

  const body = e.error;
  if (body && typeof body === 'object' && !(body instanceof ProgressEvent) && !(body instanceof Blob)) {
    const p = body as Problem;
    const fields = (p.errors || []).filter((f) => f.message);
    if (fields.length) {
      return fields
        .slice(0, 2)
        .map((f) => (f.field && f.field !== 'non_field' ? `${fieldLabel(f.field)} : ${fieldMessage(f.message!)}` : humanize(f.message!)))
        .join(' ');
    }
    if (p.detail) {
      const text = humanize(p.detail);
      if (e.status === 429 && !/\d|réessayez/i.test(text)) return `${text} Réessayez dans ${waitText(retryAfter)}.`;
      return text;
    }
  }

  if (e.detail) return humanize(e.detail);
  if (isHttp) return byStatus(e.status, retryAfter, onLogin);
  if (e.message && !e.message.startsWith('Http failure')) return humanize(e.message);
  return 'Une erreur est survenue. Réessayez.';
}
