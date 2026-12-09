// Голоса Джарвиса. Внешность у помощника одна и не зависит от выбранного голоса.
// Сохраняем идентификаторы голосовых движков для совместимости с настройками.
const VOICES = {
  recordings: { name: "Джарвис", character: "Записанный голос Джарвиса через Fish Audio. Без интернета — готовые записи." },
  jarvis_deep: { name: "Глубокий голос", character: "Более глубокий вариант голоса через Fish Audio." },
  jarvis_radio: { name: "Радиоголос", character: "Чёткий голос с эффектом рации." },
  dmitri: { name: "Мужской голос", character: "Мужской голос без дополнительных эффектов." },
  ruslan: { name: "Голос инженера", character: "Мужской голос с тембром инженера." },
  irina: { name: "Женский голос", character: "Женский голос Джарвиса." },
  clone: { name: "Копия голоса", character: "Локальная копия голоса, если она настроена." },
  none: { name: "Без озвучивания", character: "Ответы отображаются на экране без голосовой озвучки." },
};

// Единая визуальная палитра Джарвиса. Голос больше не меняет модель, броню или цвет.
export const JARVIS_APPEARANCE = {
  name: "Джарвис",
  character: "Постоянный визуальный образ помощника.",
  palette: { armour: 0x9c0d14, plate: 0xe2a53c, frame: 0x3b3d44, light: 0x8fe3ff, spark: 0xf2fdff },
};

export const AGENTS = VOICES;

export function getAgent(voiceId) {
  return { ...(VOICES[voiceId] ?? { ...VOICES.none, name: voiceId, character: "" }), palette: JARVIS_APPEARANCE.palette };
}

export function getJarvisAppearance() {
  return JARVIS_APPEARANCE;
}
