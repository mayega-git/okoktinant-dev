import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Menu, Panier, Supplement, QUANTITE_MAX_PAR_ARTICLE } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { IconComponent } from '../../shared/icon.component';

@Component({
  selector: 'app-cart-page',
  imports: [RouterLink, IconComponent],
  template: `
    <main class="page cart-page">
      <div class="page-head cart-head">
        <div>
          <p class="kicker">Commande</p>
          <h1>Panier</h1>
          <p class="muted">Vérifiez les plats, puis choisissez le créneau de mardi ou de jeudi.</p>
        </div>
        @if (count()) {
          <p class="cart-count">{{ count() }} {{ count() > 1 ? 'articles' : 'article' }}</p>
        }
      </div>

      @if (loading()) {
        <div class="skeleton"></div>
      } @else if (error()) {
        <div class="empty">
          <p>{{ error() }}</p>
          <button class="btn" type="button" (click)="load()">Réessayer</button>
        </div>
      } @else if (!panier()?.lignes?.length) {
        <section class="cart-empty">
          <app-icon name="bag" [size]="28" />
          <h2>Votre panier est vide</h2>
          <p class="muted">Les plats du campus partent encore chauds, avec leur accompagnement.</p>
          <a routerLink="/catalogue" class="btn">Voir la carte</a>
        </section>
      } @else {
        <div class="cart-layout">
          <section class="cart-lines" aria-label="Plats du panier">
            @for (ligne of panier()!.lignes; track ligne.id_ligne_panier) {
              <article class="cart-line">
                <a class="cart-line-photo" [routerLink]="['/produits', ligne.produit]">
                  <img [src]="dishPhoto(ligne.nom_produit, ligne.image_url)" [alt]="ligne.nom_produit" />
                </a>
                <div class="cart-line-copy">
                  <div class="cart-line-top">
                    <a [routerLink]="['/produits', ligne.produit]"><strong>{{ ligne.nom_produit }}</strong></a>
                    <strong class="cart-line-total">{{ fcfa(lineTotal(ligne)) }}</strong>
                  </div>
                  <p class="tiny">{{ ligne.nom_accompagnement || 'Sans accompagnement' }}</p>
                  <p class="tiny">{{ fcfa(ligne.prix_fcfa) }} × {{ ligne.quantite }}</p>
                  @for (s of ligne.supplements_json; track s.id_supplement) {
                    <p class="tiny">{{ suppName(s.id_supplement) }} × {{ s.quantite }} · {{ fcfa(suppPrice(s.id_supplement) * s.quantite) }}</p>
                  }
                  <div class="cart-line-actions">
                    <div class="qty">
                      <button type="button" [attr.aria-label]="'Diminuer ' + ligne.nom_produit" [disabled]="busy()" (click)="change(ligne, ligne.quantite - 1)">
                        <app-icon name="minus" [size]="16" />
                      </button>
                      <strong>{{ ligne.quantite }}</strong>
                      <button type="button" [attr.aria-label]="'Augmenter ' + ligne.nom_produit" [disabled]="busy() || ligne.quantite >= maxQuantite" (click)="change(ligne, ligne.quantite + 1)">
                        <app-icon name="plus" [size]="16" />
                      </button>
                    </div>
                    <button class="cart-remove" type="button" [disabled]="busy()" (click)="remove(ligne.id_ligne_panier, ligne.nom_produit)">
                      <app-icon name="trash" [size]="16" />
                      Retirer
                    </button>
                  </div>
                </div>
              </article>
            }
            <a routerLink="/catalogue" class="text-link cart-continue">Continuer la carte <app-icon name="arrow" [size]="16" /></a>
          </section>

          <aside class="cart-summary">
            <p class="kicker">Récapitulatif</p>
            <h2>Votre commande</h2>
            <div class="cart-summary-row">
              <span>Plats</span>
              <span>{{ count() }}</span>
            </div>
            <div class="cart-summary-row cart-summary-total">
              <span>Sous-total</span>
              <strong>{{ fcfa(total()) }}</strong>
            </div>
            <p class="tiny">Les frais de livraison s’ajoutent au choix de la zone. Le retrait campus reste sans frais.</p>
            <a routerLink="/checkout" class="btn">Passer la commande</a>
            <p class="cart-hours"><app-icon name="clock" [size]="16" /> Mardi & jeudi · 12h–14h</p>
          </aside>
        </div>
      }
    </main>
  `,
})
export class CartPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly panier = signal<Panier | null>(null);
  readonly menus = signal<Menu[]>([]);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  readonly total = computed(() => (this.panier()?.lignes || []).reduce((sum, l) => sum + this.lineTotal(l), 0));
  readonly maxQuantite = QUANTITE_MAX_PAR_ARTICLE;
  readonly count = computed(() => (this.panier()?.lignes || []).reduce((sum, l) => sum + l.quantite, 0));

  constructor() {
    void this.load();
  }

  suppOf(id: string): Supplement | undefined {
    return this.menus().flatMap((m) => m.supplements).find((s) => s.id_supplement === id);
  }

  suppName(id: string): string {
    return this.suppOf(id)?.nom || 'Supplément';
  }

  suppPrice(id: string): number {
    return Number(this.suppOf(id)?.prix_fcfa || 0);
  }

  lineTotal(ligne: Panier['lignes'][number]): number {
    const extras = (ligne.supplements_json || []).reduce((sum, s) => sum + this.suppPrice(s.id_supplement) * s.quantite, 0);
    return Number(ligne.prix_fcfa) * ligne.quantite + extras;
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const [panier, menus] = await Promise.all([this.api.panier(), this.api.menus()]);
      this.panier.set(panier);
      this.menus.set(menus.data);
    } catch (err) {
      this.panier.set(null);
      this.menus.set([]);
      this.error.set(detailOf(err, 'Impossible de charger votre panier.'));
    } finally {
      this.loading.set(false);
    }
  }

  async change(ligne: Panier['lignes'][number], quantite: number): Promise<void> {
    if (this.busy()) return;
    if (quantite < 1) {
      await this.remove(ligne.id_ligne_panier, ligne.nom_produit);
      return;
    }
    this.busy.set(true);
    try {
      this.panier.set(await this.api.setQuantite(ligne, quantite));
    } catch (err) {
      this.toast.error(detailOf(err, 'La quantité n’a pas pu être modifiée.'));
    } finally {
      this.busy.set(false);
    }
  }

  async remove(id: string, nom?: string): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    try {
      this.panier.set(await this.api.removeLigne(id));
      this.toast.show(nom ? `${nom} retiré du panier.` : 'Plat retiré du panier.');
    } catch (err) {
      this.toast.error(detailOf(err, 'Le plat n’a pas pu être retiré.'));
    } finally {
      this.busy.set(false);
    }
  }
}
