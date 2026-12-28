"use client";

import { useEffect, useRef, useState } from "react";
import { makeApi } from "@/lib/api";

type Group = { channel: string; team: string; link: string };

export function SlackAnswer() {
  const [group, setGroup] = useState<Group | null>(null);
  const [error, setError] = useState("");
  const [back, setBack] = useState("/monitoring");
  const started = useRef(false); // the code of Slack works once

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const q = new URLSearchParams(window.location.search);
    window.history.replaceState(null, "", window.location.pathname);
    const code = q.get("code"), state = q.get("state") ?? "";
    (async () => {
      try { if (sessionStorage.getItem("aegis-slack-back") === "/start") setBack("/start"); } catch { /* stays on Monitoring */ }
      try {
        if (!code) throw new Error(q.get("error") === "access_denied" ? "You did not allow AEGIS in Slack, so nothing was connected." : "Slack sent no answer. Choose Connect Slack again.");
        // The state begins with the company that was open when the person clicked the button.
        setGroup(await makeApi(state.split(".")[0]).send("POST", "/api/monitoring/slack/finish", { code, state }));
      } catch (e) {
        setError((e as Error).message);
      }
    })();
  }, []);

  return (
    <div className="text-sm" aria-live="polite">
      {!group && !error && <p role="status">Please wait…</p>}
      {error && <p role="alert" className="font-semibold text-ui-bad">{error}</p>}
      {group && (
        <>
          <p className="break-words">Done. Alerts now go to <b>#{group.channel}</b> in the Slack of <b>{group.team}</b>. AEGIS has added you to the channel. One step is left: give your team a link to join.</p>
          <a href={group.link} target="_blank" rel="noreferrer" className="btn-secondary mt-4 w-full justify-center">Open the channel</a>
        </>
      )}
      {(group || error) && <a href={group ? `${back}#slack-group` : back} className={`${group ? "btn-primary" : "btn-secondary"} mt-3 w-full justify-center`}>{group ? "Add the link for my team" : back === "/start" ? "Continue the set-up" : "Back to Monitoring"}</a>}
    </div>
  );
}
