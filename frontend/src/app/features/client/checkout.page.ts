import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { labelCreneau } from '../../core/creneau';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Creneau, Menu, Panier, Zone } from '../../core/models';
import { PHONE_HINT, isValidPhone, normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';
import { memoriserSuivi } from '../../core/suivi';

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
      @if (loading()) {
        <div class="skeleton" aria-busy="true" aria-live="polite"></div>
        <p class="muted">Préparation de la commande…</p>
      } @else if (error()) {
        <div class="empty">
          <p>{{ error() }}</p>
          <button class="btn" type="button" (click)="load()">Réessayer</button>
        </div>
      } @else if (!panier()?.lignes?.length) {
        <div class="empty">
          <p>Votre panier est vide. Ajoutez un okok avant de finaliser.</p>
          <a routerLink="/catalogue" class="btn">Voir la carte</a>
        </div>
      } @else {
      <div class="checkout-layout">
        <form class="stack form-narrow" (ngSubmit)="submit()" novalidate>
          <div class="field">
            <label for="mode">Mode de remise</label>
            <select id="mode" name="mode" [(ngModel)]="mode">
              <option value="LIVRAISON">Livraison</option>
              <option value="RETRAIT">Retrait au campus</option>
            </select>
          </div>
          <div class="field">
            <label for="creneau">Créneau</label>
            <select id="creneau" name="creneau" [(ngModel)]="idCreneau" required [attr.aria-invalid]="fieldError() === 'creneau'">
              @for (c of creneaux(); track c.id_creneau) {
                <option [value]="c.id_creneau">{{ labelCreneau(c) }} · {{ c.places_restantes }} places</option>
              }
            </select>
          </div>
          @if (mode === 'LIVRAISON') {
            <div class="field">
              <label for="zone">Zone</label>
              <select id="zone" name="zone" [(ngModel)]="idZone" [attr.aria-invalid]="fieldError() === 'zone'">
                @for (z of zones(); track z.id_zone) {
                  <option [value]="z.id_zone">{{ z.nom_zone }} · {{ z.tarif_fcfa }} FCFA</option>
                }
              </select>
            </div>
            <div class="field">
              <label for="adresse">Adresse de livraison</label>
              <input id="adresse" name="adresse" [(ngModel)]="adresse" required [attr.aria-invalid]="fieldError() === 'adresse'" />
            </div>
            <div class="field">
              <label for="repere">Repère</label>
              <input id="repere" name="repere" [(ngModel)]="repere" placeholder="Portail, bâtiment, étage…" />
            </div>
          }
          <div class="field">
            <label for="nom">Nom du destinataire</label>
            <input id="nom" name="nom" [(ngModel)]="nom" required [attr.aria-invalid]="fieldError() === 'nom'" />
          </div>
          <div class="field">
            <label for="tel">Téléphone</label>
            <input id="tel" name="tel" [(ngModel)]="tel" required inputmode="tel" autocomplete="tel" [attr.aria-invalid]="fieldError() === 'tel'" />
          </div>
          @if (!creneaux().length) {
            <p class="chip warn">Aucun créneau ouvert pour le moment.</p>
          }
          @if (formError()) {
            <p class="chip bad" role="alert">{{ formError() }}</p>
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
  readonly loading = signal(true);
  readonly error = signal('');
  readonly formError = signal('');
  readonly fieldError = signal('');
  readonly fcfa = fcfa;
  readonly labelCreneau = labelCreneau;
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
    if (this.mode !== 'LIVRAISON' || !this.panier()?.lignes?.length) return 0;
    return Number(this.zones().find((z) => z.id_zone === this.idZone)?.tarif_fcfa || 0);
  }

  total(): number {
    return this.sousTotal() + this.frais();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const [zones, creneaux, panier, menus] = await Promise.all([this.api.zones(), this.api.creneaux(), this.api.panier(), this.api.menus()]);
      this.zones.set(zones.data.filter((z) => z.active));
      this.creneaux.set(creneaux.data.filter((c) => c.places_restantes > 0 && c.ouvert_a_la_commande !== false));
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
    } finally {
      this.loading.set(false);
    }
  }

  private invalid(): { field: string; message: string } | null {
    if (!this.panier()?.lignes?.length) return { field: '', message: 'Votre panier est vide. Ajoutez un plat avant de commander.' };
    if (!this.idCreneau) return { field: 'creneau', message: 'Choisissez un créneau.' };
    if (this.mode === 'LIVRAISON') {
      if (!this.idZone) return { field: 'zone', message: 'Choisissez une zone de livraison.' };
      if (!this.adresse.trim()) return { field: 'adresse', message: 'Indiquez l’adresse de livraison.' };
    }
    if (!this.nom.trim()) return { field: 'nom', message: 'Indiquez le nom de la personne qui reçoit la commande.' };
    if (!isValidPhone(normalizePhone(this.tel))) return { field: 'tel', message: PHONE_HINT };
    return null;
  }

  async submit(): Promise<void> {
    const problem = this.invalid();
    if (problem) {
      this.fieldError.set(problem.field);
      this.formError.set(problem.message);
      this.toast.error(problem.message);
      return;
    }
    this.fieldError.set('');
    this.formError.set('');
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
      memoriserSuivi(commande.id_commande, commande.reference, commande.jeton_suivi);
      this.toast.success(`Commande ${commande.reference} enregistrée. Il reste à la payer.`);
      await this.router.navigate(['/paiement', commande.id_commande]);
    } catch (err) {
      this.toast.error(detailOf(err, 'La commande n’a pas pu être enregistrée.'));
    } finally {
      this.busy.set(false);
    }
  }
}
