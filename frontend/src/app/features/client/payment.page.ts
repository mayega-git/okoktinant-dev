import { Component, OnDestroy, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { pollWhileVisible } from '../../core/poll';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande, Paiement } from '../../core/models';
import { labelOf } from '../../core/labels';
import { isValidPhone, normalizePhone } from '../../core/phone';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';
import { environment } from '../../../environments/environment';

const POLL_WINDOW_MS = 3 * 60 * 1000;

@Component({
  selector: 'app-payment-page',
  imports: [FormsModule, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Caisse</p>
        <h1>Paiement</h1>
        <p class="muted">MoMo, Orange Money ou espèces à la remise.</p>
      </div>
      @if (loadError()) {
        <div class="empty">
          <p>{{ loadError() }}</p>
          <button class="btn" type="button" (click)="load()">Réessayer</button>
        </div>
      }
      @if (commande(); as cmd) {
        <div class="stack form-narrow" style="margin-top:18px">
          <div class="card">
            <div class="between"><span>{{ cmd.reference }}</span><strong>{{ fcfa(cmd.montant_total) }}</strong></div>
            <p class="tiny">{{ cmd.nom_destinataire || cmd.nom_visiteur }} · {{ cmd.mode_remise | label }} · {{ cmd.lignes?.[0]?.nom_produit_snapshot }}</p>
          </div>
          @if (expired()) {
            <p class="chip bad">Le délai de 15 minutes pour payer est dépassé. Repassez la commande depuis le panier.</p>
          } @else {
            <p class="tiny">Temps restant pour payer : {{ remain() }}</p>
          }
          @if (!paiement()) {
            <div class="field">
              <label for="operateur">Opérateur</label>
              <select id="operateur" [(ngModel)]="operateur">
                <option value="MTN_MOMO">MTN MoMo</option>
                <option value="ORANGE_MONEY">Orange Money</option>
                @if (sandbox) {
                  <option value="SANDBOX">Mode test</option>
                }
                <option value="ESPECES">Espèces à la remise</option>
              </select>
            </div>
            <div class="field"><label for="tel-payeur">Téléphone payeur</label><input id="tel-payeur" [(ngModel)]="tel" inputmode="tel" autocomplete="tel" /></div>
            <button class="btn" type="button" [disabled]="busy() || expired()" (click)="pay()">Payer</button>
          } @else {
            <p>Statut : <strong>{{ paiement()!.statut_paiement | label }}</strong></p>
            @if (paiement()!.statut_paiement === 'EN_ATTENTE' && operateur !== 'ESPECES') {
              @if (waiting()) {
                <p class="muted">Validez le débit USSD sur votre téléphone. Vérification automatique en cours.</p>
              } @else {
                <p class="muted">Aucune confirmation de l’opérateur pour l’instant. Validez le débit sur votre téléphone, puis vérifiez.</p>
                <button class="btn" type="button" [disabled]="busy()" (click)="checkAgain()">Vérifier le paiement</button>
              }
            }
            @if (paiement()!.statut_paiement === 'ECHOUE') {
              <p class="chip bad">{{ paiement()!.motif_echec || 'Paiement échoué' }}</p>
              <button class="btn" type="button" (click)="paiement.set(null)">Réessayer</button>
            }
          }
        </div>
      }
    </main>
  `,
})
export class PaymentPage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly commande = signal<Commande | null>(null);
  readonly paiement = signal<Paiement | null>(null);
  readonly busy = signal(false);
  readonly remain = signal('15:00');
  readonly fcfa = fcfa;
  readonly waiting = signal(false);
  readonly expired = signal(false);
  readonly loadError = signal('');
  readonly sandbox = !environment.production || environment.demoMode;
  operateur = 'MTN_MOMO';
  tel = sessionStorage.getItem('okok_last_tel') || '';
  private stopPoll?: () => void;
  private pollUntil = 0;
  private tick?: ReturnType<typeof setInterval>;

  constructor() {
    void this.load();
  }

  ngOnDestroy(): void {
    this.stopPoll?.();
    if (this.tick) clearInterval(this.tick);
  }

  async load(): Promise<void> {
    const id = this.route.snapshot.paramMap.get('id') || sessionStorage.getItem('okok_last_commande') || '';
    this.loadError.set('');
    if (!id) {
      this.loadError.set('Aucune commande à payer. Repassez par le panier.');
      return;
    }
    try {
      const cmd = await this.api.commande(id);
      this.commande.set(cmd);
      if (!this.tel) this.tel = cmd.tel_destinataire || cmd.tel_visiteur || '';
      if (cmd.statut_commande !== 'EN_ATTENTE_PAIEMENT') {
        this.toast.show(`La commande ${cmd.reference} est déjà ${labelOf(cmd.statut_commande).toLowerCase()}.`);
        await this.router.navigate(['/confirmation', cmd.id_commande]);
        return;
      }
      this.startCountdown(cmd.expire_reservation_a);
    } catch (err) {
      this.loadError.set(
        (err as { status?: number }).status === 404
          ? 'Commande introuvable. Vérifiez le lien ou repassez par le panier.'
          : detailOf(err, 'Impossible de charger la commande à payer.'),
      );
    }
  }

  async pay(): Promise<void> {
    const cmd = this.commande();
    if (!cmd) return;
    if (this.expired()) {
      this.toast.error('Le délai de paiement est dépassé. Repassez la commande depuis le panier.');
      return;
    }
    const tel = normalizePhone(this.tel);
    if (this.operateur !== 'ESPECES' && !isValidPhone(tel)) {
      this.toast.error('Indiquez le numéro mobile money qui va payer. Exemple : 690 00 01 11.');
      return;
    }
    this.busy.set(true);
    try {
      const paiement = await this.api.payer({
        idCommande: cmd.id_commande,
        montantFcfa: Number(cmd.montant_total),
        operateur: this.operateur,
        telPayeur: tel,
      });
      this.paiement.set(paiement);
      if (this.operateur === 'ESPECES') {
        this.toast.success('Commande confirmée. Vous paierez en espèces à la remise.');
        await this.router.navigate(['/confirmation', cmd.id_commande]);
        return;
      }
      if (paiement.statut_paiement === 'PAYE') {
        this.toast.success('Paiement reçu. Merci !');
        await this.router.navigate(['/confirmation', cmd.id_commande]);
        return;
      }
      this.toast.show(`Demande envoyée à ${labelOf(this.operateur)}. Validez le débit sur votre téléphone.`);
      this.startPolling(paiement.id_paiement);
    } catch (err) {
      this.toast.error(detailOf(err, 'Le paiement n’a pas pu être lancé.'));
    } finally {
      this.busy.set(false);
    }
  }

  async checkAgain(): Promise<void> {
    const pay = this.paiement();
    if (!pay) return;
    this.busy.set(true);
    try {
      await this.refreshPay(pay.id_paiement);
      if (this.paiement()?.statut_paiement === 'EN_ATTENTE') {
        this.toast.show('Toujours en attente de l’opérateur. Nouvelle vérification pendant 3 minutes.');
        this.startPolling(pay.id_paiement);
      }
    } finally {
      this.busy.set(false);
    }
  }

  private startPolling(id: string): void {
    this.stopPolling();
    this.pollUntil = Date.now() + POLL_WINDOW_MS;
    this.waiting.set(true);
    this.stopPoll = pollWhileVisible(() => {
      if (Date.now() > this.pollUntil) {
        this.stopPolling();
        this.toast.show('Pas encore de confirmation de l’opérateur. Validez le débit, puis appuyez sur « Vérifier le paiement ».');
        return;
      }
      void this.refreshPay(id);
    }, 4000);
  }

  private stopPolling(): void {
    this.stopPoll?.();
    this.stopPoll = undefined;
    this.waiting.set(false);
  }

  private async refreshPay(id: string): Promise<void> {
    try {
      const paiement = await this.api.paiement(id, this.commande()?.id_commande || '');
      this.paiement.set(paiement);
      if (paiement.statut_paiement === 'PAYE') {
        this.stopPolling();
        this.toast.success('Paiement reçu. Merci !');
        await this.router.navigate(['/confirmation', paiement.id_commande_ref]);
      }
      if (paiement.statut_paiement === 'ECHOUE') {
        this.stopPolling();
        this.toast.error(paiement.motif_echec ? `Paiement refusé : ${paiement.motif_echec}` : 'Paiement refusé par l’opérateur. Vérifiez votre solde puis réessayez.');
      }
    } catch (err) {
      this.stopPolling();
      this.toast.error(detailOf(err, 'Impossible de vérifier le paiement.'));
    }
  }

  private startCountdown(iso: string): void {
    if (this.tick) clearInterval(this.tick);
    if (!iso || Number.isNaN(new Date(iso).getTime())) return;
    const update = () => {
      const ms = Math.max(0, new Date(iso).getTime() - Date.now());
      const m = Math.floor(ms / 60000);
      const s = Math.floor((ms % 60000) / 1000);
      this.remain.set(`${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`);
      if (ms === 0 && !this.expired() && !this.paiement()) {
        this.expired.set(true);
        if (this.tick) clearInterval(this.tick);
      }
    };
    update();
    this.tick = setInterval(update, 1000);
  }
}
