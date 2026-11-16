function renderRoomRecoveryControls() {
  $('room-recovery-controls').hidden = !Object.values(current().arms).some(arm => arm.roomRecovery);
}

function appendRoomRecoverySummary(body, arm) {
  const recovery = arm.roomRecovery;
  if (!recovery) return;
  if (recovery.status !== 'available') {
    body.append(el('p', 'Room split preview unavailable for this run', 'room-support-summary'));
    return;
  }
  const proposed = recovery.proposals.length;
  const held = Object.keys(recovery.reviews).length - proposed;
  body.append(el('p', `${proposed} proposed ${proposed === 1 ? 'split' : 'splits'} · ${held} held for review`, 'room-support-summary'));
}

function drawRoomRecovery(svg, arm, matrix) {
  if (!$('show-room-recovery').checked || !includedClass('room')) return;
  for (const proposal of arm.roomRecovery?.proposals || []) {
    if (roomScreened(arm, proposal.parentId)) continue;
    for (const part of proposal.parts) shape(svg, part.geometry, matrix, '#06784a', 'region', true);
  }
}

$('show-room-recovery').addEventListener('change', renderPanels);
