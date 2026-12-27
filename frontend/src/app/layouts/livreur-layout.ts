import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ToastService } from '../core/toast.service';
import { IconComponent } from '../shared/icon.component';
import { LogoComponent } from '../shared/logo.component';

@Component({
  selector: 'app-livreur-layout',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, LogoComponent, IconComponent],
  template: `
    <div class="app-shell">
      <header class="page topbar">
        <app-logo subtitle="Espace livreur" />
        <nav class="livreur-top-nav">
          <a routerLink="/livreur/courses" routerLinkActive="active">Courses</a>
          <a routerLink="/livreur/course" routerLinkActive="active">En cours</a>
          <a routerLink="/livreur/historique" routerLinkActive="active">Historique</a>
          <a routerLink="/livreur/compte" routerLinkActive="active">Compte</a>
        </nav>
        <button class="side-logout" type="button" [disabled]="busy" (click)="logout()">
          <app-icon name="logout" [size]="18" />
          Déconnexion
        </button>
      </header>
      <div id="contenu"><router-outlet /></div>
      <nav class="bottom-nav">
        <a routerLink="/livreur/courses" routerLinkActive="active"><app-icon name="bike" /> Courses</a>
        <a routerLink="/livreur/course" routerLinkActive="active"><app-icon name="map" /> En cours</a>
        <a routerLink="/livreur/historique" routerLinkActive="active"><app-icon name="list" /> Historique</a>
        <a routerLink="/livreur/compte" routerLinkActive="active"><app-icon name="user" /> Compte</a>
      </nav>
    </div>
  `,
})
export class LivreurLayout {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  busy = false;

  async logout(): Promise<void> {
    this.busy = true;
    await this.auth.logout();
    this.busy = false;
    this.toast.show('Vous êtes déconnecté.');
    await this.router.navigateByUrl('/connexion');
  }
}
