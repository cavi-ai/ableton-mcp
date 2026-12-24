"""Live midi helpers."""
import json
import math
import re

try:
    from .live_helpers import _clip_reference, _clip_slot, _midi_clip, _set_fingerprint, _song_musical_context, _track, _undo_step
except ImportError:
    from live_helpers import _clip_reference, _clip_slot, _midi_clip, _set_fingerprint, _song_musical_context, _track, _undo_step

class _CrossHelpers:
    # live_helpers re-exports this module, so cross-family names load at call time.
    def __getattr__(self, name):
        try:
            from . import live_helpers
        except ImportError:
            import live_helpers
        return getattr(live_helpers, name)

_cross = _CrossHelpers()

def _midi_note_record(note):
    return {'noteId': int(note.note_id), 'pitch': int(note.pitch), 'start': float(note.start_time), 'duration': float(note.duration), 'velocity': int(note.velocity), 'velocityDeviation': int(note.velocity_deviation), 'releaseVelocity': int(note.release_velocity), 'probability': float(note.probability), 'mute': bool(note.mute)}

def _drum_random(seed):
    state = seed & 4294967295
    while True:
        state = state + 1831565813 & 4294967295
        value = (state ^ state >> 15) * (1 | state) & 4294967295
        value = (value + ((value ^ value >> 7) * (61 | value) & 4294967295) ^ value) & 4294967295
        yield (((value ^ value >> 14) & 4294967295) / 4294967296.0)

