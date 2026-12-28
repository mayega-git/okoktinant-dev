import { Routes } from '@angular/router';
import { authGuard, passwordGuard, roleGuard } from './core/guards';
import { DeskLayout } from './layouts/desk-layout';
import { LivreurLayout } from './layouts/livreur-layout';
import { PublicLayout } from './layouts/public-layout';

export const routes: Routes = [
  {
    path: '',
    component: PublicLayout,
    children: [
      { path: '', loadComponent: () => import('./features/public/home.page').then((m) => m.HomePage) },
      { path: 'catalogue', loadComponent: () => import('./features/public/catalog.page').then((m) => m.CatalogPage) },
      { path: 'produits/:id', loadComponent: () => import('./features/public/product.page').then((m) => m.ProductPage) },
      { path: 'panier', loadComponent: () => import('./features/public/cart.page').then((m) => m.CartPage) },
      { path: 'connexion', loadComponent: () => import('./features/auth/login.page').then((m) => m.LoginPage) },
      { path: 'inscription', loadComponent: () => import('./features/auth/register.page').then((m) => m.RegisterPage) },
      { path: 'mot-de-passe-oublie', loadComponent: () => import('./features/auth/forgot-password.page').then((m) => m.ForgotPasswordPage) },
      { path: 'otp', loadComponent: () => import('./features/auth/otp.page').then((m) => m.OtpPage) },
      { path: 'checkout', loadComponent: () => import('./features/client/checkout.page').then((m) => m.CheckoutPage) },
      { path: 'paiement/:id', loadComponent: () => import('./features/client/payment.page').then((m) => m.PaymentPage) },
      { path: 'confirmation/:id', loadComponent: () => import('./features/client/confirm.page').then((m) => m.ConfirmPage) },
      { path: 'commandes', loadComponent: () => import('./features/client/orders.page').then((m) => m.OrdersPage) },
      { path: 'commandes/:id', loadComponent: () => import('./features/client/order-detail.page').then((m) => m.OrderDetailPage) },
      { path: 'suivi/:id', loadComponent: () => import('./features/client/track.page').then((m) => m.TrackPage) },
      { path: 'compte', loadComponent: () => import('./features/client/account.page').then((m) => m.AccountPage) },
      { path: 'confidentialite', loadComponent: () => import('./features/legal/confidentialite.page').then((m) => m.ConfidentialitePage) },
      { path: 'avis/:id', canActivate: [authGuard], loadComponent: () => import('./features/client/review.page').then((m) => m.ReviewPage) },
      { path: 'changer-mot-de-passe', canActivate: [authGuard], loadComponent: () => import('./features/auth/password.page').then((m) => m.PasswordPage) },
    ],
  },
  {
    path: 'livreur',
    component: LivreurLayout,
    canActivate: [roleGuard('LIVREUR'), passwordGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'courses' },
      { path: 'courses', loadComponent: () => import('./features/livreur/courses.page').then((m) => m.CoursesPage) },
      { path: 'course', loadComponent: () => import('./features/livreur/active.page').then((m) => m.ActiveCoursePage) },
      { path: 'remise', loadComponent: () => import('./features/livreur/handover.page').then((m) => m.HandoverPage) },
      { path: 'incident', loadComponent: () => import('./features/livreur/incident.page').then((m) => m.IncidentPage) },
      { path: 'tournee', loadComponent: () => import('./features/livreur/tour.page').then((m) => m.TourPage) },
      { path: 'historique', loadComponent: () => import('./features/livreur/history.page').then((m) => m.HistoryPage) },
      { path: 'compte', loadComponent: () => import('./features/livreur/account.page').then((m) => m.LivreurAccountPage) },
      { path: '**', loadComponent: () => import('./features/public/not-found.page').then((m) => m.NotFoundPage) },
    ],
  },
  {
    path: 'fournisseur',
    component: DeskLayout,
    canActivate: [roleGuard('FOURNISSEUR'), passwordGuard],
    children: [
      { path: '', loadComponent: () => import('./features/fournisseur/dashboard.page').then((m) => m.FournisseurDashboardPage) },
      { path: 'produits', loadComponent: () => import('./features/fournisseur/products.page').then((m) => m.FournisseurProductsPage) },
      { path: 'proposer', loadComponent: () => import('./features/fournisseur/propose.page').then((m) => m.ProposePage) },
      { path: 'commandes', loadComponent: () => import('./features/fournisseur/orders.page').then((m) => m.FournisseurOrdersPage) },
      { path: 'livraisons', loadComponent: () => import('./features/fournisseur/deliveries.page').then((m) => m.FournisseurDeliveriesPage) },

      { path: 'avis', loadComponent: () => import('./features/fournisseur/reviews.page').then((m) => m.FournisseurReviewsPage) },
      { path: 'compte', loadComponent: () => import('./features/fournisseur/account.page').then((m) => m.FournisseurAccountPage) },
      { path: '**', loadComponent: () => import('./features/public/not-found.page').then((m) => m.NotFoundPage) },
    ],
  },
  {
    path: 'admin',
    component: DeskLayout,
    canActivate: [roleGuard('ADMIN', 'SUPERVISEUR'), passwordGuard],
    children: [
      { path: '', loadComponent: () => import('./features/admin/dashboard.page').then((m) => m.AdminDashboardPage) },
      { path: 'catalogue', loadComponent: () => import('./features/admin/catalog.page').then((m) => m.AdminCatalogPage) },
      { path: 'menus', loadComponent: () => import('./features/admin/menus.page').then((m) => m.AdminMenusPage) },
      { path: 'livraisons', loadComponent: () => import('./features/admin/deliveries.page').then((m) => m.AdminDeliveriesPage) },
      { path: 'utilisateurs', loadComponent: () => import('./features/admin/users.page').then((m) => m.AdminUsersPage) },
      { path: 'ventes', loadComponent: () => import('./features/admin/sales.page').then((m) => m.AdminSalesPage) },
      { path: 'paiements', loadComponent: () => import('./features/admin/payments.page').then((m) => m.AdminPaymentsPage) },
      { path: 'avis', loadComponent: () => import('./features/admin/reviews.page').then((m) => m.AdminReviewsPage) },
      { path: 'promos', loadComponent: () => import('./features/admin/promos.page').then((m) => m.AdminPromosPage) },
      { path: 'parametres', loadComponent: () => import('./features/admin/settings.page').then((m) => m.AdminSettingsPage) },
      { path: 'commandes/:id', loadComponent: () => import('./features/admin/order-detail.page').then((m) => m.AdminOrderDetailPage) },
      { path: '**', loadComponent: () => import('./features/public/not-found.page').then((m) => m.NotFoundPage) },
    ],
  },
  // Doit rester en dernier : placé dans le groupe public, '**' masquerait les espaces staff.
  {
    path: '',
    component: PublicLayout,
    children: [
      { path: '**', loadComponent: () => import('./features/public/not-found.page').then((m) => m.NotFoundPage) },
    ],
  },
];
