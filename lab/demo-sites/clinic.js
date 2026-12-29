// City Care, appointments of a hospital: website -> booking -> doctors and reminders.
const fs = require("fs");
const { call, serve, log, now, sleep, port } = require("./common");
const DOCTORS = { heart: "Dr. Rao", skin: "Dr. Mehta", eyes: "Dr. Iyer" };
let number = 300;

const parts = {
  website: () => serve({ "/book": (b) => call(port("booking"), "/appointments", b) }, "clinic.html"),
  booking: () => serve({
    "/appointments": async (b) => {
      const { doctor } = await call(port("doctors"), "/free", b);
      const n = ++number;
      await call(port("reminders"), "/remind", { n, doctor }).catch(() => log.warn(`appointment ${n} has no reminder`)); // the patient does not notice
      return { number: n, doctor, time: b.time };
    },
  }),
  doctors: () => serve({ "/free": async (b) => { await sleep(now.change === "slow" ? 1500 + Math.random() * 500 : 6); return { doctor: DOCTORS[b.help] ?? "Dr. Rao" }; } }),
  reminders: () => serve({
    "/remind": async ({ n, doctor }) => {
      const text = fs.readFileSync(now.change === "file" ? "pages/reminder-new.txt" : "pages/reminder.txt", "utf8"); // the new version was sent without its file
      return { text: text.replace("{n}", n).replace("{doctor}", doctor) };
    },
  }),
};
parts[process.env.PART]();
