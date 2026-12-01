import { stat, readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { assessProfiles, FIXED_LIMITS } from './index.mjs';

const root = dirname(fileURLToPath(import.meta.url));
const options = {
  input: resolve(root, 'mock/hai-ho-so-bloom-ro-rang.json'),
  output: resolve(root, 'output/profiles.json'),
  audit: resolve(root, 'output/audit.json'),
};

try {
  for (let i = 2; i < process.argv.length; i += 2) {
    const flag = process.argv[i];
    if (
      !['--input', '--output', '--audit'].includes(flag) ||
      !process.argv[i + 1] ||
      process.argv[i + 1].startsWith('--')
    ) {
      throw new Error('Dùng --input FILE --output FILE --audit FILE. Không có cờ đổi ngưỡng.');
    }
    options[flag.slice(2)] = resolve(process.argv[i + 1]);
  }
  const paths = Object.values(options).map((p) =>
    process.platform === 'win32' ? p.toLowerCase() : p,
  );
  if (new Set(paths).size !== paths.length)
    throw new Error('Input, output và audit phải là ba file khác nhau.');
  if ((await stat(options.input)).size > FIXED_LIMITS.maxInputBytes)
    throw new Error('Input vượt giới hạn 2 MiB.');
  const text = await readFile(options.input, 'utf8');
  const input = JSON.parse(text.replace(/^\uFEFF/, ''));
  const result = assessProfiles(input);
  for (const [file, value] of [
    [options.output, result.profiles],
    [options.audit, result],
  ]) {
    await mkdir(dirname(file), { recursive: true });
    await writeFile(file, JSON.stringify(value, null, 2) + '\n', 'utf8');
  }
  console.log(
    JSON.stringify(
      {
        profiles: options.output,
        audit: options.audit,
        policyVersion: result.meta.policyVersion,
        topics: result.profiles.learningProfile.topics.map((t) => ({
          topicId: t.topicId,
          topic: t.topicLabel,
          learningBloom: t.bloomEstimate.estimatedBloomLevel,
          learningStatus: t.bloomEstimate.status,
          learningDisplay: t.bloomEstimate.displayLabel,
          testBloom: result.profiles.mockExamProfile.topics.find((z) => z.topicId === t.topicId)
            .bloomEstimate.estimatedBloomLevel,
          testDisplay: result.profiles.mockExamProfile.topics.find((z) => z.topicId === t.topicId)
            .bloomEstimate.displayLabel,
        })),
      },
      null,
      2,
    ),
  );
} catch (error) {
  console.error(JSON.stringify({ message: error.message, issues: error.issues ?? [] }, null, 2));
  process.exitCode = 1;
}
