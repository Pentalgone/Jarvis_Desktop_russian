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

// Единая палитра Pentalgone: светлый титан, графит и холодное голубое свечение.
export const JARVIS_APPEARANCE = {
  name: "Джарвис",
  character: "Оригинальный человекоподобный андроид Pentalgone JARVIS.",
  palette: { armour: 0x263746, plate: 0xb7c9d8, frame: 0x202a35, light: 0x63d9ff, spark: 0xe7f8ff },
};

export const AGENTS = VOICES;

export function getAgent(voiceId) {
  return { ...(VOICES[voiceId] ?? { ...VOICES.none, name: voiceId, character: "" }), palette: JARVIS_APPEARANCE.palette };
}

export function getJarvisAppearance() {
  return JARVIS_APPEARANCE;
}
