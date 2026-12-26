import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Creneau, Menu, Panier, Zone } from '../../core/models';
import { PHONE_HINT, isValidPhone, normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-checkout-page',
  imports: [FormsModule, RouterLink],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Visiteur ou client</p>
        <h1>Finaliser</h1>
        <p class="muted">Créneau, zone, adresse et coordonnées avant le paiement.</p>
      </div>
      @if (error()) {
        <div class="empty">
          <p>{{ error() }}</p>
          <button class="btn" type="button" (click)="load()">Réessayer</button>
        </div>
      } @else {
      <div class="checkout-layout">
        <form class="stack form-narrow" (ngSubmit)="submit()">
          <div class="field">
            <label>Mode de remise</label>
            <select name="mode" [(ngModel)]="mode">
              <option value="LIVRAISON">Livraison</option>
              <option value="RETRAIT">Retrait au campus</option>
            </select>
          </div>
          <div class="field">
            <label>Créneau</label>
            <select name="creneau" [(ngModel)]="idCreneau" required>
              @for (c of creneaux(); track c.id_creneau) {
                <option [value]="c.id_creneau">{{ labelCreneau(c) }} · {{ c.places_restantes }} places</option>
              }
            </select>
          </div>
          @if (mode === 'LIVRAISON') {
            <div class="field">
              <label>Zone</label>
              <select name="zone" [(ngModel)]="idZone">
                @for (z of zones(); track z.id_zone) {
                  <option [value]="z.id_zone">{{ z.nom_zone }} · {{ z.tarif_fcfa }} FCFA</option>
                }
              </select>
            </div>
            <div class="field"><label>Adresse de livraison</label><input name="adresse" [(ngModel)]="adresse" required /></div>
            <div class="field"><label>Repère</label><input name="repere" [(ngModel)]="repere" placeholder="Portail, bâtiment, étage…" /></div>
          }
          <div class="field"><label>Nom du destinataire</label><input name="nom" [(ngModel)]="nom" required /></div>
          <div class="field"><label>Téléphone</label><input name="tel" [(ngModel)]="tel" required /></div>
          @if (!creneaux().length) {
            <p class="chip warn">Aucun créneau ouvert pour le moment.</p>
          }
          <p class="tiny">Nom, téléphone et adresse servent uniquement à préparer et livrer cette commande. <a routerLink="/confidentialite">En savoir plus</a></p>
          <button class="btn" type="submit" [disabled]="busy() || !idCreneau">Confirmer la commande</button>
        </form>
        <aside class="card stack">
          <p class="kicker">Récapitulatif</p>
          <h2>Avant paiement</h2>
          @for (ligne of panier()?.lignes || []; track ligne.id_ligne_panier) {
            <div class="between tiny">
              <span>{{ ligne.nom_produit }} × {{ ligne.quantite }}</span>
              <span>{{ fcfa(lineTotal(ligne)) }}</span>
            </div>
          }
          <div class="between"><span>Plats</span><span>{{ fcfa(sousTotal()) }}</span></div>
          <div class="between"><span>Livraison</span><span>{{ fcfa(frais()) }}</span></div>
          <div class="between"><strong>Total</strong><strong>{{ fcfa(total()) }}</strong></div>
          <p class="tiny">Le paiement se fait à l’étape suivante. Les frais de zone sont inclus ici.</p>
        </aside>
      </div>
      }
    </main>
  `,
})
export class CheckoutPage {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly zones = signal<Zone[]>([]);
  readonly creneaux = signal<Creneau[]>([]);
  readonly panier = signal<Panier | null>(null);
  readonly menus = signal<Menu[]>([]);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly fcfa = fcfa;
  readonly Number = Number;
  mode: 'LIVRAISON' | 'RETRAIT' = 'LIVRAISON';
  idCreneau = '';
  idZone = '';
  nom = '';
  tel = '';
  adresse = '';
  repere = '';
  readonly sousTotal = computed(() =>
    (this.panier()?.lignes || []).reduce((sum, ligne) => sum + this.lineTotal(ligne), 0),
  );

  constructor() {
    const p = this.auth.profile();
    this.nom = `${p?.prenom || ''} ${p?.nom || ''}`.trim();
    this.tel = p?.telephone || '';
    this.adresse = p?.adresse || '';
    void this.load();
  }

  lineTotal(ligne: Panier['lignes'][number]): number {
    const extras = (ligne.supplements_json || []).reduce((sum, item) => {
      const supp = this.menus().flatMap((menu) => menu.supplements).find((s) => s.id_supplement === item.id_supplement);
      return sum + Number(supp?.prix_fcfa || 0) * item.quantite;
    }, 0);
    return Number(ligne.prix_fcfa) * ligne.quantite + extras;
  }

  frais(): number {
    if (this.mode !== 'LIVRAISON') return 0;
    return Number(this.zones().find((z) => z.id_zone === this.idZone)?.tarif_fcfa || 0);
  }

  total(): number {
    return this.sousTotal() + this.frais();
  }

  labelCreneau(c: Creneau): string {
    const jours = ['Dim', 'Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam'];
    const jour = c.date_specifique || (c.jour_semaine != null ? jours[c.jour_semaine] : '');
    return `${jour} ${c.heure_debut.slice(0, 5)}–${c.heure_fin.slice(0, 5)}`;
  }

  async load(): Promise<void> {
    this.error.set('');
    try {
      const [zones, creneaux, panier, menus] = await Promise.all([this.api.zones(), this.api.creneaux(), this.api.panier(), this.api.menus()]);
      this.zones.set(zones.data.filter((z) => z.active));
      this.creneaux.set(creneaux.data.filter((c) => c.places_restantes > 0));
      this.panier.set(panier);
      this.menus.set(menus.data);
      this.idCreneau = this.creneaux()[0]?.id_creneau || '';
      this.idZone = this.zones()[0]?.id_zone || '';
    } catch (err) {
      this.zones.set([]);
      this.creneaux.set([]);
      this.panier.set(null);
      this.menus.set([]);
      this.error.set(detailOf(err, 'Impossible de préparer la commande.'));
    }
  }

  private invalid(): string | null {
    if (!this.panier()?.lignes?.length) return 'Votre panier est vide. Ajoutez un plat avant de commander.';
    if (!this.idCreneau) return 'Choisissez un créneau.';
    if (this.mode === 'LIVRAISON') {
      if (!this.idZone) return 'Choisissez une zone de livraison.';
      if (!this.adresse.trim()) return 'Indiquez l’adresse de livraison.';
    }
    if (!this.nom.trim()) return 'Indiquez le nom de la personne qui reçoit la commande.';
    if (!isValidPhone(normalizePhone(this.tel))) return PHONE_HINT;
    return null;
  }

  async submit(): Promise<void> {
    const problem = this.invalid();
    if (problem) {
      this.toast.error(problem);
      return;
    }
    const tel = normalizePhone(this.tel);
    this.busy.set(true);
    try {
      const commande = await this.api.creerCommande({
        modeRemise: this.mode,
        idCreneau: this.idCreneau,
        idZone: this.mode === 'LIVRAISON' ? this.idZone : undefined,
        nomDestinataire: this.nom.trim(),
        telDestinataire: tel,
        nomVisiteur: this.nom.trim(),
        telVisiteur: tel,
        adresseLivraison: this.mode === 'LIVRAISON' ? this.adresse.trim() : undefined,
        repereLivraison: this.mode === 'LIVRAISON' ? this.repere.trim() : undefined,
        canalVente: 'EN_LIGNE',
      });
      sessionStorage.setItem('okok_last_commande', commande.id_commande);
      sessionStorage.setItem('okok_last_tel', tel);
      sessionStorage.setItem('okok_last_ref', commande.reference);
      this.toast.success(`Commande ${commande.reference} enregistrée. Il reste à la payer.`);
      await this.router.navigate(['/paiement', commande.id_commande]);
    } catch (err) {
      this.toast.error(detailOf(err, 'La commande n’a pas pu être enregistrée.'));
    } finally {
      this.busy.set(false);
    }
  }
}
