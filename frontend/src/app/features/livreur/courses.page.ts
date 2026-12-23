import { Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Livraison } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { IconComponent } from '../../shared/icon.component';

@Component({
  selector: 'app-courses-page',
  imports: [IconComponent, RouterLink],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Tournée campus</p>
        <h1>Courses disponibles</h1>
        <p class="muted">Une seule course active à la fois. Mardi et jeudi, 12h–14h.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="tiny">Ouvertes</span><strong>{{ courses().length }}</strong></article>
        <article class="card kpi"><span class="tiny">Plats</span><strong>{{ plats() }}</strong></article>
        <article class="card kpi"><span class="tiny">Frais cumulés</span><strong>{{ fcfa(frais()) }}</strong></article>
      </div>
      @if (loading()) {
        <div class="skeleton"></div>
      } @else if (!courses().length) {
        <div class="card empty">Aucune course pour le moment. Revenez au prochain créneau ou consultez l’historique.</div>
        <a routerLink="/livreur/historique" class="btn-ghost">Voir l’historique</a>
      } @else {
        <div class="stack">
          @for (c of courses(); track c.id_livraison) {
            <article class="card">
              <div class="between">
                <strong>{{ c.reference_commande }}</strong>
                <span class="chip">{{ c.nom_zone || c.quartier || 'Campus' }}</span>
              </div>
              <p>{{ c.adresse_livraison || c.adresse || 'Adresse communiquée après acceptation' }}</p>
              <p class="tiny">{{ c.nb_articles || c.nb_plats || 1 }} plat(s) · {{ fcfa(c.frais_livraison) }}</p>
              <button class="btn" type="button" (click)="accept(c.id_livraison)"><app-icon name="bike" /> Accepter</button>
            </article>
          }
        </div>
      }
    </main>
  `,
})
export class CoursesPage {
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly loading = signal(true);
  readonly courses = signal<Livraison[]>([]);
  readonly fcfa = fcfa;

  plats(): number {
    return this.courses().reduce((s, c) => s + (c.nb_articles || c.nb_plats || 1), 0);
  }

  frais(): number {
    return this.courses().reduce((s, c) => s + Number(c.frais_livraison), 0);
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.courses.set((await this.api.coursesDisponibles()).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les courses disponibles.'));
    } finally {
      this.loading.set(false);
    }
  }

  async accept(id: string): Promise<void> {
    const ref = this.courses().find((c) => c.id_livraison === id)?.reference_commande;
    try {
      await this.api.accepterCourse(id);
      this.toast.success(ref ? `Course ${ref} acceptée.` : 'Course acceptée.');
      await this.router.navigateByUrl('/livreur/course');
    } catch (err) {
      this.toast.error(detailOf(err, 'La course n’a pas pu être acceptée.'));
      if ((err as { status?: number }).status === 409) await this.load();
    }
  }
}
