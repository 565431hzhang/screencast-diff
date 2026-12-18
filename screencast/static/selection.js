// Keep the screenshot, its OCR row and the playback clock together. A subtitle
// can start between pictures, and an edit may only match the older picture.
export function selectView(hit, frame, before = hit.match === null) {
  const edit = hit.source === 'changes';
  const previous = edit && before;
  return {
    hit, frame, edit, before: previous,
    screen: previous ? frame.previous : frame,
    match: previous ? hit.before_match : hit.match,
    ms: previous ? frame.previous.ms : hit.ms,
    replayMs: edit ? Math.max(0, hit.ms - 2000) : hit.ms,
  };
}
