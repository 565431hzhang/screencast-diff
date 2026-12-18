import assert from 'node:assert/strict';
import test from 'node:test';
import { selectView } from '../screencast/static/selection.js';

const frame = { id: 2, ms: 6000, previous: { id: 1, ms: 3000 } };
const edit = { source: 'changes', ms: 6000, before_match: 0, match: null };

test('a removed value opens its old picture, even in row zero', () => {
  const before = selectView(edit, frame);
  assert.equal(before.screen, frame.previous);
  assert.equal(before.match, 0);
  assert.equal(before.ms, 3000);
  const after = selectView(edit, frame, false);
  assert.equal(after.screen, frame);
  assert.equal(after.match, null);
  assert.equal(after.ms, 6000);
  assert.equal(before.replayMs, 4000);
  assert.equal(after.replayMs, 4000);
});

test('a replacement defaults to the new side and early replay starts at zero', () => {
  const early = { id: 2, ms: 500, previous: { id: 1, ms: 0 } };
  const view = selectView({ ...edit, ms: 500, match: 0 }, early);
  assert.equal(view.screen, early);
  assert.equal(view.ms, 500);
  assert.equal(view.replayMs, 0);
});

test('subtitles keep their own time, including when no still is indexed', () => {
  const cue = { source: 'subtitles', ms: 6500, match: null };
  for (const still of [frame, { id: null, lines: [] }]) {
    const view = selectView(cue, still);
    assert.equal(view.before, false);
    assert.equal(view.screen, still);
    assert.equal(view.ms, 6500);
  }
});
