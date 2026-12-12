// Photos added in the browser ("New visit" on the board, "Add to this visit" on a visit page), and names
// for photos and voice notes captured in the browser. Downscaled copies are only thumbnails or what a
// simulated visit keeps in this tab; the copilot always gets the original file.

export function downscale(file, size = 960) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, size / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      resolve({ src: canvas.toDataURL('image/jpeg', 0.78), alt: file.name.replace(/\.[^.]+$/, '') });
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(`${file.name} could not be read as an image.`));
    };
    img.src = url;
  });
}

// ---------- files captured in the browser ("Add to this visit": camera and voice note) ----------

// "20261212-153045" in local time, for file names a person can sort.
export function stamp(date = new Date()) {
  const two = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}${two(date.getMonth() + 1)}${two(date.getDate())}-${two(date.getHours())}${two(date.getMinutes())}${two(date.getSeconds())}`;
}

// photo-20261212-153045.jpg; a second shot in the same second gets -2, -3 ... (taken: names in use).
export function captureName(prefix, extension, date = new Date(), taken = []) {
  const base = `${prefix}-${stamp(date)}`;
  let name = `${base}.${extension}`;
  for (let n = 2; taken.includes(name); n += 1) name = `${base}-${n}.${extension}`;
  return name;
}

// The recording format: Opus in WebM, else Ogg, else whatever the browser records ('').
export function pickAudioMime(isSupported = () => false) {
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/ogg'].find((type) => {
    try {
      return isSupported(type);
    } catch {
      return false;
    }
  }) ?? '';
}

// The file extension the API accepts for a recorded mime type (.webm .ogg .m4a .mp3 .wav ...).
export function audioExtension(mime = '') {
  const type = String(mime).toLowerCase().split(';')[0].trim();
  return {
    'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/aac': 'm4a', 'audio/mpeg': 'mp3', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/flac': 'flac',
  }[type] ?? 'webm';
}

// Audio files the API takes as voice notes.
export const isAudioFile = (file) => /^audio\//.test(file?.type ?? '') || /\.(webm|ogg|oga|m4a|mp3|wav|flac|mp4|mpeg|mpga)$/i.test(file?.name ?? '');

// "1:05" for a recording timer.
export const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
