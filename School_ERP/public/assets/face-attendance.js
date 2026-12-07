const workspace = document.getElementById('face-attendance');
const video = document.getElementById('face-video');
const start = document.getElementById('camera-start');
const stop = document.getElementById('camera-stop');
const scan = document.getElementById('face-scan');
const profile = document.getElementById('face-profile');
const status = document.getElementById('face-status');
const captureButtons = [scan?.querySelector('button'), profile?.querySelector('[value="enroll"]')].filter(Boolean);
let stream;
let starting = false;
let pending = false;

function message(text, error = false) {
  status.textContent = text;
  status.classList.toggle('error', error);
  status.hidden = false;
}

function updateCameraControls() {
  const ready = Boolean(stream && video.videoWidth && video.videoHeight);
  for (const button of captureButtons) button.disabled = !ready || pending;
  if (start) start.disabled = Boolean(stream) || starting || pending;
  if (stop) stop.disabled = !stream || pending;
}

function stopCamera() {
  if (!stream) return;
  for (const track of stream.getTracks()) track.stop();
  stream = undefined;
  video.srcObject = null;
  updateCameraControls();
}

start?.addEventListener('click', async () => {
  starting = true;
  updateCameraControls();
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Camera access requires localhost or HTTPS in a supported browser.');
    }
    stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: { ideal: 'user' } },
      audio: false,
    });
    video.srcObject = stream;
    for (const track of stream.getVideoTracks()) {
      track.addEventListener('ended', () => {
        stopCamera();
        message('The camera disconnected. Start it again or use the manual register.', true);
      });
    }
    await video.play();
    message('Camera ready.');
  } catch (error) {
    stopCamera();
    message(error.name === 'NotAllowedError'
      ? 'Camera permission was denied. Allow it in the browser, then try again.'
      : error.message, true);
  } finally {
    starting = false;
    updateCameraControls();
  }
});

video?.addEventListener('loadedmetadata', updateCameraControls);
stop?.addEventListener('click', stopCamera);
window.addEventListener('pagehide', stopCamera);

function frame() {
  if (!stream || !video.videoWidth || !video.videoHeight) throw new Error('Start the camera first.');
  const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', 0.82).split(',')[1];
}

async function send(form, url, payload, onSuccess) {
  if (pending) return;
  pending = true;
  updateCameraControls();
  message('Processing…');
  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
      },
      body: JSON.stringify(payload),
      cache: 'no-store',
    });
    if (response.redirected) throw new Error('Your session expired. Reload and sign in again.');
    if (!response.headers.get('Content-Type')?.includes('application/json')) {
      throw new Error('The request could not be completed. Check your access or use the manual register.');
    }
    const result = await response.json();
    message(result.message, !response.ok);
    if (response.ok && onSuccess) onSuccess();
  } catch (error) {
    message(error.message, true);
  } finally {
    pending = false;
    updateCameraControls();
  }
}

scan?.addEventListener('submit', event => {
  event.preventDefault();
  if (pending) return;
  try {
    send(scan, workspace.dataset.scanUrl, {
      section: Number(scan.elements.section.value),
      frame: frame(),
    });
  } catch (error) {
    message(error.message, true);
  }
});

profile?.addEventListener('submit', event => {
  event.preventDefault();
  if (pending) return;
  const action = event.submitter?.value;
  if (!action) return;
  const selected = profile.elements.student.selectedOptions[0];
  const data = {action, student: Number(selected.value)};
  try {
    if (action === 'enroll') {
      const consent = document.getElementById('consent-confirmed');
      const reference = document.getElementById('consent-reference');
      if (!consent.checked || !reference.value.trim()) throw new Error('Verify guardian consent and enter its record reference.');
      data.consent_confirmed = true;
      data.consent_reference = reference.value.trim();
      data.frame = frame();
    } else if (!window.confirm('Remove this student’s face profile?')) {
      return;
    }
    send(profile, workspace.dataset.profileUrl, data, () => {
      selected.textContent = selected.dataset.label + (action === 'enroll' ? ' · Enrolled' : '');
      profile.reset();
    });
  } catch (error) {
    message(error.message, true);
  }
});
