// Pocket Pay, a small wallet: website -> login and accounts -> database.
const crypto = require("crypto"), Redis = require("ioredis");
const { call, serve, log, now, sleep, port, Refused } = require("./common");
const sign = (user, key) => crypto.createHmac("sha256", key).update(user).digest("hex");

const parts = {
  website: () => serve({
    "/signin": (b) => call(port("login"), "/token", b),
    "/send": async (b) => { await call(port("login"), "/check", { user: b.user, token: b.token }); return call(port("accounts"), "/move", b); },
  }, "bank.html"),
  login: () => serve({
    "/token": ({ user }) => ({ user, token: sign(String(user), "demo-key-1") }),
    "/check": ({ user, token }) => { // a new key for checking, but the old one still signs
      if (sign(String(user), now.change === "key" ? "demo-key-2" : "demo-key-1") !== token) throw new Refused(401, "the sign-in is not valid");
      return { user };
    },
  }),
  accounts: () => {
    const db = new Redis({ host: "127.0.0.1", port: port("database"), maxRetriesPerRequest: 0, enableReadyCheck: false, disableClientInfo: true, retryStrategy: () => 1000 });
    db.on("error", (e) => log.error(`database: ${e.message}`));
    serve({ "/move": async ({ user, amount }) => { await sleep(3); return { sent: +amount || 0, balance: await db.decrby(`balance:${user}`, Math.min(500, Math.max(1, Math.floor(+amount) || 1))) + 100_000 }; } });
  },
  database: () => require("./database"),
};
parts[process.env.PART]();
