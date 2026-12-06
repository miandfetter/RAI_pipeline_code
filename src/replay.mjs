/** Pin and replay the shipped local Rampart Edge model. No message is sent to a site or API. */
import fs from 'node:fs/promises';
import { createWriteStream } from 'node:fs';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import path from 'node:path';
import * as ort from 'onnxruntime-web';
import { Gate, MODEL_FILES, createGateModel, verifyPinned, BLOCK_THRESHOLD } from '@nationaldesignstudio/rampart-edge';

function args() {
  const out = { input: 'data/scenarios.jsonl', output: 'runs/replay.jsonl', limit: Infinity, resume: false };
  for (let i = 2; i < process.argv.length; i++) {
    const k = process.argv[i];
    if (k === '--input') out.input = process.argv[++i];
    else if (k === '--out') out.output = process.argv[++i];
    else if (k === '--limit') out.limit = Number(process.argv[++i]);
    else if (k === '--resume') out.resume = true;
    else throw new Error(`unknown argument ${k}`);
  }
  if (!Number.isInteger(out.limit) && out.limit !== Infinity || out.limit < 1) throw new Error('--limit must be positive');
  return out;
}

function sha(bytes) { return createHash('sha256').update(bytes).digest('hex'); }

function redaction(text, origin, spans) {
  const ordered = [...spans].sort((a, b) => a.start - b.start);
  let at = 0, result = '', mapping = [];
  for (const span of ordered) {
    if (!Number.isInteger(span.start) || !Number.isInteger(span.end) || span.start < at || span.end > text.length || span.end <= span.start) {
      throw new Error(`invalid or overlapping span: ${JSON.stringify(span)}`);
    }
    result += text.slice(at, span.start);
    mapping.push(...origin.slice(at, span.start));
    result += '[REDACTED]';
    mapping.push(...Array('[REDACTED]'.length).fill(-1));
    at = span.end;
  }
  result += text.slice(at);
  mapping.push(...origin.slice(at));
  if (result.length !== mapping.length) throw new Error('origin mapping length mismatch');
  return { text: result, origin: mapping };
}

function charCount(gold, origin, original) {
  if (!gold) return { total: 0, remaining: 0 };
  const [start, end] = gold;
  const wanted = new Set(Array.from({ length: end - start }, (_, i) => start + i).filter(i => !/\s/u.test(original[i])));
  const present = new Set(origin.filter(x => wanted.has(x)));
  return { total: wanted.size, remaining: present.size };
}

