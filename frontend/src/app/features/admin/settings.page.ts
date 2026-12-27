import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiFacade } from '../../core/api.facade';
import { labelJour } from '../../core/creneau';
import { detailOf } from '../../core/errors';
import { Creneau, Zone } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-settings-page',
  imports: [FormsModule, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Campus</p>
        <h1>Paramètres</h1>
        <p class="muted">Zones de livraison et créneaux mardi / jeudi.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Zones</span><strong>{{ zones().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Créneaux</span><strong>{{ creneaux().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Places restantes</span><strong>{{ places() }}</strong></article>
      </div>
      <div class="split-desk">
        <section class="card stack">
          <h2>Zones</h2>
          @for (z of zones(); track z.id_zone) {
            <div class="stack" style="padding:12px 0; border-bottom:1px solid var(--line)">
              <div class="grid-2">
                <div class="field"><label>Nom</label><input [(ngModel)]="z.nom_zone" /></div>
                <div class="field"><label>Tarif FCFA</label><input type="number" [(ngModel)]="z.tarif_fcfa" /></div>
              </div>
              <div class="grid-2">
                <div class="field"><label>Durée max (min)</label><input type="number" [(ngModel)]="z.duree_max_min" /></div>
                <div class="field"><label>Arrêts max</label><input type="number" [(ngModel)]="z.max_arrets_autorises" /></div>
              </div>
              <label class="row"><input type="checkbox" [(ngModel)]="z.active" /> Zone active</label>
              <button class="btn" type="button" (click)="saveZone(z)">Enregistrer la zone</button>
            </div>
          }
        </section>
        <section class="card">
          <h2>Créneaux</h2>
          @for (c of creneaux(); track c.id_creneau) {
            <div class="between" style="padding:12px 0; border-bottom:1px solid var(--line)">
              <div>
                <strong>{{ jour(c) }} {{ c.heure_debut.slice(0,5) }}–{{ c.heure_fin.slice(0,5) }}</strong>
                <p class="tiny">{{ c.reservations_actuelles }} / {{ c.capacite_max }} réservées · {{ c.statut_creneau | label }}</p>
              </div>
              <span>{{ c.places_restantes }} places</span>
            </div>
          }
        </section>
      </div>
    </main>
  `,
})
export class AdminSettingsPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly zones = signal<Zone[]>([]);
  readonly creneaux = signal<Creneau[]>([]);

  places(): number {
    return this.creneaux().reduce((s, c) => s + c.places_restantes, 0);
  }

  jour(c: Creneau): string {
    return c.date_specifique || labelJour(c.jour_semaine) || 'Créneau';
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      const [z, c] = await Promise.all([this.api.zones(true), this.api.creneaux(true)]);
      this.zones.set(z.data);
      this.creneaux.set(c.data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les paramètres.'));
    }
  }

  async saveZone(zone: Zone): Promise<void> {
    if (!zone.nom_zone?.trim()) {
      this.toast.error('Le nom de la zone est obligatoire.');
      return;
    }
    const tarif = Number(zone.tarif_fcfa);
    const duree = Number(zone.duree_max_min);
    const arrets = Number(zone.max_arrets_autorises);
    if (!Number.isFinite(tarif) || tarif < 0) {
      this.toast.error(`${zone.nom_zone} : le tarif doit être un montant positif ou nul.`);
      return;
    }
    if (!Number.isInteger(duree) || duree < 1) {
      this.toast.error(`${zone.nom_zone} : la durée maximale doit être d’au moins 1 minute.`);
      return;
    }
    if (!Number.isInteger(arrets) || arrets < 1) {
      this.toast.error(`${zone.nom_zone} : il faut au moins 1 arrêt autorisé.`);
      return;
    }
    try {
      await this.api.sauverZone(zone.id_zone, {
        nomZone: zone.nom_zone,
        tarifFcfa: Number(zone.tarif_fcfa),
        dureeMaxMin: Number(zone.duree_max_min),
        maxArrets: Number(zone.max_arrets_autorises),
        active: zone.active,
      });
      this.toast.success(`Zone ${zone.nom_zone} mise à jour${zone.active ? '' : ' (désactivée)'}.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, `La zone ${zone.nom_zone} n’a pas pu être enregistrée.`));
    }
  }
}
