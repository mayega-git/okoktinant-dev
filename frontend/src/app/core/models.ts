export type UserRole = 'CLIENT' | 'FOURNISSEUR' | 'LIVREUR' | 'ADMIN' | 'SUPERVISEUR';
export type Lang = 'fr' | 'en';

export interface CursorPage<T> {
  data: T[];
  pagination: { next_cursor: string | null; has_more: boolean };
}

export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance?: string;
  errors?: Array<{ field: string; code: string; message: string }>;
}

export interface AuthTokens {
  accessToken: string;
  refreshToken: string;
  expiresIn: number;
  role: UserRole;
  doitChangerMdp: boolean;
}

export interface UserProfile {
  id_utilisateur: string;
  role: UserRole;
  nom: string;
  prenom: string;
  telephone: string;
  email: string | null;
  adresse: string;
  statut_compte: 'NON_ACTIVE' | 'ACTIF' | 'SUSPENDU' | 'SUPPRIME';
  langue_preferee: Lang;
  doit_changer_mdp: boolean;
  date_inscription: string;
  date_consentement?: string | null;
  version_politique?: string;
}

export interface Accompagnement {
  id_accompagnement: string;
  nom: string;
  poids_net_g: number;
  actif: boolean;
}

export interface Supplement {
  id_supplement: string;
  nom: string;
  unite: string;
  prix_fcfa: string;
  qte_max_par_plat: number;
}

export interface Menu {
  id_menu: string;
  nom: string;
  categorie: string;
  description: string;
  image_url: string;
  statut: string;
  accompagnements: Accompagnement[];
  supplements: Supplement[];
}

export interface Produit {
  id_produit: string;
  menu: string;
  menu_nom: string;
  categorie: string;
  fournisseur: string;
  id_fournisseur?: string;
  nom: string;
  prix_fcfa: string;
  poids_net_g: number;
  unite_vente: string;
  composition: string;
  allergenes: string;
  image_url?: string;
  stock_disponible: number;
  stock_reserve: number;
  stock_seuil_critique: number;
  statut_publication: 'BROUILLON' | 'PUBLIE' | 'INDISPONIBLE' | 'RETIRE';
  version: number;
  accompagnements?: Accompagnement[];
  supplements?: Supplement[];
}

export type IaContexte = 'product' | 'cart' | 'home' | 'chat';

export interface IaSuggestion {
  idProduit: string;
  type: 'produit' | 'accompagnement' | 'supplement';
  score?: number;
  motif?: string;
}

export interface IaRecommandations {
  items: IaSuggestion[];
  strategie: string;
}

export interface Promotion {
  id_offre: string;
  nom: string;
  type_reduction: string;
  valeur: string;
  date_debut: string;
  date_fin: string;
  statut: string;
}

export interface LignePanier {
  id_ligne_panier: string;
  produit: string;
  nom_produit: string;
  prix_fcfa: string;
  image_url?: string;
  accompagnement: string | null;
  nom_accompagnement: string;
  quantite: number;
  supplements_json: Array<{ id_supplement: string; quantite: number }>;
}

export interface Panier {
  id_panier: string;
  jeton_visiteur: string;
  lignes: LignePanier[];
}

/** Quantité maximale par article, alignée sur QUANTITE_MAX_PAR_ARTICLE côté boutique. */
export const QUANTITE_MAX_PAR_ARTICLE = 20;

export interface Commande {
  id_commande: string;
  reference: string;
  /** Jeton du lien de suivi : présent seulement dans la réponse de création de la commande. */
  jeton_suivi?: string;
  id_creneau_ref: string;
  id_zone_ref: string | null;
  mode_remise: 'LIVRAISON' | 'RETRAIT';
  canal_vente: 'EN_LIGNE' | 'VENTE_DIRECTE';
  montant_produits: string;
  frais_livraison: string;
  montant_remise: string;
  montant_total: string;
  statut_commande: string;
  expire_reservation_a: string;
  date_commande: string;
  nom_destinataire?: string;
  tel_destinataire?: string;
  adresse_livraison?: string;
  repere_livraison?: string;
  nb_articles?: number;
  nom_visiteur?: string;
  tel_visiteur?: string;
  lignes?: Array<{
    id_ligne_commande: string;
    produit: string;
    nom_produit_snapshot: string;
    prix_unitaire_snapshot: string;
    nom_accomp_snapshot: string;
    quantite: number;
    sous_total: string;
    supplements: Array<{ nom_supp_snapshot: string; quantite: number; sous_total: string }>;
  }>;
  historiques?: Array<{ ancien_statut: string; nouveau_statut: string; horodatage: string }>;
}

