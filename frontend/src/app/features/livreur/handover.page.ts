import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { environment } from '../../../environments/environment';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { fcfa } from '../../core/money';
import { Livraison, Paiement } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-handover-page',
  imports: [FormsModule, RouterLink, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Chaîne du chaud</p>
        <h1>Remise</h1>
        <p class="muted">PIN client, température et scellé avant de clôturer la course.</p>
      </div>
      <div class="split-desk">
        <form class="card stack" (ngSubmit)="submit()">
          <div class="field"><label for="pin">Code PIN client</label><input id="pin" name="pin" [(ngModel)]="code" required inputmode="numeric" maxlength="4" autocomplete="one-time-code" /></div>
          <div class="field"><label for="temp">Température à l’arrivée (°C)</label><input id="temp" name="temp" type="number" [(ngModel)]="temp" required /></div>
          <label class="row"><input type="checkbox" [(ngModel)]="scelle" name="scelle" /> Scellé intact</label>
          @if (demo) { <p class="tiny">Démo : PIN 4821, température ≥ 60 °C.</p> }
          <button class="btn" type="submit" [disabled]="busy()">Confirmer la remise</button>
        </form>
        <section class="card">
          <h2>Course</h2>
          @if (course(); as c) {
            <p><strong>{{ c.reference_commande }}</strong></p>
            <p>{{ c.nom_destinataire }}</p>
            <p class="tiny">{{ c.adresse_livraison || c.adresse }} · {{ c.tel_destinataire }}</p>
            <p class="tiny">{{ c.nb_articles || c.nb_plats || 1 }} plat(s) · {{ c.nom_zone || c.quartier }}</p>
            @if (paiement(); as pay) {
              <p class="tiny">Paiement {{ pay.mode_paiement | label }} · {{ pay.statut_paiement | label }}</p>
              @if (pay.mode_paiement === 'ESPECES_LIVRAISON' && pay.statut_paiement !== 'PAYE') {
                <button class="btn" type="button" (click)="encaisser(pay.id_paiement)">Encaisser les espèces</button>
              }
            }
          } @else {
            <p class="muted">Aucune course active. Acceptez une livraison avant la remise.</p>
            <a routerLink="/livreur/courses" class="btn" style="margin-top:12px">Voir les courses</a>
          }
        </section>
      </div>
    </main>
  `,
})
export class HandoverPage {
  private readonly api = inject(ApiFacade);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly demo = environment.demoMode;
  readonly busy = signal(false);
  readonly course = signal<Livraison | null>(null);
  readonly paiement = signal<Paiement | null>(null);
  code = '';
  temp = 65;
  scelle = true;

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    let course: Livraison | null;
    try {
      course = await this.api.courseActive();
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger la course.'));
      return;
    }
    this.course.set(course);
    if (!course) return;
    try {
      this.paiement.set(await this.api.paiementCommande(course.id_commande_ref));
    } catch {
      // Pas encore de paiement enregistré pour cette commande : rien à encaisser.
      this.paiement.set(null);
    }
  }

  async encaisser(id: string): Promise<void> {
    try {
      const pay = await this.api.encaisserEspeces(id);
      this.paiement.set(pay);
      this.toast.success(pay.montant_fcfa ? `Espèces encaissées : ${fcfa(pay.montant_fcfa)}.` : 'Espèces encaissées.');
    } catch (err) {
      this.toast.error(detailOf(err, 'L’encaissement n’a pas été enregistré.'));
    }
  }

  async submit(): Promise<void> {
    const course = this.course();
    if (!course) {
      this.toast.error('Aucune course active : acceptez une livraison avant la remise.');
      return;
    }
    const code = String(this.code ?? '').trim();
    const temp = Number(this.temp);
    if (!/^\d{4}$/.test(code)) {
      this.toast.error('Saisissez le code PIN à 4 chiffres donné par le client.');
      return;
    }
    if (this.temp === null || this.temp === undefined || String(this.temp) === '' || !Number.isFinite(temp)) {
      this.toast.error('Indiquez la température du repas à l’arrivée.');
      return;
    }
    const pay = this.paiement();
    if (pay?.mode_paiement === 'ESPECES_LIVRAISON' && pay.statut_paiement !== 'PAYE') {
      this.toast.error('Encaissez d’abord les espèces avant de confirmer la remise.');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.terminerCourse(course.id_livraison, code, temp, this.scelle);
      sessionStorage.removeItem('okok_course_active');
      this.toast.success(`Livraison ${course.reference_commande} confirmée.`);
      await this.router.navigateByUrl('/livreur/historique');
    } catch (err) {
      this.toast.error(detailOf(err, 'La remise n’a pas pu être confirmée.'));
    } finally {
      this.busy.set(false);
    }
  }
}