def _validate_drum_variation_payload(clip, params):
    variation = params.get('variation')
    if not isinstance(variation, dict) or params.get('changes') != variation.get('changes') or params.get('newNotes', []) != variation.get('newNotes'):
        raise ValueError('drum variation payload does not match its signed plan')
    note_range = variation.get('range', {})
    (start_beat, end_beat) = (note_range.get('startBeat'), note_range.get('endBeat'))
    if not all((isinstance(value, (int, float)) and math.isfinite(value) for value in (start_beat, end_beat))) or start_beat < 0 or end_beat <= start_beat or (end_beat > float(clip.length)):
        raise ValueError('drum variation range is invalid')
    lane_notes = variation.get('laneNotes')
    threshold = variation.get('preserveAccentsAbove')
    if not isinstance(lane_notes, list) or not lane_notes or any((type(pitch) is not int or pitch < 0 or pitch > 127 for pitch in lane_notes)) or (len(lane_notes) != len(set(lane_notes))) or (type(threshold) is not int) or (threshold < 1) or (threshold > 127):
        raise ValueError('drum variation lanes or accent threshold are invalid')
    grid_steps = {'straight16': 4, 'eighthTriplet': 3, 'sixteenthTriplet': 6}
    grid = variation.get('grid')
    (start_bar, bars, seed) = (variation.get('startBar'), variation.get('bars'), variation.get('seed'))
    (timing_amount, velocity_amount) = (variation.get('timingAmount'), variation.get('velocityAmount'))
    if grid not in grid_steps or type(start_bar) is not int or start_bar < 0 or (start_bar > 4095) or (type(bars) is not int) or (bars < 1) or (bars > 16) or (type(seed) is not int) or (seed < 0) or (seed > 4294967295) or (not isinstance(timing_amount, (int, float))) or (not math.isfinite(timing_amount)) or (timing_amount < 0) or (timing_amount > 0.49) or (type(velocity_amount) is not int) or (velocity_amount < 0) or (velocity_amount > 32):
        raise ValueError('drum variation deterministic options are invalid')
    signature = params['clipTiming']['timeSignature']
    bar_length = signature['numerator'] * 4 / signature['denominator']
    step_beats = 1 / grid_steps[grid]
    if not float(bar_length * grid_steps[grid]).is_integer():
        raise ValueError('drum variation grid must be bar-aligned for the current time signature')
    if start_beat != start_bar * bar_length or end_beat != start_beat + bars * bar_length or variation.get('stepBeats') != step_beats:
        raise ValueError('drum variation range or grid does not match its deterministic options')
    before_notes = params['before']['notes']
    before_by_id = {note['noteId']: note for note in before_notes}
    changed_before = variation.get('changedBefore')
    preserved = variation.get('preservedNotes')
    if not isinstance(changed_before, list) or not isinstance(preserved, list) or sorted(changed_before + preserved, key=lambda note: note['noteId']) != sorted(before_notes, key=lambda note: note['noteId']):
        raise ValueError('drum variation note partition does not match the observed clip')
    changed_ids = set()
    final_notes = [dict(note) for note in before_notes]
    final_by_id = {note['noteId']: note for note in final_notes}
    allowed = {'noteId', 'start', 'velocity'}
    random_values = _drum_random(seed)
    expected_changes = []
    expected_changed_before = []
    for note in before_notes:
        if note['pitch'] in lane_notes and (note['start'] < start_beat < note['start'] + note['duration'] or note['start'] < end_beat < note['start'] + note['duration']):
            raise ValueError('target-lane note crosses the variation boundary')
    expected_preserved = [note for note in before_notes if note['pitch'] not in lane_notes or not start_beat <= note['start'] < end_beat]
    selected = [note for note in before_notes if note['pitch'] in lane_notes and start_beat <= note['start'] < end_beat]
    for note in selected:
        if note['start'] + note['duration'] > end_beat:
            raise ValueError('target-lane note crosses the variation boundary')
        expected = {'noteId': note['noteId']}
        if timing_amount > 0:
            magnitude = (next(random_values) * 2 - 1) * step_beats * timing_amount
            moved = note['start'] + magnitude
            if moved < start_beat:
                moved = note['start'] + abs(magnitude)
            if moved + note['duration'] > end_beat:
                moved = note['start'] - abs(magnitude)
            moved = max(start_beat, min(end_beat - note['duration'], moved))
            if moved != note['start']:
                expected['start'] = moved
        if velocity_amount > 0 and note['velocity'] < threshold:
            delta = math.floor((next(random_values) * 2 - 1) * velocity_amount + 0.5)
            velocity = max(1, min(127, note['velocity'] + delta))
            if velocity != note['velocity']:
                expected['velocity'] = velocity
        if len(expected) > 1:
            expected_changes.append(expected)
            expected_changed_before.append(note)
        else:
            expected_preserved.append(note)
    if params['changes'] != expected_changes or changed_before != expected_changed_before or sorted(preserved, key=lambda note: note['noteId']) != sorted(expected_preserved, key=lambda note: note['noteId']):
        raise ValueError('drum variation changes do not match its deterministic plan')
    for change in params['changes']:
        if set(change) - allowed:
            raise ValueError('drum variation contains unsupported change fields')
        note_id = change.get('noteId')
        before = before_by_id.get(note_id)
        if before is None or before not in changed_before or before['pitch'] not in lane_notes or (note_id in changed_ids):
            raise ValueError('drum variation change target is invalid')
        changed_ids.add(note_id)
        if 'velocity' in change and before['velocity'] >= threshold:
            raise ValueError('drum variation cannot alter a protected accent')
        if 'velocity' in change and (type(change['velocity']) is not int or change['velocity'] < 1 or change['velocity'] > 127):
            raise ValueError('drum variation velocity is outside its supported range')
        start = change.get('start', before['start'])
        if not isinstance(start, (int, float)) or not math.isfinite(start) or start < start_beat or (start + before['duration'] > end_beat):
            raise ValueError('drum variation start is outside its selected range')
        final_by_id[note_id].update(change)
    if changed_ids != {note['noteId'] for note in changed_before}:
        raise ValueError('drum variation changed-note partition is incomplete')
    final_bar_start = end_beat - signature['numerator'] * 4 / signature['denominator']
    fill = variation.get('fill')
    expected_new_notes = []
    if fill is not None:
        fill_grid = fill.get('grid') if isinstance(fill, dict) else None
        fill_steps = grid_steps.get(fill_grid)
        active_steps = fill.get('activeSteps') if isinstance(fill, dict) else None
        (fill_note, fill_velocity, gate) = (fill.get('note'), fill.get('velocity'), fill.get('gate'))
        steps_per_bar = bar_length * fill_steps if fill_steps else None
        if fill_steps is None or not float(steps_per_bar).is_integer() or type(fill_note) is not int or (not 0 <= fill_note <= 127) or (type(fill_velocity) is not int) or (not 1 <= fill_velocity <= 127) or (not isinstance(gate, (int, float))) or (not math.isfinite(gate)) or (not 0 < gate <= 1) or (not isinstance(active_steps, list)) or (not active_steps) or (len(active_steps) != len(set(active_steps))) or any((type(step) is not int or step < 1 or step > steps_per_bar for step in active_steps)):
            raise ValueError('drum variation fill options are invalid')
        fill_step_beats = 1 / fill_steps
        expected_new_notes = [{'pitch': fill_note, 'start': final_bar_start + (step - 1) * fill_step_beats, 'duration': fill_step_beats * gate, 'velocity': fill_velocity, 'velocityDeviation': 0, 'releaseVelocity': 0, 'probability': 1, 'mute': False} for step in sorted(active_steps)]
    if params.get('newNotes', []) != expected_new_notes:
        raise ValueError('drum variation fill notes do not match its deterministic plan')
    if not params['changes'] and (not expected_new_notes):
        raise ValueError('drum variation would not change any notes')
    for note in params.get('newNotes', []):
        required = {'pitch', 'start', 'duration', 'velocity', 'velocityDeviation', 'releaseVelocity', 'probability', 'mute'}
        if set(note) != required or not isinstance(fill, dict) or note['pitch'] != fill.get('note'):
            raise ValueError('drum variation fill contains unsupported fields')
        if not all((isinstance(note[field], (int, float)) and math.isfinite(note[field]) for field in ('start', 'duration'))) or note['duration'] <= 0 or note['start'] < final_bar_start or (note['start'] + note['duration'] > end_beat):
            raise ValueError('drum variation fill is outside the final selected bar')
        final_notes.append(dict(note))
    for (left_index, left) in enumerate(final_notes):
        for right_index in range(left_index + 1, len(final_notes)):
            right = final_notes[right_index]
            involves_change = left.get('noteId') in changed_ids or right.get('noteId') in changed_ids or 'noteId' not in left or ('noteId' not in right)
            if involves_change and left['pitch'] == right['pitch'] and (left['start'] < right['start'] + right['duration']) and (right['start'] < left['start'] + left['duration']):
                raise ValueError('drum variation would create a same-lane note collision')

