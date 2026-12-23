import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Paiement } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-admin-payments-page',
  imports: [FormsModule, LabelPipe],
  template: `
    <main class="page-desk">
      <div class="page-head">
        <p class="kicker">Caisse</p>
        <h1>Paiements</h1>
        <p class="muted">Transactions MoMo, Orange Money, sandbox et espèces.</p>
      </div>
      <div class="grid-3" style="margin-bottom:16px">
        <article class="card kpi"><span class="kpi-label">Paiements</span><strong>{{ items().length }}</strong></article>
        <article class="card kpi"><span class="kpi-label">Payés</span><strong>{{ count('PAYE') }}</strong></article>
        <article class="card kpi"><span class="kpi-label">En attente</span><strong>{{ count('EN_ATTENTE') }}</strong></article>
      </div>
      <div class="card">
        <table class="table">
          <thead><tr><th>Référence</th><th>Opérateur</th><th>Montant</th><th>Statut</th><th></th></tr></thead>
          <tbody>
            @for (p of items(); track p.id_paiement) {
              <tr>
                <td>{{ p.reference_transaction }}</td>
                <td>{{ p.operateur | label }}</td>
                <td>{{ fcfa(p.montant_fcfa) }}</td>
                <td>{{ p.statut_paiement | label }}</td>
                <td>
                  @if (confirming() === p.id_paiement) {
                    <div class="stack">
                      <input [(ngModel)]="motif" placeholder="Motif du remboursement" maxlength="255" />
                      <div class="row wrap">
                        <button class="btn-danger" type="button" [disabled]="busy()" (click)="refund(p)">Rembourser {{ fcfa(p.montant_fcfa) }}</button>
                        <button class="btn-ghost btn" type="button" (click)="confirming.set(null)">Annuler</button>
                      </div>
                    </div>
                  } @else if (p.statut_paiement === 'PAYE') {
                    <button class="btn-ghost btn" type="button" (click)="askRefund(p)">Rembourser</button>
                  }
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    </main>
  `,
})
export class AdminPaymentsPage {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  readonly items = signal<Paiement[]>([]);
  readonly busy = signal(false);
  readonly confirming = signal<string | null>(null);
  motif = '';
  readonly fcfa = fcfa;

  count(statut: string): number {
    return this.items().filter((p) => p.statut_paiement === statut).length;
  }

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      this.items.set((await this.api.paiements()).data);
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger les paiements.'));
    }
  }

  askRefund(p: Paiement): void {
    this.motif = '';
    this.confirming.set(p.id_paiement);
  }

  async refund(p: Paiement): Promise<void> {
    const motif = this.motif.trim();
    if (!motif) {
      this.toast.error('Indiquez le motif du remboursement.');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.rembourserPaiement(p.id_paiement, motif);
      this.toast.success(`Remboursement de ${fcfa(p.montant_fcfa)} demandé.`);
      this.confirming.set(null);
      await this.load();
    } catch (err) {
      this.toast.error(detailOf(err, 'Le remboursement n’a pas pu être demandé.'));
    } finally {
      this.busy.set(false);
    }
  }
}
