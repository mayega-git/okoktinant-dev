import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';
import { Livraison } from '../../core/models';
import { MapComponent } from '../../shared/map.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-tour-page',
  imports: [MapComponent, RouterLink, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Itinéraire</p>
        <h1>Tournée</h1>
        <p class="muted">Un arrêt, une adresse, la carte campus.</p>
      </div>
      @if (course(); as c) {
        <div class="grid-3" style="margin-bottom:16px">
          <article class="card kpi"><span class="tiny">Zone</span><strong>{{ c.nom_zone || c.quartier || 'Campus' }}</strong></article>
          <article class="card kpi"><span class="tiny">Arrêts</span><strong>{{ tournee().length || 1 }}</strong></article>
          <article class="card kpi"><span class="tiny">Plats</span><strong>{{ c.nb_articles || c.nb_plats || 1 }}</strong></article>
        </div>
        <div class="card stack">
          <p><strong>{{ c.reference_commande }}</strong> · {{ c.nom_destinataire }}</p>
          <p class="muted">{{ c.adresse_livraison || c.adresse }} · {{ c.tel_destinataire }}</p>
          @if (c.repere_livraison) { <p class="tiny">Repère : {{ c.repere_livraison }}</p> }
          <app-map />
          @for (stop of tournee(); track stop.id_livraison) {
            <p class="tiny">{{ stop.ordre_tournee || '—' }} · {{ stop.reference_commande }} · {{ stop.adresse_livraison || stop.adresse }} · {{ stop.statut_livraison | label }}</p>
          }
          <div class="row wrap">
            <a routerLink="/livreur/course" class="btn">Retour course</a>
            <a routerLink="/livreur/remise" class="btn-ghost">Remise</a>
          </div>
        </div>
      } @else {
        <section class="card">
          <h2>Pas de tournée active</h2>
          <p class="muted">Acceptez une course pour afficher l’itinéraire.</p>
          <a routerLink="/livreur/courses" class="btn" style="margin-top:12px">Voir les courses</a>
        </section>
      }
    </main>
  `,
})
export class TourPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly course = signal<Livraison | null>(null);
  readonly tournee = signal<Livraison[]>([]);

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      const [course, tournee] = await Promise.all([this.api.courseActive(), this.api.tournee()]);
      this.course.set(course);
      this.tournee.set(tournee.data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger la tournée.'));
    }
  }
}
