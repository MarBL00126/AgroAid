import { apiFetch } from '@/services/api';

export type Lote = {
  id: number;
  nombre: string;
  cultivo: string | null;
  etapa: string | null;
  area_ha: number;
  centroide_lat: number;
  centroide_lon: number;
};

export type NdviEstado =
  | 'ok'
  | 'actualizando'
  | 'sin_imagen_limpia'
  | 'error_fuente';

export type NdviPunto = {
  fecha: string;
  valor: number;
  pct_nubes: number;
};

export type NdviResponse = {
  estado: NdviEstado;
  valor: number | null;
  fecha: string | null;
  dias_desde_imagen: number | null;
  tendencia: string | null;
  tendencia_15d: { direction: 'sube' | 'baja' | 'estable'; delta: number } | null;
  nubosidad: number | null;
  interpretacion: string | null;
  desactualizado: boolean;
  serie: NdviPunto[];
};

// Los lotes se dibujan o importan desde la webapp (/lotes); la app solo los consume.
export function listLotes() {
  return apiFetch<Lote[]>('/api/lotes');
}

export function getNdvi(loteId: number) {
  return apiFetch<NdviResponse>(`/api/lotes/${loteId}/ndvi`);
}

export function refreshNdvi(loteId: number) {
  return apiFetch<NdviResponse>(`/api/lotes/${loteId}/ndvi/refresh`, {
    method: 'POST'
  });
}
