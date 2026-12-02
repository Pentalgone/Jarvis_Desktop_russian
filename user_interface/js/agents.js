// Имена, характеры и цвета агентов. У каждого голоса свой робот, и его цвета не зависят
// от темы: armour — корпус, plate — лицо и накладки, frame — механизмы, light — свет,
// spark — самый яркий свет.

export const AGENTS = {
  recordings: {
    name: "Джарвис", character: "Настоящий голос Джарвиса через Fish Audio. Без интернета — готовыми записями.",
    palette: { armour: 0x9c0d14, plate: 0xe2a53c, frame: 0x3b3d44, light: 0x8fe3ff, spark: 0xf2fdff },
  },
  jarvis_deep: {
    name: "Титан", character: "Глубокий живой голос через Fish Audio. Сильный и спокойный рыцарь.",
    palette: { armour: 0x1f6b4c, plate: 0xd99a52, frame: 0x3f4a45, light: 0xffc86b, spark: 0xfff4d6 },
  },
  jarvis_radio: {
    name: "Сигнал", character: "Чёткий, будто говорит по рации. Пилот с зеркальным забралом.",
    palette: { armour: 0xd99a10, plate: 0x8d949e, frame: 0x4a515c, light: 0x63e6ff, spark: 0xe9fdff },
  },
  dmitri: {
    name: "Вектор", character: "Мужской голос без эффектов. Быстрый и точный гонщик.",
    palette: { armour: 0x1d55d8, plate: 0xe6edf5, frame: 0x48566e, light: 0x7fd0ff, spark: 0xf1faff },
  },
  ruslan: {
    name: "Кузнец", character: "Мужской голос. Инженер с шестью объективами и респиратором.",
    palette: { armour: 0xd9571f, plate: 0x79828d, frame: 0x4b4038, light: 0xffb347, spark: 0xfff0cf },
  },
  irina: {
    name: "Аврора", character: "Женский голос. Светлая и внимательная, в золотой тиаре и парящем венце.",
    palette: { armour: 0xef6f94, plate: 0xfff0e6, trim: 0xe6b36a, frame: 0xb98a92, light: 0xffb8ec, spark: 0xfff4fb },
  },
  clone: {
    name: "Эхо", character: "Копия голоса на вашем компьютере. Скрытный, отвечает не сразу.",
    palette: { armour: 0x6540d6, plate: 0xc9bff0, frame: 0x4a4270, light: 0xc29bff, spark: 0xf6efff },
  },
  none: {
    name: "Тишина", character: "Ответы без готовой записи видны только на экране.",
    palette: { armour: 0x55606e, plate: 0x9aa7b5, frame: 0x3e4650, light: 0xa9c4df, spark: 0xf2f7fc },
  },
};

export function getAgent(voiceId) {
  return AGENTS[voiceId] ?? { ...AGENTS.none, name: voiceId, character: "" };
}
