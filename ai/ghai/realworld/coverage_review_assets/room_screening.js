function renderSheetScreeningControls() {
  $('sheet-screening-controls').hidden = !Object.values(current().arms).some(arm => arm.sheetScreening);
}

function roomScreened(arm, id) {
  const rooms = arm.sheetScreening?.rooms;
  return $('apply-sheet-screening').checked && rooms && Object.hasOwn(rooms, id) && rooms[id].status === 'screened';
}

function appendSheetScreeningSummary(body, arm) {
  const screening = arm.sheetScreening;
  if (!screening) return;
  if (screening.status !== 'available') {
    body.append(el('p', 'Sheet screening unavailable for this comparison', 'room-support-summary'));
    return;
  }
  const count = Object.values(screening.rooms).filter(room => room.status === 'screened').length;
  const action = $('apply-sheet-screening').checked ? 'hidden in preview' : 'eligible to hide';
  body.append(el('p', `Sheet annotations · ${count} ${count === 1 ? 'candidate' : 'candidates'} ${action}`, 'room-support-summary'));
}

$('apply-sheet-screening').addEventListener('change', renderPanels);
