import { Component, inject, signal } from '@angular/core';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { fcfa } from '../../core/money';
import { Produit } from '../../core/models';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-catalog-page',
  imports: [LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Boutique</p>
        <h1>Catalogue</h1>
        <p class="muted">Okok publié, quantité disponible et prix de vente.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Produits</span><strong>{{ produits().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Publiés</span><strong>{{ publies() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Quantité basse</span><strong>{{ bas() }}</strong></article>
      </div>
      @if (!produits().length) {
        <div class="card empty">Aucun produit en catalogue.</div>
      } @else {
      <div class="card">
        <table class="table">
          <thead><tr><th>Okok</th><th>Menu</th><th>Prix</th><th>Quantité</th><th>Statut</th></tr></thead>
          <tbody>
            @for (p of produits(); track p.id_produit) {
              <tr>
                <td>
                  <div class="media-row">
                    <img [src]="dishPhoto(p.nom, p.image_url)" [alt]="p.nom" />
                    <strong>{{ p.nom }}</strong>
                  </div>
                </td>
                <td>{{ p.categorie | label }}</td>
                <td>{{ fcfa(p.prix_fcfa) }}</td>
                <td>{{ p.stock_disponible }}</td>
                <td><span class="chip">{{ p.statut_publication | label }}</span></td>
              </tr>
            }
          </tbody>
        </table>
      </div>
      }
    </main>
  `,
})
export class AdminCatalogPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly produits = signal<Produit[]>([]);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;

  publies(): number {
    return this.produits().filter((p) => p.statut_publication === 'PUBLIE').length;
  }

  bas(): number {
    return this.produits().filter((p) => p.stock_disponible <= p.stock_seuil_critique).length;
  }

  constructor() {
    this.api
      .produits(undefined, true)
      .then((page) => this.produits.set(page.data))
      .catch((err) => this.toast.error(detailOf(err, 'Impossible de charger le catalogue.')));
  }
}
