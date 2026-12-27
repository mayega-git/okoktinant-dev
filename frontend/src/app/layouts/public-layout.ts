import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { ApiFacade } from '../core/api.facade';
import { AuthService } from '../core/auth.service';
import { CartService } from '../core/cart.service';
import { I18nService } from '../core/i18n.service';
import { AssistantComponent } from '../shared/assistant.component';
import { IconComponent } from '../shared/icon.component';
import { LogoComponent } from '../shared/logo.component';

@Component({
  selector: 'app-public-layout',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, LogoComponent, IconComponent, AssistantComponent],
  template: `
    <div class="app-shell">
      @if (!isBare()) {
        <header class="site-header">
          <a routerLink="/"><app-logo /></a>
          <nav class="site-nav">
            <a routerLink="/catalogue" routerLinkActive="active">Menu</a>
            <a routerLink="/panier" routerLinkActive="active">Panier@if (cart.count()) { ({{ cart.count() }}) }</a>
            <a routerLink="/commandes" routerLinkActive="active">Commandes</a>
            @if (auth.isLoggedIn()) {
              <a [routerLink]="auth.accountForRole(auth.role())">Compte</a>
            } @else {
              <a routerLink="/connexion" class="btn">Connexion</a>
            }
          </nav>
          <a routerLink="/panier" class="icon-btn" [attr.aria-label]="cart.count() ? 'Panier, ' + cart.count() + ' article(s)' : 'Panier'">
            <app-icon name="bag" />
            @if (cart.count()) { <span class="cart-badge">{{ cart.count() }}</span> }
          </a>
        </header>
      }
      <div id="contenu"><router-outlet /></div>
      @if (showAssistant()) {
        <app-assistant />
      }
      <nav class="bottom-nav">
        <a routerLink="/" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }"><app-icon name="house" /> Accueil</a>
        <a routerLink="/catalogue" routerLinkActive="active"><app-icon name="food" /> Menu</a>
        <a routerLink="/panier" routerLinkActive="active"><app-icon name="bag" /> Panier@if (cart.count()) { ({{ cart.count() }}) }</a>
        <a [routerLink]="auth.isLoggedIn() ? auth.accountForRole(auth.role()) : '/compte'" routerLinkActive="active"><app-icon name="user" /> Compte</a>
      </nav>
    </div>
  `,
})
export class PublicLayout {
  readonly auth = inject(AuthService);
  readonly cart = inject(CartService);
  private readonly api = inject(ApiFacade);
  readonly i18n = inject(I18nService);
  private readonly router = inject(Router);
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e): e is NavigationEnd => e instanceof NavigationEnd),
      map(() => this.router.url.split('?')[0].split('#')[0]),
      startWith(this.router.url.split('?')[0].split('#')[0]),
    ),
    { initialValue: this.router.url.split('?')[0].split('#')[0] },
  );

  constructor() {
    void this.api.panier().catch(() => undefined);
  }

  isLanding(): boolean {
    return this.url() === '/';
  }

  isBare(): boolean {
    const path = this.url();
    return path === '/' || path === '/connexion' || path === '/inscription' || path === '/otp';
  }

  showAssistant(): boolean {
    const path = this.url();
    return !['/connexion', '/inscription', '/otp', '/paiement'].some((p) => path === p || path.startsWith(`${p}/`));
  }
}
