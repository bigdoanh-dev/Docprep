import { mkdir, writeFile } from 'node:fs/promises';
import { SAMPLES } from './profiles.mjs';

const directory = new URL('./mock-profiles/', import.meta.url);
await mkdir(directory, { recursive: true });
for (const sample of SAMPLES) {
  await writeFile(new URL(`${sample.id}.json`, directory), JSON.stringify(sample.snapshot, null, 2) + '\n', 'utf8');
}
console.log(`Đã xuất ${SAMPLES.length} hồ sơ giả lập vào demo/adaptive-chat/mock-profiles/.`);
