"""Grounded verification remains authoritative when teaching metadata is attached."""
from app.chat import grounded_answer, pipeline, teaching


def test_grounded_result_keeps_verified_snapshot_without_claiming_bloom_layout_passed(monkeypatch):
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam',
                                     'Ưu tiên hồ sơ Test B2.', source='imported_demo')
    prepared = pipeline.Prepared(None, [], grounded={}, policy=policy,
                                 teaching={'routing': {'id': 'sang-loc'}, **policy.metadata()})
    citations = [{'n': 1, 'passage_id': 'source-1'}]
    checked = {'content': 'Verified answer [1]', 'citations': citations,
               'verification_outcome': 'checked', 'corpus_release_id': 'release-1'}
    def generate(gw, original):
        original.grounded['_checked'] = checked.copy()
        return pipeline.ChatOutcome('answered', checked['content'], citations, ['source-1'])
    monkeypatch.setattr(grounded_answer, 'generate', generate)
    events = list(pipeline.generate(None, prepared))
    outcome = events[-1][1]
    assert outcome.text == checked['content'] and outcome.citations == checked['citations']
    assert prepared.grounded['_checked'] == checked
    assert outcome.teaching['bloom'] == 'B2'
    assert outcome.teaching['adapted'] is None and outcome.adapted is None
    assert outcome.teaching['adaptation_path'] == 'grounded_generation'
