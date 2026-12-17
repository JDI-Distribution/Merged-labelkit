const PALLET_DEFAULTS = {};
export function configurePalletDefaults(defaults) {
  if (!defaults || !Number(defaults.max_length_in)) throw new Error('Pallet defaults could not be loaded from the server.');
  Object.assign(PALLET_DEFAULTS, defaults);
}


export function defaultConstraints() {
  return { ...PALLET_DEFAULTS };
}

export function normalizeConstraints(raw = {}) {
  const readPositive = (value, fallback) => {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : fallback;
  };
  return {
    max_length_in: readPositive(raw.max_length_in, PALLET_DEFAULTS.max_length_in),
    max_width_in: readPositive(raw.max_width_in, PALLET_DEFAULTS.max_width_in),
    max_height_in: readPositive(raw.max_height_in, PALLET_DEFAULTS.max_height_in),
    max_gross_lbs: readPositive(raw.max_gross_lbs, PALLET_DEFAULTS.max_gross_lbs),
    cases_per_layer: Math.floor(readPositive(raw.cases_per_layer, 0)),
    max_layers: Math.floor(readPositive(raw.max_layers, 0)),
    pallet_base_height_in: readPositive(raw.pallet_base_height_in, PALLET_DEFAULTS.pallet_base_height_in),
  };
}


export function colorToRgb(color) {
  const raw = String(color || '').trim().replace('#', '');
  if (!/^[0-9a-f]{6}$/i.test(raw)) return [0.85, 0.60, 0.29];
  return [0, 2, 4].map(offset => parseInt(raw.slice(offset, offset + 2), 16) / 255);
}



export const packingModel = Object.freeze({
  PALLET_DEFAULTS,
  defaultConstraints,
  normalizeConstraints,
  configurePalletDefaults,
  colorToRgb,
});

globalThis.LabelKitPackingModel = packingModel;
