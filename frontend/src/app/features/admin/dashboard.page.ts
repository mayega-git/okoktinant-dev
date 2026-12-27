import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { fcfa } from '../../core/money';
import { Avis, Commande, Livraison, Produit } from '../../core/models';
import { commentaireVisible } from '../../core/offre';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-dash-page',
  imports: [RouterLink, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Administration</p>
        <h1>Pilotage</h1>
        <p class="muted">Créneau campus, stocks, courses et ventes du jour.</p>
      </div>
      <div class="grid-4" style="margin:18px 0">
        <article class="card kpi"><span class="kpi-label">CA du jour</span><strong>{{ fcfa(caJour()) }}</strong><span class="kpi-hint">Aujourd’hui</span></article>
        <article class="card kpi"><span class="kpi-label">CA période</span><strong>{{ fcfa(caPeriode()) }}</strong><span class="kpi-hint">Créneau en cours</span></article>
        <article class="card kpi"><span class="kpi-label">Courses en cours</span><strong>{{ courses() }}</strong><span class="kpi-hint">Assignées ou en tournée</span></article>
        <article class="card kpi"><span class="kpi-label">Incidents ouverts</span><strong>{{ incidents() }}</strong><span class="kpi-hint">À traiter</span></article>
      </div>
      <div class="split-desk">
        <section class="card">
          <div class="between"><h2>Dernières commandes</h2><a routerLink="/admin/ventes" class="tiny">Vente directe</a></div>
          <table class="table">
            <thead><tr><th>Réf.</th><th>Client</th><th>Statut</th><th>Total</th></tr></thead>
            <tbody>
              @for (c of commandes(); track c.id_commande) {
                <tr>
                  <td><a [routerLink]="['/admin/commandes', c.id_commande]">{{ c.reference }}</a></td>
                  <td>{{ c.nom_destinataire || c.nom_visiteur || 'Client' }}</td>
                  <td>{{ c.statut_commande | label }}</td>
                  <td>{{ fcfa(c.montant_total) }}</td>
                </tr>
              }
            </tbody>
          </table>
        </section>
        <div class="stack">
          <section class="card">
            <h2>Courses</h2>
            @for (l of livraisons().slice(0, 5); track l.id_livraison) {
              <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
                <div>
                  <strong>{{ l.reference_commande }}</strong>
                  <p class="muted">{{ l.nom_zone || l.quartier }} · {{ l.statut_livraison | label }}</p>
                </div>
                <span class="tiny">{{ l.livreur || 'À assigner' }}</span>
              </div>
            }
            <a routerLink="/admin/livraisons" class="btn-ghost" style="margin-top:12px">Toutes les livraisons</a>
          </section>
          <section class="card">
            <h2>Stock bas</h2>
            @if (!bas().length) { <p class="muted">Aucun seuil critique.</p> }
            @for (p of bas(); track p.id_produit) {
              <p>{{ p.nom }} · {{ p.stock_disponible }} restant(s)</p>
            }
          </section>
          <section class="card">
            <div class="between"><h2>Avis</h2><a routerLink="/admin/avis" class="tiny">Modérer</a></div>
            @for (a of avis().slice(0, 3); track a.id_avis) {
              <p style="margin:8px 0"><strong>{{ a.auteur_nom || a.auteur }} · {{ a.note }}/5</strong>@if (commentaireVisible(a.commentaire)) {<br /><span class="tiny">{{ commentaireVisible(a.commentaire) }}</span>}</p>
            }
          </section>
        </div>
      </div>
    </main>
  `,
})
export class AdminDashboardPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly commandes = signal<Commande[]>([]);
  readonly livraisons = signal<Livraison[]>([]);
  readonly bas = signal<Produit[]>([]);
  readonly avis = signal<Avis[]>([]);
  readonly caJour = signal(0);
  readonly caPeriode = signal(0);
  readonly courses = signal(0);
  readonly incidents = signal(0);
  readonly fcfa = fcfa;
  readonly commentaireVisible = commentaireVisible;

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    let dash, livraisons, avis;
    try {
      [dash, livraisons, avis] = await Promise.all([this.api.tableauAdmin(), this.api.livraisons(), this.api.avis()]);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger le tableau de bord.'));
      return;
    }
    this.commandes.set(dash.dernieres_commandes);
    this.bas.set(dash.produits_stock_bas);
    this.caJour.set(Number(dash.chiffre_affaires_jour_fcfa));
    this.caPeriode.set(Number(dash.chiffre_affaires_periode_fcfa));
    this.courses.set(dash.livraisons_en_cours);
    this.incidents.set(dash.incidents_ouverts);
    this.livraisons.set(livraisons.data);
    this.avis.set(avis);
  }
}
