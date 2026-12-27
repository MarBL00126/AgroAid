import { useCallback, useEffect, useRef, useState } from 'react';

import {
  getNdvi,
  listLotes,
  refreshNdvi,
  type Lote,
  type NdviResponse
} from '@/services/lotes';

const POLL_MS = 4000;
const POLL_MAX = 45;

export function useLotes() {
  const [lotes, setLotes] = useState<Lote[]>([]);
  const [loteId, setLoteId] = useState<number | null>(null);
  const [ndvi, setNdvi] = useState<NdviResponse | null>(null);
  const [ndviError, setNdviError] = useState<string | null>(null);
  const [isLoadingNdvi, setIsLoadingNdvi] = useState(false);
  const runRef = useRef(0);

  // Sin sesion registrada (403) o sin lotes, la app funciona igual sin esta seccion
  useEffect(() => {
    listLotes()
      .then(setLotes)
      .catch(() => setLotes([]));
  }, []);

  const loadNdvi = useCallback(async (id: number, force = false) => {
    const run = ++runRef.current;
    setNdviError(null);
    setIsLoadingNdvi(true);

    try {
      let data = force ? await refreshNdvi(id) : await getNdvi(id);

      for (let i = 0; run === runRef.current; i++) {
        setNdvi(data);

        if (data.estado !== 'actualizando' || i >= POLL_MAX) {
          break;
        }

        await new Promise((resolve) => setTimeout(resolve, POLL_MS));

        if (run !== runRef.current) {
          return;
        }

        data = await getNdvi(id);
      }
    } catch (err) {
      if (run === runRef.current) {
        setNdviError(
          err instanceof Error ? err.message : 'No se pudo cargar el NDVI.'
        );
      }
    } finally {
      if (run === runRef.current) {
        setIsLoadingNdvi(false);
      }
    }
  }, []);

  const selectLote = useCallback(
    (id: number | null) => {
      runRef.current++;
      setLoteId(id);
      setNdvi(null);
      setNdviError(null);
      setIsLoadingNdvi(false);

      if (id !== null) {
        void loadNdvi(id);
      }
    },
    [loadNdvi]
  );

  const refresh = useCallback(() => {
    if (loteId !== null) {
      void loadNdvi(loteId, true);
    }
  }, [loteId, loadNdvi]);

  useEffect(
    () => () => {
      runRef.current++;
    },
    []
  );

  return {
    lotes,
    loteId,
    lote: lotes.find((l) => l.id === loteId) ?? null,
    ndvi,
    ndviError,
    isLoadingNdvi,
    selectLote,
    refresh
  };
}
