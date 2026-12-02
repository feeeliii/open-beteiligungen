import quellenListe from '../data/quellen.json';

/** Link innerhalb der Seite, berücksichtigt den Basis-Pfad (GitHub Pages). */
export function url(pfad = ''): string {
  const basis = import.meta.env.BASE_URL.replace(/\/$/, '');
  return `${basis}/${pfad.replace(/^\//, '')}`;
}

const REPO = 'https://github.com/feeeliii/open-beteiligungen/blob/main/';
const quellen: Record<string, any> = Object.fromEntries((quellenListe as any[]).map((q) => [q.id, q]));

export function quelle(id: string) {
  const q = quellen[id] ?? { id, titel: id, url: '' };
  const link = q.url?.startsWith('http') ? q.url : q.url ? REPO + q.url : '';
  return { ...q, link };
}

export function euro(wert: number | null | undefined): string {
  if (wert === null || wert === undefined) return '–';
  const a = Math.abs(wert);
  const f = (x: number, d = 1) => x.toLocaleString('de-DE', { maximumFractionDigits: d });
  if (a >= 1e9) return `${f(wert / 1e9, 2)} Mrd. €`;
  if (a >= 1e6) return `${f(wert / 1e6)} Mio. €`;
  if (a >= 1e3) return `${f(wert / 1e3, 0)} Tsd. €`;
  return `${f(wert, 0)} €`;
}

export function zahl(wert: number | null | undefined): string {
  return wert === null || wert === undefined ? '–' : wert.toLocaleString('de-DE', { maximumFractionDigits: 0 });
}

export function datum(iso: string | null | undefined): string {
  if (!iso) return '';
  const [j, m, t] = iso.split('-');
  return t ? `${t}.${m}.${j}` : iso;
}

export function zeitraum(von?: string | null, bis?: string | null): string {
  if (von && bis) return `${datum(von)} – ${datum(bis)}`;
  if (von) return `ab ${datum(von)}`;
  if (bis) return `bis ${datum(bis)}`;
  return '';
}
