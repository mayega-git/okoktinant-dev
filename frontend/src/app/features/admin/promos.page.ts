import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { Promotion } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-promos-page',
  imports: [FormsModule, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Offres</p>
        <h1>Promotions</h1>
        <p class="muted">Réductions campus, actives ou déjà annulées.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Offres</span><strong>{{ promos().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Actives</span><strong>{{ actives() }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Annulées</span><strong>{{ promos().length - actives() }}</strong></article>
      </div>
      <div class="split-desk">
        <form class="card stack" (ngSubmit)="create()">
          <h2>Nouvelle offre</h2>
          <div class="field"><label>Nom</label><input name="nom" [(ngModel)]="nom" required /></div>
          <div class="field"><label>Réduction (%)</label><input name="val" type="number" min="1" max="100" [(ngModel)]="valeur" required /></div>
          <button class="btn" type="submit" [disabled]="busy()">Créer</button>
        </form>
        <div class="stack">
          @for (p of promos(); track p.id_offre) {
            <article class="card between">
              <div>
                <strong>{{ p.nom }}</strong>
                <p class="tiny">{{ p.valeur }} · {{ p.type_reduction | label }} · {{ p.statut | label }}</p>
                <p class="tiny">{{ p.date_debut.slice(0, 10) }} → {{ p.date_fin.slice(0, 10) }}</p>
              </div>
              @if (confirming() === p.id_offre) {
                <div class="row wrap">
                  <button class="btn-danger" type="button" (click)="cancel(p)">Confirmer l’annulation</button>
                  <button class="btn-ghost" type="button" (click)="confirming.set(null)">Garder</button>
                </div>
              } @else if (p.statut === 'ACTIVE') {
                <button class="btn-danger" type="button" (click)="confirming.set(p.id_offre)">Annuler</button>
              }
            </article>
          }
        </div>
      </div>
    </main>
  `,
})
export class AdminPromosPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly promos = signal<Promotion[]>([]);
  readonly busy = signal(false);
  readonly confirming = signal<string | null>(null);
  nom = '';
  valeur: number | string = 10;

  actives(): number {
    return this.promos().filter((p) => p.statut === 'ACTIVE').length;
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.promos.set((await this.api.promotions()).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les promotions.'));
    }
  }

  async create(): Promise<void> {
    const nom = this.nom.trim();
    const valeur = Number(this.valeur);
    if (!nom) {
      this.toast.error('Indiquez le nom de l’offre.');
      return;
    }
    if (!Number.isFinite(valeur) || valeur <= 0 || valeur > 100) {
      this.toast.error('La réduction doit être comprise entre 1 et 100 %.');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.creerPromo({ nom, valeur: String(valeur), typeReduction: 'POURCENTAGE' });
      this.toast.success(`Offre ${nom} (−${valeur} %) créée.`);
      this.nom = '';
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'L’offre n’a pas pu être créée.'));
    } finally {
      this.busy.set(false);
    }
  }

  async cancel(p: Promotion): Promise<void> {
    this.confirming.set(null);
    try {
      await this.api.annulerPromo(p.id_offre);
      this.toast.success(`Offre ${p.nom} annulée.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'L’offre n’a pas pu être annulée.'));
    }
  }
}