def _basic_midi_note_records(clip):
    return [{'pitch': int(note[0]), 'start': float(note[1]), 'duration': float(note[2]), 'velocity': int(note[3]), 'mute': bool(note[4])} for note in clip.get_notes(0.0, 0, float(clip.length), 128)]
_DECLARED_MIDI_TRANSFORMS = {'apply_midi_humanization': ('start', 'velocity'), 'apply_midi_velocity_curve': ('velocity',), 'apply_midi_gate_pattern': ('duration',), 'apply_midi_probability_pattern': ('probability',), 'apply_midi_strum_pattern': ('start', 'duration'), 'apply_midi_chord_inversion': ('pitch',), 'apply_midi_drop_voicing': ('pitch',), 'apply_midi_chord_voice_leading': ('pitch',), 'apply_midi_chord_arpeggiation': ('start', 'duration'), 'apply_midi_transposition': ('pitch',), 'apply_midi_diatonic_transposition': ('pitch',), 'apply_midi_scale_chord_remapping': ('pitch',)}
_MIDI_NOTE_FIELDS = ('pitch', 'start', 'duration', 'velocity', 'velocityDeviation', 'releaseVelocity', 'probability', 'mute')

def _declared_midi_note_edits(current, changes, editable, removed=()):
    by_id = {note['noteId']: note for note in current}
    final = {note['noteId']: dict(note) for note in current}
    for change in changes:
        note_id = change.get('noteId') if isinstance(change, dict) else None
        if note_id not in by_id or change.get('previous') != by_id[note_id]:
            raise ValueError('MIDI transform target changed since observation')
        edited = [field for field in _MIDI_NOTE_FIELDS if field in change]
        if any((field not in editable for field in edited)):
            raise ValueError('MIDI transform change edits an unsupported note field')
        final[note_id].update({field: change[field] for field in edited})
    for note_id in removed:
        if note_id not in final:
            raise ValueError('one or more note IDs no longer exist')
        del final[note_id]
    return final

