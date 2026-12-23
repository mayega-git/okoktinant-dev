import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { fcfa } from '../../core/money';
import { Commande, NotificationItem, Produit } from '../../core/models';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-fourn-dash-page',
  imports: [RouterLink, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Cuisine Pichelle</p>
        <h1>Tableau de bord</h1>
        <p class="muted">Stocks, commandes à préparer et alertes du jour.</p>
      </div>
      <div class="grid-3" style="margin:18px 0">
        <article class="card kpi"><span class="kpi-label">Chiffre d’affaires</span><strong>{{ fcfa(ca()) }}</strong><span class="kpi-hint">Cuisine du campus</span></article>
        <article class="card kpi"><span class="kpi-label">Stock bas</span><strong>{{ bas().length }}</strong><span class="kpi-hint">Seuil critique</span></article>
        <article class="card kpi"><span class="kpi-label">Commandes</span><strong>{{ commandes().length }}</strong><span class="kpi-hint">Toutes les références</span></article>
      </div>
      <div class="row wrap">
        <a routerLink="/fournisseur/produits" class="btn">Gérer les produits</a>
        <a routerLink="/fournisseur/commandes" class="btn-ghost">Préparer les commandes</a>
      </div>
      <div class="split-desk" style="margin-top:16px">
        <section class="card">
          <h2>À préparer</h2>
          @for (c of aPreparer(); track c.id_commande) {
            <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
              <div>
                <strong>{{ c.reference }}</strong>
                <p class="muted">{{ c.nom_destinataire || c.nom_visiteur }} · {{ c.statut_commande | label }}</p>
              </div>
              <span>{{ fcfa(c.montant_total) }}</span>
            </div>
          }
        </section>
        <section class="card">
          <h2>Stock bas</h2>
          @if (!bas().length) { <p class="muted">Aucun seuil critique.</p> }
          @for (p of bas(); track p.id_produit) {
            <div class="media-row" style="margin-top:10px">
              <img [src]="dishPhoto(p.nom, p.image_url)" [alt]="p.nom" />
              <div>
                <strong>{{ p.nom }}</strong>
                <p class="tiny">{{ fcfa(p.prix_fcfa) }} · stock {{ p.stock_disponible }}</p>
              </div>
            </div>
          }
        </section>
      </div>
      <section class="stack" style="margin-top:16px">
        <h2>Alertes</h2>
        @for (n of notifs(); track n.id_notification) {
          <article class="card"><strong>Alerte cuisine</strong><p class="muted">{{ n.contenu_rendu }}</p></article>
        }
      </section>
    </main>
  `,
})
export class FournisseurDashboardPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly commandes = signal<Commande[]>([]);
  readonly bas = signal<Produit[]>([]);
  readonly notifs = signal<NotificationItem[]>([]);
  readonly ca = signal(0);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;

  aPreparer(): Commande[] {
    return this.commandes().filter((c) => ['CONFIRMEE', 'EN_PREPARATION', 'PRETE'].includes(c.statut_commande));
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      const [dash, notifs] = await Promise.all([this.api.tableauFournisseur(), this.api.notifications()]);
      this.commandes.set(dash.dernieres_commandes);
      this.bas.set(dash.produits_stock_bas);
      this.ca.set(Number(dash.chiffre_affaires_fcfa));
      this.notifs.set(notifs.data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger le tableau de bord.'));
    }
  }
}
