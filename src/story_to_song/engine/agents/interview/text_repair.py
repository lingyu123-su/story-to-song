"""Replace checked, unique summary spans; all other prose and citations stay intact."""
from copy import deepcopy
from pydantic import Field
from story_to_song.engine.json_text import require_json_text
from .contracts import Output
from .guided import GuidedSummary
from .summary import summary_reason
from .summary_check import summary_findings


class SummaryTextPatch(Output):
    index: int = Field(ge=0, le=5)
    text: str = Field(max_length=1600, description="Replacement for this target span only, in the interface language. Empty only when removing an unsupported claim leaves a natural complete sentence.")


class InterviewSummaryTextRepair(Output):
    patches: list[SummaryTextPatch] = Field(min_length=1, max_length=6)


def text_repair_targets(payload):
    context = payload.get('context', {})
    if (payload.get('version', 2) < 5 or not context.get('guided_flow')
            or context.get('summary_repair_scope') == 'whole_brief'):
        return []
    candidate = context.get('summary_candidate')
    raw = context.get('summary_fidelity_findings')
    if not candidate or not raw or context.get('summary_format_error'):
        return []
    answers = payload['input']['answers']
    candidate = GuidedSummary.model_validate(candidate).model_dump()
    reason = candidate['reason']
    if summary_reason(candidate, answers) != reason:
        return []
    findings = summary_findings({'acceptable': False, 'findings': raw}, reason, answers)
    targets = []
    for index, finding in enumerate(findings):
        span = finding['draft_quote']
        if finding['kind'] == 'missing_requirement' or not span or reason.count(span) != 1:
            return []
        start = reason.index(span)
        targets.append({'index': index, **finding, 'start': start, 'end': start + len(span)})
    ordered = sorted(targets, key=lambda item: item['start'])
    if any(left['end'] > right['start'] for left, right in zip(ordered, ordered[1:])):
        return []
    return targets


def apply_text_repair(payload, reply):
    targets = text_repair_targets(payload)
    patches = InterviewSummaryTextRepair.model_validate(reply).model_dump()['patches']
    indices = [item['index'] for item in patches]
    if not targets or len(indices) != len(set(indices)) or set(indices) != {item['index'] for item in targets}:
        raise ValueError('invalid_summary_text_repair')
    replacements = {item['index']: item['text'] for item in patches}
    result = deepcopy(payload['context']['summary_candidate'])
    for item in sorted(targets, key=lambda target: target['start'], reverse=True):
        result['reason'] = result['reason'][:item['start']] + replacements[item['index']] + result['reason'][item['end']:]
    result = GuidedSummary.model_validate(result).model_dump()
    require_json_text(result)
    result['reason'] = summary_reason(result, payload['input']['answers'])
    if result['reason'] == payload['context']['summary_candidate']['reason']:
        raise ValueError('unchanged_summary_text_repair')
    return result
