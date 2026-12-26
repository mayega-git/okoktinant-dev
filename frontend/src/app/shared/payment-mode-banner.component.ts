import { Component, inject, signal } from '@angular/core';
import { ApiFacade } from '../core/api.facade';

/** R41 : bandeau visible sur tout le site quand les paiements sont simulés (mode SANDBOX). */
@Component({
  selector: 'app-payment-mode-banner',
  template: `
    @if (simule()) {
      <div class="payment-mode-banner" role="note">
        <strong>Démonstration</strong>
        <span>Aucun paiement réel : le mobile money est simulé, aucun argent n'est débité.</span>
      </div>
    }
  `,
})
export class PaymentModeBannerComponent {
  private readonly api = inject(ApiFacade);
  readonly simule = signal(false);

  constructor() {
    void this.api
      .modePaiement()
      .then((m) => this.simule.set(!m.paiementsReels))
      .catch(() => this.simule.set(false));
  }
}
