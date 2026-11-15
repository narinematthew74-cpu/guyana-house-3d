const roomTrace = {active: false, rooms: [], corners: [], complete: false, message: ''};

function renderRoomControls() {
  const eligible = Boolean(current().roomTrace);
  if (!eligible || !sourceLayer.url) roomTrace.active = false;
  const {active, rooms, corners} = roomTrace;
  $('trace-rooms').hidden = !eligible || active;
  $('trace-rooms').disabled = !sourceLayer.url;
  $('room-trace-controls').hidden = !active;
  $('coordinate-frame').disabled = active;
  $('review-mode').disabled = active;
  $('review-panels').toggleAttribute('data-tracing', active);
  $('finish-room').disabled = corners.length < 3;
  $('undo-corner').disabled = !corners.length;
  $('undo-room').disabled = !rooms.length;
  $('all-rooms-traced').checked = roomTrace.complete;
  $('all-rooms-traced').disabled = Boolean(corners.length) || !rooms.length;
  $('save-room-reference').disabled = !roomTrace.complete;
  $('room-trace-status').textContent = roomTrace.message ||
    `${rooms.length} rooms finished · ${corners.length} corners on the current room`;
  if (active) $('frame-notice').textContent = 'Reference tracing. Zoom in and Shift-drag or use arrow keys to pan.';
  return active;
}

function traceCorner(svg, event, [width, height]) {
  if (event.shiftKey || event.button !== 0) return;
  const matrix = svg.getScreenCTM();
  if (!matrix) return;
  const location = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
  if (location.x < 0 || location.y < 0 || location.x > width || location.y > height) return;
  const corner = [location.x, location.y].map(n => Math.round(n * 1000) / 1000);
  if (roomTrace.rooms.length === 200 || roomTrace.corners.length === 100) {
    roomTrace.message = 'Room or corner limit reached.';
  } else if (!roomTrace.corners.some(point => point[0] === corner[0] && point[1] === corner[1])) {
    roomTrace.corners.push(corner);
    roomTrace.complete = false;
    roomTrace.message = '';
  }
  render();
}

function renderReferencePanel(target) {
  if (!roomTrace.active) return false;
  const {size} = current().sourceAttachment;
  const svg = canvas({size, label: 'Original drawing for room tracing'});
  svg.setAttribute('data-room-canvas', '');
  for (const corners of roomTrace.rooms) shape(svg, {type: 'polygon', points: corners}, null, '#007c83', 'object', true);
  if (roomTrace.corners.length >= 2) shape(svg, {type: 'polyline', points: roomTrace.corners}, null, '#b75112', 'object', true);
  if (roomTrace.corners.length) shape(svg, {type: 'points', points: roomTrace.corners}, null, '#b75112', 'object', true);
  svg.addEventListener('click', event => traceCorner(svg, event, size));
  const section = el('article', undefined, 'panel overlay');
  const body = el('div', undefined, 'panel-body');
  body.append(svg);
  section.append(body);
  target.append(section);
  return true;
}

function finishRoom() {
  const {corners, rooms} = roomTrace;
  if (corners.length < 3 || rooms.length === 200) return;
  const areaTwice = corners.reduce((sum, [x, y], index) => {
    const [nextX, nextY] = corners[(index + 1) % corners.length];
    return sum + x * nextY - nextX * y;
  }, 0);
  if (Math.abs(areaTwice) < 1) {
    roomTrace.message = 'Trace a room with a clear boundary. Click corners in order around its perimeter.';
  } else {
    rooms.push(corners);
    roomTrace.corners = [];
    roomTrace.message = '';
  }
  render();
}

function saveRoomReference() {
  if (!roomTrace.active || !roomTrace.complete || !sourceLayer.sha256) return;
  const {caseId, roomTrace: meta, sourceAttachment} = current();
  const [width, height] = sourceAttachment.size;
  const annotation = {
    schema: 'ghx.annotation/1', houseId: caseId, documentId: meta.documentId,
    image: {file: 'original-drawing', width, height, sha256: sourceLayer.sha256},
    taxonomyVersion: meta.taxonomyVersion,
    producedBy: {kind: 'human', name: 'Local reviewer', tool: 'GuyanaHouse room tracing'},
    objects: roomTrace.rooms.map((points, index) => ({
      id: `room-${index + 1}`, label: 'room', geometry: {type: 'polygon', points}, reviewStatus: 'accepted',
    })),
  };
  const record = {schema: 'ghai.local-room-reference/1', caseId, allRoomsTraced: true, annotation};
  const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], {type: 'application/json'}));
  const download = el('a');
  download.href = url;
  download.download = 'room-reference.json';
  download.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  roomTrace.message = 'Room reference download requested.';
  renderRoomControls();
}

$('case-select').addEventListener('change', () => {
  Object.assign(roomTrace, {active: false, rooms: [], corners: [], complete: false, message: ''});
});
$('trace-rooms').addEventListener('click', () => {
  if (!current().roomTrace || !sourceLayer.url) return;
  roomTrace.active = true;
  state.frame = 'source';
  state.zoom = 1;
  state.centre = [.5, .5];
  render();
});
$('exit-room-trace').addEventListener('click', () => {
  roomTrace.active = false;
  render();
  $('trace-rooms').focus();
});
$('finish-room').addEventListener('click', finishRoom);
for (const [button, key] of [['undo-corner', 'corners'], ['undo-room', 'rooms']]) {
  $(button).addEventListener('click', () => {
    roomTrace[key].pop();
    roomTrace.complete = false;
    roomTrace.message = '';
    renderRoomControls();
    renderPanels();
  });
}
$('all-rooms-traced').addEventListener('change', event => {
  roomTrace.complete = event.target.checked && roomTrace.rooms.length > 0 && !roomTrace.corners.length;
  renderRoomControls();
});
$('save-room-reference').addEventListener('click', saveRoomReference);
