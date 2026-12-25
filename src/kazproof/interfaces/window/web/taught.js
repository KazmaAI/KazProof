// One sentence to an agent is enough once it knows KazProof. This page teaches it with one button. It starts no agent and sends nothing.
import { button, copy, el, muted, program, row, state, text } from "./parts.js";

// `sentence` is what the person says to the agent, and `after` what comes then.
export function taught(app, sentence, after = null) {
  const t = app.t, node = el("div", { class: "taught" });
  const draw = (known, problem) => node.replaceChildren(...(known.ready ? [state("ok", t("agents.skill.ready")), el("ol", {}, el("li", {}, t("agents.skill.open")), el("li", {}, t("agents.skill.say"), el("div", { class: "command" }, el("code", { dir: "auto" }, sentence), copy(sentence))), after ? el("li", {}, after) : null)]
    : [text(t("agents.skill.about")), row(button(t(known.places.some((x) => x.state === "old") ? "agents.skill.renew" : "agents.skill.add"), app.attempt(add), { class: "primary" })), muted(t("agents.skill.where"))]), ...(problem ? [state("error", t("agents.skill.refused")), program(problem)] : []));
  const look = async () => { const answer = await app.ask("agents.skill", {}); return answer.result ?? answer; };
  async function add() {
    try { await app.start("agents.teach", {}, { title: t("agents.skill.add"), quiet: true }); } catch (problem) { if (problem.kind && problem.kind !== "failed") throw problem; draw(await look(), problem.message); return; }
    draw(await look());
    app.say(t("agents.skill.done"));
  }
  look().then((known) => draw(known), (problem) => node.replaceChildren(state("error", t("agents.skill.unread")), program(problem.message)));
  return node;
}