def _midi_readback_matches(readback, expected_existing, added_note_ids, new_notes):
    observed = {note['noteId']: note for note in readback}
    expected = dict(expected_existing)
    if len(observed) != len(readback) or len(added_note_ids) != len(new_notes) or len(set(added_note_ids)) != len(added_note_ids) or any((note_id in expected for note_id in added_note_ids)):
        return False
    expected.update(((note_id, {'velocityDeviation': 0, 'releaseVelocity': 0, 'probability': 1, 'mute': False, **note}) for (note_id, note) in zip(added_note_ids, new_notes)))
    return set(observed) == set(expected) and all((all((observed[note_id][field] == wanted[field] for field in ('pitch', 'velocity', 'velocityDeviation', 'releaseVelocity', 'mute'))) and all((abs(observed[note_id][field] - wanted[field]) <= 2e-07 for field in ('start', 'duration', 'probability'))) for (note_id, wanted) in expected.items()))

def _validate_functional_progression_payload(song, params, state_version):
    if params.get('expectedStateVersion') != state_version or params.get('musicalContext') != _song_musical_context(song, state_version):
        raise ValueError('functional progression context changed since observation')
    progression = params.get('progression')
    if not isinstance(progression, dict) or params.get('notes') != progression.get('notes') or params.get('lengthBeats') != progression.get('lengthBeats'):
        raise ValueError('functional progression payload does not match its signed plan')
    degrees = [chord.get('degree') for chord in progression.get('chords', [])]
    recipes = progression.get('chordRecipes')
    functions = progression.get('harmonicFunctions')
    bass_degrees = progression.get('bassDegrees')
    chords = progression.get('chords')
    scale_voices = {'triad': 3, 'seventh': 4, 'ninth': 5}
    chromatic = {'dominant7': [0, 4, 7, 10], 'dominant9': [0, 4, 7, 10, 14], 'dominant7_b9': [0, 4, 7, 10, 13], 'dominant7_sharp9': [0, 4, 7, 10, 15], 'dominant7_sharp11': [0, 4, 7, 10, 18], 'dominant7_b13': [0, 4, 7, 10, 20], 'dominant13': [0, 4, 7, 10, 14, 21]}
    if not isinstance(chords, list) or not chords or len(chords) > 64 or (not isinstance(recipes, list)) or (len(recipes) != len(chords)) or (not isinstance(functions, list)) or (len(functions) != len(chords)) or (not isinstance(bass_degrees, list)) or (len(bass_degrees) != len(chords)) or any((recipe not in scale_voices and recipe not in chromatic for recipe in recipes)) or any((function not in ('diatonic', 'secondary_dominant', 'borrowed_parallel_minor') for function in functions)) or any((bass_degree is not None and (type(bass_degree) is not int or not 1 <= bass_degree <= len(params.get('musicalContext', {}).get('key', {}).get('scaleIntervals', []))) for bass_degree in bass_degrees)):
        raise ValueError('functional progression chord options are invalid')
    key = params['musicalContext']['key']
    (root, intervals) = (key['rootNote'], key['scaleIntervals'])
    scale = progression.get('scale', {})
    if scale.get('rootNote') != root or scale.get('intervals') != intervals or progression.get('scaleSize') != len(intervals) or any((type(degree) is not int or not 1 <= degree <= len(intervals) for degree in degrees)):
        raise ValueError("functional progression scale does not match Live's current scale")
    (start_beats, chord_beats) = (progression.get('startBeats'), progression.get('chordBeats'))
    (velocity, min_pitch, max_pitch) = (progression.get('velocity'), progression.get('minPitch'), progression.get('maxPitch'))
    voice_leading = progression.get('voiceLeading')
    if not isinstance(start_beats, (int, float)) or not math.isfinite(start_beats) or start_beats < 0 or (not isinstance(chord_beats, (int, float))) or (not math.isfinite(chord_beats)) or (chord_beats <= 0) or (type(velocity) is not int) or (not 1 <= velocity <= 127) or any((type(value) is not int or not 0 <= value <= 127 for value in (min_pitch, max_pitch))) or (min_pitch > max_pitch) or (voice_leading not in ('closest', 'root_position')):
        raise ValueError('functional progression deterministic options are invalid')

    def movement(previous, pitches):
        if previous is None:
            return 0
        shared = min(len(previous), len(pitches))
        return sum((abs(pitches[index] - previous[index]) for index in range(shared))) + abs(len(previous) - len(pitches)) * 12
    (expected_chords, previous) = ([], None)
    parallel_minor = [0, 2, 3, 5, 7, 8, 10]
    for (index, (degree, recipe, function, bass_degree, supplied)) in enumerate(zip(degrees, recipes, functions, bass_degrees, chords)):
        if function == 'secondary_dominant' and (not recipe.startswith('dominant')):
            raise ValueError('functional progression secondary dominant requires a dominant recipe')
        if function == 'borrowed_parallel_minor' and recipe not in scale_voices:
            raise ValueError('functional progression borrowed harmony requires a scale-stacked recipe')
        function_intervals = parallel_minor if function == 'borrowed_parallel_minor' else intervals
        target_class = (root + function_intervals[degree - 1]) % 12
        root_class = (target_class + 7) % 12 if function == 'secondary_dominant' else target_class
        if recipe in chromatic:
            offsets = chromatic[recipe]
        else:
            root_interval = function_intervals[degree - 1]
            offsets = []
            for voice in range(scale_voices[recipe]):
                scale_index = degree - 1 + voice * 2
                (octave, degree_index) = divmod(scale_index, len(function_intervals))
                offsets.append(function_intervals[degree_index] + octave * 12 - root_interval)
        candidates = []
        for chord_root in range(root_class, 128, 12):
            root_pitches = [chord_root + offset for offset in offsets]
            for inversion in range(len(offsets)):
                if voice_leading == 'root_position' and inversion:
                    break
                pitches = root_pitches[inversion:] + [pitch + 12 for pitch in root_pitches[:inversion]]
                if pitches[0] >= min_pitch and pitches[-1] <= max_pitch:
                    candidates.append({'pitches': pitches, 'inversion': inversion})
        if not candidates:
            raise ValueError('functional progression chord cannot fit within the signed MIDI range')
        center = (min_pitch + max_pitch) / 2
        selected = min(candidates, key=lambda candidate: (movement(previous, candidate['pitches']), 0 if previous is not None else candidate['inversion'], abs(sum(candidate['pitches']) / len(candidate['pitches']) - center), candidate['inversion'], candidate['pitches'][0]))
        target_bass_pitch = None
        if bass_degree is not None:
            bass_class = (root + intervals[bass_degree - 1]) % 12
            bass_candidates = [pitch for pitch in range(bass_class, 128, 12) if min_pitch <= pitch < selected['pitches'][0]]
            if not bass_candidates:
                raise ValueError('functional progression bass cannot fit below its chord within the signed MIDI range')
            target_bass_pitch = bass_candidates[-1]
        pitches = selected['pitches'] if target_bass_pitch is None else [target_bass_pitch] + selected['pitches']
        critical = {'index': index, 'degree': degree, 'recipe': recipe, 'harmonicFunction': function, 'bassDegree': bass_degree, 'targetBassPitch': target_bass_pitch, 'rootPitchClass': root_class, 'pitches': pitches}
        if any((supplied.get(field) != value for (field, value) in critical.items())):
            raise ValueError('functional progression chords do not match the signed options')
        expected_chords.append(pitches)
        previous = selected['pitches']
    articulation = progression.get('articulation', {})
    (mode, step_beats, gate, steps_per_chord) = (articulation.get(field) for field in ('mode', 'stepBeats', 'gate', 'stepsPerChord'))
    if mode not in ('block', 'pulse', 'arpeggio_up', 'arpeggio_down') or not isinstance(step_beats, (int, float)) or step_beats <= 0 or (not isinstance(gate, (int, float))) or (not 0 < gate <= 1) or (type(steps_per_chord) is not int) or (steps_per_chord < 1) or (abs(steps_per_chord * step_beats - chord_beats) > 1e-09):
        raise ValueError('functional progression articulation is invalid')
    expected_notes = []
    for (chord_index, pitches) in enumerate(expected_chords):
        chord_start = start_beats + chord_index * chord_beats
        if mode == 'block':
            expected_notes.extend(({'pitch': pitch, 'start': chord_start, 'duration': chord_beats, 'velocity': velocity, 'mute': False} for pitch in pitches))
            continue
        ordered = list(reversed(pitches)) if mode == 'arpeggio_down' else pitches
        for step in range(steps_per_chord):
            event_pitches = ordered if mode == 'pulse' else [ordered[step % len(ordered)]]
            expected_notes.extend(({'pitch': pitch, 'start': chord_start + step * step_beats, 'duration': step_beats * gate, 'velocity': velocity, 'mute': False} for pitch in event_pitches))
    if params.get('notes') != expected_notes or progression.get('notes') != expected_notes or progression.get('lengthBeats') != start_beats + len(chords) * chord_beats or (len(expected_notes) > 4096):
        raise ValueError('functional progression notes do not match the signed harmony')

