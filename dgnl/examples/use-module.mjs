import { readFile } from 'node:fs/promises';
import { assessProfiles } from '../index.mjs';
const input = JSON.parse(
  await readFile(new URL('../mock/hai-ho-so-bloom-ro-rang.json', import.meta.url), 'utf8'),
);
const result = assessProfiles(input);
console.log(
  JSON.stringify(
    result.profiles.learningProfile.topics.map((t) => ({
      topic: t.topicLabel,
      learning: t.bloomEstimate.displayLabel,
      test: result.profiles.mockExamProfile.topics.find((z) => z.topicId === t.topicId)
        .bloomEstimate.displayLabel,
    })),
    null,
    2,
  ),
);
