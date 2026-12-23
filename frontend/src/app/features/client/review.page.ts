import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiFacade } from '../../core/api.facade';
import { detailOf } from '../../core/errors';
import { ToastService } from '../../core/toast.service';

const COMMENT_MAX = 1000;

@Component({
  selector: 'app-review-page',
  imports: [FormsModule],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Après la remise</p>
        <h1>Votre avis</h1>
        <p class="muted">
          @if (nom) {
            {{ nom }} ·
          }
          Note et commentaire visibles par la cuisine et l’administration.
        </p>
      </div>
      <form class="card stack" (ngSubmit)="submit()">
        <div class="field">
          <label>Note</label>
          <select name="note" [(ngModel)]="note">
            <option [ngValue]="5">5 · Excellent</option>
            <option [ngValue]="4">4 · Très bien</option>
            <option [ngValue]="3">3 · Correct</option>
            <option [ngValue]="2">2 · Moyen</option>
            <option [ngValue]="1">1 · Décevant</option>
          </select>
        </div>
        <div class="field">
          <label>Commentaire (facultatif)</label>
          <textarea name="c" [(ngModel)]="commentaire" [maxlength]="max"></textarea>
          <span class="tiny">{{ commentaire.length }} / {{ max }}</span>
        </div>
        <button class="btn" type="submit" [disabled]="busy()">Publier</button>
      </form>
    </main>
  `,
})
export class ReviewPage {
  private readonly api = inject(ApiFacade);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  readonly busy = signal(false);
  readonly max = COMMENT_MAX;
  readonly nom = this.route.snapshot.queryParamMap.get('nom') || '';
  note = 5;
  commentaire = '';

  async submit(): Promise<void> {
    const note = Math.round(Number(this.note));
    if (!Number.isInteger(note) || note < 1 || note > 5) {
      this.toast.error('Choisissez une note entière entre 1 et 5.');
      return;
    }
    const commentaire = this.commentaire.trim().slice(0, COMMENT_MAX);
    const commande = this.route.snapshot.queryParamMap.get('commande') || '';
    if (!commande) {
      this.toast.error('Ouvrez la notation depuis une commande livrée (Mes commandes, puis « Noter ce plat »).');
      return;
    }
    this.busy.set(true);
    try {
      await this.api.deposerAvis(this.route.snapshot.paramMap.get('id') || '', commande, note, commentaire);
      this.toast.success(this.nom ? `Merci ! Votre avis sur ${this.nom} est publié.` : 'Merci ! Votre avis est publié.');
      await this.router.navigateByUrl(commande ? `/commandes/${commande}` : '/commandes');
    } catch (err) {
      this.toast.error(detailOf(err, 'Votre avis n’a pas pu être envoyé.'));
    } finally {
      this.busy.set(false);
    }
  }
}
