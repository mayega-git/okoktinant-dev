import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../environments/environment';
import { DemoApi } from '../demo/demo-api';
import { AuthService } from './auth.service';
import { blobToDataUrl, compressDishPhoto } from './dish';
import {
  AdminDashboard,
  Avis,
  AvisSummary,
  Commande,
  Creneau,
  CursorPage,
  FournisseurDashboard,
  IaContexte,
  IaRecommandations,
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
  Accompagnement,
  Supplement,
} from './models';

@Injectable({ providedIn: 'root' })
export class ApiFacade {
  private readonly http = inject(HttpClient);
  private readonly demo = inject(DemoApi);
  private readonly auth = inject(AuthService);
  private readonly base = environment.apiBase;

  menus(inclureInactifs = false): Promise<CursorPage<Menu>> {
    const q = inclureInactifs ? '?inclureInactifs=true' : '';
    return this.demoOr(() => this.demo.listMenus(inclureInactifs), () => this.get(`/menus${q}`));
  }

  produits(categorie?: string, mine = false): Promise<CursorPage<Produit>> {
    const params = new URLSearchParams();
    if (categorie) params.set('categorie', categorie);
    if (mine) params.set('mine', 'true');
    const q = params.toString() ? `?${params}` : '';
    return this.demoOr(() => this.demo.listProduits(categorie, mine), () => this.get(`/produits${q}`));
  }

  produit(id: string): Promise<Produit> {
    return this.demoOr(() => this.demo.getProduit(id), () => this.get(`/produits/${id}`));
  }

  promotions(): Promise<CursorPage<Promotion>> {
    return this.demoOr(() => this.demo.listPromos(), () => this.get('/promotions'));
  }

  async panier(): Promise<Panier> {
    if (environment.demoMode) return this.demo.getPanier();
    const panier = await this.get<Panier>('/panier/lignes');
    if (panier.jeton_visiteur) localStorage.setItem('okok_visitor_token', panier.jeton_visiteur);
    return panier;
  }

  async addPanier(body: { idProduit: string; quantite: number; idAccomp?: string; supplements?: Array<{ id_supplement: string; quantite: number }> }): Promise<Panier> {
    if (environment.demoMode) return this.demo.addLigne(body.idProduit, body.quantite, body.idAccomp, body.supplements);
    const panier = await this.post<Panier>('/panier/lignes', {
      idProduit: body.idProduit,
      idAccomp: body.idAccomp,
      quantite: body.quantite,
      supplements: body.supplements ?? [],
    });
    if (panier.jeton_visiteur) localStorage.setItem('okok_visitor_token', panier.jeton_visiteur);
    return panier;
  }

  async setQuantite(ligne: Panier['lignes'][number], quantite: number): Promise<Panier> {
    if (environment.demoMode) return this.demo.setQuantite(ligne.id_ligne_panier, quantite);
    if (quantite < 1) return this.removeLigne(ligne.id_ligne_panier);
    return this.patch(`/panier/lignes/${ligne.id_ligne_panier}`, { quantite });
  }

  async removeLigne(id: string): Promise<Panier> {
    if (environment.demoMode) return this.demo.removeLigne(id);
    await this.delete(`/panier/lignes/${id}`);
    return this.panier();
  }

  zones(inclureInactives = false): Promise<CursorPage<Zone>> {
    const q = inclureInactives ? '?inclureInactives=true' : '';
    return this.demoOr(() => this.demo.listZones(inclureInactives), () => this.get(`/zones${q}`));
  }

  creneaux(inclureInactifs = false): Promise<CursorPage<Creneau>> {
    const q = inclureInactifs ? '?inclureInactifs=true' : '';
    return this.demoOr(() => this.demo.listCreneaux(inclureInactifs), () => this.get(`/creneaux${q}`));
  }

  sauverZone(id: string, body: Record<string, unknown>): Promise<Zone> {
    if (environment.demoMode) return Promise.resolve(this.demo.updateZone(id, body));
    return this.patch(`/zones/${id}`, body);
  }

  creerCommande(body: Record<string, unknown>): Promise<Commande> {
    if (environment.demoMode) return Promise.resolve(this.demo.createCommande(body as never));
    return this.post('/commandes', body, this.idemp());
  }

