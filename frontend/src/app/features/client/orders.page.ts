import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { cleanPhone, isValidPhone, normalizePhone } from '../../core/phone';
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
        <p class="muted">Historique client, ou recherche visiteur par référence et téléphone.</p>
      </div>
      @if (auth.isLoggedIn()) {
        <div class="grid-3" style="margin-bottom:16px">
          <article class="card kpi"><span class="tiny">Total</span><strong>{{ commandes().length }}</strong></article>
          <article class="card kpi"><span class="tiny">En cours</span><strong>{{ enCours() }}</strong></article>
          <article class="card kpi"><span class="tiny">Livrées</span><strong>{{ livrees() }}</strong></article>
        </div>
      }
      @if (!auth.isLoggedIn()) {
        <form class="card stack" (ngSubmit)="lookup()">
          <p class="muted">Saisissez la référence et le téléphone utilisés à la commande.</p>
          <div class="grid-2">
            <div class="field"><label>Référence</label><input name="ref" [(ngModel)]="reference" placeholder="OKT-0412" required /></div>
            <div class="field"><label>Téléphone</label><input name="tel" [(ngModel)]="telephone" required /></div>
          </div>
          <div class="row wrap">
            <button class="btn" type="submit" [disabled]="busy()">Retrouver la commande</button>
            <a routerLink="/connexion" class="btn-ghost">Se connecter</a>
            @if (last) {
              <a class="btn-ghost btn" [routerLink]="['/commandes', last]">Dernière commande</a>
            }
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
  readonly last = sessionStorage.getItem('okok_last_commande');
  reference = sessionStorage.getItem('okok_last_ref') || '';
  telephone = sessionStorage.getItem('okok_last_tel') || '';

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
    const reference = this.reference.trim().toUpperCase();
    const telephone = normalizePhone(this.telephone);
    if (!reference) {
      this.toast.error('Indiquez la référence de la commande (ex. OKK-…).');
      return;
    }
    if (!isValidPhone(telephone)) {
      this.toast.error('Indiquez le téléphone utilisé pour la commande. Exemple : 690 00 01 11.');
      return;
    }
    this.busy.set(true);
    try {
      const typed = cleanPhone(this.telephone);
      const cmd = await this.api.suiviCommande(reference, telephone).catch((err) => {
        if (typed === telephone) throw err;
        return this.api.suiviCommande(reference, typed);
      });
      sessionStorage.setItem('okok_last_commande', cmd.id_commande);
      sessionStorage.setItem('okok_last_tel', telephone);
      sessionStorage.setItem('okok_last_ref', cmd.reference);
      await this.router.navigate(['/commandes', cmd.id_commande]);
    } catch (err) {
      const status = (err as { status?: number }).status;
      this.toast.error(
        status === 404 || status === 403
          ? 'Aucune commande ne correspond à cette référence et à ce numéro.'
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
