import { environment } from '../../environments/environment';

export const DISH_PHOTOS = [
  { src: '/photos/okok-manioc.jpg', label: 'Okok et manioc' },
  { src: '/photos/okok-mixe.jpg', label: 'Okok servi' },
  { src: '/photos/okok-feuilles.jpg', label: 'Feuilles d’okok' },
  { src: '/photos/batons-manioc.jpg', label: 'Bâtons de manioc' },
] as const;

export function dishKind(idOrName: string): string {
  const value = idOrName.toLowerCase();
  if (value.includes('feuille')) return 'feuilles';
  if (value.includes('bâton') || value.includes('baton')) return 'baton';
  if (value.includes('salé') || value.includes('sale') || value.includes('naturel')) return 'sale';
  return 'sucre';
}

export function mediaSrc(imageUrl?: string): string {
  if (!imageUrl) return '';
  if (imageUrl.startsWith('/media/')) {
    const origin = environment.apiBase.replace(/\/api\/v1\/?$/, '');
    return origin ? `${origin}${imageUrl}` : imageUrl;
  }
  return imageUrl;
}

export function dishPhoto(idOrName: string, imageUrl?: string): string {
  if (imageUrl) return mediaSrc(imageUrl);
  switch (dishKind(idOrName)) {
    case 'feuilles':
      return '/photos/okok-feuilles.jpg';
    case 'baton':
      return '/photos/batons-manioc.jpg';
    case 'sale':
      return '/photos/okok-manioc.jpg';
    default:
      return '/photos/okok-mixe.jpg';
  }
}

export async function compressDishPhoto(file: File): Promise<Blob> {
  if (!file.type.startsWith('image/')) {
    throw { status: 422, detail: 'Choisissez un fichier image.' };
  }
  const bitmap = await createImageBitmap(file);
  const max = 1200;
  const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) throw { status: 422, detail: 'Impossible de lire cette photo.' };
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.82));
  if (!blob) throw { status: 422, detail: 'Impossible de préparer cette photo.' };
  return blob;
}

export function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject({ status: 422, detail: 'Impossible de lire cette photo.' });
    reader.readAsDataURL(blob);
  });
}
