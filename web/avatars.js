// Profile pictures: a photo of your own, one of the drawn avatars, or your first letter.
const NS = 'http://www.w3.org/2000/svg';
// Each drawing sits in a 48 x 48 box. "f:" is filled with gold, the rest are gold lines.
export const AVATARS = {
  Planet: ['f:M24 14a10 10 0 1 0 0 20a10 10 0 0 0 0-20', 'M14.6 27.6C8 31.4 5 34.200 6 36c1.600 2.800 11-1 21-7s17.600-12.400 16-15.200c-1-1.800-5.200-1-11.400 1.400'],
  Zero: ['M24 9c-6 0-10 6.500-10 15s4 15 10 15s10-6.500 10-15S30 9 24 9'],
  Question: ['M16 18c0-5 3.600-8 8-8s8 3 8 7.500c0 6-8 6.500-8 12.500', 'f:M24 35a2.500 2.500 0 1 0 0 5a2.500 2.500 0 0 0 0-5'],
  Table: ['M12 14c0-2.500 5.400-4 12-4s12 1.500 12 4s-5.400 4-12 4s-12-1.500-12-4', 'M12 14v20c0 2.500 5.400 4 12 4s12-1.500 12-4V14', 'M12 24c0 2.500 5.400 4 12 4s12-1.500 12-4'],
  Bars: ['f:M11 26h6v12h-6z', 'f:M21 10h6v28h-6z', 'f:M31 19h6v19h-6z'],
  Key: ['M24 9a7 7 0 1 0 0 14a7 7 0 0 0 0-14', 'M24 23v17M24 38h6M24 32h5'],
  Clock: ['M24 10a14 14 0 1 0 0 28a14 14 0 0 0 0-28', 'M24 16v8l6 4'],
  Robot: ['M13 18h22v17H13z', 'M24 18v-6', 'f:M24 8a2.500 2.500 0 1 0 0 5a2.500 2.500 0 0 0 0-5', 'f:M19 23a2 2 0 1 0 0 4a2 2 0 0 0 0-4', 'f:M29 23a2 2 0 1 0 0 4a2 2 0 0 0 0-4', 'M20 31h8'],
};
const PHOTO = /^data:image\/jpeg;base64,[\w+/=]+$/;

export function draw(name) {
  const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', '0 0 48 48'); svg.setAttribute('aria-hidden', 'true');
  for (const d of AVATARS[name]) { const p = document.createElementNS(NS, 'path'), full = d.startsWith('f:'); p.setAttribute('d', full ? d.slice(2) : d); if (full) p.setAttribute('class', 'full'); svg.append(p); }
  return svg;
}

export function paint(el, name, picture = '') {
  el.classList.toggle('drawn', !!picture);
  if (PHOTO.test(picture)) { const img = new Image(); img.src = picture; img.alt = ''; el.replaceChildren(img); } else if (Object.hasOwn(AVATARS, picture)) el.replaceChildren(draw(picture));
  else { el.classList.remove('drawn'); el.textContent = (name.trim().charAt(0) || '?').toUpperCase(); }
}

// Cuts a square from the middle and makes it small, so that it fits in the profile. The original never leaves the device.
export async function shrink(file, side = 256) {
  const all = await createImageBitmap(file), s = Math.min(all.width, all.height), c = document.createElement('canvas'); c.width = c.height = side;
  const g = c.getContext('2d'); g.fillStyle = '#14100a'; g.fillRect(0, 0, side, side); g.imageSmoothingQuality = 'high';
  g.drawImage(all, (all.width - s) / 2, (all.height - s) / 2, s, s, 0, 0, side, side); all.close();
  return c.toDataURL('image/jpeg', .82);
}
