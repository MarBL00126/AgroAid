import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '@/constants/colors';
import type { Lote, NdviResponse } from '@/services/lotes';

type Props = {
  lote: Lote;
  ndvi: NdviResponse | null;
  isLoading: boolean;
  error: string | null;
  onRefresh: () => void;
};

const NEUTRAL = '#64748B';
const DEEP_GREEN = '#166534';
const EARLY_STAGES = ['siembra', 'emergencia', 'barbecho'];

function normalize(text: string | null) {
  return (text ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

// En siembra o emergencia un NDVI bajo es esperable: no se marca como alerta
export function semaforoColor(valor: number, etapa: string | null) {
  if (EARLY_STAGES.includes(normalize(etapa)) && valor < 0.4) return NEUTRAL;
  if (valor < 0.2) return colors.risk.critical;
  if (valor < 0.4) return colors.risk.medium;
  if (valor < 0.7) return colors.risk.low;
  return DEEP_GREEN;
}

function formatFecha(iso: string) {
  const [year, month, day] = iso.split('-');
  return `${day}/${month}/${year}`;
}

export function NdviCard({ lote, ndvi, isLoading, error, onRefresh }: Props) {
  const updating = ndvi?.estado === 'actualizando';

  return (
    <View style={styles.card}>
      <Text style={styles.title}>{lote.nombre}</Text>
      <Text style={styles.meta}>
        {Math.round(lote.area_ha)} ha
        {lote.cultivo ? ` - ${lote.cultivo}` : ''}
        {lote.etapa ? ` - ${lote.etapa}` : ''}
      </Text>

      {error ? <Text style={styles.error}>{error}</Text> : null}

      {!ndvi && isLoading ? (
        <View style={styles.inline}>
          <ActivityIndicator color={colors.brand.primary} />
          <Text style={styles.meta}>Cargando NDVI...</Text>
        </View>
      ) : null}

      {ndvi && ndvi.valor === null ? (
        <View style={styles.notice}>
          {updating ? (
            <View style={styles.inline}>
              <ActivityIndicator color={colors.brand.primary} />
              <Text style={styles.noticeText}>
                Buscando la imagen satelital mas reciente. Puede tardar hasta 30
                segundos.
              </Text>
            </View>
          ) : (
            <Text style={styles.noticeText}>
              {ndvi.estado === 'error_fuente'
                ? 'No se pudo consultar el servicio satelital. Proba de nuevo en unos minutos.'
                : 'Sin datos recientes por nubes: no hay imagen satelital limpia de este lote en los ultimos 90 dias.'}
            </Text>
          )}
        </View>
      ) : null}

      {ndvi && ndvi.valor !== null && ndvi.fecha ? (
        <>
          <View style={styles.inline}>
            <View
              style={[
                styles.dot,
                { backgroundColor: semaforoColor(ndvi.valor, lote.etapa) }
              ]}
            />
            <View style={styles.flex}>
              <Text style={styles.value}>{ndvi.valor.toFixed(2)}</Text>
              <Text style={styles.body}>{ndvi.interpretacion}</Text>
            </View>
          </View>

          <Text style={styles.meta}>
            Imagen del {formatFecha(ndvi.fecha)} (hace {ndvi.dias_desde_imagen}{' '}
            dias) - Nubosidad {ndvi.nubosidad}%
          </Text>
          <Text style={styles.meta}>
            Tendencia: {ndvi.tendencia ?? 'sin referencia de hace 15 dias'}
          </Text>

          <Sparkline puntos={ndvi.serie} />

          {ndvi.desactualizado ? (
            <View style={styles.notice}>
              <Text style={styles.noticeText}>
                El dato tiene mas de 10 dias y puede estar desactualizado.
              </Text>
            </View>
          ) : null}

          {updating ? (
            <View style={styles.inline}>
              <ActivityIndicator color={colors.brand.primary} />
              <Text style={styles.meta}>Buscando una imagen mas nueva...</Text>
            </View>
          ) : null}
        </>
      ) : null}

      <Pressable
        accessibilityRole="button"
        disabled={isLoading}
        onPress={onRefresh}
        style={[styles.button, isLoading && styles.disabled]}
      >
        <Text style={styles.buttonText}>Actualizar NDVI</Text>
      </Pressable>
    </View>
  );
}

function Sparkline({ puntos }: { puntos: NdviResponse['serie'] }) {
  const recientes = puntos.slice(-12);

  if (recientes.length < 2) {
    return null;
  }

  return (
    <View accessibilityLabel="Evolucion del NDVI" style={styles.spark}>
      {recientes.map((punto) => (
        <View
          key={punto.fecha}
          style={[
            styles.bar,
            { height: Math.max(3, Math.min(1, Math.max(0, punto.valor)) * 56) }
          ]}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface.card,
    borderColor: colors.surface.border,
    borderRadius: 8,
    borderWidth: 1,
    gap: 8,
    padding: 14
  },
  title: {
    color: colors.text.primary,
    fontSize: 17,
    fontWeight: '700'
  },
  meta: {
    color: colors.text.secondary,
    fontSize: 13
  },
  body: {
    color: colors.text.primary
  },
  flex: {
    flex: 1
  },
  inline: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: 12
  },
  dot: {
    borderRadius: 22,
    height: 44,
    width: 44
  },
  value: {
    color: colors.text.primary,
    fontSize: 30,
    fontWeight: '800'
  },
  spark: {
    alignItems: 'flex-end',
    backgroundColor: colors.surface.muted,
    borderRadius: 8,
    flexDirection: 'row',
    gap: 4,
    height: 70,
    paddingHorizontal: 8,
    paddingVertical: 7
  },
  bar: {
    backgroundColor: colors.brand.primary,
    borderRadius: 2,
    flex: 1
  },
  notice: {
    backgroundColor: '#FEF3C7',
    borderRadius: 8,
    padding: 10
  },
  noticeText: {
    color: '#92400E',
    flexShrink: 1,
    fontSize: 13
  },
  error: {
    color: colors.risk.critical
  },
  button: {
    alignItems: 'center',
    borderColor: colors.surface.border,
    borderRadius: 8,
    borderWidth: 1,
    justifyContent: 'center',
    minHeight: 40
  },
  buttonText: {
    color: colors.brand.primary,
    fontWeight: '700'
  },
  disabled: {
    opacity: 0.55
  }
});
