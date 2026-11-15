const sourceLayer = {url: null, sha256: null, revision: 0, opacity: .7, message: ''};

function releaseSource() {
  ++sourceLayer.revision;
  if (sourceLayer.url) URL.revokeObjectURL(sourceLayer.url);
  sourceLayer.url = null;
  sourceLayer.sha256 = null;
  sourceLayer.message = '';
  $('source-file').value = '';
}

function renderSourceControls() {
  const available = Boolean(current().sourceAttachment);
  $('source-controls').hidden = !available;
  $('source-opacity').disabled = !sourceLayer.url;
  $('remove-source').disabled = !sourceLayer.url;
  $('source-state').textContent = sourceLayer.message || 'Choose the original image used for this run. It stays in this tab.';
  if (available && state.frame === 'source') {
    $('frame-notice').textContent = sourceLayer.url
      ? 'Detections are aligned to your verified drawing. Zoom in, then drag or use arrow keys to pan all views.'
      : 'Source pixels. Select the original drawing to see predictions over the image.';
  }
}

async function imageIdentity(file) {
  function hex(bytes) {
    return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
  }
  const original = hex(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()));
  const alias = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(original));
  return {sha256: original, key: 'source-' + hex(alias)};
}

async function orientedRaster(file, [width, height]) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, {imageOrientation: 'from-image'});
  } catch {
    throw Error('This browser could not open the original image format.');
  }
  try {
    if (bitmap.width !== width || bitmap.height !== height) {
      throw Error('The browser could not align the image to the recorded orientation.');
    }
    const buffer = document.createElement('canvas');
    buffer.width = width;
    buffer.height = height;
    const context = buffer.getContext('2d');
    if (!context) throw Error('The browser could not create a drawing layer.');
    context.drawImage(bitmap, 0, 0);
    const blob = await new Promise(resolve => buffer.toBlob(resolve, 'image/png'));
    if (!blob) throw Error('The browser could not create a drawing layer.');
    return blob;
  } finally {
    bitmap.close();
  }
}

async function selectSource(file) {
  const spec = current()?.sourceAttachment;
  if (!file || !spec) return;
  releaseSource();
  const revision = sourceLayer.revision;
  sourceLayer.message = 'Checking the image against this run…';
  render();
  try {
    if (!globalThis.crypto?.subtle || !globalThis.createImageBitmap) {
      throw Error('Local image verification is unavailable in this browser. Open the file in a current Chrome or Edge browser.');
    }
    if (file.size === 0 || file.size > 64 * 1024 * 1024) throw Error('Choose the original image file up to 64 MiB.');
    const {sha256, key} = await imageIdentity(file);
    if (revision !== sourceLayer.revision) return;
    if (key !== spec.key) throw Error('This file does not match the image used for this run. Choose the original file.');
    const blob = await orientedRaster(file, spec.size);
    if (revision !== sourceLayer.revision) return;
    sourceLayer.url = URL.createObjectURL(blob);
    sourceLayer.sha256 = sha256;
    sourceLayer.message = 'Original drawing verified. Use the layer controls to inspect detections.';
    state.frame = 'source';
    state.zoom = 1;
    state.centre = [.5, .5];
  } catch (error) {
    if (revision !== sourceLayer.revision) return;
    sourceLayer.message = error.message;
  }
  render();
}

function appendDetectionSummary(body, arm) {
  if (!arm.annotationRecorded) return;
  const counts = {wall: 0, door: 0, window: 0, room: 0};
  for (const {label} of arm.objects) {
    if (Object.hasOwn(counts, label)) ++counts[label];
  }
  const labels = Object.entries(counts).map(([label, count]) => `${count} ${label}${count === 1 ? '' : 's'}`);
  const fraction = arm.trace?.sourceAreaFraction;
  const coverage = typeof fraction === 'number' ? ` · ${(fraction * 100).toFixed(1)}% source coverage` : '';
  body.append(el('p', `Detections · ${labels.join(' · ')}${coverage}`, 'detection-summary'));
}

function panBy(dx, dy) {
  const margin = .5 / state.zoom;
  state.centre = [state.centre[0] + dx, state.centre[1] + dy]
    .map(coordinate => Math.min(1 - margin, Math.max(margin, coordinate)));
  for (const view of document.querySelectorAll('svg[data-height]')) {
    const width = Number(view.getAttribute('data-width'));
    const height = Number(view.getAttribute('data-height'));
    view.setAttribute('viewBox', [
      (state.centre[0] - margin) * width, (state.centre[1] - margin) * height,
      width / state.zoom, height / state.zoom,
    ].join(' '));
  }
}

function decorateSourceCanvas(svg, {size: [width, height]}) {
  if (sourceLayer.url && state.frame === 'source') {
    svg.append(svgEl('image', {
      href: sourceLayer.url, x: 0, y: 0, width, height,
      opacity: roomTrace.active ? 1 : sourceLayer.opacity, 'data-source-layer': '',
    }));
  }
  if (state.zoom <= 1) return;
  svg.setAttribute('data-height', height);
  svg.setAttribute('tabindex', '0');
  svg.setAttribute('aria-label', svg.getAttribute('aria-label') + '. Pan with arrow keys.');
  let drag;
  svg.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0 || (roomTrace.active && !event.shiftKey)) return;
    svg.focus();
    svg.setPointerCapture(event.pointerId);
    drag = [event.clientX, event.clientY];
    svg.setAttribute('data-dragging', '');
  });
  svg.addEventListener('pointermove', event => {
    if (!drag || !svg.hasPointerCapture(event.pointerId)) return;
    const scale = svg.getScreenCTM()?.a;
    if (!scale) return;
    panBy((drag[0] - event.clientX) / (scale * width), (drag[1] - event.clientY) / (scale * height));
    drag = [event.clientX, event.clientY];
  });
  svg.addEventListener('lostpointercapture', () => {
    drag = null;
    svg.removeAttribute('data-dragging');
  });
  svg.addEventListener('keydown', event => {
    const step = .15 / state.zoom;
    const direction = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[event.key];
    if (!Array.isArray(direction)) return;
    event.preventDefault();
    panBy(...direction);
  });
}

$('case-select').addEventListener('change', releaseSource);
$('source-file').addEventListener('change', event => selectSource(event.target.files[0]));
$('remove-source').addEventListener('click', () => {
  releaseSource();
  render();
    $('source-file').focus();
});
$('source-opacity').addEventListener('input', event => {
  sourceLayer.opacity = Number(event.target.value) / 100;
  for (const layer of document.querySelectorAll('[data-source-layer]')) {
    layer.setAttribute('opacity', roomTrace.active ? 1 : sourceLayer.opacity);
  }
});
