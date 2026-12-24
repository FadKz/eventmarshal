/* Admin › Event basics: the event logo. The browser prepares the image (trims
   empty edges, turns SVG into pixels, keeps it small) and the server checks it. */
(function () {
  'use strict';
  const LIMIT = 200 * 1024, state = {root: null, options: null, data: null, image: null, plate: 'none', busy: false};

  const load = source => new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('This file could not be opened as an image.'));
    image.src = source;
  });
  const read = file => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('This file could not be read.'));
    reader.readAsDataURL(file);
  });
  function draw(image, x, y, w, h, width, height) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width)); canvas.height = Math.max(1, Math.round(height));
    canvas.getContext('2d', {willReadFrequently: true}).drawImage(image, x, y, w, h, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  async function prepare(file) {
    if (!/^image\//.test(file.type)) throw new Error('Choose an image file, such as PNG, SVG, JPEG or WebP.');
    if (file.size > 15 * 1024 * 1024) throw new Error('Choose an image under 15 MB.');
    const image = await load(await read(file));
    const w = image.naturalWidth || 1200, h = image.naturalHeight || 400;
    // Vector logos are often tiny on paper, so they are drawn at full size.
    const scale = /svg/.test(file.type) ? Math.min(1200 / w, 800 / h) : Math.min(1, 1200 / w, 800 / h);
    const full = draw(image, 0, 0, w, h, w * scale, h * scale);
    const pixels = full.getContext('2d').getImageData(0, 0, full.width, full.height).data;
    let left = full.width, top = full.height, right = -1, bottom = -1, light = 0, seen = 0;
    for (let y = 0, i = 0; y < full.height; y++) for (let x = 0; x < full.width; x++, i += 4) {
      if (pixels[i + 3] < 24) continue;
      if (x < left) left = x; if (x > right) right = x; if (y < top) top = y; if (y > bottom) bottom = y;
      seen++;
      if (.2126 * pixels[i] + .7152 * pixels[i + 1] + .0722 * pixels[i + 2] > 92) light++;
    }
    if (!seen) throw new Error('This image is empty.');
    const cw = right - left + 1, ch = bottom - top + 1;
    if (cw < 16 || ch < 16) throw new Error('This logo is too small. Use one at least 200 pixels wide.');
    for (let size = 1; size > .2; size *= .8) for (const type of ['image/webp', 'image/png']) {
      const url = draw(full, left, top, cw, ch, Math.max(16, cw * size), Math.max(16, ch * size)).toDataURL(type, .92);
      const data = url.split(',')[1];
      // A browser that cannot write WebP answers with PNG, which is fine too.
      if (data.length * .75 <= LIMIT) return {url, data, plate: light / seen < .45 ? 'light' : 'none'};
    }
    throw new Error('This image could not be made small enough. Try a simpler version of the logo.');
  }

  function render(message = '') {
    if (!state.root) return;
    const saved = state.data.logo, source = state.image?.url || saved?.url;
    state.root.innerHTML = '<section class="card" id="event-logo-card"><h2>Event logo</h2>' +
      '<p class="small mut">Replaces the EventMarshal mark at the top of every page, on the sign-in page and on the room screen.</p>' +
      '<div class="event-logo-preview">' + (source ? '<img alt="Event logo preview" data-plate="' + state.plate + '" src="' + EM.esc(source) + '">' : '<span class="mut">No logo yet</span>') + '</div>' +
      '<div class="row section-tools"><label class="btn ghost event-logo-file">' + (source ? 'Choose another image' : 'Choose an image') + '<input type="file" accept="image/*"></label>' +
      (source ? '<label class="chk"><input type="checkbox" name="plate"' + (state.plate === 'light' ? ' checked' : '') + '> White background behind the logo</label>' : '') + '</div>' +
      '<p class="small mut">PNG or SVG with a transparent background works best. Dark logos need the white background, because every screen is dark.</p>' +
      '<div class="row section-tools"><button type="button" class="btn" id="event-logo-save"' + (state.busy || !(state.image || saved && saved.plate !== state.plate) ? ' disabled' : '') + '>Save logo</button>' +
      (saved ? '<button type="button" class="btn ghost" id="event-logo-remove"' + (state.busy ? ' disabled' : '') + '>Remove logo</button>' : '') +
      '<span class="small mut" id="event-logo-status" role="status">' + EM.esc(message) + '</span></div></section>';
    state.root.querySelector('[type=file]').onchange = async event => {
      const file = event.target.files[0];
      if (!file) return;
      try { state.image = await prepare(file); state.plate = state.image.plate; render('Check the preview, then save.'); }
      catch (error) { render(error.message); }
    };
    const plate = state.root.querySelector('[name=plate]');
    if (plate) plate.onchange = () => { state.plate = plate.checked ? 'light' : 'none'; render(); state.root.querySelector('[name=plate]').focus(); };
    state.root.querySelector('#event-logo-save').onclick = () => send({image: state.image?.data ?? null, plate: state.plate}, 'Logo saved. It is on every screen now.');
    const remove = state.root.querySelector('#event-logo-remove');
    if (remove) remove.onclick = () => { if (confirm('Remove the event logo from every screen?')) send({remove: true}, 'Logo removed.'); };
  }

  async function send(body, done) {
    if (state.busy) return;
    state.busy = true;
    render('Saving…');
    let message = done;
    try {
      state.data = await state.options.post('/api/admin/event-logo', {revision: state.data.revision, ...body});
      state.image = null;
      state.plate = state.data.logo?.plate || 'none';
      const page = document.body.dataset;
      if (state.data.logo) { page.eventLogo = state.data.logo.url; page.eventLogoPlate = state.data.logo.plate; }
      else { delete page.eventLogo; delete page.eventName; }
      EM.nav?.render?.();
    } catch (error) {
      message = error.message;
      if (error.status === 409) try { state.data = await state.options.get('/api/admin/event-logo'); } catch { /* keep the preview */ }
    }
    state.busy = false;
    render(message);
  }

  EM.eventLogo = {
    async mount(root, options) {
      Object.assign(state, {root, options, image: null});
      state.data = await options.get('/api/admin/event-logo');
      state.plate = state.data.logo?.plate || 'none';
      if (state.root === root) render();
    }
  };
})();
