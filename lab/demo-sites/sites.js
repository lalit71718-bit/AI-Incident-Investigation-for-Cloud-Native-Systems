// The three platforms: their parts, their visitors, and what can break. `say` is what AEGIS should find; it is only shown on the control page and never sent.
const pick = (list) => list[Math.floor(Math.random() * list.length)];
module.exports = {
  shop: {
    name: "Pen & Paper", kind: "Online shop", parts: ["website", "orders", "stock", "payment"],
    visit: (go) => go("/buy", { item: pick(["pen", "notebook", "backpack"]), method: pick(["upi", "card:hdfc"]) }),
    faults: {
      bug: { name: "A new version of payment has a mistake", part: "payment", change: "bug", say: "Server errors in payment. A mistake in the program code: it stops when somebody pays with UPI." },
      stop: { name: "The payment server stops", part: "payment", stop: true, say: "payment does not answer. The orders part cannot connect to it. (The Investigation page names orders, the part in front of it.)" },
      slow: { name: "Payment becomes very slow", part: "payment", change: "slow", say: "payment: answers are slow." },
    },
  },
  clinic: {
    name: "City Care", kind: "Hospital appointments", parts: ["website", "booking", "doctors", "reminders"],
    visit: (go) => go("/book", { help: pick(["heart", "skin", "eyes"]), time: pick(["10:00", "11:30", "16:00"]) }),
    faults: {
      stop: { name: "The booking server stops", part: "booking", stop: true, say: "booking does not answer. The website cannot connect to it. (The Investigation page names website, the part in front of it.)" },
      file: { name: "Reminders fail, and no patient notices", part: "reminders", change: "file", say: "Server errors in reminders. A file that it needs is missing." },
      slow: { name: "The list of doctors becomes slow", part: "doctors", change: "slow", say: "doctors: answers are slow." },
    },
  },
  bank: {
    name: "Pocket Pay", kind: "Money wallet", parts: ["website", "login", "accounts", "database"],
    visit: async (go, me) => {
      me.token ??= (await go("/signin", { user: "visitor" }))?.token;
      return go("/send", { user: "visitor", token: me.token, amount: pick([10, 50, 200]) });
    },
    faults: {
      database: { name: "The database stops", part: "database", stop: true, say: "The database Redis cannot be reached. The accounts part needs it." },
      key: { name: "The sign-in key is changed by mistake", part: "login", change: "key", say: "Many users cannot sign in. Was the sign-in key changed? (The Investigation page finds no fault here: it does not count refused sign-ins.)" },
      all: { name: "The whole platform stops", part: null, stop: true, slow: true, say: "The platform has stopped: nothing arrives any more. This takes about 4 minutes, and only works after 30 minutes of normal use. (The Investigation page has too little data then, and says so.)" },
    },
  },
};