  commandes(): Promise<CursorPage<Commande>> {
    return this.demoOr(() => this.demo.listCommandes(this.auth.role()), () => this.get('/commandes?limit=100'));
  }

  commande(id: string, telephone?: string): Promise<Commande> {
    const tel = telephone || sessionStorage.getItem('okok_last_tel') || '';
    const q = !this.auth.accessToken() && tel ? `?telephone=${encodeURIComponent(tel)}` : '';
    return this.demoOr(() => this.demo.getCommande(id, this.auth.accessToken() ? undefined : tel), () => this.get(`/commandes/${id}${q}`));
  }

  suiviCommande(reference: string, telephone: string): Promise<Commande> {
    const q = `?reference=${encodeURIComponent(reference)}&telephone=${encodeURIComponent(telephone)}`;
    return this.demoOr(() => this.demo.suiviCommande(reference, telephone), () => this.get(`/commandes/suivi${q}`));
  }

  livraisonCommande(id: string, telephone?: string): Promise<SuiviLivraison> {
    const tel = telephone || sessionStorage.getItem('okok_last_tel') || '';
    const q = !this.auth.accessToken() && tel ? `?telephone=${encodeURIComponent(tel)}` : '';
    return this.demoOr(() => this.demo.livraisonCommande(id), () => this.get(`/commandes/${id}/livraison${q}`));
  }

  paiementCommande(id: string): Promise<Paiement> {
    return this.demoOr(() => this.demo.paiementCommande(id), () => this.get(`/commandes/${id}/paiement`));
  }

  annulerCommande(id: string, motifAnnulation: string): Promise<Commande> {
    return this.demoOr(() => this.demo.cancelCommande(id, motifAnnulation), () => this.post(`/commandes/${id}/annuler`, { motifAnnulation }));
  }

  preparerCommande(id: string, statut: 'EN_PREPARATION' | 'PRETE'): Promise<Commande> {
    return this.demoOr(() => this.demo.prepareCommande(id, statut), () => this.patch(`/commandes/${id}/preparation`, { statut }));
  }

  payer(body: Record<string, unknown>): Promise<Paiement> {
    if (environment.demoMode) return Promise.resolve(this.demo.pay(String(body['idCommande']), String(body['operateur'])));
    return this.post('/paiements', body, this.idemp());
  }

  paiement(id: string, telephone?: string): Promise<Paiement> {
    const tel = telephone || sessionStorage.getItem('okok_last_tel') || '';
    const q = !this.auth.accessToken() && tel ? `?telephone=${encodeURIComponent(tel)}` : '';
    return this.demoOr(() => this.demo.getPaiement(id), () => this.get(`/paiements/${id}${q}`));
  }

  paiements(statut?: string): Promise<CursorPage<Paiement>> {
    const q = statut ? `?statut=${encodeURIComponent(statut)}` : '';
    return this.demoOr(() => this.demo.listPaiements(statut), () => this.get(`/paiements${q}`));
  }

  encaisserEspeces(id: string): Promise<Paiement> {
    if (environment.demoMode) return Promise.resolve(this.demo.encaisserEspeces(id));
    return this.post(`/paiements/${id}/encaisser-especes`, {});
  }

  rembourserPaiement(id: string, motif: string): Promise<unknown> {
    if (environment.demoMode) return Promise.resolve(this.demo.rembourser(id, motif));
    return this.post(`/paiements/${id}/rembourser`, { motif });
  }

  coursesDisponibles(): Promise<CursorPage<Livraison>> {
    return this.demoOr(() => this.demo.disponibles(), () => this.get('/livraisons/disponibles'));
  }

  livraisons(): Promise<CursorPage<Livraison>> {
    return this.demoOr(() => this.demo.toutesLivraisons(), () => this.get('/livraisons?limit=100'));
  }

  async courseActive(): Promise<Livraison | null> {
    if (environment.demoMode) return this.demo.activeLivraison();
    const raw = await this.get<Livraison | { data: null }>('/livraisons/active');
    if (raw && 'data' in raw && raw.data === null && !('id_livraison' in raw)) return null;
    return raw as Livraison;
  }

  async historiqueCourses(): Promise<Livraison[]> {
    if (environment.demoMode) return this.demo.historiqueLivraisons();
    const page = await this.get<CursorPage<Livraison>>('/livraisons/historique');
    return page.data;
  }

