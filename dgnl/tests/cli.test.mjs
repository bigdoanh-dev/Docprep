import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, existsSync, unlinkSync, rmdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const cli = fileURLToPath(new URL('../cli.mjs', import.meta.url));
test('CLI works from a different cwd, exports two profiles and audit using only fixed policy', () => {
  const temp = mkdtempSync(join(tmpdir(), 'dgnl-cli-')),
    output = join(temp, 'profiles.json'),
    audit = join(temp, 'audit.json');
  try {
    const p = spawnSync(process.execPath, [cli, '--output', output, '--audit', audit], {
      cwd: temp,
      encoding: 'utf8',
      windowsHide: true,
    });
    assert.equal(p.status, 0, p.stderr);
    const summary = JSON.parse(p.stdout),
      profiles = JSON.parse(readFileSync(output, 'utf8')),
      full = JSON.parse(readFileSync(audit, 'utf8'));
    assert.equal(summary.topics[0].learningBloom, 'B4');
    assert.equal(summary.topics[0].testBloom, 'B2');
    assert.equal(profiles.learningProfile.topics.length, 3);
    assert.equal(profiles.mockExamProfile.topics.length, 3);
    assert.equal(full.meta.policySource, 'hardcoded');
  } finally {
    for (const file of [output, audit]) if (existsSync(file)) unlinkSync(file);
    rmdirSync(temp);
  }
});
test('CLI rejects threshold flags and cannot overwrite its input', () => {
  const bad = spawnSync(process.execPath, [cli, '--min-rate', '0.1'], {
    encoding: 'utf8',
    windowsHide: true,
  });
  assert.equal(bad.status, 1);
  assert.match(bad.stderr, /Không có cờ đổi ngưỡng/);
  const input = fileURLToPath(new URL('../mock/it-mau.json', import.meta.url)),
    before = readFileSync(input, 'utf8');
  const same = spawnSync(process.execPath, [cli, '--input', input, '--output', resolve(input)], {
    encoding: 'utf8',
    windowsHide: true,
  });
  assert.equal(same.status, 1);
  assert.equal(readFileSync(input, 'utf8'), before);
  assert.match(same.stderr, /ba file khác nhau/);
});