def _validate_scale_melody_payload(song, params, state_version, fingerprint):
    if params.get('expectedStateVersion') != state_version:
        raise ValueError('melody state version changed')
    if params.get('musicalContext') != _song_musical_context(song, state_version):
        raise ValueError('melody musical context changed since observation')
    grid_reference = params.get('gridReference', {})
    current_grid = {'tempoBpm': float(song.tempo), 'timeSignature': {'numerator': int(song.signature_numerator), 'denominator': int(song.signature_denominator)}}
    if {'tempoBpm': grid_reference.get('tempoBpm'), 'timeSignature': grid_reference.get('timeSignature')} != current_grid or grid_reference.get('setFingerprint') != fingerprint:
        raise ValueError('melody song grid changed since observation')
    melody = params.get('melody')
    if not isinstance(melody, dict) or params.get('notes') != melody.get('notes') or params.get('lengthBeats') != melody.get('lengthBeats'):
        raise ValueError('melody payload does not match its signed plan')
    steps = {'straight16': 4, 'eighthTriplet': 3, 'sixteenthTriplet': 6}
    grid = melody.get('grid')
    (motif_bars, repeats) = (melody.get('motifBars'), melody.get('repeats'))
    (gate, velocity) = (melody.get('gate'), melody.get('velocity'))
    (base_pitch, min_pitch, max_pitch) = (melody.get('basePitch'), melody.get('minPitch'), melody.get('maxPitch'))
    if grid not in steps or type(motif_bars) is not int or (not 1 <= motif_bars <= 16) or (type(repeats) is not int) or (not 1 <= repeats <= 16) or (not isinstance(gate, (int, float))) or (not math.isfinite(gate)) or (not 0 < gate <= 1) or (type(velocity) is not int) or (not 1 <= velocity <= 127) or any((type(value) is not int or not 0 <= value <= 127 for value in (base_pitch, min_pitch, max_pitch))) or (min_pitch > max_pitch) or (not min_pitch <= base_pitch <= max_pitch) or (base_pitch % 12 != int(song.root_note)):
        raise ValueError('melody deterministic options are invalid')
    bar_length = int(song.signature_numerator) * 4 / int(song.signature_denominator)
    steps_per_bar = bar_length * steps[grid]
    if not float(steps_per_bar).is_integer():
        raise ValueError('melody grid must land on every bar boundary')
    steps_per_motif = int(steps_per_bar) * motif_bars
    step_beats = 1 / steps[grid]
    motif_length = bar_length * motif_bars
    if melody.get('stepsPerMotif') != steps_per_motif or melody.get('stepBeats') != step_beats or melody.get('motifLengthBeats') != motif_length or (melody.get('lengthBeats') != motif_length * repeats):
        raise ValueError('melody timing does not match its deterministic grid')
    key = params['musicalContext']['key']
    intervals = key['scaleIntervals']
    scale = melody.get('scale', {})
    if scale.get('rootNote') != key['rootNote'] or scale.get('intervals') != intervals:
        raise ValueError('melody scale does not match the observed Live key')
    motif = melody.get('motif')
    if not isinstance(motif, list) or not motif or len(motif) * repeats > 4096:
        raise ValueError('melody motif is empty or exceeds 4096 MIDI notes')
    expected_motif = []
    seen = set()
    for event in motif:
        (step, degree) = (event.get('step'), event.get('degree'))
        (octave, event_velocity) = (event.get('octaveOffset'), event.get('velocity'))
        if type(step) is not int or not 0 <= step < steps_per_motif or step in seen or (type(degree) is not int) or (not 1 <= degree <= 9) or (type(octave) is not int) or (not -4 <= octave <= 4) or (type(event_velocity) is not int) or (not 1 <= event_velocity <= 127):
            raise ValueError('melody event is invalid')
        seen.add(step)
        degree_index = degree - 1
        scale_index = degree_index % len(intervals)
        pitch = base_pitch + intervals[scale_index] + 12 * (degree_index // len(intervals) + octave)
        if pitch < min_pitch or pitch > max_pitch:
            raise ValueError('melody event pitch is outside the requested range')
        expected_motif.append({'step': step, 'degree': degree, 'octaveOffset': octave, 'velocity': event_velocity, 'pitch': pitch, 'pitchClass': pitch % 12, 'noteName': scale['noteNames'][scale_index]})
    expected_motif.sort(key=lambda event: event['step'])
    if motif != expected_motif:
        raise ValueError('melody motif does not match its deterministic scale plan')
    duration = step_beats * gate
    expected_notes = [{'pitch': event['pitch'], 'start': repeat * motif_length + event['step'] * step_beats, 'duration': duration, 'velocity': event['velocity'], 'mute': False} for repeat in range(repeats) for event in expected_motif]
    if params['notes'] != expected_notes:
        raise ValueError('melody notes do not match its deterministic motif')

def _midi_variation_source(song, track_id, clip_id, state_version):
    (clip, timeline) = _midi_clip(song, track_id, clip_id)
    if timeline is not None:
        raise ValueError('MIDI variations require a Session source clip')
    if getattr(clip, 'is_recording', False) or getattr(clip, 'is_triggered', False):
        raise ValueError('source clip is recording or has a pending launch')
    notes = [_midi_note_record(note) for note in clip.get_all_notes_extended()]
    if len(notes) > 4096:
        raise ValueError('MIDI variations support at most 4096 source notes')
    timing = _cross._clip_timing(song, track_id, clip_id, state_version)
    for key in ('stateVersion', 'trackId', 'clipId'):
        timing.pop(key)
    return {'name': clip.name, 'lengthBeats': float(clip.length), 'timing': timing, 'startMarker': float(getattr(clip, 'start_marker', clip.loop_start)), 'endMarker': float(getattr(clip, 'end_marker', clip.loop_end)), 'color': getattr(clip, 'color', None), 'notes': sorted(notes, key=lambda note: note['noteId'])}

def _midi_variation_context(song, params, state_version):
    (track_id, source_id) = (params['trackId'], params['sourceClipId'])
    (_, track) = _track(song, track_id)
    if bool(getattr(track, 'is_frozen', False)):
        raise ValueError('MIDI variations are unavailable on a frozen track')
    if bool(song.record_mode) or bool(song.session_record):
        raise ValueError('stop recording before creating MIDI variations')
    return {'stateVersion': state_version, 'setFingerprint': _set_fingerprint(song), 'trackId': track_id, 'sourceClipId': source_id, 'source': _midi_variation_source(song, track_id, source_id, state_version), 'slots': [{'id': f'{track_id}:clip-{index}', 'hasClip': bool(slot.has_clip), 'isTriggered': bool(getattr(slot, 'is_triggered', False))} for (index, slot) in enumerate(track.clip_slots)]}

def _duplicate_midi_variations(song, params, state_version):
    if params.get('expectedStateVersion') != state_version:
        raise ValueError('MIDI variation state version changed')
    before = _midi_variation_context(song, params, state_version)
    if before != params.get('before'):
        raise ValueError('MIDI variation source or destinations changed')
    variants = params.get('variants')
    if not isinstance(variants, list) or not 1 <= len(variants) <= 4:
        raise ValueError('supply one to four named variations')
    track_id = params['trackId']
    (_, _, source_slot) = _clip_slot(song, track_id, params['sourceClipId'])
    (targets, ids) = ([], set())
    for variant in variants:
        (clip_id, name) = (variant.get('clipId'), variant.get('name'))
        if not isinstance(name, str) or not name.strip() or len(name) > 128 or (clip_id in ids):
            raise ValueError('variation names and destinations must be valid and unique')
        ids.add(clip_id)
        (_, _, slot) = _clip_slot(song, track_id, clip_id)
        if slot.has_clip or getattr(slot, 'is_triggered', False) or slot == source_slot:
            raise ValueError('variation destination must be empty with no pending launch')
        targets.append((slot, variant))

    def comparable(source):
        value = {key: value for (key, value) in source.items() if key not in ('name', 'notes')}
        value['notes'] = sorted(({key: value for (key, value) in note.items() if key != 'noteId'} for note in source['notes']), key=lambda note: json.dumps(note, sort_keys=True))
        return value
    (created, observed) = ([], [])
    with _undo_step(song):
        try:
            for (slot, variant) in targets:
                created.append(slot)
                source_slot.duplicate_clip_to(slot)
                slot.clip.name = variant['name']
                copied = _midi_variation_source(song, track_id, variant['clipId'], state_version)
                if copied['name'] != variant['name'] or comparable(copied) != comparable(before['source']):
                    raise RuntimeError('MIDI variation copied content readback mismatch')
                observed.append({**variant, 'source': copied})
            if _midi_variation_source(song, track_id, params['sourceClipId'], state_version) != before['source']:
                raise RuntimeError('original MIDI clip changed while copying')
        except Exception as mutation_error:
            rollback_errors = []
            for slot in reversed(created):
                try:
                    if slot.has_clip:
                        slot.delete_clip()
                    if slot.has_clip:
                        raise RuntimeError('new copy remains in destination')
                except Exception as error:
                    rollback_errors.append(str(error))
            if rollback_errors:
                raise RuntimeError('MIDI variation copy failed and cleanup was incomplete (%s); original error: %s' % ('; '.join(rollback_errors), mutation_error))
            raise
    return {'stateVersion': state_version + 1, 'trackId': track_id, 'sourceClipId': params['sourceClipId'], 'source': before['source'], 'variants': observed, 'verification': 'Exposed notes and clip timing match; hidden expression and envelopes are not independently inspected.'}

def _clip_tonal_context(song, track_id, clip_id):
    (index, owner) = _track(song, track_id)
    (clip, timeline) = _clip_reference(song, track_id, clip_id)
    result = {'trackId': track_id, 'clipId': clip_id, 'name': clip.name, 'location': 'arrangement' if timeline is not None else 'session', 'type': 'audio' if getattr(clip, 'is_audio_clip', False) else 'midi', 'track': _cross._track_record(song, owner, index), 'timeline': timeline, 'devices': [_cross._device_record(device, f'{track_id}:device-{i}') for (i, device) in enumerate(owner.devices)], 'isFrozen': bool(getattr(owner, 'is_frozen', False)), 'clipMuted': bool(getattr(clip, 'muted', False))}

    def has_drums(devices):
        for device in devices:
            if bool(getattr(device, 'can_have_drum_pads', False)):
                return True
            if bool(getattr(device, 'can_have_chains', False)):
                for chain in getattr(device, 'chains', ()):
                    if has_drums(chain.devices):
                        return True
        return False
    if result['type'] == 'audio':
        result['status'] = 'audio'
    elif bool(getattr(clip, 'is_recording', False)):
        result['status'] = 'recording'
    elif has_drums(owner.devices):
        result['status'] = 'drums'
    else:
        notes = list(clip.get_all_notes_extended())
        result['totalNotes'] = len(notes)
        result['status'] = 'note_limit' if len(notes) > 4096 else 'available'
        if result['status'] == 'available':
            result['notes'] = [_midi_note_record(note) for note in notes]
            result['range'] = {'startBeats': float(clip.loop_start if clip.looping else getattr(clip, 'start_marker', 0)), 'endBeats': float(clip.loop_end if clip.looping else getattr(clip, 'end_marker', clip.length))}
            result['rangeBasis'] = 'clip-loop' if clip.looping else 'clip-markers'
    return result

def _musical_parts_context(song, params, state_version):
    requested = params.get('parts')
    if not isinstance(requested, list) or not 1 <= len(requested) <= 8:
        raise ValueError('supply one to eight explicit clip references')
    (seen, parts, total) = (set(), [], 0)
    for part in requested:
        if not isinstance(part, dict) or not isinstance(part.get('trackId'), str) or (not isinstance(part.get('clipId'), str)):
            raise ValueError('each part requires trackId and clipId')
        identity = (part['trackId'], part['clipId'])
        if identity in seen:
            raise ValueError('musical parts must be unique')
        seen.add(identity)
        observed = _clip_tonal_context(song, *identity)
        total += len(observed.get('notes', ()))
        if total > 16384:
            raise ValueError('musical parts support at most 16384 analyzed notes per request; choose fewer parts')
        parts.append(observed)
    return {'stateVersion': state_version, 'setFingerprint': _set_fingerprint(song), 'musicalContext': _song_musical_context(song, state_version), 'parts': parts, 'scope': 'Explicit stored clip loop or marker ranges sampled in one Live callback; not simultaneous playback or whole-Set evidence.'}