  tournee(date?: string, creneau?: string): Promise<CursorPage<Livraison>> {
    const params = new URLSearchParams();
    if (date) params.set('date', date);
    if (creneau) params.set('creneau', creneau);
    const q = params.toString() ? `?${params}` : '';
    return this.demoOr(() => this.demo.tournee(date), () => this.get(`/livraisons/tournee${q}`));
  }

  livreurMe(): Promise<LivreurMe> {
    return this.demoOr(() => this.demo.livreurMe(), () => this.get('/livreurs/me'));
  }

  setDisponibilite(disponibilite: boolean): Promise<LivreurMe> {
    if (environment.demoMode) return Promise.resolve(this.demo.setDisponibilite(disponibilite));
    return this.patch('/livreurs/me', { disponibilite });
  }

  incidents(): Promise<CursorPage<Incident>> {
    return this.demoOr(() => this.demo.listIncidents(), () => this.get('/incidents'));
  }

  deciderIncident(id: string, decisionAdmin: string, commentaireAdmin = ''): Promise<Incident> {
    if (environment.demoMode) return Promise.resolve(this.demo.deciderIncident(id, decisionAdmin, commentaireAdmin));
    return this.patch(`/incidents/${id}`, { decisionAdmin, commentaireAdmin });
  }

  async accepterCourse(id: string): Promise<Livraison> {
    const liv = environment.demoMode
      ? this.demo.acceptLivraison(id)
      : await this.post<Livraison>(`/livraisons/${id}/accepter`, {});
    sessionStorage.setItem('okok_course_active', JSON.stringify(liv));
    return liv;
  }

  async demarrerCourse(id: string): Promise<void> {
    if (environment.demoMode) {
      this.demo.startLivraison(id);
      return;
    }
    await this.envoyerPosition(id, 3.866667, 11.516667);
  }

  async envoyerPosition(id: string, latitude: number, longitude: number): Promise<void> {
    if (environment.demoMode) return;
    await this.post(`/livraisons/${id}/position`, { latitude, longitude });
  }

  terminerCourse(id: string, codeRemise: string, tempArriveeC: number, integriteScelle: boolean): Promise<Livraison> {
    if (environment.demoMode) return Promise.resolve(this.demo.finishLivraison(id, codeRemise, tempArriveeC, integriteScelle));
    return this.post(`/livraisons/${id}/terminer`, { codeRemise, tempArriveeC, integriteScelle });
  }

