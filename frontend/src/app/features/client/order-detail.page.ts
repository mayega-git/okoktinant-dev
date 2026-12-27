import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { dishPhoto } from '../../core/dish';
import { ApiFacade } from '../../core/api.facade';
import { AuthService } from '../../core/auth.service';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Commande } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-order-detail-page',
  imports: [RouterLink, FormsModule, LabelPipe],
  template: `
    <main class="page">
      @if (commande(); as cmd) {
        <div class="page-head">
          <p class="kicker">Commande</p>
          <h1>{{ cmd.reference }}</h1>
          <p class="muted">{{ cmd.nom_destinataire || cmd.nom_visiteur }} · {{ cmd.mode_remise | label }} · {{ cmd.date_commande.slice(0, 16).replace('T', ' ') }}</p>
          @if (cmd.adresse_livraison) {
            <p class="tiny">{{ cmd.adresse_livraison }}{{ cmd.repere_livraison ? ' · ' + cmd.repere_livraison : '' }}</p>
          }
        </div>
        <p class="chip">{{ cmd.statut_commande | label }}</p>
        <div class="split-desk" style="margin-top:16px">
          <section class="card">
            <h2>Plats</h2>
            @for (l of cmd.lignes || []; track l.id_ligne_commande; let i = $index) {
              <div class="order-line">
                <img [src]="dishPhoto(l.nom_produit_snapshot)" [alt]="l.nom_produit_snapshot" />
                <div>
                  <strong>{{ l.nom_produit_snapshot }} × {{ l.quantite }}</strong>
                  <p class="tiny">{{ l.nom_accomp_snapshot || 'Sans accompagnement' }}</p>
                  @if (cmd.statut_commande === 'LIVREE' && firstOfProduit(cmd, i)) {
                    <a class="review-link" [routerLink]="['/avis', l.produit]" [queryParams]="{ commande: cmd.id_commande, nom: l.nom_produit_snapshot }">Noter cet okok</a>
                  }
                </div>
                <span>{{ fcfa(l.sous_total) }}</span>
              </div>
            }
          </section>
          <div class="stack">
            <section class="card stack">
              <div class="between"><span>Produits</span><span>{{ fcfa(cmd.montant_produits) }}</span></div>
              <div class="between"><span>Livraison</span><span>{{ fcfa(cmd.frais_livraison) }}</span></div>
              <div class="between"><span>Remise</span><span>{{ fcfa(cmd.montant_remise) }}</span></div>
              <div class="between"><strong>Total</strong><strong>{{ fcfa(cmd.montant_total) }}</strong></div>
            </section>
            <section class="card">
              <h2>Suivi</h2>
              @for (h of cmd.historiques || []; track h.horodatage) {
                <p class="tiny">{{ h.horodatage.slice(0, 16).replace('T', ' ') }} · {{ h.nouveau_statut | label }}</p>
              }
            </section>
            <div class="row wrap">
              <a class="btn" [routerLink]="['/suivi', cmd.id_commande]">Suivre</a>
            </div>
            @if (peutVoirCode(cmd)) {
              @if (codeRemise()) {
                <p><strong>Code de remise : {{ codeRemise() }}</strong></p>
                <p class="tiny">Donnez-le au livreur à la réception. Les codes précédents ne sont plus valables.</p>
              } @else {
                <button class="btn-ghost" type="button" (click)="demanderCode(cmd)">Afficher mon code de remise</button>
              }
            }
            @if (cmd.statut_commande === 'CONFIRMEE' || cmd.statut_commande === 'EN_ATTENTE_PAIEMENT') {
              <div class="field"><label>Motif d’annulation</label><input [(ngModel)]="motif" maxlength="255" /></div>
              @if (confirming()) {
                <p class="tiny">L’annulation est définitive. Confirmer ?</p>
                <div class="row wrap">
                  <button class="btn-danger" type="button" [disabled]="busy()" (click)="cancel()">Oui, annuler</button>
                  <button class="btn-ghost" type="button" [disabled]="busy()" (click)="confirming.set(false)">Garder la commande</button>
                </div>
              } @else {
                <button class="btn-danger" type="button" (click)="askCancel()">Annuler la commande</button>
              }
            }
          </div>
        </div>
      } @else {
        <div class="empty">Détail indisponible. Retrouvez la commande avec la référence et le téléphone depuis la page Commandes.</div>
      }
    </main>
  `,
})
export class OrderDetailPage {
  private readonly api = inject(ApiFacade);
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);
  readonly commande = signal<Commande | null>(null);
  readonly fcfa = fcfa;
  readonly dishPhoto = dishPhoto;
  readonly confirming = signal(false);
  readonly busy = signal(false);
  motif = 'Changement d’horaire';

  constructor() {
    void this.load();
  }

  readonly codeRemise = signal('');

  peutVoirCode(cmd: Commande): boolean {
    return !!this.auth.accessToken() && ['CONFIRMEE', 'EN_PREPARATION', 'PRETE', 'EN_LIVRAISON'].includes(cmd.statut_commande);
  }

  async demanderCode(cmd: Commande): Promise<void> {
    try {
      this.codeRemise.set((await this.api.nouveauCodeRemise(cmd.id_commande)).codeRemise);
    } catch (err) {
      this.toast.error(detailOf(err, 'Le code n’a pas pu être généré.'));
    }
  }

  firstOfProduit(cmd: Commande, index: number): boolean {
    const lignes = cmd.lignes || [];
    return lignes.findIndex((l) => l.produit === lignes[index].produit) === index;
  }

  private async load(): Promise<void> {
    try {
      this.commande.set(await this.api.commande(this.route.snapshot.paramMap.get('id') || ''));
    } catch (err) {
      const status = (err as { status?: number }).status;
      this.toast.error(
        status === 404 || status === 403
          ? 'Commande introuvable avec ce lien. Recherchez-la par référence et téléphone.'
          : detailOf(err, 'Impossible de charger la commande.'),
      );
    }
  }

  askCancel(): void {
    if (!this.motif.trim()) {
      this.toast.error('Indiquez le motif de l’annulation.');
      return;
    }
    this.confirming.set(true);
  }

  async cancel(): Promise<void> {
    const cmd = this.commande();
    if (!cmd) return;
    this.busy.set(true);
    try {
      this.commande.set(await this.api.annulerCommande(cmd.id_commande, this.motif.trim()));
      this.toast.success(`Commande ${cmd.reference} annulée.`);
    } catch (err) {
      this.toast.error(detailOf(err, 'L’annulation n’a pas abouti.'));
    } finally {
      this.busy.set(false);
      this.confirming.set(false);
    }
  }
}
