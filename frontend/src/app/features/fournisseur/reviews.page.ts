import { Component, inject, signal } from '@angular/core';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { Avis, Produit } from '../../core/models';
import { commentaireVisible } from '../../core/offre';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-fourn-reviews-page',
  imports: [LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Retours</p>
        <h1>Avis clients</h1>
        <p class="muted">Notes publiées après la remise, plat par plat.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Avis</span><strong>{{ avis().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Moyenne</span><strong>{{ moyenne() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">En attente</span><strong>{{ attente() }}</strong></article>
      </div>
      @if (!avis().length) {
        <div class="card empty">Aucun avis.</div>
      } @else {
        <div class="stack">
          @for (a of avis(); track a.id_avis) {
            <article class="card">
              <div class="media-row">
                <img [src]="photoOf(a.produit)" [alt]="nomOf(a.produit)" />
                <div>
                  <div class="between"><strong>{{ a.auteur_nom || a.auteur || 'Client' }}</strong><span>{{ a.note }}/5</span></div>
                  <p class="tiny">{{ a.produit_nom || nomOf(a.produit) }} · {{ a.statut_moderation | label }} · {{ a.date_publication.slice(0, 10) }}</p>
                  @if (commentaireVisible(a.commentaire)) {
                    <p>{{ commentaireVisible(a.commentaire) }}</p>
                  }
                </div>
              </div>
            </article>
          }
        </div>
      }
    </main>
  `,
})
export class FournisseurReviewsPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly avis = signal<Avis[]>([]);
  readonly produits = signal<Produit[]>([]);
  readonly commentaireVisible = commentaireVisible;

  moyenne(): string {
    if (!this.avis().length) return '—';
    const n = this.avis().reduce((s, a) => s + a.note, 0) / this.avis().length;
    return n.toFixed(1);
  }

  attente(): number {
    return this.avis().filter((a) => a.statut_moderation === 'EN_ATTENTE').length;
  }

  nomOf(id: string): string {
    return this.produits().find((p) => p.id_produit === id)?.nom || 'Plat';
  }

  photoOf(id: string): string {
    return dishPhoto(this.nomOf(id));
  }

  constructor() {
    Promise.all([this.api.avis(), this.api.produits(undefined, true)])
      .then(([avis, produits]) => {
        this.avis.set(avis);
        this.produits.set(produits.data);
      })
      .catch((err) => this.toast.error(detailOf(err, 'Impossible de charger les avis.')));
  }
}
