// Pen & Paper, a small online shop: website -> orders -> stock and payment.
const { call, serve, log, now, sleep, port } = require("./common");
const PRICES = { pen: 40, notebook: 120, backpack: 1500 };
let left = 5000, number = 1000;

const parts = {
  website: () => serve({ "/buy": (b) => call(port("orders"), "/orders", b) }, "shop.html"),
  orders: () => serve({
    "/orders": async (b) => {
      const total = PRICES[b.item] ?? 40;
      await call(port("stock"), "/reserve", { item: b.item });
      const paid = await call(port("payment"), "/pay", { method: b.method, total });
      log.info(`order ${++number} is complete`);
      return { order: number, total, receipt: paid.receipt };
    },
  }),
  stock: () => serve({ "/reserve": async () => { await sleep(4); if (--left < 1) left = 5000; return { left }; } }),
  payment: () => serve({
    "/pay": async ({ method, total }) => {
      await sleep(now.change === "slow" ? 1800 + Math.random() * 600 : 8);
      const name = now.change === "bug" ? `${method.split(":")[1].toUpperCase()} Bank` : method; // "upi" has no bank after a colon
      return { receipt: `Rs ${total} paid by ${name}` };
    },
  }),
};
parts[process.env.PART]();
