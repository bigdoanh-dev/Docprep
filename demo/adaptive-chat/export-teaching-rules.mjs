// Python runtime consumes this reviewed configuration, never the Node demo server.
import { readFile, writeFile } from 'node:fs/promises';
import { TEACHING_STANDARDS } from './profiles.mjs';
import { TOPIC_RULES } from './topic-router.mjs';

const path = new URL('../../backend/config/adaptive-teaching.json', import.meta.url);
const output = JSON.stringify({ version: 'imported-profile-teaching-v5', topicVersion: 'keyword-topics-v1',
  standards: TEACHING_STANDARDS, topics: TOPIC_RULES }, null, 2) + '\n';
if (process.argv.includes('--check')) {
  if (await readFile(path, 'utf8') !== output) throw new Error('Run node demo/adaptive-chat/export-teaching-rules.mjs');
} else await writeFile(path, output, 'utf8');
