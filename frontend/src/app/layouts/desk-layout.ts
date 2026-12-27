import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { ToastService } from '../core/toast.service';
import { IconComponent } from '../shared/icon.component';
import { LogoComponent } from '../shared/logo.component';

@Component({
  selector: 'app-desk-layout',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, LogoComponent, IconComponent],
  template: `
    <div class="desk">
      <aside class="side">
        <app-logo [subtitle]="auth.role() === 'ADMIN' || auth.role() === 'SUPERVISEUR' ? 'Administration' : 'Fournisseur'" />
        <nav class="side-nav">
          @for (item of links(); track item.to) {
            <a [routerLink]="item.to" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: item.to === '/admin' || item.to === '/fournisseur' }"><app-icon [name]="item.icon" [size]="16" /> {{ item.label }}</a>
          }
        </nav>
        <div class="side-foot">
          <button class="side-logout" type="button" (click)="logout()">
            <app-icon name="logout" [size]="18" />
            Déconnexion
          </button>
        </div>
      </aside>
      <div class="desk-main">
        <header class="desk-mobile">
          <app-logo [withText]="false" />
          <nav class="row wrap">
            @for (item of links(); track item.to) {
              <a [routerLink]="item.to" routerLinkActive="active" class="chip">{{ item.label }}</a>
            }
          </nav>
          <button class="side-logout" type="button" (click)="logout()">
            <app-icon name="logout" [size]="18" />
            Déconnexion
          </button>
        </header>
        <div id="contenu"><router-outlet /></div>
      </div>
    </div>
  `,
})
export class DeskLayout {
  readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);

  links() {
    if (this.auth.role() === 'FOURNISSEUR') {
      return [
        { to: '/fournisseur', icon: 'dash', label: 'Tableau de bord' },
        { to: '/fournisseur/produits', icon: 'package', label: 'Mes produits' },
        { to: '/fournisseur/proposer', icon: 'plus', label: 'Proposer un produit' },
        { to: '/fournisseur/commandes', icon: 'list', label: 'Commandes' },
        { to: '/fournisseur/livraisons', icon: 'map', label: 'Livraisons' },
        { to: '/fournisseur/avis', icon: 'star', label: 'Avis clients' },
        { to: '/fournisseur/compte', icon: 'user', label: 'Compte' },
      ];
    }
    return [
      { to: '/admin', icon: 'dash', label: 'Tableau de bord' },
      { to: '/admin/catalogue', icon: 'store', label: 'Catalogue' },
      { to: '/admin/menus', icon: 'food', label: 'Menus' },
      { to: '/admin/livraisons', icon: 'bike', label: 'Livraisons' },
      { to: '/admin/utilisateurs', icon: 'users', label: 'Utilisateurs' },
      { to: '/admin/ventes', icon: 'wallet', label: 'Ventes directes' },
      { to: '/admin/paiements', icon: 'wallet', label: 'Paiements' },
      { to: '/admin/avis', icon: 'star', label: 'Avis & litiges' },
      { to: '/admin/promos', icon: 'package', label: 'Promotions' },
      { to: '/admin/parametres', icon: 'settings', label: 'Paramètres' },
    ];
  }

  async logout(): Promise<void> {
    await this.auth.logout();
    this.toast.show('Vous êtes déconnecté.');
    await this.router.navigateByUrl('/');
  }
}
