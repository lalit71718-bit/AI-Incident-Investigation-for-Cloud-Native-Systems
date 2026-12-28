// The website of the train tickets: it asks the booking service (Java) for every ticket.
const http = require("http");
http.createServer((q, s) => {
  const r = http.request(process.env.NEXT_URL + "/book", { method: "POST", timeout: 6000 }, (a) => { a.resume(); a.on("end", () => { s.statusCode = a.statusCode < 500 ? 200 : 502; s.end("done"); }); });
  r.on("timeout", () => r.destroy(new Error("booking did not answer in time")));
  r.on("error", () => { s.statusCode = 502; s.end("please try again"); });
  r.end();
}).listen(+process.env.PORT, "127.0.0.1");
