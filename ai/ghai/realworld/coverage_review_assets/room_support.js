function renderRoomSupportControls() {
  $('room-support-controls').hidden = !Object.values(current().arms).some(arm => arm.roomSupport);
}

function appendRoomSupportSummary(body, arm) {
  const support = arm.roomSupport;
  if (!support) return;
  if (support.status !== 'available') {
    body.append(el('p', 'Room support · insufficient enclosure evidence', 'room-support-summary'));
    return;
  }
  const outside = Object.values(support.rooms).filter(room => room.outsideBoundedInteriors);
  const flagged = outside.filter(room => room.status === 'flagged').length;
  const summary = `${outside.length} exterior candidates · ${flagged} clear of walls and edges · ${outside.length - flagged} uncertain`;
  body.append(el('p', summary, 'room-support-summary'));
}

function drawRoomSupport(svg, arm, matrix) {
  if (!$('show-room-support').checked || !state.objects || !includedClass('room') || arm.roomSupport?.status !== 'available') return;
  for (const object of arm.objects) {
    if (object.label !== 'room' || roomScreened(arm, object.id) || !Object.hasOwn(arm.roomSupport.rooms, object.id)) continue;
    const room = arm.roomSupport.rooms[object.id];
    if (!room.outsideBoundedInteriors) continue;
    const colour = room.status === 'flagged' ? '#a3263b' : '#ad640f';
    shape(svg, object.geometry, matrix, colour, 'region', true);
  }
}

$('show-room-support').addEventListener('change', renderPanels);
