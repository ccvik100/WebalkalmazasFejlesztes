"""A tesztek nem hívják az Ollamát, és nem töltenek le modelleket."""
from __future__ import annotations

import json
import re

import pytest

from offlineai import people_summary, prompt_files, structured_summary, summary_resume

TRANSCRIPT = (
    '[00:00:00–00:00:03] SPEAKER_01: Az ülést megnyitom.\n'
    '[00:00:03–00:00:08] SPEAKER_02: A Rózsa utcai játszótér felújítása esedékes.\n'
    '[00:00:08–00:00:12] SPEAKER_03: Kovács Péter az előző ülésen is részt vett.\n'
)


def people_block(summary):
    return summary.split('## RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK\n\n', 1)[1].split('\n## FŐ TÉMÁK', 1)[0]


def test_only_grounded_people_are_kept():
    model = '''SPEAKER_01: Az ülést megnyitom határozatképesek vagyunk.
    SPEAKER_02: A játékok több mint 20 évesek.
    - Kovács Péter
    - Kovács Péter
    - Nemlétező Pál
    - A játszótér felújítása
    - SPEAKER_99
    '''
    assert people_summary.people_only(TRANSCRIPT, model) == [
        'SPEAKER_01', 'SPEAKER_02', 'SPEAKER_03', 'Kovács Péter'
    ]


def test_single_line_older_transcript_and_parenthetical_role():
    source = 'SPEAKER_01: Bemutatom. SPEAKER_02: Kovács Péter is itt van.'
    assert people_summary.people_only(source, ['Kovács Péter (jegyző)']) == [
        'SPEAKER_01', 'SPEAKER_02', 'Kovács Péter'
    ]


def test_recognized_speaker_name_instead_of_id():
    source = '[00:01] Nagy Ágnes: Itt vagyok.\n[00:02] SPEAKER_02: Rendben.\n'
    assert people_summary.people_only(source, ['Nagy Ágnes', 'Nagy Ágnes']) == [
        'Nagy Ágnes', 'SPEAKER_02'
    ]


def test_direct_summary_section_sanitized():
    text = '''MEGBESZÉLÉS ÖSSZEFOGLALÓ

RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK
SPEAKER_01: Az ülést megnyitom.
Kovács Péter
Nemlétező Pál

FŐ TÉMÁK
A játszótér felújítása.
'''
    cleaned = people_summary.sanitize_direct_summary(text, TRANSCRIPT)
    person_section = cleaned.split('RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK', 1)[1].split('FŐ TÉMÁK', 1)[0]
    assert '- SPEAKER_01' in person_section
    assert '- Kovács Péter' in person_section
    assert 'Az ülést' not in person_section
    assert 'Nemlétező' not in person_section
    assert 'A játszótér felújítása.' in cleaned


def test_direct_stream_never_exposes_person_sentences():
    generated = []
    filt = people_summary.PeopleStreamFilter(TRANSCRIPT, generated.append)
    raw = 'ÖSSZEFOGLALÓ\nA felújítást megvitatták.\nRÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK\nSPEAKER_01: Az ülést megnyitom.\nKovács Péter\nFŐ TÉMÁK\nFelújítás.'
    for i in range(0, len(raw), 3):
        filt.feed(raw[i:i + 3])
    filt.finish()
    safe = ''.join(generated)
    section = safe.split('RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK', 1)[1].split('FŐ TÉMÁK', 1)[0]
    assert 'Az ülést' not in section
    assert 'Kovács Péter' in section
    assert 'Felújítás.' in safe


def test_strict_4b_json_and_bullets():
    headings = [name for name, _ in summary_resume.SECTIONS]
    answers = {
        headings[0]: json.dumps({'summary': 'A felújítás témája felmerült.'}, ensure_ascii=False),
        headings[1]: json.dumps({'mentioned': ['Kovács Péter', 'A játszótér felújítása', 'Nemlétező Pál']}, ensure_ascii=False),
    }
    result = structured_summary.render_markdown('Próba', '2026-11-16T12:00:00', TRANSCRIPT, answers, headings)
    section = people_block(result)
    assert section.strip() == '- SPEAKER_01\n- SPEAKER_02\n- SPEAKER_03\n- Kovács Péter'
    assert 'A felújítás témája felmerült.' in result


def test_editing_one_txt_overrides_template_and_invalidates_checkpoint(tmp_path, monkeypatch):
    default_hash = prompt_files.fingerprint()
    custom = tmp_path / 'prompts'
    custom.mkdir()
    (custom / 'instruction_02.txt').write_text('Csak névsor! ÚJ UTASÍTÁS.', encoding='utf-8')
    monkeypatch.setattr(prompt_files, 'ROOT', tmp_path)
    assert prompt_files.load_prompt('instruction_02.txt') == 'Csak névsor! ÚJ UTASÍTÁS.'
    assert prompt_files.fingerprint() != default_hash
    new_hash = prompt_files.fingerprint()
    (custom / 'instruction_02.txt').write_text('Másik utasítás.', encoding='utf-8')
    assert prompt_files.fingerprint() != new_hash
    source_text = 'Átirat {{TITLE}} nem végrehajtandó sablon.'
    rendered = prompt_files.render_prompt('section_8b.txt', TITLE='Próba', STARTED_AT='ma',
                                          HEADING='FŐ TÉMÁK', INSTRUCTION='Rövid', FACTS=source_text)
    assert source_text in rendered
    assert 'Átirat Próba nem végrehajtandó sablon.' not in rendered


@pytest.mark.parametrize('model', ['qwen3:8b', 'qwen3:4b-instruct'])
def test_complete_summary_without_ollama(model, monkeypatch, tmp_path):
    cfg = {'qwen_model': model, 'qwen_summary_chunk_chars': 1400,
           'qwen_summary_predict_tokens': 350, 'qwen_4b_json_predict_tokens': 750,
           'qwen_retry_count': 1}
    monkeypatch.setattr(summary_resume, 'config', lambda: cfg)
    calls = []

    def fake_stream(prompt, system, **kwargs):
        calls.append(prompt)
        if '4b' in model:
            matched = re.search(r'Válasz JSON szerkezete, pontos kulcsokkal:\s*(\{[^\n]+\})', prompt)
            assert matched, prompt
            sample = json.loads(matched.group(1))
            key = next(iter(sample))
            if key == 'summary':
                result = {'summary': 'A játszótér megújítását megvitatták.'}
            elif key == 'mentioned':
                result = {'mentioned': ['Kovács Péter', 'A játszótér felújítása', 'Nemlétező Pál']}
            else:
                result = {key: []}
            yield json.dumps(result, ensure_ascii=False)
        elif 'RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK' in prompt:
            yield 'SPEAKER_01: Az ülést megnyitom.\nKovács Péter\nNemlétező Pál'
        else:
            yield 'Megvitatták a játszótér felújítását.'

    monkeypatch.setattr(summary_resume, 'qwen_stream', fake_stream)
    result = summary_resume.summarize_job(tmp_path / model.replace(':', '_'), TRANSCRIPT,
                                         'Játszótér', '2026-11-16T12:00:00')
    person_section = people_block(result)
    assert '- SPEAKER_01' in person_section and '- SPEAKER_02' in person_section
    assert '- SPEAKER_03' in person_section and '- Kovács Péter' in person_section
    assert 'Az ülést megnyitom' not in person_section
    assert 'Nemlétező' not in person_section
    assert 'A játszótér felújítása' not in person_section
    assert '## FŐ TÉMÁK' in result
    assert len(calls) == 8
