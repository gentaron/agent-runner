// OpenCode に渡す依頼文の末尾に、開発の判断（gentaron/development-reference-mcp の束）を添える。
// つないだだけの MCP は呼ばれないので、着手の前に必ず読む形にする。通信もトークンも使わない。
//   PROMPT=... node judge/preflight.mjs   → 添えたあとの依頼文を標準出力へ
// 束が壊れている・当たりが無いときは、依頼文をそのまま返す（判断の助言であって、安全の関門ではない）。
import fs from "node:fs";
import { createHash } from "node:crypto";

const read = (name) => fs.readFileSync(new URL(`./${name}`, import.meta.url), "utf8");

export async function preflight(prompt) {
  try {
    for (const [name, want] of Object.entries(JSON.parse(read("manifest.json")).sha256)) {
      if (createHash("sha256").update(read(name)).digest("hex") !== want) throw new Error(`${name} が書き出し時と違う`);
    }
    const { decide, formatDecision } = await import("./search.mjs");
    // 夜間スカウトの依頼文は定型文が長いので、「やること」の行があればそこで引く
    const task = /^やること: (.+)$/m.exec(prompt)?.[1] ?? prompt;
    const body = formatDecision(decide(JSON.parse(read("cards.json")), task.slice(0, 300)));
    if (!body) return prompt;
    return `${prompt}\n\n---\n参考: 持ち主の開発の判断基準（上の依頼と食い違うときは、依頼を優先する）\n\n${body.slice(0, 2500)}\n`;
  } catch (e) {
    console.error(`::warning::開発の判断を添えられなかった: ${e.message}`);
    return prompt;
  }
}

if (process.argv[1] && import.meta.url === new URL(`file://${process.argv[1]}`).href) {
  process.stdout.write(await preflight(process.env.PROMPT ?? ""));
}
