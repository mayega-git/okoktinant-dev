import { Component, OnDestroy, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { environment } from '../../../environments/environment';
import { ApiFacade } from '../../core/api.facade';
import { pollWhileVisible } from '../../core/poll';
import { detailOf } from '../../core/errors';
import { Livraison } from '../../core/models';
import { ToastService } from '../../core/toast.service';
import { IconComponent } from '../../shared/icon.component';
import { MapComponent } from '../../shared/map.component';
import { LabelPipe } from '../../shared/label.pipe';

@Component({
  selector: 'app-active-page',
  imports: [RouterLink, IconComponent, MapComponent, LabelPipe],
  template: `
    <main class="page">
      <div class="page-head">
        <p class="kicker">Livraison</p>
        <h1>Course en cours</h1>
      </div>
      @if (!course()) {
        <section class="card">
          <h2>Aucune course active</h2>
          <p class="muted">Acceptez une course disponible pour afficher la carte, l’appel client et la remise PIN.</p>
          <div class="actions" style="margin-top:12px">
            <a routerLink="/livreur/courses" class="btn">Voir les courses</a>
            <a routerLink="/livreur/historique" class="btn-ghost">Historique</a>
          </div>
        </section>
        <section class="card" style="margin-top:16px">
          <h2>Courses ouvertes</h2>
          @if (!ouvertes().length) { <p class="muted">Rien à prendre pour le moment.</p> }
          @for (c of ouvertes(); track c.id_livraison) {
            <div class="between" style="padding:10px 0; border-bottom:1px solid var(--line)">
              <div>
                <strong>{{ c.reference_commande }}</strong>
                <p class="tiny">{{ c.nom_zone || c.quartier }} · {{ c.adresse_livraison || c.adresse }}</p>
              </div>
              <button class="btn" type="button" [disabled]="busy()" (click)="accepter(c.id_livraison)">Accepter</button>
            </div>
          }
        </section>
      } @else {
        <article class="card stack">
          <div class="between">
            <strong>{{ course()!.reference_commande }}</strong>
            <span class="chip">{{ course()!.statut_livraison | label }}</span>
          </div>
          <p>{{ course()!.nom_destinataire }} · {{ course()!.adresse_livraison || course()!.adresse }}</p>
          @if (course()!.repere_livraison) {
            <p class="tiny">Repère : {{ course()!.repere_livraison }}</p>
          }
          <a class="btn-ghost btn" [href]="'tel:' + course()!.tel_destinataire"><app-icon name="phone" /> Appeler</a>
          <app-map />
          @if (course()!.statut_livraison === 'ASSIGNEE') {
            <button class="btn" type="button" (click)="start()">Démarrer la tournée</button>
          }
          <div class="row wrap">
            <a routerLink="/livreur/remise" class="btn">Remise</a>
            <a routerLink="/livreur/incident" class="btn-danger">Incident</a>
            <a routerLink="/livreur/tournee" class="btn-ghost btn">Tournée</a>
          </div>
        </article>
      }
    </main>
  `,
})
export class ActiveCoursePage implements OnDestroy {
  private readonly api = inject(ApiFacade);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);
  readonly course = signal<Livraison | null>(null);
  readonly ouvertes = signal<Livraison[]>([]);
  readonly busy = signal(false);
  private stopGps?: () => void;
  private gpsWarned = false;

  constructor() {
    void this.load();
    this.stopGps = pollWhileVisible(() => void this.ping(), 30000);
  }

  ngOnDestroy(): void {
    this.stopGps?.();
  }

  private async load(): Promise<void> {
    try {
      this.course.set(await this.api.courseActive());
    } catch (err) {
      this.toast.error(detailOf(err, 'Impossible de charger votre course.'));
      return;
    }
    if (!this.course()) {
      try {
        this.ouvertes.set((await this.api.coursesDisponibles()).data);
      } catch {
        this.ouvertes.set([]);
      }
    }
  }

  async accepter(id: string): Promise<void> {
    this.busy.set(true);
    try {
      await this.api.accepterCourse(id);
      this.toast.success('Course acceptée.');
      await this.load();
      await this.router.navigateByUrl('/livreur/course');
    } catch (err) {
      this.toast.error(detailOf(err, 'La course n’a pas pu être acceptée.'));
    } finally {
      this.busy.set(false);
    }
  }

  async start(): Promise<void> {
    const c = this.course();
    if (!c) return;
    let lat: number;
    let lon: number;
    try {
      const pos = await this.position();
      lat = pos.coords.latitude;
      lon = pos.coords.longitude;
    } catch (err) {
      if (environment.demoMode) {
        lat = 3.8667;
        lon = 11.5167;
      } else {
        const denied = (err as GeolocationPositionError).code === 1;
        this.toast.error(
          denied
            ? 'Position GPS refusée : autorisez la localisation pour démarrer la tournée.'
            : 'Position GPS indisponible. Activez la localisation avant de démarrer.',
        );
        return;
      }
    }
    try {
      await this.api.demarrerCourse(c.id_livraison, lat, lon);
      this.toast.success('Tournée démarrée. Le client suit votre position.');
      await this.load();
      void this.ping();
    } catch (err) {
      this.toast.error(detailOf(err, 'La tournée n’a pas pu démarrer.'));
    }
  }

  private position(): Promise<GeolocationPosition> {
    return new Promise((resolve, reject) => {
      if (!('geolocation' in navigator)) {
        reject(new Error('unsupported'));
        return;
      }
      navigator.geolocation.getCurrentPosition(resolve, reject, { enableHighAccuracy: true, timeout: 15000, maximumAge: 20000 });
    });
  }

  private async ping(): Promise<void> {
    const c = this.course();
    if (!c || c.statut_livraison !== 'EN_COURS') return;
    let lat: number;
    let lon: number;
    try {
      const pos = await this.position();
      lat = pos.coords.latitude;
      lon = pos.coords.longitude;
    } catch (err) {
      if (environment.demoMode) {
        await this.api.envoyerPosition(c.id_livraison, 3.8667, 11.5167).catch(() => undefined);
        return;
      }
      if (!this.gpsWarned) {
        this.gpsWarned = true;
        const denied = (err as GeolocationPositionError).code === 1;
        this.toast.error(
          denied
            ? 'Position GPS refusée : autorisez la localisation dans le navigateur pour que le client vous suive.'
            : 'Position GPS indisponible. Vérifiez que la localisation est activée.',
        );
      }
      return;
    }
    try {
      await this.api.envoyerPosition(c.id_livraison, lat, lon);
      this.gpsWarned = false;
    } catch (err) {
      if (!this.gpsWarned) {
        this.gpsWarned = true;
        this.toast.error(detailOf(err, 'Votre position n’a pas pu être envoyée.'));
      }
    }
  }
}
