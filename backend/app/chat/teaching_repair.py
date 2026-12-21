"""Patch only named teaching units; an accepted unit cannot be rewritten by a repair."""
from copy import deepcopy


def targets(units, ids, reasons):
    return {u['_id']: {'section': u['section'], 'candidate': {'text': u['text'], 'evidence': u.get('evidence', [])},
                       'validation_error': reasons.get(u['_id'], reasons.get('*', ''))}
            for u in units if u['_id'] in ids}


def merge(candidate, response, selected, foundation):
    if not isinstance(response, dict) or set(response) != {'patches'}:
        raise ValueError('repair_root')
    patches = response['patches']
    if not isinstance(patches, dict) or set(patches) != set(selected):
        raise ValueError('repair_targets')
    out = deepcopy(candidate)
    root = out['lesson' if foundation else 'sentences']
    for key, patch in patches.items():
        if (not isinstance(patch, dict) or set(patch) != {'text', 'evidence'}
                or not isinstance(patch['text'], str) or not patch['text'].strip()
                or not isinstance(patch['evidence'], list)):
            raise ValueError('repair_unit')
        section, index = key.rsplit('.', 1)
        if section == 'terms' and isinstance(root.get(section), dict) and index in root[section]:
            root[section][index] = deepcopy(patch)
            continue
        # Optional examples are removed coherently, never repaired partially.
        if section == 'example' or not isinstance(root.get(section), list) or int(index) >= len(root[section]):
            raise ValueError('repair_path')
        root[section][int(index)] = deepcopy(patch)
    return out
