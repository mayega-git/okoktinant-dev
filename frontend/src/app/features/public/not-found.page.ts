import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'app-not-found-page',
  imports: [RouterLink],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Page introuvable</p>
        <h1>Cette page n’existe pas.</h1>
        <p class="muted">Le lien est peut-être ancien. Revenez à l’accueil ou ouvrez la carte de l’okok.</p>
      </div>
      <div class="actions">
        <a routerLink="/" class="btn">Accueil</a>
        <a routerLink="/catalogue" class="btn-ghost">Voir la carte</a>
      </div>
    </main>
  `,
})
export class NotFoundPage {}
