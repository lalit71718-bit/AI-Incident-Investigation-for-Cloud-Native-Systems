// A very small database that speaks the language of Redis, so that nobody has to install one. It is a program of its own and sends nothing to AEGIS.
const net = require("net");
const data = new Map();
const run = ([name, key, by]) => {
  switch (String(name).toUpperCase()) {
    case "DECRBY": data.set(key, (data.get(key) ?? 0) - +by); return `:${data.get(key)}\r\n`;
    case "HELLO": return "%3\r\n$6\r\nserver\r\n$5\r\nredis\r\n$7\r\nversion\r\n$5\r\n7.0.0\r\n$5\r\nproto\r\n:3\r\n"; // the greeting of protocol 3
    case "PING": return "+PONG\r\n";
    case "CLIENT": case "SELECT": return "+OK\r\n";
    default: return "-ERR unknown command\r\n";
  }
};
net.createServer((c) => {
  let t = "";
  c.on("error", () => {}).on("data", (d) => {
    t += d;
    for (;;) { // "*2\r\n$4\r\nPING\r\n...": the number of words, then every word with its length
      const lines = t.split("\r\n"), n = +lines[0].slice(1);
      if (lines[0][0] !== "*" || lines.length < 2 * n + 2) return;
      c.write(run(Array.from({ length: n }, (_, i) => lines[2 + 2 * i])));
      t = lines.slice(2 * n + 1).join("\r\n");
    }
  });
}).listen(+process.env.PORT, "127.0.0.1", () => process.send?.({ ready: true }));
process.on("disconnect", () => process.exit(0));
