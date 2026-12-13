const KEYS = { learning: 'learningProfile', mock_exam: 'mockExamProfile' };
const NAMES = { learning: 'Ôn tập', mock_exam: 'Test' };

export function usableBloom(topic) {
  return topic?.status === 'estimated_demo' && /^B[1-5]$/.test(topic.estimatedBloomLevel ?? '')
    && !['needs_reassessment', 'stale', 'pending'].includes(topic.currentValidity)
    ? topic.estimatedBloomLevel : null;
}

// Shared by server and browser; receives normalized profiles and never changes them.
export function selectTeachingProfile(profiles, requestedKind, topicId) {
  if (requestedKind !== 'lower' && !Object.hasOwn(KEYS, requestedKind)) {
    throw new Error('Hồ sơ phải là lower, learning hoặc mock_exam.');
  }
  const blooms = Object.fromEntries(Object.entries(KEYS).map(([kind, key]) => [kind,
    usableBloom(profiles?.[key]?.topics.find(topic => topic.topicId === topicId)),
  ]));
  if (requestedKind !== 'lower') return { requestedKind, profileKind: requestedKind, blooms, reason: '' };
  const candidates = Object.keys(KEYS).filter(kind => blooms[kind]);
  // Stable tie: use learning when both have the same level; do not average profiles.
  candidates.sort((a, b) => Number(blooms[a][1]) - Number(blooms[b][1]));
  const profileKind = candidates[0] ?? null;
  const reason = candidates.length === 2
    ? blooms.learning === blooms.mock_exam
      ? `Ôn tập và Test cùng ${blooms.learning}; dùng hồ sơ Ôn tập cho cách giảng.`
      : `Ưu tiên hồ sơ ${NAMES[profileKind]} ${blooms[profileKind]} vì thấp hơn trong chủ đề này (Ôn tập ${blooms.learning}, Test ${blooms.mock_exam}).`
    : profileKind
      ? `Chỉ hồ sơ ${NAMES[profileKind]} có mức dùng được (${blooms[profileKind]}); dùng mức này, chưa đủ căn cứ so sánh hai hồ sơ.`
      : 'Chưa có mức Bloom dùng được của chủ đề này trong cả hai hồ sơ; giải thích trung tính, không coi thiếu dữ liệu là năng lực thấp.';
  return { requestedKind, profileKind, blooms, reason };
}
