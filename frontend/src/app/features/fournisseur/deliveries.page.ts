import { Component, OnDestroy, inject, signal } from '@angular/core';
import { ApiFacade } from '../../core/api.facade';
import { pollWhileVisible } from '../../core/poll';
import { detailOf } from '../../core/errors';
import { Commande, SuiviLivraison } from '../../core/models';
import { LabelPipe } from '../../shared/label.pipe';
import { MapComponent, MapPoint } from '../../shared/map.component';

interface CourseFournisseur {
  commande: Commande;
  suivi: SuiviLivraison | null;
}

@Component({
  selector: 'app-fourn-deliveries-page',
  imports: [LabelPipe, MapComponent],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Cuisine</p>
        <h1>Livraisons</h1>
        <p class="muted">Suivi des courses qui emportent vos plats. La position apparaît dès que le livreur est en route.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Courses</span><strong>{{ courses().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">En route</span><strong>{{ enRoute() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Sur la carte</span><strong>{{ markers().length }}</strong></article>
      </div>
      <section class="card" style="margin-bottom:16px">
        <div class="between">
          <h2>Carte de vos livraisons</h2>
          <span class="tiny">Mise à jour toutes les 30 secondes</span>
        </div>
        @if (error()) {
          <p class="muted">{{ error() }}</p>
        } @else if (!markers().length) {
          <p class="muted">Aucune position GPS pour vos courses en ce moment.</p>
        }
        <app-map [points]="markers()" [desk]="true" />
      </section>
      @if (!courses().length && !error()) {
        <div class="card empty">Aucune livraison liée à vos plats pour le moment.</div>
      }
      <div class="stack">
        @for (course of courses(); track course.commande.id_commande) {
          <article class="card">
            <div class="between">
              <strong>{{ course.commande.reference }}</strong>
              <span class="chip">{{ (course.suivi?.statut_livraison || course.commande.statut_commande) | label }}</span>
            </div>
            <p class="muted">{{ course.commande.nom_destinataire || course.commande.nom_visiteur || 'Destinataire' }} · {{ course.commande.adresse_livraison || 'Adresse à confirmer' }}</p>
            @if (course.commande.repere_livraison) {
              <p class="tiny">Repère : {{ course.commande.repere_livraison }}</p>
            }
            @if (!course.suivi?.id_livraison) {
              <p class="tiny">La course s’ouvre dès que la commande est marquée prête.</p>
            } @else if (!course.suivi?.carteDisponible) {
              <p class="tiny">La carte s’affiche dès que le livreur envoie sa position.</p>
            } @else {
              <p class="tiny">Position visible sur la carte.</p>
            }
          </article>
        }
      </div>
    </main>
  `,
})
export class FournisseurDeliveriesPage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  readonly courses = signal<CourseFournisseur[]>([]);
  readonly markers = signal<MapPoint[]>([]);
  readonly error = signal('');
  private stopPoll?: () => void;

  constructor() {
    void this.load();
    this.stopPoll = pollWhileVisible(() => void this.load(), 30000);
  }

  ngOnDestroy(): void {
    this.stopPoll?.();
  }

  enRoute(): number {
    return this.courses().filter((course) => ['ASSIGNEE', 'EN_COURS'].includes(course.suivi?.statut_livraison || '')).length;
  }

  private async load(): Promise<void> {
    try {
      const page = await this.api.commandes();
      const livraisons = page.data.filter((cmd) => cmd.mode_remise === 'LIVRAISON' && cmd.statut_commande !== 'ANNULEE');
      const courses = await Promise.all(
        livraisons.map(async (commande) => {
          try {
            return { commande, suivi: await this.api.livraisonCommande(commande.id_commande) };
          } catch {
            return { commande, suivi: null };
          }
        }),
      );
      this.courses.set(courses);
      this.markers.set(
        courses
          .filter((course) => course.suivi?.carteDisponible && course.suivi.position)
          .map((course) => ({
            lat: Number(course.suivi!.position!.lat),
            lon: Number(course.suivi!.position!.lon),
            label: course.commande.reference,
          })),
      );
      this.error.set('');
    } catch (err) {
      this.error.set(detailOf(err, 'Impossible de charger les livraisons.'));
    }
  }
}
