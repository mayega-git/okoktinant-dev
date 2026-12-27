import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { analyserLienSuivi, memoriserSuivi, suivisConnus } from '../../core/suivi';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-orders-page',
  imports: [RouterLink, FormsModule, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Suivi</p>
        <h1>Commandes</h1>
        <p class="muted">Historique client, ou suivi visiteur par lien de suivi.</p>
      </div>
      @if (auth.isLoggedIn()) {
        <div class="grid-3" style="margin-bottom:16px">
          <article class="card kpi"><span class="tiny">Total</span><strong>{{ commandes().length }}</strong></article>
          <article class="card kpi"><span class="tiny">En cours</span><strong>{{ enCours() }}</strong></article>
          <article class="card kpi"><span class="tiny">Livrées</span><strong>{{ livrees() }}</strong></article>
        </div>
      }
      @if (!auth.isLoggedIn()) {
        @if (connues.length) {
          <div class="stack" style="margin-bottom:16px">
            <p class="muted">Commandes passées depuis cet appareil :</p>
            @for (c of connues; track c.id) {
              <a class="card between" [routerLink]="['/commandes', c.id]">
                <strong>{{ c.reference || 'Commande' }}</strong>
                <span class="tiny">{{ c.date.slice(0, 16).replace('T', ' ') }}</span>
              </a>
            }
          </div>
        }
        <form class="card stack" (ngSubmit)="lookup()">
          <p class="muted">Collez le lien de suivi reçu à la commande (message ou page de confirmation).</p>
          <div class="field"><label for="lien-suivi">Lien de suivi</label><input id="lien-suivi" name="lien" [(ngModel)]="lien" placeholder="https://…/suivi/…#…" required /></div>
          <div class="row wrap">
            <button class="btn" type="submit" [disabled]="busy()">Retrouver la commande</button>
            <a routerLink="/connexion" class="btn-ghost">Se connecter</a>
          </div>
        </form>
      } @else if (loading()) {
        <div class="skeleton"></div>
      } @else if (!commandes().length) {
        <div class="card empty">Aucune commande pour le moment. <a routerLink="/catalogue">Voir le menu</a></div>
      } @else {
        <div class="stack">
          @for (c of commandes(); track c.id_commande) {
            <a class="card" [routerLink]="['/commandes', c.id_commande]">
              <div class="between"><strong>{{ c.reference }}</strong><span class="chip">{{ c.statut_commande | label }}</span></div>
              <div class="order-line">
                <img [src]="dishPhoto(c.lignes?.[0]?.nom_produit_snapshot || 'okok')" [alt]="c.reference" />
                <div>
                  <strong>{{ c.lignes?.[0]?.nom_produit_snapshot || 'Commande campus' }}</strong>
                  <p class="tiny">{{ c.date_commande.slice(0, 16).replace('T', ' ') }} · {{ c.mode_remise | label }}</p>
                </div>
                <span>{{ fcfa(c.montant_total) }}</span>
              </div>
            </a>
          }
        </div>
      }
    </main>
  `,
})
export class OrdersPage {
  readonly auth = inject(AuthService);
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly commandes = signal<Commande[]>([]);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  readonly connues = suivisConnus();
  lien = '';

  enCours(): number {
    return this.commandes().filter((c) => !['LIVREE', 'ANNULEE'].includes(c.statut_commande)).length;
  }

  livrees(): number {
    return this.commandes().filter((c) => c.statut_commande === 'LIVREE').length;
  }

  constructor() {
    if (this.auth.isLoggedIn()) void this.load();
    else this.loading.set(false);
  }

  async lookup(): Promise<void> {
    const lu = analyserLienSuivi(this.lien);
    if (!lu) {
      this.toast.error('Collez le lien de suivi complet, tel que reçu à la commande.');
      return;
    }
    this.busy.set(true);
    try {
      const cmd = await this.api.suiviCommande(lu.jeton);
      memoriserSuivi(cmd.id_commande, cmd.reference, lu.jeton);
      sessionStorage.setItem('okok_last_commande', cmd.id_commande);
      sessionStorage.setItem('okok_last_ref', cmd.reference);
      await this.router.navigate(['/commandes', cmd.id_commande]);
    } catch (err) {
      const status = (err as { status?: number }).status;
      this.toast.error(
        status === 404 || status === 403
          ? 'Ce lien de suivi ne correspond à aucune commande.'
          : detailOf(err, 'La recherche de commande a échoué.'),
      );
    } finally {
      this.busy.set(false);
    }
  }

  private async load(): Promise<void> {
    try {
      this.commandes.set((await this.api.commandes()).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger vos commandes.'));
    } finally {
      this.loading.set(false);
    }
  }
}
