import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiFacade } from '../../core/api.facade';
import { pollWhileVisible } from '../../core/poll';
import { detailOf } from '../../core/errors';
import { labelOf } from '../../core/labels';
import { fcfa } from '../../core/money';
import { Incident, Livraison } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';
import { MapComponent, MapPoint } from '../../shared/map.component';

@Component({
  selector: 'app-admin-deliveries-page',
  imports: [FormsModule, LabelPipe, MapComponent],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Logistique</p>
        <h1>Livraisons</h1>
        <p class="muted">Toutes les courses du campus, avec la position GPS dès que le livreur est en route.</p>
      </div>
      <div class="grid-4" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Total</span><strong>{{ items().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Disponibles</span><strong>{{ count('DISPONIBLE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">En cours</span><strong>{{ count('EN_COURS') + count('ASSIGNEE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Incidents</span><strong>{{ incidents().length }}</strong></article>
      </div>
      <section class="card" style="margin-bottom:16px">
        <div class="between">
          <h2>Carte des courses</h2>
          <span class="tiny">{{ markers().length }} position{{ markers().length > 1 ? 's' : '' }} active{{ markers().length > 1 ? 's' : '' }}</span>
        </div>
        @if (error()) {
          <p class="muted">{{ error() }}</p>
        } @else if (!markers().length) {
          <p class="muted">Aucune position GPS active pour le moment. La carte se met à jour dès qu’un livreur envoie sa position.</p>
        }
        <app-map [points]="markers()" [desk]="true" />
      </section>
      <div class="card">
        <table class="table">
          <thead><tr><th>Commande</th><th>Destinataire</th><th>Zone</th><th>Statut</th><th>Livreur</th><th>GPS</th><th>Frais</th></tr></thead>
          <tbody>
            @for (l of items(); track l.id_livraison) {
              <tr>
                <td>{{ l.reference_commande }}</td>
                <td>{{ l.nom_destinataire }} · {{ l.tel_destinataire || '—' }}</td>
                <td>{{ l.nom_zone || l.quartier || l.zone }}</td>
                <td>{{ l.statut_livraison | label }}</td>
                <td>{{ l.livreur || '—' }}</td>
                <td>{{ l.position ? 'Visible' : '—' }}</td>
                <td>{{ fcfa(l.frais_livraison) }}</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
      <section class="stack" style="margin-top:16px">
        <h2>Incidents</h2>
        @if (!incidents().length) { <div class="card empty">Aucun incident signalé.</div> }
        @for (inc of incidents(); track inc.id_incident) {
          <article class="card stack">
            <div class="between"><strong>{{ inc.reference_commande }}</strong><span class="chip">{{ inc.decision_admin | label }}</span></div>
            <p class="tiny">{{ inc.type_incident | label }} · {{ inc.date_signalement.slice(0, 16).replace('T', ' ') }}</p>
            <p>{{ inc.description }}</p>
            <div class="grid-2">
              <div class="field">
                <label>Décision</label>
                <select [(ngModel)]="decisions[inc.id_incident]">
                  <option value="EN_ANALYSE">En analyse</option>
                  <option value="REMPLACEMENT">Remplacement</option>
                  <option value="REMBOURSEMENT">Remboursement</option>
                  <option value="AVOIR">Avoir</option>
                  <option value="CLOTURE">Clôture</option>
                  <option value="SANS_SUITE">Sans suite</option>
                </select>
              </div>
              <div class="field"><label>Commentaire</label><input [(ngModel)]="comments[inc.id_incident]" /></div>
            </div>
            <button class="btn" type="button" (click)="decide(inc)">Enregistrer la décision</button>
          </article>
        }
      </section>
    </main>
  `,
})
export class AdminDeliveriesPage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly items = signal<Livraison[]>([]);
  readonly incidents = signal<Incident[]>([]);
  readonly markers = signal<MapPoint[]>([]);
  readonly error = signal('');
  readonly fcfa = fcfa;
  decisions: Record<string, string> = {};
  comments: Record<string, string> = {};
  private stopPoll?: () => void;

  count(statut: string): number {
    return this.items().filter((l) => l.statut_livraison === statut).length;
  }

  constructor() {
    void this.load();
    this.stopPoll = pollWhileVisible(() => void this.load(), 30000);
  }

  ngOnDestroy(): void {
    this.stopPoll?.();
  }

  private async load(): Promise<void> {
    try {
      const [livraisons, incidents] = await Promise.all([this.api.livraisons(), this.api.incidents()]);
      this.items.set(livraisons.data);
      this.incidents.set(incidents.data);
      this.markers.set(
        livraisons.data
          .filter((liv) => liv.position)
          .map((liv) => ({
            lat: Number(liv.position!.lat),
            lon: Number(liv.position!.lon),
            label: `${liv.reference_commande} · ${liv.livreur || 'Livreur'}`,
          })),
      );
      this.error.set('');
      for (const inc of incidents.data) {
        this.decisions[inc.id_incident] = this.decisions[inc.id_incident] || inc.decision_admin || 'EN_ANALYSE';
        this.comments[inc.id_incident] = this.comments[inc.id_incident] ?? inc.commentaire_admin ?? '';
      }
    } catch (err) {
      this.error.set(detailOf(err, 'Impossible de charger les livraisons.'));
    }
  }

  async decide(inc: Incident): Promise<void> {
    const decision = this.decisions[inc.id_incident];
    if (!decision) {
      this.toast.error('Choisissez une décision pour cet incident.');
      return;
    }
    try {
      await this.api.deciderIncident(inc.id_incident, decision, (this.comments[inc.id_incident] || '').trim());
      this.toast.success(`Décision « ${labelOf(decision).toLowerCase()} » enregistrée.`);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'La décision n’a pas pu être enregistrée.'));
    }
  }
}
