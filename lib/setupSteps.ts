/** What a company types to send its telemetry. No secrets here: the key comes from the page and stays in the browser. */

export type Language = "python" | "node" | "java" | "dotnet";
export const LANGUAGES: [Language, string][] = [["node", "Node.js"], ["python", "Python"], ["java", "Java"], ["dotnet", ".NET"]];
/** direct: the service sends to AEGIS itself. collector: many services send to one Collector, and only that knows the key. */
export type Way = "direct" | "collector";
export const COLLECTOR_IMAGE = "otel/opentelemetry-collector-contrib:0.167.0";

const INSTALL: Record<Language, string> = {
  node: "npm install @opentelemetry/api @opentelemetry/auto-instrumentations-node",
  python: "pip install opentelemetry-distro opentelemetry-exporter-otlp-proto-http\nopentelemetry-bootstrap -a install",
  java: "curl -L -o opentelemetry-javaagent.jar https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/latest/download/opentelemetry-javaagent.jar",
  dotnet: "# install the OpenTelemetry .NET automatic instrumentation first:\n# https://opentelemetry.io/docs/zero-code/dotnet/\n. $HOME/.otel-dotnet-auto/instrument.sh",
};
const START: Record<Language, string> = {
  node: 'export NODE_OPTIONS="--require @opentelemetry/auto-instrumentations-node/register"\nnode app.js',
  python: "opentelemetry-instrument python app.py",
  java: 'export JAVA_TOOL_OPTIONS="-javaagent:./opentelemetry-javaagent.jar"\njava -jar app.jar',
  dotnet: "./MyApp",
};
export const NOTES: Record<Language, string> = {
  node: "Messages are sent if your app writes them with Pino, Winston or Bunyan. console.log is not sent.",
  python: "Messages are sent if your app writes them with Python's logging. print is not sent.",
  java: "Works with Java 8 and newer. Messages are sent if your app writes them with Logback, Log4j or java.util.logging.",
  dotnet: "Messages are sent if your app writes them with ILogger. We have not tested .NET ourselves yet.",
};

/** A name that is safe inside a command; the same rule for every service. */
export const cleanName = (name: string) => name.trim().toLowerCase().replace(/[^a-z0-9._]+/g, "-").replace(/^[-.]+|-+$/g, "").slice(0, 60);

export const install = (l: Language) => INSTALL[l];

/** The settings and the start command of one service. */
export function start(l: Language, o: { way: Way; endpoint: string; key: string; environment: string; service: string }): string {
  return [
    `export OTEL_SERVICE_NAME=${cleanName(o.service) || "my-service"}`,
    `export OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=${o.environment}`,
    `export OTEL_EXPORTER_OTLP_ENDPOINT=${o.way === "direct" ? o.endpoint : "http://localhost:4318"}`,
    ...(o.way === "direct" ? [`export OTEL_EXPORTER_OTLP_HEADERS="authorization=Bearer%20${o.key}"`] : []),
    "export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf",
    "export OTEL_TRACES_EXPORTER=otlp OTEL_METRICS_EXPORTER=otlp OTEL_LOGS_EXPORTER=otlp",
    START[l],
  ].join("\n");
}

export const collectorFile = (endpoint: string, environment: string) => `receivers:
  otlp:
    protocols:
      http: { endpoint: "0.0.0.0:4318" }
      grpc: { endpoint: "0.0.0.0:4317" }

processors:
  memory_limiter: { check_interval: 1s, limit_mib: 200 }
  resource:
    attributes:
      - { key: deployment.environment.name, value: "${environment}", action: insert }

exporters:
  otlp_http/aegis:
    endpoint: ${endpoint}
    headers:
      authorization: Bearer \${env:AEGIS_CONNECTION_KEY}
    sending_queue:
      batch: { flush_timeout: 2s, min_size: 500, max_size: 2000 }

service:
  pipelines:
    logs: { receivers: [otlp], processors: [memory_limiter, resource], exporters: [otlp_http/aegis] }
    metrics: { receivers: [otlp], processors: [memory_limiter, resource], exporters: [otlp_http/aegis] }
    traces: { receivers: [otlp], processors: [memory_limiter, resource], exporters: [otlp_http/aegis] }
`;

/** Only this computer can reach the Collector; opening it to a network is a decision of the company. */
export const collectorRun = (key: string) => `docker run -d --name aegis-collector --restart unless-stopped \\
  -p 127.0.0.1:4317:4317 -p 127.0.0.1:4318:4318 \\
  -e AEGIS_CONNECTION_KEY=${key} \\
  -v "$PWD/aegis-collector.yaml:/etc/otelcol-contrib/config.yaml:ro" \\
  ${COLLECTOR_IMAGE}`;

export type Connection = {
  id: string; name: string; environment: string; source: "live" | "synthetic"; state: "waiting" | "silent" | "learning" | "on" | "off" | "too much data";
  services: string[]; signals: { logs: boolean; metrics: boolean; traces: boolean }; refused: string[];
};
export type SetupState = { canManage: boolean; website: boolean; slack: boolean; people: number; telemetry: Connection[]; full: boolean };

/** One honest sentence about what AEGIS can see now. `level` full: nothing is missing. */
export function coverage(s: SetupState): { level: "none" | "limited" | "learning" | "full"; text: string } {
  const has = (...states: Connection["state"][]) => s.telemetry.some((c) => states.includes(c.state));
  if (s.full) return { level: "limited", text: "The storage is full. AEGIS cannot save new data now, so it can miss new problems inside your app." };
  if (has("on")) {
    const c = s.telemetry.filter((x) => x.state === "on");
    return c.some((x) => x.signals.traces) ? { level: "full", text: "Full monitoring is on. AEGIS watches every part of your app that sends data." }
      : { level: "limited", text: "The path of the requests (traces) is missing. Without it AEGIS cannot follow a problem from one part of your app to the next." };
  }
  if (has("learning")) return { level: "learning", text: "Your data arrives. AEGIS first learns what is normal. This takes about 30 minutes. Then it starts to watch." };
  const web = s.website ? "AEGIS can only see if your website opens, not which part is broken." : "AEGIS does not watch anything yet.";
  if (has("silent")) return { level: "limited", text: `Your app has stopped sending data. ${web}` };
  if (has("too much data")) return { level: "limited", text: "Your app sends more data than AEGIS can check in time. Connect fewer parts of it." };
  if (has("off")) return { level: "limited", text: "The automatic check is switched off. You can switch it on again on the Monitoring page." };
  if (has("waiting")) return { level: s.website ? "limited" : "none", text: `No data from your app has arrived yet. ${web}` };
  return { level: s.website ? "limited" : "none", text: `${web} Connect your app to find the broken part.` };
}

/** The steps of the page that are done, of four. */
export const doneSteps = (s: SetupState) => ({ website: s.website, telemetry: s.telemetry.some((c) => c.state === "on" || c.state === "learning"), slack: s.slack, people: s.people > 1 });