export interface Zone {
  id_zone: string;
  nom_zone: string;
  tarif_fcfa: string;
  duree_max_min: number;
  max_arrets_autorises: number;
  active: boolean;
}

export interface Creneau {
  id_creneau: string;
  jour_semaine: number | null;
  date_specifique: string | null;
  heure_debut: string;
  heure_fin: string;
  capacite_max: number;
  reservations_actuelles: number;
  places_restantes: number;
  /** Faux une fois l'heure limite de commande passée (heure du serveur). */
  ouvert_a_la_commande?: boolean;
  statut_creneau: string;
}

export interface Livraison {
  id_livraison: string;
  id_commande_ref: string;
  reference_commande: string;
  livreur: string | null;
  creneau: string;
  zone: string;
  nom_zone?: string;
  date_livraison: string;
  heure_prise_en_charge: string | null;
  heure_remise: string | null;
  statut_livraison: string;
  frais_livraison: string;
  nom_destinataire?: string;
  tel_destinataire?: string;
  adresse_livraison?: string;
  repere_livraison?: string;
  nb_articles?: number;
  adresse?: string;
  quartier?: string;
  distance_km?: number;
  nb_plats?: number;
  ordre_tournee?: number;
  position?: { lat: string; lon: string } | null;
}

export interface SuiviLivraison {
  id_livraison: string | null;
  id_commande_ref?: string;
  id_commande?: string;
  reference_commande?: string;
  reference?: string;
  statut_livraison?: string;
  statut_commande?: string;
  frais_livraison?: string;
  heure_prise_en_charge: string | null;
  heure_remise: string | null;
  position: { lat: string; lon: string } | null;
  carteDisponible: boolean;
}

export interface Paiement {
  id_paiement: string;
  id_commande_ref: string;
  reference_transaction: string;
  montant_fcfa: string;
  devise: string;
  mode_paiement: string;
  operateur: string;
  statut_paiement: string;
  reference_operateur: string;
  motif_echec: string;
  date_paiement: string;
}

export interface NotificationItem {
  id_notification: string;
  code_evenement: string;
  canal: string;
  langue_utilisee: string;
  contenu_rendu: string;
  statut_envoi: string;
  est_lue: boolean;
  date_creation: string;
}

export interface Avis {
  id_avis: string;
  produit: string;
  produit_nom?: string;
  commande?: string;
  note: number;
  commentaire: string;
  statut_moderation: string;
  date_publication: string;
  auteur_nom?: string;
  auteur?: string;
}

export interface AvisSummary {
  moyenne: number | null;
  nombre_avis: number;
}

export interface Incident {
  id_incident: string;
  livraison: string;
  reference_commande: string;
  type_incident: string;
  description: string;
  decision_admin: string;
  commentaire_admin: string;
  repas_isole: boolean;
  date_signalement: string;
}

export interface LivreurMe {
  id_livreur: string;
  id_utilisateur_ref: string;
  zone_principale: string;
  nom_zone: string;
  nom: string;
  prenom: string;
  telephone: string;
  vehicule: string;
  plaque_immatriculation: string;
  disponibilite: boolean;
  statut: string;
}

export interface AdminDashboard {
  date: string;
  chiffre_affaires_jour_fcfa: string;
  chiffre_affaires_periode_fcfa: string;
  commandes_par_statut: Record<string, number>;
  produits_stock_bas: Produit[];
  livraisons_en_cours: number;
  incidents_ouverts: number;
  dernieres_commandes: Commande[];
}

export interface FournisseurDashboard {
  chiffre_affaires_fcfa: string;
  commandes_par_statut: Record<string, number>;
  produits_stock_bas: Produit[];
  dernieres_commandes: Commande[];
}

export interface SessionState {
  tokens: AuthTokens | null;
  profile: UserProfile | null;
}
