import { Component, OnDestroy, inject, signal } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { pollWhileVisible } from '../../core/poll';
import { detailOf } from '../../core/errors';
import { labelOf } from '../../core/labels';
import { SuiviLivraison } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { memoriserSuivi } from '../../core/suivi';
import { MapComponent } from '../../shared/map.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-track-page',
  imports: [MapComponent, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Course</p>
        <h1>Suivi</h1>
        <p class="muted">Position du livreur dès que la tournée démarre.</p>
      </div>
      @if (suivi(); as s) {
        <div class="card stack">
          <div class="between">
            <strong>{{ s.reference_commande || s.reference }}</strong>
            <span class="chip">{{ (s.statut_livraison || s.statut_commande || 'EN_PREPARATION') | label }}</span>
          </div>
          @if (!s.id_livraison) {
            <p class="muted">La course n’est pas encore prête. Le suivi s’ouvre dès que la cuisine marque la commande prête.</p>
          } @else {
            <p class="tiny">Prise en charge {{ s.heure_prise_en_charge || '—' }} · Remise {{ s.heure_remise || '—' }}</p>
            @if (s.carteDisponible) {
              <app-map [lat]="lat()" [lon]="lon()" />
            } @else {
              <p class="muted">La carte s’affiche dès que le livreur est en route.</p>
            }
          }
        </div>
      } @else {
        <div class="empty">Suivi indisponible. Ouvrez-le depuis la commande, avec le téléphone utilisé au paiement.</div>
      }
    </main>
  `,
})
export class TrackPage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);
  readonly suivi = signal<SuiviLivraison | null>(null);
  readonly lat = signal(3.8667);
  readonly lon = signal(11.5167);
  private stopPoll?: () => void;
  private failed = false;

  constructor() {
    // Lien de suivi ouvert : le jeton est dans le fragment (#). On le garde sur l'appareil puis on l'efface de l'adresse.
    const id = this.route.snapshot.paramMap.get('id') || '';
    const jeton = this.route.snapshot.fragment || '';
    if (id && /^[A-Za-z0-9_-]{20,}$/.test(jeton)) {
      memoriserSuivi(id, '', jeton);
      history.replaceState(history.state, '', location.pathname + location.search);
    }
    void this.load();
    this.stopPoll = pollWhileVisible(() => void this.load(), 30000);
  }

  ngOnDestroy(): void {
    this.stopPoll?.();
  }

  private async load(): Promise<void> {
    const id = this.route.snapshot.paramMap.get('id') || '';
    try {
      let suivi: SuiviLivraison;
      try {
        suivi = await this.api.livraisonCommande(id);
      } catch {
        suivi = await this.api.suivi(id);
      }
      this.announce(suivi);
      this.suivi.set(suivi);
      this.failed = false;
      if (suivi.position) {
        this.lat.set(Number(suivi.position.lat));
        this.lon.set(Number(suivi.position.lon));
      }
    } catch (err) {
      // Rechargé toutes les 30 s : on ne prévient qu'une fois tant que l'erreur dure.
      if (!this.failed) this.toast.error(detailOf(err, 'Le suivi n’a pas pu être mis à jour.'));
      this.failed = true;
    }
  }

  private announce(next: SuiviLivraison): void {
    const prev = this.suivi();
    const before = prev?.statut_livraison || prev?.statut_commande;
    const now = next.statut_livraison || next.statut_commande;
    if (!prev || !now || before === now) return;
    if (now === 'EN_COURS' || now === 'EN_LIVRAISON') this.toast.show('Votre livreur est en route.');
    else if (now === 'LIVREE') this.toast.success('Commande livrée. Bon appétit !');
    else if (now === 'INCIDENT') this.toast.error('Un incident est signalé sur la livraison. L’équipe okok vous recontacte.');
    else if (now === 'ANNULEE') this.toast.error('La livraison a été annulée.');
    else this.toast.show(`Nouveau statut : ${labelOf(now).toLowerCase()}.`);
  }
}
