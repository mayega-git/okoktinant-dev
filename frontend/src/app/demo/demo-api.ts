import { Injectable } from '@angular/core';
import {
  AdminDashboard,
  Avis,
  AvisSummary,
  AuthTokens,
  Commande,
  Creneau,
  CursorPage,
  FournisseurDashboard,
  Incident,
  Livraison,
  LivreurMe,
  Menu,
  NotificationItem,
  Paiement,
  Panier,
  Produit,
  Promotion,
  SuiviLivraison,
  UserProfile,
  UserRole,
  Zone,
} from '../core/models';
import { uid } from '../core/money';
import {
  DEMO_PASSWORD,
  demoAvis,
  demoCommandes,
  demoCreneaux,
  demoLivraisons,
  demoMenus,
  demoNotifs,
  demoProduits,
  demoPromos,
  demoUsers,
  demoZones,
} from './demo-data';

function page<T>(data: T[]): CursorPage<T> {
  return { data, pagination: { next_cursor: null, has_more: false } };
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

@Injectable({ providedIn: 'root' })
export class DemoApi {
  users = clone(demoUsers);
  menus = clone(demoMenus);
  produits = clone(demoProduits);
  zones = clone(demoZones);
  creneaux = clone(demoCreneaux);
  promos = clone(demoPromos);
  commandes = clone(demoCommandes);
  livraisons = clone(demoLivraisons);
  avis = clone(demoAvis);
  notifs = clone(demoNotifs);
  panier: Panier = { id_panier: 'pan-demo', jeton_visiteur: 'visit-demo', lignes: [] };
  paiements: Paiement[] = [];
  incidents: Incident[] = [];
  pendingOtpPhone: string | null = null;
  livreurDisponible = true;
  activeLivraisonId: string | null = null;

  constructor() {
    this.restore();
  }

  login(telephone: string, motDePasse: string): AuthTokens {
    const user = this.users.find((u) => u.telephone === telephone);
    if (!user || motDePasse !== DEMO_PASSWORD) {
      throw { status: 401, detail: 'Identifiants incorrects.' };
    }
    return {
      accessToken: `demo-${user.role}`,
      refreshToken: `demo-refresh-${user.role}`,
      expiresIn: 900,
      role: user.role,
      doitChangerMdp: user.doit_changer_mdp,
    };
  }

  profileByRole(role: UserRole): UserProfile {
    return clone(this.users.find((u) => u.role === role) ?? this.users[0]);
  }

  profileByToken(token: string | null): UserProfile | null {
    if (!token?.startsWith('demo-') || token.startsWith('demo-refresh')) return null;
    const role = token.replace('demo-', '') as UserRole;
    return this.users.find((u) => u.role === role) ?? null;
  }

  register(payload: Partial<UserProfile> & { motDePasse?: string }): UserProfile {
    const user: UserProfile = {
      id_utilisateur: uid('u'),
      role: 'CLIENT',
      nom: payload.nom || 'Client',
      prenom: payload.prenom || '',
      telephone: payload.telephone || '',
      email: payload.email ?? null,
      adresse: payload.adresse || '',
      statut_compte: 'NON_ACTIVE',
      langue_preferee: 'fr',
      doit_changer_mdp: false,
      date_inscription: new Date().toISOString(),
    };
    this.users.push(user);
    this.pendingOtpPhone = user.telephone;
    this.persist();
    return clone(user);
  }

  verifyOtp(telephone: string, code: string): UserProfile {
    if (code !== '123456') throw { status: 422, detail: 'Code OTP incorrect. En démo, utilisez 123456.' };
    const user = this.users.find((u) => u.telephone === telephone);
    if (!user) throw { status: 404, detail: 'Compte introuvable.' };
    user.statut_compte = 'ACTIF';
    this.persist();
    return clone(user);
  }

  listMenus(inclureInactifs = false): CursorPage<Menu> {
    const data = inclureInactifs ? this.menus : this.menus.filter((m) => m.statut === 'ACTIF');
    return page(clone(data));
  }

  listProduits(categorie?: string, mine = false): CursorPage<Produit> {
    const data = this.produits.filter((p) => {
      if (p.statut_publication === 'RETIRE') return false;
      if (!mine && p.statut_publication !== 'PUBLIE' && p.statut_publication !== 'INDISPONIBLE') return false;
      return !categorie || p.categorie === categorie;
    });
    return page(clone(data));
  }

  getProduit(id: string): Produit {
    const p = this.produits.find((x) => x.id_produit === id && x.statut_publication !== 'RETIRE');
    if (!p) throw { status: 404, detail: 'Produit introuvable.' };
    const menu = this.menus.find((m) => m.id_menu === p.menu);
    return clone({
      ...p,
      id_fournisseur: p.id_fournisseur || p.fournisseur,
      accompagnements: menu?.accompagnements ?? [],
      supplements: menu?.supplements ?? [],
    });
  }

  saveProduit(input: Partial<Produit> & { idMenu?: string }): Produit {
    if (input.id_produit) {
      const current = this.produits.find((p) => p.id_produit === input.id_produit);
      if (!current) throw { status: 404, detail: 'Produit introuvable.' };
      Object.assign(current, input, { version: current.version + 1 });
      const image = (input as { imageUrl?: string }).imageUrl;
      if (image != null) current.image_url = image;
      current.statut_publication = current.stock_disponible > 0 ? 'PUBLIE' : 'INDISPONIBLE';
      this.persist();
      return clone(current);
    }
    const menu = this.menus.find((m) => m.id_menu === input.idMenu) ?? this.menus[0];
    const created: Produit = {
      id_produit: uid('p'),
      menu: menu.id_menu,
      menu_nom: menu.nom,
      categorie: menu.categorie,
      fournisseur: 'f-pichelle',
      nom: input.nom || menu.nom,
      prix_fcfa: String(input.prix_fcfa || '1500'),
      poids_net_g: Number(input.poids_net_g || 250),
      unite_vente: 'PLAT',
      composition: input.composition || '',
      allergenes: input.allergenes || '',
      stock_disponible: Number(input.stock_disponible || 0),
      stock_reserve: 0,
      stock_seuil_critique: 5,
      image_url: String((input as { imageUrl?: string }).imageUrl || input.image_url || ''),
      statut_publication: Number(input.stock_disponible || 0) > 0 ? 'PUBLIE' : 'INDISPONIBLE',
      version: 1,
    };
    this.produits.unshift(created);
    this.persist();
    return clone(created);
  }

  deleteProduit(id: string): void {
    const p = this.produits.find((x) => x.id_produit === id);
    if (p) p.statut_publication = 'RETIRE';
    this.persist();
  }

  getPanier(): Panier {
    return clone(this.panier);
  }

  addLigne(idProduit: string, quantite: number, idAccomp?: string, supplements: Array<{ id_supplement: string; quantite: number }> = []): Panier {
    const prod = this.getProduit(idProduit);
    if (prod.statut_publication !== 'PUBLIE' || prod.stock_disponible < quantite) {
      throw { status: 409, detail: 'Produit indisponible ou stock insuffisant.' };
    }
    const menu = this.menus.find((m) => m.id_menu === prod.menu);
    const accomp = menu?.accompagnements.find((a) => a.id_accompagnement === idAccomp);
    const existing = this.panier.lignes.find(
      (l) => l.produit === idProduit && (l.accompagnement || '') === (idAccomp || '') && JSON.stringify(l.supplements_json) === JSON.stringify(supplements),
    );
    if (existing) existing.quantite += quantite;
    else {
      this.panier.lignes.push({
        id_ligne_panier: uid('lp'),
        produit: idProduit,
        nom_produit: prod.nom,
        prix_fcfa: prod.prix_fcfa,
        accompagnement: idAccomp || null,
        nom_accompagnement: accomp?.nom || '',
        quantite,
        supplements_json: supplements,
      });
    }
    this.persist();
    return this.getPanier();
  }

  setQuantite(idLigne: string, quantite: number): Panier {
    const line = this.panier.lignes.find((l) => l.id_ligne_panier === idLigne);
    if (!line) throw { status: 404, detail: 'Ligne introuvable.' };
    if (quantite <= 0) this.panier.lignes = this.panier.lignes.filter((l) => l.id_ligne_panier !== idLigne);
    else line.quantite = quantite;
    this.persist();
    return this.getPanier();
  }

  removeLigne(idLigne: string): Panier {
    this.panier.lignes = this.panier.lignes.filter((l) => l.id_ligne_panier !== idLigne);
    this.persist();
    return this.getPanier();
  }

  createCommande(payload: {
    modeRemise: 'LIVRAISON' | 'RETRAIT';
    idCreneau: string;
    idZone?: string;
    nomVisiteur?: string;
    telVisiteur?: string;
    nomDestinataire?: string;
    telDestinataire?: string;
    adresseLivraison?: string;
    repereLivraison?: string;
    canalVente?: 'EN_LIGNE' | 'VENTE_DIRECTE';
  }): Commande {
    if (!this.panier.lignes.length) throw { status: 422, detail: 'Le panier est vide.' };
    const zone = this.zones.find((z) => z.id_zone === payload.idZone);
    const supplements = this.menus.flatMap((m) => m.supplements);
    const lineSupp = (ligne: Panier['lignes'][number]) =>
      (ligne.supplements_json || []).reduce((sum, s) => {
        const found = supplements.find((x) => x.id_supplement === s.id_supplement);
        return sum + Number(found?.prix_fcfa || 0) * s.quantite;
      }, 0);
    const produits = this.panier.lignes.reduce((sum, l) => sum + Number(l.prix_fcfa) * l.quantite + lineSupp(l), 0);
    const frais = payload.modeRemise === 'LIVRAISON' ? Number(zone?.tarif_fcfa || 0) : 0;
    const cmd: Commande = {
      id_commande: uid('cmd'),
      reference: `OKT-${Math.floor(1000 + Math.random() * 9000)}`,
      jeton_suivi: crypto.randomUUID().replace(/-/g, '') + crypto.randomUUID().replace(/-/g, ''),
      id_creneau_ref: payload.idCreneau,
      id_zone_ref: payload.idZone || null,
      mode_remise: payload.modeRemise,
      canal_vente: payload.canalVente || 'EN_LIGNE',
      montant_produits: String(produits),
      frais_livraison: String(frais),
      montant_remise: '0',
      montant_total: String(produits + frais),
      statut_commande: payload.canalVente === 'VENTE_DIRECTE' ? 'CONFIRMEE' : 'EN_ATTENTE_PAIEMENT',
      expire_reservation_a: new Date(Date.now() + 15 * 60_000).toISOString(),
      date_commande: new Date().toISOString(),
      nom_visiteur: payload.nomDestinataire || payload.nomVisiteur,
      tel_visiteur: payload.telDestinataire || payload.telVisiteur,
      nom_destinataire: payload.nomDestinataire || payload.nomVisiteur,
      tel_destinataire: payload.telDestinataire || payload.telVisiteur,
      adresse_livraison: payload.adresseLivraison || '',
      repere_livraison: payload.repereLivraison || '',
      nb_articles: this.panier.lignes.reduce((s, l) => s + l.quantite, 0),
      lignes: this.panier.lignes.map((l) => ({
        id_ligne_commande: uid('lc'),
        produit: l.produit,
        nom_produit_snapshot: l.nom_produit,
        prix_unitaire_snapshot: l.prix_fcfa,
        nom_accomp_snapshot: l.nom_accompagnement,
        quantite: l.quantite,
        sous_total: String(Number(l.prix_fcfa) * l.quantite + lineSupp(l)),
        supplements: (l.supplements_json || []).map((s) => {
          const found = supplements.find((x) => x.id_supplement === s.id_supplement);
          return {
            nom_supp_snapshot: found?.nom || 'Supplément',
            quantite: s.quantite,
            sous_total: String(Number(found?.prix_fcfa || 0) * s.quantite),
          };
        }),
      })),
      historiques: [{ ancien_statut: '', nouveau_statut: 'EN_ATTENTE_PAIEMENT', horodatage: new Date().toISOString() }],
    };
    this.commandes.unshift(cmd);
    this.panier.lignes = [];
    this.persist();
    return clone(cmd);
  }

  listCommandes(_role: UserRole | null): CursorPage<Commande> {
    return page(clone(this.commandes.map((c) => this.normalizeCommande(c))));
  }

  getCommande(id: string): Commande {
    const cmd = this.commandes.find((c) => c.id_commande === id || c.reference === id);
    if (!cmd) throw { status: 404, detail: 'Commande introuvable.' };
    const { jeton_suivi: _jeton, ...rest } = this.normalizeCommande(cmd);
    return clone(rest as Commande);
  }

  suiviCommande(jeton: string): Commande {
    const cmd = this.commandes.find((c) => !!jeton && c.jeton_suivi === jeton);
    if (!cmd) throw { status: 404, detail: 'Commande introuvable.' };
    return this.getCommande(cmd.id_commande);
  }

  livraisonCommande(id: string): SuiviLivraison {
    const cmd = this.getCommande(id);
    const liv = this.livraisons.find((l) => l.id_commande_ref === cmd.id_commande);
    if (!liv) {
      return {
        id_livraison: null,
        id_commande: cmd.id_commande,
        reference: cmd.reference,
        statut_commande: cmd.statut_commande,
        heure_prise_en_charge: null,
        heure_remise: null,
        position: null,
        carteDisponible: false,
      };
    }
    return { ...this.suivi(liv.id_livraison), id_commande: cmd.id_commande, statut_commande: cmd.statut_commande };
  }

  paiementCommande(id: string): Paiement {
    const cmd = this.getCommande(id);
    const p = this.paiements.find((x) => x.id_commande_ref === cmd.id_commande);
    if (!p) throw { status: 404, detail: 'Aucun paiement enregistré pour cette commande.' };
    return clone(p);
  }

  cancelCommande(id: string, motif: string): Commande {
    const cmd = this.commandes.find((c) => c.id_commande === id);
    if (!cmd) throw { status: 404, detail: 'Commande introuvable.' };
    cmd.statut_commande = 'ANNULEE';
    cmd.historiques = [...(cmd.historiques || []), { ancien_statut: 'CONFIRMEE', nouveau_statut: 'ANNULEE', horodatage: new Date().toISOString() }];
    void motif;
    this.persist();
    return clone(cmd);
  }

  prepareCommande(id: string, statut: 'EN_PREPARATION' | 'PRETE'): Commande {
    const cmd = this.commandes.find((c) => c.id_commande === id);
    if (!cmd) throw { status: 404, detail: 'Commande introuvable.' };
    cmd.statut_commande = statut;
    if (statut === 'PRETE' && !this.livraisons.some((l) => l.id_commande_ref === id)) {
      this.livraisons.unshift({
        id_livraison: uid('liv'),
        id_commande_ref: cmd.id_commande,
        reference_commande: cmd.reference,
        livreur: null,
        creneau: cmd.id_creneau_ref,
        zone: cmd.id_zone_ref || 'z-a',
        date_livraison: new Date().toISOString().slice(0, 10),
        heure_prise_en_charge: null,
        heure_remise: null,
        statut_livraison: 'DISPONIBLE',
        frais_livraison: cmd.frais_livraison,
        nom_destinataire: cmd.nom_destinataire || cmd.nom_visiteur,
        tel_destinataire: cmd.tel_destinataire || cmd.tel_visiteur,
        adresse_livraison: cmd.adresse_livraison || 'Campus ENSPY',
        adresse: cmd.adresse_livraison || 'Campus ENSPY',
        nom_zone: 'Ngoa-Ekelle',
        quartier: 'Ngoa-Ekelle',
        distance_km: 1.5,
        nb_articles: cmd.nb_articles || cmd.lignes?.reduce((s, l) => s + l.quantite, 0) || 1,
        nb_plats: cmd.nb_articles || cmd.lignes?.reduce((s, l) => s + l.quantite, 0) || 1,
      });
    }
    this.persist();
    return clone(cmd);
  }

  pay(idCommande: string, operateur: string): Paiement {
    const cmd = this.getCommande(idCommande);
    const paiement: Paiement = {
      id_paiement: uid('pay'),
      id_commande_ref: idCommande,
      reference_transaction: `TX-${Math.floor(Math.random() * 1e8)}`,
      montant_fcfa: cmd.montant_total,
      devise: 'FCFA',
      mode_paiement: operateur === 'ESPECES' ? 'ESPECES_LIVRAISON' : 'MOBILE_MONEY',
      operateur,
      statut_paiement: operateur === 'ESPECES' ? 'EN_ATTENTE' : 'PAYE',
      reference_operateur: 'SBX-DEMO',
      motif_echec: '',
      date_paiement: new Date().toISOString(),
    };
    this.paiements.unshift(paiement);
    const live = this.commandes.find((c) => c.id_commande === idCommande);
    if (live && operateur !== 'ESPECES') live.statut_commande = 'CONFIRMEE';
    this.persist();
    return clone(paiement);
  }

  getPaiement(id: string): Paiement {
    const p = this.paiements.find((x) => x.id_paiement === id);
    if (!p) throw { status: 404, detail: 'Paiement introuvable.' };
    return clone(p);
  }

  listZones(inclureInactives = false): CursorPage<Zone> {
    const data = inclureInactives ? this.zones : this.zones.filter((z) => z.active);
    return page(clone(data));
  }

  listCreneaux(inclureInactifs = false): CursorPage<Creneau> {
    const data = inclureInactifs ? this.creneaux : this.creneaux.filter((c) => c.statut_creneau !== 'INACTIF');
    return page(clone(data));
  }

  updateZone(id: string, body: Record<string, unknown>): Zone {
    const zone = this.zones.find((z) => z.id_zone === id);
    if (!zone) throw { status: 404, detail: 'Zone introuvable.' };
    if (body['nomZone'] != null) zone.nom_zone = String(body['nomZone']);
    if (body['tarifFcfa'] != null) zone.tarif_fcfa = String(body['tarifFcfa']);
    if (body['dureeMaxMin'] != null) zone.duree_max_min = Number(body['dureeMaxMin']);
    if (body['maxArrets'] != null) zone.max_arrets_autorises = Number(body['maxArrets']);
    if (body['active'] != null) zone.active = Boolean(body['active']);
    this.persist();
    return clone(zone);
  }

  listPromos(): CursorPage<Promotion> {
    return page(clone(this.promos));
  }

  disponibles(): CursorPage<Livraison> {
    return page(
      clone(
        this.livraisons
          .filter((l) => l.statut_livraison === 'DISPONIBLE')
          .map((l) => ({ ...l, tel_destinataire: undefined })),
      ),
    );
  }

  listPaiements(statut?: string): CursorPage<Paiement> {
    const data = statut ? this.paiements.filter((p) => p.statut_paiement === statut) : this.paiements;
    return page(clone(data));
  }

  encaisserEspeces(id: string): Paiement {
    const p = this.paiements.find((x) => x.id_paiement === id);
    if (!p) throw { status: 404, detail: 'Paiement introuvable.' };
    p.statut_paiement = 'PAYE';
    const cmd = this.commandes.find((c) => c.id_commande === p.id_commande_ref);
    if (cmd) cmd.statut_commande = 'CONFIRMEE';
    this.persist();
    return clone(p);
  }

  rembourser(id: string, motif: string): Paiement {
    const p = this.paiements.find((x) => x.id_paiement === id);
    if (!p) throw { status: 404, detail: 'Paiement introuvable.' };
    p.statut_paiement = 'REMBOURSE';
    p.motif_echec = motif;
    this.persist();
    return clone(p);
  }

  tournee(date?: string): CursorPage<Livraison> {
    const day = date || new Date().toISOString().slice(0, 10);
    return page(clone(this.livraisons.filter((l) => l.livreur === 'u-livreur' && l.date_livraison === day)));
  }

  livreurMe(): LivreurMe {
    const user = this.users.find((u) => u.role === 'LIVREUR')!;
    return {
      id_livreur: 'liv-demo',
      id_utilisateur_ref: user.id_utilisateur,
      zone_principale: this.zones[0]?.id_zone || 'z-a',
      nom_zone: this.zones[0]?.nom_zone || 'Campus',
      nom: user.nom,
      prenom: user.prenom,
      telephone: user.telephone,
      vehicule: 'Moto',
      plaque_immatriculation: 'CE 1234 AB',
      disponibilite: this.livreurDisponible,
      statut: 'ACTIF',
    };
  }

  setDisponibilite(disponibilite: boolean): LivreurMe {
    if (!disponibilite && this.activeLivraison()) {
      throw { status: 409, detail: 'Impossible de passer indisponible tant qu’une course active est en cours.' };
    }
    this.livreurDisponible = disponibilite;
    this.persist();
    return this.livreurMe();
  }

  listIncidents(): CursorPage<Incident> {
    return page(clone(this.incidents));
  }

  deciderIncident(id: string, decisionAdmin: string, commentaireAdmin: string): Incident {
    const inc = this.incidents.find((x) => x.id_incident === id);
    if (!inc) throw { status: 404, detail: 'Incident introuvable.' };
    inc.decision_admin = decisionAdmin;
    inc.commentaire_admin = commentaireAdmin;
    this.persist();
    return clone(inc);
  }

  avisProduit(id: string): { data: Avis[]; summary: AvisSummary } {
    const data = this.listAvis(id).filter((a) => a.statut_moderation === 'APPROUVE');
    const moyenne = data.length ? Number((data.reduce((s, a) => s + a.note, 0) / data.length).toFixed(2)) : null;
    return { data, summary: { moyenne, nombre_avis: data.length } };
  }

  listUsers(role?: string, q?: string, statut?: string): CursorPage<UserProfile> {
    const query = (q || '').toLowerCase();
    const data = this.users.filter((u) => {
      if (role && u.role !== role) return false;
      if (statut && u.statut_compte !== statut) return false;
      if (query && !`${u.nom} ${u.prenom} ${u.telephone}`.toLowerCase().includes(query)) return false;
      return true;
    });
    return page(clone(data));
  }

  updateMenu(id: string, body: Record<string, unknown>): Menu {
    const menu = this.menus.find((m) => m.id_menu === id);
    if (!menu) throw { status: 404, detail: 'Menu introuvable.' };
    if (body['nom'] != null) menu.nom = String(body['nom']);
    if (body['categorie'] != null) menu.categorie = String(body['categorie']);
    if (body['description'] != null) menu.description = String(body['description']);
    if (body['imageUrl'] != null) menu.image_url = String(body['imageUrl']);
    if (body['statut'] != null) menu.statut = String(body['statut']);
    this.persist();
    return clone(menu);
  }

  deleteMenu(id: string): void {
    const linked = this.produits.some((p) => p.menu === id && p.statut_publication !== 'RETIRE');
    if (linked) throw { status: 409, detail: 'Des produits actifs sont encore liés à ce menu.' };
    this.menus = this.menus.filter((m) => m.id_menu !== id);
    this.persist();
  }

  tableauAdmin(date?: string): AdminDashboard {
    const day = date || new Date().toISOString().slice(0, 10);
    const paid = ['CONFIRMEE', 'EN_PREPARATION', 'PRETE', 'EN_LIVRAISON', 'LIVREE'];
    const by: Record<string, number> = {};
    for (const c of this.commandes) by[c.statut_commande] = (by[c.statut_commande] || 0) + 1;
    const caJour = this.commandes
      .filter((c) => paid.includes(c.statut_commande) && c.date_commande.slice(0, 10) === day)
      .reduce((s, c) => s + Number(c.montant_total), 0);
    const caTotal = this.commandes.filter((c) => paid.includes(c.statut_commande)).reduce((s, c) => s + Number(c.montant_total), 0);
    return {
      date: day,
      chiffre_affaires_jour_fcfa: String(caJour),
      chiffre_affaires_periode_fcfa: String(caTotal),
      commandes_par_statut: by,
      produits_stock_bas: clone(this.produits.filter((p) => p.stock_disponible <= p.stock_seuil_critique && p.statut_publication !== 'RETIRE')),
      livraisons_en_cours: this.livraisons.filter((l) => ['ASSIGNEE', 'EN_COURS'].includes(l.statut_livraison)).length,
      incidents_ouverts: this.incidents.filter((i) => !['CLOTURE', 'SANS_SUITE'].includes(i.decision_admin)).length,
      dernieres_commandes: clone(this.commandes.slice(0, 10).map((c) => this.normalizeCommande(c))),
    };
  }

  tableauFournisseur(): FournisseurDashboard {
    const by: Record<string, number> = {};
    for (const c of this.commandes) by[c.statut_commande] = (by[c.statut_commande] || 0) + 1;
    const ca = this.commandes
      .filter((c) => ['CONFIRMEE', 'EN_PREPARATION', 'PRETE', 'EN_LIVRAISON', 'LIVREE'].includes(c.statut_commande))
      .reduce((s, c) => s + Number(c.montant_produits), 0);
    return {
      chiffre_affaires_fcfa: String(ca),
      commandes_par_statut: by,
      produits_stock_bas: clone(this.produits.filter((p) => p.stock_disponible <= p.stock_seuil_critique && p.statut_publication !== 'RETIRE')),
      dernieres_commandes: clone(this.commandes.slice(0, 10).map((c) => this.normalizeCommande(c))),
    };
  }

  toutesLivraisons(): CursorPage<Livraison> {
    return page(clone(this.livraisons));
  }

  activeLivraison(): Livraison | null {
    const found = this.livraisons.find((l) => l.id_livraison === this.activeLivraisonId) ||
      this.livraisons.find((l) => ['ASSIGNEE', 'EN_COURS', 'INCIDENT'].includes(l.statut_livraison) && l.livreur === 'u-livreur');
    return found ? clone(found) : null;
  }

  historiqueLivraisons(): Livraison[] {
    return clone(this.livraisons.filter((l) => ['LIVREE', 'ANNULEE'].includes(l.statut_livraison)));
  }

  acceptLivraison(id: string): Livraison {
    if (this.activeLivraison()) throw { status: 409, detail: 'Une seule course active autorisée.' };
    const liv = this.livraisons.find((l) => l.id_livraison === id);
    if (!liv || liv.statut_livraison !== 'DISPONIBLE') throw { status: 409, detail: 'Course plus disponible.' };
    liv.statut_livraison = 'ASSIGNEE';
    liv.livreur = 'u-livreur';
    this.activeLivraisonId = liv.id_livraison;
    this.persist();
    return clone(liv);
  }

  startLivraison(id: string): Livraison {
    const liv = this.livraisons.find((l) => l.id_livraison === id);
    if (!liv) throw { status: 404, detail: 'Livraison introuvable.' };
    liv.statut_livraison = 'EN_COURS';
    liv.heure_prise_en_charge = new Date().toTimeString().slice(0, 8);
    const cmd = this.commandes.find((c) => c.id_commande === liv.id_commande_ref);
    if (cmd) cmd.statut_commande = 'EN_LIVRAISON';
    this.persist();
    return clone(liv);
  }

  finishLivraison(id: string, code: string, temp: number, scelle: boolean): Livraison {
    if (code !== '4821' && code !== '1234') throw { status: 422, detail: 'Code de remise invalide. En démo : 4821.' };
    if (!scelle || temp < 60) throw { status: 422, detail: 'Chaîne du chaud non conforme.' };
    const liv = this.livraisons.find((l) => l.id_livraison === id);
    if (!liv) throw { status: 404, detail: 'Livraison introuvable.' };
    liv.statut_livraison = 'LIVREE';
    liv.heure_remise = new Date().toTimeString().slice(0, 8);
    this.activeLivraisonId = null;
    const cmd = this.commandes.find((c) => c.id_commande === liv.id_commande_ref);
    if (cmd) cmd.statut_commande = 'LIVREE';
    this.persist();
    return clone(liv);
  }

  incident(id: string, type: string, description: string): void {
    const liv = this.livraisons.find((l) => l.id_livraison === id);
    if (!liv) throw { status: 404, detail: 'Livraison introuvable.' };
    liv.statut_livraison = 'INCIDENT';
    this.incidents.unshift({
      id_incident: uid('inc'),
      livraison: liv.id_livraison,
      reference_commande: liv.reference_commande,
      type_incident: type,
      description,
      decision_admin: 'EN_ANALYSE',
      commentaire_admin: '',
      repas_isole: false,
      date_signalement: new Date().toISOString(),
    });
    this.persist();
  }

  suivi(id: string): SuiviLivraison {
    const liv = this.livraisons.find((l) => l.id_livraison === id || l.id_commande_ref === id || l.reference_commande === id);
    if (!liv) throw { status: 404, detail: 'Suivi introuvable.' };
    const active = ['ASSIGNEE', 'EN_COURS'].includes(liv.statut_livraison);
    return {
      id_livraison: liv.id_livraison,
      id_commande_ref: liv.id_commande_ref,
      reference_commande: liv.reference_commande,
      statut_livraison: liv.statut_livraison,
      frais_livraison: liv.frais_livraison,
      heure_prise_en_charge: liv.heure_prise_en_charge,
      heure_remise: liv.heure_remise,
      position: active ? { lat: '3.8667', lon: '11.5167' } : null,
      carteDisponible: active,
    };
  }

  listAvis(produitId?: string): Avis[] {
    return clone(produitId ? this.avis.filter((a) => a.produit === produitId) : this.avis);
  }

  addAvis(produit: string, commande: string, note: number, commentaire: string): Avis {
    const avis: Avis = {
      id_avis: uid('av'),
      produit,
      commande,
      note,
      commentaire,
      statut_moderation: 'APPROUVE',
      date_publication: new Date().toISOString(),
      auteur: 'Aïcha',
      auteur_nom: 'Aïcha',
    };
    this.avis.unshift(avis);
    this.persist();
    return clone(avis);
  }

  deleteAvis(id: string): void {
    this.avis = this.avis.filter((a) => a.id_avis !== id);
    this.persist();
  }

  listNotifs(): CursorPage<NotificationItem> {
    return page(clone(this.notifs));
  }

  readNotif(id: string): void {
    const n = this.notifs.find((x) => x.id_notification === id);
    if (n) n.est_lue = true;
    this.persist();
  }

  createMenu(nom: string, categorie: string, description: string, imageUrl = ''): Menu {
    const menu: Menu = {
      id_menu: uid('m'),
      nom,
      categorie,
      description,
      image_url: imageUrl,
      statut: 'ACTIF',
      accompagnements: categorie === 'PLAT_CUISINE' ? this.menus[0].accompagnements : [],
      supplements: this.menus[0].supplements,
    };
    this.menus.unshift(menu);
    this.persist();
    return clone(menu);
  }

  createPromo(nom: string, valeur: string): Promotion {
    const promo: Promotion = {
      id_offre: uid('promo'),
      nom,
      type_reduction: 'POURCENTAGE',
      valeur,
      date_debut: new Date().toISOString(),
      date_fin: new Date(Date.now() + 7 * 86400000).toISOString(),
      statut: 'ACTIVE',
    };
    this.promos.unshift(promo);
    this.persist();
    return clone(promo);
  }

  cancelPromo(id: string): void {
    const p = this.promos.find((x) => x.id_offre === id);
    if (p) p.statut = 'ANNULEE';
    this.persist();
  }

  createStaff(role: UserRole, nom: string, telephone: string): UserProfile {
    const user: UserProfile = {
      id_utilisateur: uid('u'),
      role,
      nom,
      prenom: '',
      telephone,
      email: null,
      adresse: '',
      statut_compte: 'NON_ACTIVE',
      langue_preferee: 'fr',
      doit_changer_mdp: true,
      date_inscription: new Date().toISOString(),
    };
    this.users.push(user);
    this.persist();
    return clone(user);
  }

  setStatut(id: string, action: 'SUSPENDRE' | 'REACTIVER'): UserProfile {
    const user = this.users.find((u) => u.id_utilisateur === id);
    if (!user) throw { status: 404, detail: 'Compte introuvable.' };
    user.statut_compte = action === 'SUSPENDRE' ? 'SUSPENDU' : 'ACTIF';
    this.persist();
    return clone(user);
  }

  private persist(): void {
    sessionStorage.setItem(
      'okok_demo_state_v3',
      JSON.stringify({
        users: this.users,
        menus: this.menus,
        produits: this.produits,
        zones: this.zones,
        creneaux: this.creneaux,
        promos: this.promos,
        commandes: this.commandes,
        livraisons: this.livraisons,
        avis: this.avis,
        notifs: this.notifs,
        panier: this.panier,
        paiements: this.paiements,
        incidents: this.incidents,
        pendingOtpPhone: this.pendingOtpPhone,
        livreurDisponible: this.livreurDisponible,
        activeLivraisonId: this.activeLivraisonId,
      }),
    );
  }

  private normalizeCommande(cmd: Commande): Commande {
    return {
      ...cmd,
      nom_destinataire: cmd.nom_destinataire || cmd.nom_visiteur,
      tel_destinataire: cmd.tel_destinataire || cmd.tel_visiteur,
      nom_visiteur: cmd.nom_visiteur || cmd.nom_destinataire,
      tel_visiteur: cmd.tel_visiteur || cmd.tel_destinataire,
      nb_articles: cmd.nb_articles ?? cmd.lignes?.reduce((s, l) => s + l.quantite, 0),
    };
  }

  private restore(): void {
    sessionStorage.removeItem('okok_demo_state');
    sessionStorage.removeItem('okok_demo_state_v2');
    const raw = sessionStorage.getItem('okok_demo_state_v3');
    if (!raw) return;
    try {
      const state = JSON.parse(raw) as Partial<DemoApi>;
      Object.assign(this, state);
    } catch {
      sessionStorage.removeItem('okok_demo_state_v3');
    }
  }
}
