import { Component, inject, signal } from '@angular/core';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-fourn-orders-page',
  imports: [LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Cuisine</p>
        <h1>Commandes</h1>
        <p class="muted">Préparer, marquer prête, puis laisser partir en course ou au retrait.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">À préparer</span><strong>{{ count('CONFIRMEE') + count('EN_PREPARATION') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Prêtes</span><strong>{{ count('PRETE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Total</span><strong>{{ commandes().length }}</strong></article>
      </div>
      <div class="stack">
        @for (c of commandes(); track c.id_commande) {
          <article class="card">
            <div class="between"><strong>{{ c.reference }}</strong><span class="chip">{{ c.statut_commande | label }}</span></div>
            <p class="muted">{{ c.nom_destinataire || c.nom_visiteur }} · {{ c.mode_remise | label }} · {{ fcfa(c.montant_total) }}</p>
            @if (c.adresse_livraison) {
              <p class="tiny">{{ c.adresse_livraison }}{{ c.repere_livraison ? ' · ' + c.repere_livraison : '' }}</p>
            }
            @for (l of c.lignes || []; track l.id_ligne_commande) {
              <div class="order-line">
                <img [src]="dishPhoto(l.nom_produit_snapshot)" [alt]="l.nom_produit_snapshot" />
                <div>
                  <strong>{{ l.nom_produit_snapshot }} × {{ l.quantite }}</strong>
                  <p class="tiny">{{ l.nom_accomp_snapshot || 'Sans accompagnement' }}</p>
                </div>
                <span>{{ fcfa(l.sous_total) }}</span>
              </div>
            }
            <div class="row wrap" style="margin-top:12px">
              <button class="btn-ghost btn" type="button" (click)="prep(c.id_commande, 'EN_PREPARATION')">En préparation</button>
              <button class="btn" type="button" (click)="prep(c.id_commande, 'PRETE')">Prête</button>
            </div>
          </article>
        }
      </div>
    </main>
  `,
})
export class FournisseurOrdersPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly commandes = signal<Commande[]>([]);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;

  count(statut: string): number {
    return this.commandes().filter((c) => c.statut_commande === statut).length;
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.commandes.set((await this.api.commandes()).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les commandes.'));
    }
  }

  async prep(id: string, statut: 'EN_PREPARATION' | 'PRETE'): Promise<void> {
    const ref = this.commandes().find((c) => c.id_commande === id)?.reference || 'La commande';
    try {
      await this.api.preparerCommande(id, statut);
      this.toast.success(statut === 'PRETE' ? `${ref} est prête : un livreur peut la prendre.` : `${ref} passe en préparation.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'Le statut n’a pas pu être modifié.'));
      if ((err as { status?: number }).status === 409) await this.load();
    }
  }
}
