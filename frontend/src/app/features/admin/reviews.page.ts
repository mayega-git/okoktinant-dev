import { Component, inject, signal } from '@angular/core';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { Avis, Produit } from '../../core/models';
import { commentaireVisible } from '../../core/offre';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-reviews-page',
  imports: [LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Modération</p>
        <h1>Avis et litiges</h1>
        <p class="muted">Notes clients, commentaires et retraits.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Avis</span><strong>{{ avis().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Moyenne</span><strong>{{ moyenne() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">En attente</span><strong>{{ attente() }}</strong></article>
      </div>
      <div class="stack">
        @for (a of avis(); track a.id_avis) {
          <article class="card between">
            <div class="media-row" style="flex:1">
              <img [src]="photoOf(a.produit)" [alt]="nomOf(a.produit)" />
              <div>
                <strong>{{ a.auteur_nom || a.auteur || 'Client' }} · {{ a.note }}/5</strong>
                <p class="tiny">{{ a.produit_nom || nomOf(a.produit) }} · {{ a.statut_moderation | label }} · {{ a.date_publication.slice(0, 10) }}</p>
                @if (commentaireVisible(a.commentaire)) {
                  <p>{{ commentaireVisible(a.commentaire) }}</p>
                }
              </div>
            </div>
            @if (confirming() === a.id_avis) {
              <div class="row wrap">
                <span class="tiny">Supprimer définitivement ?</span>
                <button class="btn-danger" type="button" [disabled]="busy()" (click)="remove(a)">Confirmer</button>
                <button class="btn-ghost" type="button" (click)="confirming.set(null)">Annuler</button>
              </div>
            } @else {
              <button class="btn-danger" type="button" (click)="confirming.set(a.id_avis)">Supprimer</button>
            }
          </article>
        }
      </div>
    </main>
  `,
})
export class AdminReviewsPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly avis = signal<Avis[]>([]);
  readonly produits = signal<Produit[]>([]);
  readonly confirming = signal<string | null>(null);
  readonly busy = signal(false);
  readonly commentaireVisible = commentaireVisible;

  moyenne(): string {
    if (!this.avis().length) return '—';
    return (this.avis().reduce((s, a) => s + a.note, 0) / this.avis().length).toFixed(1);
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
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      const [avis, produits] = await Promise.all([this.api.avis(), this.api.produits()]);
      this.avis.set(avis);
      this.produits.set(produits.data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les avis.'));
    }
  }

  async remove(a: Avis): Promise<void> {
    this.busy.set(true);
    try {
      await this.api.supprimerAvis(a.produit, a.id_avis);
      this.confirming.set(null);
      this.toast.success(`Avis de ${a.auteur_nom || a.auteur || 'ce client'} supprimé.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'L’avis n’a pas pu être supprimé.'));
    } finally {
      this.busy.set(false);
    }
  }
}
