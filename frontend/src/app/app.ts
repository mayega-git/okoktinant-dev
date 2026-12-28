import { Component, inject } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { NavigationEnd, Router, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { ToastService } from './core/toast.service';
import { DemoBarComponent } from './shared/demo-bar.component';
import { IconComponent } from './shared/icon.component';
import { PaymentModeBannerComponent } from './shared/payment-mode-banner.component';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, DemoBarComponent, PaymentModeBannerComponent, IconComponent],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  readonly toast = inject(ToastService);
  private readonly router = inject(Router);
  private readonly title = inject(Title);

  constructor() {
    this.router.events.pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd)).subscribe((e) => {
      this.title.setTitle(titreDe(e.urlAfterRedirects));
    });
  }
}

function titreDe(url: string): string {
  const path = url.split('?')[0].split('#')[0];
  const noms: Record<string, string> = {
    '/': 'Accueil',
    '/catalogue': 'Carte',
    '/panier': 'Panier',
    '/checkout': 'Finaliser',
    '/commandes': 'Commandes',
    '/connexion': 'Connexion',
    '/inscription': 'Inscription',
    '/compte': 'Compte',
    '/confidentialite': 'Confidentialité',
    '/otp': 'Activation',
    '/mot-de-passe-oublie': 'Mot de passe oublié',
    '/changer-mot-de-passe': 'Mot de passe',
  };
  if (noms[path]) return `${noms[path]} · OkokTinent`;
  if (path.startsWith('/produits/')) return 'Okok · OkokTinent';
  if (path.startsWith('/paiement/')) return 'Paiement · OkokTinent';
  if (path.startsWith('/confirmation/')) return 'Confirmation · OkokTinent';
  if (path.startsWith('/commandes/')) return 'Commande · OkokTinent';
  if (path.startsWith('/suivi/')) return 'Suivi · OkokTinent';
  if (path.startsWith('/avis/')) return 'Avis · OkokTinent';
  if (path.startsWith('/livreur') || path.startsWith('/admin') || path.startsWith('/fournisseur')) return 'Espace · OkokTinent';
  return 'Page introuvable · OkokTinent';
}
