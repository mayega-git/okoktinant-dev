import { Component, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { AuthService } from '../../core/auth.service';
import { lienSuivi } from '../../core/suivi';
import { ToastService } from '../../core/toast.service';
import { IconComponent } from '../../shared/icon.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-confirm-page',
  imports: [RouterLink, IconComponent, LabelPipe],
  template: `
    <main class="page">
      @if (commande(); as cmd) {
        <div class="stack">
          <p class="kicker">Confirmée</p>
          <app-icon name="check" [size]="28" />
          <h1>Commande {{ cmd.reference }}</h1>
          <p class="muted">Statut {{ cmd.statut_commande | label }} · {{ fcfa(cmd.montant_total) }}</p>
          <p class="tiny">Mardi et jeudi, 12h–14h. Référence {{ cmd.reference }}. Le code PIN de remise est envoyé dès que le paiement est confirmé.</p>
          <section class="card" style="width:100%">
            <p>{{ cmd.nom_destinataire || cmd.nom_visiteur }} · {{ cmd.mode_remise | label }}</p>
            @if (cmd.adresse_livraison) {
              <p class="tiny">{{ cmd.adresse_livraison }}{{ cmd.repere_livraison ? ' · ' + cmd.repere_livraison : '' }}</p>
            }
            @for (l of cmd.lignes || []; track l.id_ligne_commande) {
              <p class="tiny">{{ l.nom_produit_snapshot }} × {{ l.quantite }} · {{ l.nom_accomp_snapshot }}</p>
            }
          </section>
          @if (lien(); as l) {
            <section class="card stack" style="width:100%">
              <p><strong>Votre lien de suivi</strong></p>
              <p class="tiny">Sans compte, seul ce lien permet de retrouver la commande. Gardez-le : il ne sera plus affiché ailleurs que sur cet appareil.</p>
              <input readonly [value]="l" aria-label="Lien de suivi" (focus)="$any($event.target).select()" />
              <button class="btn-ghost" type="button" (click)="copier(l)">Copier le lien</button>
            </section>
          }
          <div class="actions">
            <a class="btn" [routerLink]="['/commandes', cmd.id_commande]">Voir le détail</a>
            <a class="btn-ghost" [routerLink]="['/suivi', cmd.id_commande]">Suivre</a>
          </div>
        </div>
      } @else {
        <div class="empty">
          <p>{{ error() || 'Chargement de la confirmation…' }}</p>
          @if (error()) {
            @if (ref) { <p class="tiny">Votre référence : {{ ref }}.</p> }
            <button class="btn" type="button" (click)="load()">Réessayer</button>
          }
        </div>
      }
    </main>
  `,
})
export class ConfirmPage {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);
  readonly commande = signal<Commande | null>(null);
  readonly error = signal('');
  readonly ref = sessionStorage.getItem('okok_last_ref') || '';
  readonly fcfa = fcfa;
  readonly lien = signal('');

  constructor() {
    void this.load();
  }

  async copier(lien: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(lien);
      this.toast.success('Lien de suivi copié.');
    } catch {
      this.toast.show('Sélectionnez le lien puis copiez-le.');
    }
  }

  async load(): Promise<void> {
    const id = this.route.snapshot.paramMap.get('id') || '';
    this.error.set('');
    try {
      this.commande.set(await this.api.commande(id));
      this.lien.set(this.auth.isLoggedIn() ? '' : lienSuivi(id));
    } catch (err) {
      this.commande.set(null);
      this.error.set(detailOf(err, 'La confirmation n’a pas pu être chargée.'));
    }
  }
}
