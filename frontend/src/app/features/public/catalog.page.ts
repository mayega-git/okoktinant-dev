import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { NgmMotionDirective, type TargetAndTransition, type Transition } from '@scripttype/ng-motion';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { I18nService } from '../../core/i18n.service';
import { fcfa } from '../../core/money';
import { indisponible, motifIndispo } from '../../core/creneau';
import { familleOkok } from '../../core/offre';
import { Produit } from '../../core/models';
import { DishArtComponent } from '../../shared/dish-art.component';
import { IconComponent } from '../../shared/icon.component';

@Component({
  selector: 'app-catalog-page',
  imports: [RouterLink, FormsModule, DishArtComponent, IconComponent, NgmMotionDirective],
  template: `
    <main class="carte-page">
      <div class="carte-wrap">
        <section
          class="carte-hero"
          ngmMotion
          [initial]="{ opacity: 0, y: 18 }"
          [animate]="{ opacity: 1, y: 0 }"
          [transition]="ease"
        >
          <div>
            <p class="kicker">La carte</p>
            <h1>Okok sucré ou salé.</h1>
            <p class="muted">Deux menus préparés à Polytechnique. Choisissez le bâton ou le manioc, puis le créneau.</p>
          </div>
          <div class="carte-facts">
            <div class="carte-fact">
              <span class="fact-ico"><app-icon name="clock" [size]="16" /></span>
              <div>
                <strong>Mardi & jeudi</strong>
                <span>12h–14h, encore chaud</span>
              </div>
            </div>
            <div class="carte-fact">
              <span class="fact-ico"><app-icon name="map" [size]="16" /></span>
              <div>
                <strong>Retrait ENSPY</strong>
                <span>ou livraison dans les zones proposées à la commande</span>
              </div>
            </div>
            <div class="carte-fact">
              <span class="fact-ico"><app-icon name="bag" [size]="16" /></span>
              <div>
                <strong>Sans compte</strong>
                <span>Le panier visiteur suffit pour commander</span>
              </div>
            </div>
          </div>
        </section>

        <div class="carte-toolbar">
          <label class="carte-search">
            <span class="search-ico"><app-icon name="search" [size]="18" /></span>
            <input
              id="q"
              [ngModel]="query()"
              (ngModelChange)="query.set($event)"
              placeholder="Okok sucré, okok salé…"
              [attr.aria-label]="i18n.t('search')"
            />
          </label>
          <div class="carte-filters" role="tablist" aria-label="Filtrer la carte">
            <button type="button" role="tab" [attr.aria-selected]="cat() === ''" [class.on]="cat() === ''" (click)="setCat('')">Tous</button>
            <button type="button" role="tab" [attr.aria-selected]="cat() === 'sucre'" [class.on]="cat() === 'sucre'" (click)="setCat('sucre')">Okok sucré</button>
            <button type="button" role="tab" [attr.aria-selected]="cat() === 'sale'" [class.on]="cat() === 'sale'" (click)="setCat('sale')">Okok salé</button>
          </div>
        </div>

        @if (loading()) {
          <div class="skeleton"></div>
        } @else if (error()) {
          <div class="empty">
            <p>{{ error() }}</p>
            <button class="btn" type="button" (click)="load()">Réessayer</button>
          </div>
        } @else if (!produits().length) {
          <div class="empty">Aucun okok n’est en carte pour le moment.</div>
        } @else if (!filtered().length) {
          <div class="empty">
            <p>Aucun résultat pour ce filtre.</p>
            <button class="btn-ghost" type="button" (click)="clearFilters()">Effacer la recherche</button>
          </div>
        } @else {
          <p class="carte-count">{{ filtered().length }} {{ filtered().length > 1 ? 'menus' : 'menu' }} sur la carte</p>
          <div class="carte-grid">
            @for (p of filtered(); track p.id_produit; let i = $index) {
              <a
                class="carte-dish"
                [class.sold]="soldOut(p)"
                [routerLink]="['/produits', p.id_produit]"
                ngmMotion
                [initial]="{ opacity: 0, y: 20 }"
                [animate]="{ opacity: 1, y: 0 }"
                [transition]="tileIn(i)"
                [whileHover]="hoverLift"
                [whileTap]="tapPress"
              >
                <app-dish-art [kind]="p.nom" [label]="p.nom" [imageUrl]="p.image_url || ''" />
                <div class="carte-dish-shade"></div>
                <div class="carte-dish-copy">
                  <p class="tiny">Okok · {{ p.poids_net_g }} g · {{ soldOut(p) ? motifIndispo(p.statut_publication, p.stock_disponible) : p.stock_disponible + ' disponible(s)' }}</p>
                  <h2>{{ p.nom }}</h2>
                  <p class="carte-dish-note">{{ p.composition }}</p>
                  <div class="carte-dish-meta">
                    <strong>{{ fcfa(p.prix_fcfa) }}</strong>
                    @if (soldOut(p)) {
                      <span class="sold-tag">{{ motifIndispo(p.statut_publication, p.stock_disponible) }}</span>
                    }
                  </div>
                </div>
              </a>
            }
          </div>
        }
      </div>
    </main>
  `,
})
export class CatalogPage {
  readonly i18n = inject(I18nService);
  private readonly api = inject(ApiFacade);
  readonly loading = signal(true);
  readonly error = signal('');
  readonly produits = signal<Produit[]>([]);
  readonly cat = signal('');
  readonly query = signal('');
  readonly fcfa = fcfa;
  readonly motifIndispo = motifIndispo;
  readonly ease: Transition = { duration: 0.46, ease: [0.22, 1, 0.36, 1] };
  readonly hoverLift: TargetAndTransition = { y: -6 };
  readonly tapPress: TargetAndTransition = { scale: 0.985 };
  readonly filtered = computed(() => {
    const q = this.query().trim().toLowerCase();
    const cat = this.cat();
    return this.produits().filter((p) => {
      if (cat && familleOkok(p.nom) !== cat) return false;
      return !q || `${p.nom} ${p.composition}`.toLowerCase().includes(q);
    });
  });

  constructor() {
    void this.load();
  }

  soldOut(p: Produit): boolean {
    return indisponible(p.statut_publication, p.stock_disponible);
  }

  setCat(cat: string): void {
    this.cat.set(cat);
  }

  clearFilters(): void {
    this.query.set('');
    this.cat.set('');
  }

  tileIn(index: number): Transition {
    return { duration: 0.44, delay: index * 0.05, ease: [0.22, 1, 0.36, 1] };
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const page = await this.api.produits();
      this.produits.set(page.data);
    } catch (err) {
      this.error.set(detailOf(err, 'Impossible de charger la carte.'));
    } finally {
      this.loading.set(false);
    }
  }
}
