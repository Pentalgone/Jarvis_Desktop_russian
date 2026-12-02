// Темы оформления. Цвета кнопок и текста записаны в css/themes.css, а здесь —
// материалы и свет для 3D, чтобы шлем, сфера и роботы менялись вместе с окном.

export const DEFAULT_THEME = "graphite";

// armour — корпус, plate — маска и лобовая броня, frame — кабели и механизмы,
// light — свечение, spark — самый горячий цвет, rim — свет сзади, air — туман.
export const THEMES = {
  graphite: {
    title: "Графит",
    description: "Тёмный металл и оранжевый свет",
    armour: 0x585e66, plate: 0xb9bec3, frame: 0x4b4f55,
    light: 0xff8a3d, spark: 0xffe2bd, rim: 0x9fc4e8, air: 0x0c0d0f,
    roughness: 0.92,
  },
  crimson: {
    title: "Багровое золото",
    description: "Красная броня, золото и тёплый свет",
    armour: 0xc4161c, plate: 0xffb63d, frame: 0x6e5140,
    light: 0xffc14d, spark: 0xfff3cf, rim: 0xff5a3c, air: 0x110808,
    roughness: 0.72,
  },
  plum: {
    title: "Слива",
    description: "Розовое золото и лавандовый свет",
    armour: 0x8a6a94, plate: 0xffc2b0, frame: 0x5d4a68,
    light: 0xd9b3ff, spark: 0xfff0f6, rim: 0xff9fb8, air: 0x120c16,
    roughness: 0.7,
  },
};

export function getTheme(name) {
  return THEMES[name] ?? THEMES[DEFAULT_THEME];
}

export function applyTheme(name) {
  document.documentElement.dataset.theme = name in THEMES ? name : DEFAULT_THEME;
}
