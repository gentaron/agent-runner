import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { preflight } from "./preflight.mjs";

test("依頼文は変えず、末尾に判断基準を添える", async () => {
  const p = "新しいツールを作って、足りない機能を開発して";
  const out = await preflight(p);
  assert.ok(out.startsWith(p + "\n\n---\n"));
  assert.match(out, /# 選び方/);
  assert.ok(out.length < p.length + 2800);
});

test("当たりが無ければ、依頼文をそのまま返す", async () => {
  assert.equal(await preflight("猫の飼い方"), "猫の飼い方");
});

test("夜間スカウトの依頼文は「やること」の行で引く", async () => {
  const out = await preflight("題材: x\n\nやること: 新しいツールを作り始める前にOSSを探す\n\n守ること:\n- a");
  assert.match(out, /ref-oss-first-then-build/);
});

test("非公開リポジトリを出典とするカードを含まない", () => {
  const cards = JSON.parse(fs.readFileSync(new URL("./cards.json", import.meta.url), "utf8"));
  assert.ok(cards.length > 100);
  assert.deepEqual(cards.filter((c) => c.source.type === "repo" && !c.source.public), []);
});