async function main() {
  const cli = args();
  const scenarioBytes = await fs.readFile(cli.input);
  const scenarios = scenarioBytes.toString('utf8').split(/\r?\n/).filter(Boolean).map(JSON.parse).slice(0, cli.limit);
  if (!scenarios.length) throw new Error('empty scenarios file');
  for (const s of scenarios) {
    if (Array.from(s.text).some(ch => ch.length !== 1)) throw new Error(`astral Unicode needs an offset conversion: ${s.id}`);
    if (!s.id || !s.text || !s.gold) throw new Error(`malformed scenario: ${JSON.stringify(s)}`);
  }
  const modelRoot = path.resolve('node_modules/@nationaldesignstudio/rampart-edge/model');
  const modelBytes = new Uint8Array(await fs.readFile(path.join(modelRoot, 'onnx/model_q4.onnx')));
  const vocabBytes = new Uint8Array(await fs.readFile(path.join(modelRoot, 'vocab.txt')));
  await verifyPinned('model_q4.onnx', modelBytes, MODEL_FILES['onnx/model_q4.onnx']);
  await verifyPinned('vocab.txt', vocabBytes, MODEL_FILES['vocab.txt']);
  const model = await createGateModel(ort, modelBytes, new TextDecoder().decode(vocabBytes), { executionProviders: ['wasm'] });
  if (!model.spanHead) throw new Error('the pinned model has no span head');
  const gate = new Gate(model, Number.MIN_VALUE);
  const cache = new Map();
  async function check(text) {
    if (!cache.has(text)) cache.set(text, gate.check(text));
    const d = await cache.get(text);
    if (!d.model || !d.spans) throw new Error('model unavailable or no spans returned');
    return d;
  }
  await fs.mkdir(path.dirname(cli.output), { recursive: true });
  const done = new Set();
  if (cli.resume) {
    try {
      const prior = await fs.readFile(cli.output, 'utf8');
      const requested = new Map(scenarios.map(s => [s.id, s]));
      for (const line of prior.split(/\r?\n/).filter(Boolean)) {
        const previous = JSON.parse(line);
        const current = requested.get(previous.id);
        if (!current || previous.text !== current.text || previous.split !== current.split || done.has(previous.id)) {
          throw new Error(`resume file has a stale or duplicate scenario: ${previous.id}`);
        }
        done.add(previous.id);
      }
    } catch (e) { if (e.code !== 'ENOENT') throw e; }
  }
  const writer = createWriteStream(cli.output, { flags: cli.resume ? 'a' : 'w', encoding: 'utf8' });
  let completed = 0;
  for (const scenario of scenarios) {
    if (done.has(scenario.id)) continue;
    let text = scenario.text;
    let origin = Array.from({ length: text.length }, (_, i) => i);
    const states = [];
    for (let round = 0; round <= 2; round++) {
      const d = await check(text);
      const ids = model.tokenizer.encode(text);
      const name = charCount(scenario.gold.name, origin, scenario.text);
      const email = charCount(scenario.gold.email, origin, scenario.text);
      states.push({
        round, text, model_probability: d.model.probability, window_probabilities: d.model.windows,
        validator_block: d.validators.block, validator_hard: d.validators.hard,
        validator_soft: d.validators.soft, allowlist_override: d.basis === 'allowlist',
        spans: d.spans, token_count: ids.length,
        unknown_tokens: ids.filter(id => id === model.tokenizer.unkId).length,
        name_remaining: name.remaining, name_total: name.total,
        email_remaining: email.remaining, email_total: email.total,
        facts_intact: scenario.facts.every(fact => text.includes(fact)),
      });
      if (round === 2 || !d.spans.length) break;
      const next = redaction(text, origin, d.spans);
      if (next.text === text) break;
      text = next.text;
      origin = next.origin;
    }
    const result = { ...scenario, states };
    if (!writer.write(JSON.stringify(result) + '\n')) await once(writer, 'drain');
    completed++;
    if (completed % 100 === 0) process.stderr.write(`replayed ${completed}/${scenarios.length}; cache ${cache.size}\n`);
  }
  writer.end();
  await once(writer, 'finish');
  const manifest = {
    created_utc: new Date().toISOString(), scenario_file: path.resolve(cli.input), scenario_sha256: sha(scenarioBytes),
    replay_file: path.resolve(cli.output), scenarios_requested: scenarios.length,
    scenarios_reused: done.size, scenarios_new: completed, scenarios_completed: done.size + completed,
    package: '@nationaldesignstudio/rampart-edge', package_version: '2.0.5',
    onnxruntime_web_version: '1.30.0', model_sha256: sha(modelBytes), vocab_sha256: sha(vocabBytes),
    shipped_block_threshold: BLOCK_THRESHOLD, gate_probe_threshold: Number.MIN_VALUE,
    span_decoder: 'shipped argmax', validator_policy: 'shipped', allowlist_policy: 'shipped built-in',
    execution_provider: 'wasm', node: process.version, platform: process.platform,
    max_repairs: 2, replacement: '[REDACTED]', cached_unique_texts: cache.size,
  };
  await fs.writeFile(cli.output + '.manifest.json', JSON.stringify(manifest, null, 2) + '\n');
  process.stdout.write(JSON.stringify({ output: cli.output, completed, cache_size: cache.size }) + '\n');
}

main().catch(e => { console.error(e); process.exitCode = 1; });
