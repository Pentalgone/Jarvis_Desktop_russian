// Формы для дел, напоминаний, заметок и фактов. Всё добавляется прямо в своём разделе.

const MINUTE = 60 * 1000;

// Завтра в указанный час.
function getTomorrow(hours) {
  const moment = new Date();
  moment.setDate(moment.getDate() + 1);
  moment.setHours(hours, 0, 0, 0);
  return moment;
}

// getMoment возвращает время. У последнего варианта его нет: время выбирают в поле.
const REMINDER_TIMES = [
  { title: "10 минут", getMoment: () => new Date(Date.now() + 10 * MINUTE) },
  { title: "1 час", getMoment: () => new Date(Date.now() + 60 * MINUTE) },
  { title: "Завтра в 9:00", getMoment: () => getTomorrow(9) },
  { title: "Другое", getMoment: null },
];

// Местное время в том виде, который понимают поле даты и Python: 2026-12-04T18:00.
function toLocalText(moment, length = 16) {
  const shifted = new Date(moment.getTime() - moment.getTimezoneOffset() * MINUTE);
  return shifted.toISOString().slice(0, length);
}

export class Planner {
  // save(имя функции Python, ...значения) возвращает true, когда запись сохранена.
  constructor(save) {
    this.save = save;
    this.chosenTime = REMINDER_TIMES[0];
    for (const form of document.querySelectorAll("[data-add]")) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        this.submit(form, form.dataset.add, () => [form.elements.text.value]);
      });
    }
    this.form = document.getElementById("reminder-form");
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.submit(this.form, "add_reminder", () => this.getReminder());
    });
    this.createTimes();
  }

  createTimes() {
    this.buttons = REMINDER_TIMES.map((time) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "radio");
      button.textContent = time.title;
      button.addEventListener("click", () => this.chooseTime(time));
      return button;
    });
    document.getElementById("reminder-times").replaceChildren(...this.buttons);
    this.chooseTime(this.chosenTime);
  }

  chooseTime(time) {
    this.chosenTime = time;
    this.buttons.forEach((button, index) => {
      button.setAttribute("aria-checked", String(REMINDER_TIMES[index] === time));
    });
    const { moment } = this.form.elements;
    document.getElementById("reminder-exact").hidden = Boolean(time.getMoment);
    if (time.getMoment) return;
    // Предлагаем завтрашнее утро, а прошедшее время выбрать нельзя.
    moment.min = toLocalText(new Date());
    if (!moment.value || moment.value < moment.min) moment.value = toLocalText(getTomorrow(9));
  }

  getReminder() {
    const { text, moment, repeat } = this.form.elements;
    const { getMoment } = this.chosenTime;
    // Вместе с секундами, иначе «через 10 минут» сработало бы почти на минуту раньше.
    return getMoment
      ? [text.value, toLocalText(getMoment(), 19), ""]
      : [text.value, moment.value, repeat.value];
  }

  async submit(form, name, getValues) {
    const button = form.querySelector('[type="submit"]');
    // Двойное нажатие не должно добавить запись дважды.
    if (button.disabled) return;
    button.disabled = true;
    const isSaved = await this.save(name, ...getValues());
    button.disabled = false;
    if (isSaved) form.elements.text.value = "";
    form.elements.text.focus();
  }
}
