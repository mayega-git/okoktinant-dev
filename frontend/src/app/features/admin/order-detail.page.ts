import { Component, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-order-page',
  imports: [RouterLink, LabelPipe],
  template: `
    <main class="page-desk">
      @if (commande(); as cmd) {
        <div class="page-head">
          <p class="kicker">Commande</p>
          <h1>{{ cmd.reference }}</h1>
          <p class="muted">{{ cmd.nom_destinataire || cmd.nom_visiteur }} · {{ cmd.tel_destinataire || cmd.tel_visiteur }} · {{ cmd.canal_vente | label }}</p>
          @if (cmd.adresse_livraison) {
            <p class="tiny">{{ cmd.adresse_livraison }}{{ cmd.repere_livraison ? ' · ' + cmd.repere_livraison : '' }}</p>
          }
        </div>
        <p class="chip">{{ cmd.statut_commande | label }}</p>
        <div class="split-desk" style="margin-top:16px">
          <section class="card">
            <h2>Lignes</h2>
            @for (l of cmd.lignes || []; track l.id_ligne_commande) {
              <div class="order-line">
                <img [src]="dishPhoto(l.nom_produit_snapshot)" [alt]="l.nom_produit_snapshot" />
                <div>
                  <strong>{{ l.nom_produit_snapshot }} × {{ l.quantite }}</strong>
                  <p class="tiny">{{ l.nom_accomp_snapshot || 'Sans accompagnement' }}</p>
                </div>
                <span>{{ fcfa(l.sous_total) }}</span>
              </div>
            }
          </section>
          <div class="stack">
            <section class="card stack">
              <div class="between"><span>Mode</span><span>{{ cmd.mode_remise | label }}</span></div>
              <div class="between"><span>Produits</span><span>{{ fcfa(cmd.montant_produits) }}</span></div>
              <div class="between"><span>Livraison</span><span>{{ fcfa(cmd.frais_livraison) }}</span></div>
              <div class="between"><strong>Total</strong><strong>{{ fcfa(cmd.montant_total) }}</strong></div>
            </section>
            <section class="card">
              <h2>Historique</h2>
              @for (h of cmd.historiques || []; track h.horodatage) {
                <p class="tiny">{{ h.horodatage.slice(0, 16).replace('T', ' ') }} · {{ h.ancien_statut ? (h.ancien_statut | label) : '—' }} → {{ h.nouveau_statut | label }}</p>
              }
            </section>
            <a routerLink="/admin" class="btn-ghost">Retour au pilotage</a>
          </div>
        </div>
      }
    </main>
  `,
})
export class AdminOrderDetailPage {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);
  readonly commande = signal<Commande | null>(null);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;

  constructor() {
    this.api
      .commande(this.route.snapshot.paramMap.get('id') || '')
      .then((c) => this.commande.set(c))
      .catch((err) =>
        this.toast.error(
          (err as { status?: number }).status === 404 ? 'Commande introuvable.' : detailOf(err, 'Impossible de charger la commande.'),
        ),
      );
  }
}
