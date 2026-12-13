import { readFile } from 'node:fs/promises';

export const fold = value => String(value).normalize('NFD').replace(/\p{M}/gu, '').replace(/[đĐ]/g, 'd').toLowerCase();
const scalar = value => value.startsWith('"') ? JSON.parse(value) : value.replace(/^'(.*)'$/, '$1');

// Reads only the simple, reviewed-for-format subset used by seed/content/documents.yaml.
// It is deliberately not a general YAML parser or an upload parser.
export async function loadSeedCorpus(path) {
  const lines = (await readFile(path, 'utf8')).split(/\r?\n/), passages = [];
  let document = null, passage = null;
  const flush = () => {
    if (passage) {
      if (!document?.title || !passage.id || !passage.text) throw new Error('Seed corpus thiếu metadata hoặc văn bản.');
      passages.push({ ...passage, document: document.title, documentId: document.id, demoLabel: document.demo_label ?? '' });
    }
    passage = null;
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let match;
    if ((match = /^- id: (.+)$/.exec(line))) { flush(); document = { id: scalar(match[1]) }; }
    else if ((match = /^  (title|demo_label): (.+)$/.exec(line))) document[match[1]] = scalar(match[2]);
    else if ((match = /^    - id: (.+)$/.exec(line))) { flush(); passage = { id: scalar(match[1]) }; }
    else if (passage && (match = /^      (chapter|section|article|competency_code|page): (.+)$/.exec(line))) {
      passage[match[1]] = match[1] === 'page' ? Number(match[2]) : scalar(match[2]);
    } else if (passage && /^      text: >-?\s*$/.test(line)) {
      const block = [];
      while (i + 1 < lines.length && (/^        /.test(lines[i + 1]) || !lines[i + 1].trim())) {
        block.push(lines[++i].trim());
      }
      passage.text = block.join(' ').replace(/\s+/g, ' ').trim();
    }
  }
  flush();
  if (!passages.length || new Set(passages.map(p => p.id)).size !== passages.length) throw new Error('Seed corpus rỗng hoặc trùng ID.');
  return passages;
}

const STOP = new Set('la gi va cua cac nhung mot duoc cho toi minh ban ve hay thi nhu nao sao khong co de trong tren voi khi nay do the nao phan biet giai thich them giup can muon hoi tai vi xin hay chung ta ngan gon chi tiet'.split(' '));
const tokens = value => fold(value).match(/[a-z0-9]+/g)?.filter(t => t.length > 1 && !STOP.has(t)) ?? [];

export function corpusScope(topicId, topicLabel = '') {
  const key = fold(`${topicId} ${topicLabel}`);
  if (/sang.loc|screen/.test(key)) return 'screening';
  if (/dich.te|epidemi|fnd/.test(key)) return 'epidemiology';
  if (/tiem.chung|vac.xin|vaccine|ci.04/.test(key)) return 'vaccination';
  if (/sot.xuat.huyet|dengue/.test(key)) return 'dengue';
  if (/ngo.doc/.test(key)) return 'poisoning';
  if (/tang.huyet.ap|ci.39/.test(key)) return 'hypertension';
  if (/dai.thao.duong|ci.38/.test(key)) return 'diabetes';
  if (/moi.truong|environment/.test(key)) return 'environment';
  return null;
}

function inScope(p, scope) {
  const chapter = fold(p.chapter ?? '');
  if (scope === 'screening') return p.documentId === 'DT-DEMO' && chapter.includes('sang loc');
  if (scope === 'epidemiology') return p.documentId === 'DT-DEMO' && !chapter.includes('sang loc');
  if (scope === 'vaccination') return p.documentId === 'TC-DEMO';
  if (scope === 'dengue') return p.documentId === 'BYT-QD2760-DEMO';
  if (scope === 'poisoning') return p.documentId === 'BYT-NGODOC-DEMO';
  if (scope === 'hypertension') return p.competency_code === 'CI-39';
  if (scope === 'diabetes') return p.competency_code === 'CI-38';
  return false;
}

export function retrieve(corpus, question, topicId, topicLabel = '') {
  const scope = corpusScope(topicId, topicLabel);
  if (!scope) return { passages: [], scope: null, reason: 'Chủ đề này chưa được ánh xạ với kho tài liệu demo.' };
  const candidates = corpus.filter(p => inScope(p, scope));
  const terms = [...new Set(tokens(question))];
  const idf = new Map(terms.map(t => [t, Math.log(1 + corpus.length / (1 + corpus.filter(p => tokens(p.text).includes(t)).length))]));
  const total = [...idf.values()].reduce((a, b) => a + b, 0);
  const ranked = candidates.map(p => {
    const words = new Set(tokens(`${p.chapter} ${p.section} ${p.text}`));
    const heading = new Set(tokens(`${p.chapter} ${p.section}`));
    const covered = terms.reduce((s, t) => s + (words.has(t) ? idf.get(t) : 0), 0);
    return { ...p, coverage: total ? covered / total : 0,
      score: total ? covered / total + terms.reduce((s, t) => s + (heading.has(t) ? 0.08 : 0), 0) : 0 };
  }).filter(p => p.coverage >= 0.35).sort((a, b) => b.score - a.score || a.id.localeCompare(b.id));
  // Avoid filling the context with adjacent concepts when one result is much
  // more relevant. Retain similarly ranked results for questions spanning sections.
  const selected = ranked.filter(p => p.score >= ranked[0].score * 0.75).slice(0, 4);
  return { passages: selected, scope, reason: ranked.length ? null : 'Chưa tìm được đoạn đủ liên quan trong chủ đề đã chọn.' };
}

export function patientSpecific(question) {
  const q = fold(question);
  return /\b(toi (bi|dang|co)|minh (bi|dang bi)|em (bi|dang bi)|benh nhan (cua )?toi|(con|be|bo|me|vo|chong|ong|ba) (nha )?(toi|minh|em))\b/.test(q)
    && /\b(lieu|thuoc gi|dieu tri|chan doan|xu tri|nen lam gi|phai lam sao|co sao khong|di kham|di vien|nen tiem)\b/.test(q);
}
