import { readFile } from 'node:fs/promises';
import { assessProfiles, FIXED_POLICY } from '../index.mjs';
const catalog = JSON.parse(
  await readFile(new URL('../mock/scenarios.json', import.meta.url), 'utf8'),
);
const summaries = [];
for (const item of catalog) {
  const input = JSON.parse(
    await readFile(new URL('../mock/' + item.file, import.meta.url), 'utf8'),
  );
  if (Object.hasOwn(input, 'policy')) throw new Error(item.file + ': không được chứa policy');
  const result = assessProfiles(input);
  if (result.meta.policy.maxIndependentUnits !== FIXED_POLICY.maxIndependentUnits)
    throw new Error('Unexpected policy');
  summaries.push({
    file: item.file,
    inputCount: input.responses.length,
    selectedCount: result.diagnostics.selectedCount,
    learning: result.profiles.learningProfile.topics.map((t) => ({
      topicId: t.topicId,
      bloom: t.bloomEstimate.estimatedBloomLevel,
      status: t.bloomEstimate.status,
    })),
    test: result.profiles.mockExamProfile.topics.map((t) => ({
      topicId: t.topicId,
      bloom: t.bloomEstimate.estimatedBloomLevel,
      status: t.bloomEstimate.status,
    })),
  });
}
console.log(JSON.stringify({ scenarioCount: summaries.length, summaries }, null, 2));
