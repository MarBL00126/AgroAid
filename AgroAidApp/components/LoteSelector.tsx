import { Pressable, ScrollView, StyleSheet, Text } from 'react-native';

import { colors } from '@/constants/colors';
import type { Lote } from '@/services/lotes';

type Props = {
  lotes: Lote[];
  selectedId: number | null;
  onSelect: (id: number | null) => void;
};

export function LoteSelector({ lotes, selectedId, onSelect }: Props) {
  if (lotes.length === 0) {
    return null;
  }

  return (
    <>
      <Text style={styles.label}>Lote (opcional)</Text>
      <ScrollView
        contentContainerStyle={styles.row}
        horizontal
        showsHorizontalScrollIndicator={false}
      >
        <Chip
          label="Sin lote"
          onPress={() => onSelect(null)}
          selected={selectedId === null}
        />
        {lotes.map((lote) => (
          <Chip
            key={lote.id}
            label={`${lote.nombre} - ${Math.round(lote.area_ha)} ha`}
            onPress={() => onSelect(lote.id)}
            selected={selectedId === lote.id}
          />
        ))}
      </ScrollView>
    </>
  );
}

function Chip({
  label,
  selected,
  onPress
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, selected && styles.chipSelected]}
    >
      <Text style={[styles.chipText, selected && styles.chipTextSelected]}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  label: {
    color: colors.text.secondary,
    fontSize: 13,
    fontWeight: '700'
  },
  row: {
    gap: 8
  },
  chip: {
    borderColor: colors.surface.border,
    borderRadius: 20,
    borderWidth: 1,
    justifyContent: 'center',
    minHeight: 40,
    paddingHorizontal: 14
  },
  chipSelected: {
    backgroundColor: colors.brand.primary,
    borderColor: colors.brand.primary
  },
  chipText: {
    color: colors.text.primary,
    fontWeight: '600'
  },
  chipTextSelected: {
    color: colors.text.inverse
  }
});