  signalerIncident(id: string, typeIncident: string, description: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.incident(id, typeIncident, description);
      return Promise.resolve({ ok: true });
    }
    return this.post(`/livraisons/${id}/incidents`, { typeIncident, description, repasIsole: false });
  }

  suivi(id: string): Promise<SuiviLivraison> {
    return this.demoOr(() => this.demo.suivi(id), () => this.get(`/livraisons/${id}/suivi`));
  }

  suiviReference(reference: string, telephone: string): Promise<SuiviLivraison> {
    const q = `?reference=${encodeURIComponent(reference)}&telephone=${encodeURIComponent(telephone)}`;
    return this.demoOr(() => this.demo.suiviReference(reference, telephone), () => this.get(`/livraisons/suivi${q}`));
  }

  async avis(produitId?: string): Promise<Avis[]> {
    if (environment.demoMode) return this.demo.listAvis(produitId);
    const q = produitId ? `?produit=${encodeURIComponent(produitId)}` : '';
    const page = await this.get<CursorPage<Avis>>(`/avis${q}`);
    return page.data;
  }

  async avisProduit(id: string): Promise<{ data: Avis[]; summary: AvisSummary }> {
    if (environment.demoMode) return this.demo.avisProduit(id);
    const page = await this.get<CursorPage<Avis> & { summary: AvisSummary }>(`/produits/${id}/avis`);
    return { data: page.data, summary: page.summary };
  }

  deposerAvis(produitId: string, idCommande: string, note: number, commentaire: string): Promise<unknown> {
    if (environment.demoMode) return Promise.resolve(this.demo.addAvis(produitId, idCommande, note, commentaire));
    return this.post(`/produits/${produitId}/avis`, { idCommande, note, commentaire });
  }

  supprimerAvis(produitId: string, idAvis: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.deleteAvis(idAvis);
      return Promise.resolve({ ok: true });
    }
    return this.delete(`/produits/${produitId}/avis?idAvis=${idAvis}`);
  }

  notifications(): Promise<CursorPage<NotificationItem>> {
    return this.demoOr(() => this.demo.listNotifs(), () => this.get('/notifications'));
  }

  lireNotification(id: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.readNotif(id);
      return Promise.resolve({ ok: true });
    }
    return this.patch(`/notifications/${id}/lire`, {});
  }

  sauverProduit(payload: Record<string, unknown>, id?: string): Promise<Produit> {
    if (environment.demoMode) return Promise.resolve(this.demo.saveProduit(payload as never));
    const body = this.produitBody(payload);
    if (id) return this.patch(`/produits/${id}`, body);
    return this.post('/produits', body);
  }

  async televerserPhoto(file: File): Promise<string> {
    const blob = await compressDishPhoto(file);
    if (environment.demoMode) return blobToDataUrl(blob);
    const data = new FormData();
    data.append('file', blob, 'plat.jpg');
    const saved = await firstValueFrom(this.http.post<{ imageUrl: string }>(`${this.base}/medias`, data));
    return saved.imageUrl;
  }

  private produitBody(payload: Record<string, unknown>): Record<string, unknown> {
    const body: Record<string, unknown> = { ...payload };
    if (payload['prix_fcfa'] != null && payload['prixFcfa'] == null) body['prixFcfa'] = payload['prix_fcfa'];
    if (payload['stock_disponible'] != null && payload['stockDisponible'] == null) body['stockDisponible'] = payload['stock_disponible'];
    if (payload['poids_net_g'] != null && payload['poidsNetG'] == null) body['poidsNetG'] = payload['poids_net_g'];
    if (payload['statut_publication'] != null && payload['statutPublication'] == null) body['statutPublication'] = payload['statut_publication'];
    if (payload['image_url'] != null && payload['imageUrl'] == null) body['imageUrl'] = payload['image_url'];
    if (payload['imageUrl'] != null) body['imageUrl'] = payload['imageUrl'];
    return body;
  }

  retirerProduit(id: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.deleteProduit(id);
      return Promise.resolve({ ok: true });
    }
    return this.delete(`/produits/${id}`);
  }

  users(role?: string, q?: string, statut?: string): Promise<CursorPage<UserProfile>> {
    if (environment.demoMode) return Promise.resolve(this.demo.listUsers(role, q, statut));
    const params = new URLSearchParams();
    if (role) params.set('role', role);
    if (q) params.set('q', q);
    if (statut) params.set('statut', statut);
    const qs = params.toString() ? `?${params}` : '';
    return this.get(`/users${qs}`);
  }

  staff(role?: string): Promise<CursorPage<UserProfile>> {
    return this.users(role);
  }

  creerStaff(body: Record<string, unknown>): Promise<UserProfile> {
    if (environment.demoMode) return Promise.resolve(this.demo.createStaff(body['role'] as UserRole, String(body['nom']), String(body['telephone'])));
    return this.post('/users/staff', body);
  }

  /** Retire le second facteur d'un autre administrateur (telephone perdu), R29. */
  reinitialiserTotp(id: string): Promise<unknown> {
    if (environment.demoMode) return Promise.resolve({ ok: true });
    return this.post(`/users/${id}/totp/reset`, {});
  }

  statutCompte(id: string, action: 'SUSPENDRE' | 'REACTIVER'): Promise<UserProfile> {
    if (environment.demoMode) return Promise.resolve(this.demo.setStatut(id, action));
    return this.post(`/users/${id}/statut`, { action });
  }

  creerMenu(body: Record<string, unknown>): Promise<Menu> {
    if (environment.demoMode) return Promise.resolve(this.demo.createMenu(String(body['nom']), String(body['categorie']), String(body['description'] || ''), String(body['imageUrl'] || '')));
    return this.post('/menus', body);
  }

  sauverMenu(id: string, body: Record<string, unknown>): Promise<Menu> {
    if (environment.demoMode) return Promise.resolve(this.demo.updateMenu(id, body));
    return this.patch(`/menus/${id}`, body);
  }

  retirerMenu(id: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.deleteMenu(id);
      return Promise.resolve({ ok: true });
    }
    return this.delete(`/menus/${id}`);
  }

  creerPromo(body: Record<string, unknown>): Promise<Promotion> {
    if (environment.demoMode) return Promise.resolve(this.demo.createPromo(String(body['nom']), String(body['valeur'])));
    return this.post('/promotions', body);
  }

  annulerPromo(id: string): Promise<unknown> {
    if (environment.demoMode) {
      this.demo.cancelPromo(id);
      return Promise.resolve({ ok: true });
    }
    return this.delete(`/promotions/${id}`);
  }

  tableauAdmin(date?: string): Promise<AdminDashboard> {
    const q = date ? `?date=${encodeURIComponent(date)}` : '';
    return this.demoOr(() => this.demo.tableauAdmin(date), () => this.get(`/admin/tableau-de-bord${q}`));
  }

  tableauFournisseur(): Promise<FournisseurDashboard> {
    return this.demoOr(() => this.demo.tableauFournisseur(), () => this.get('/fournisseur/tableau-de-bord'));
  }

  /** Renvoie true si le nouveau numéro doit être confirmé par un code. */
  async majProfil(body: Record<string, unknown>): Promise<boolean> {
    if (environment.demoMode) return false;
    const r = await this.patch<{ statut?: string }>('/users/me', body);
    return r?.statut === 'EN_ATTENTE_OTP';
  }

  /** Copie JSON des données personnelles gardées par le service d'authentification. */
  exporterMesDonnees(): Promise<Record<string, unknown>> {
    if (environment.demoMode) return Promise.resolve({ profil: this.auth.profile(), journal: [], date_export: new Date().toISOString() });
    return this.get('/users/me/export');
  }

  supprimerMonCompte(motDePasse: string, motif = ''): Promise<{ ok: boolean }> {
    if (environment.demoMode) return Promise.resolve({ ok: true });
    return firstValueFrom(this.http.request<{ ok: boolean }>('DELETE', `${this.base}/users/me`, { body: { motDePasse, motif } }));
  }

  nouveauCodeRemise(id: string): Promise<{ codeRemise: string }> {
    if (environment.demoMode) return Promise.resolve({ codeRemise: '0000' });
    return this.post(`/commandes/${id}/code-remise`, {});
  }

  optionsMenus(): Promise<{ accompagnements: Accompagnement[]; supplements: Supplement[] }> {
    if (environment.demoMode) {
      return Promise.resolve({
        accompagnements: (this.demo.menus[0]?.accompagnements ?? []) as Accompagnement[],
        supplements: (this.demo.menus[0]?.supplements ?? []) as Supplement[],
      });
    }
    return this.get('/menus/options');
  }

  iaRecommandations(body: {
    contexte: IaContexte;
    idProduit?: string;
    preferences?: string;
    allergenes?: string[];
    langue?: 'fr' | 'en';
    limite?: number;
  }): Promise<IaRecommandations> {
    if (environment.demoMode) {
      const items = this.demo
        .listProduits()
        .data.filter((p) => p.statut_publication === 'PUBLIE')
        .slice(0, body.limite ?? 3)
        .map((p) => ({ idProduit: p.id_produit, type: 'produit' as const, motif: 'Souvent commandé au campus' }));
      return Promise.resolve({ items, strategie: 'defaut' });
    }
    return this.post('/ia/recommendations', body);
  }

  private demoOr<T>(demoFn: () => T, liveFn: () => Promise<T>): Promise<T> {
    return environment.demoMode ? Promise.resolve(demoFn()) : liveFn();
  }

  private idemp(): HttpHeaders {
    return new HttpHeaders({ 'Idempotency-Key': crypto.randomUUID() });
  }

  private get<T>(path: string): Promise<T> {
    return firstValueFrom(this.http.get<T>(`${this.base}${path}`));
  }
  private post<T>(path: string, body: unknown, headers?: HttpHeaders): Promise<T> {
    return firstValueFrom(this.http.post<T>(`${this.base}${path}`, body, { headers }));
  }
  private patch<T>(path: string, body: unknown): Promise<T> {
    return firstValueFrom(this.http.patch<T>(`${this.base}${path}`, body));
  }
  private delete<T>(path: string): Promise<T> {
    return firstValueFrom(this.http.delete<T>(`${this.base}${path}`));
  }
}
