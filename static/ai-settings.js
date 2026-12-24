/* Admin › AI: the one connection every AI feature uses. The key is only ever
   sent to the server, which never returns it. */
(function () {
  'use strict';
  const PATH = '/api/admin/ai';
  const PRESETS = [
    ['Ollama', 'http://localhost:11434/v1'], ['LM Studio', 'http://localhost:1234/v1'], ['MLX server', 'http://localhost:8080/v1'],
    ['OpenAI', 'https://api.openai.com/v1'], ['OpenRouter', 'https://openrouter.ai/api/v1']
  ];
  const settings = {
    dirty: false, busy: false,
    async mount(root, {get, post, onSaved}) {
      const esc = EM.esc;
      let data = await get(PATH);
      this.dirty = false;
      this.busy = false;
      const live = () => root.isConnected;

      const switches = () => '<fieldset><legend>Use AI for</legend>' + data.features.map(item =>
        '<label class="ai-check"><input type="checkbox" data-feature="' + item.id + '"' + (item.on ? ' checked' : '') + (item.fixed ? ' disabled' : '') + '><span>' + esc(item.label) +
        (item.fixed ? ' <span class="small mut">Set in the server environment</span>' : '') + '</span></label>').join('') + '</fieldset>';
      const connection = () => data.managed_by === 'environment' ?
        '<dl class="ai-facts"><dt>Address</dt><dd>' + esc(data.base_url || '–') + '</dd><dt>Model</dt><dd>' + esc(data.model || '–') + '</dd><dt>API key</dt><dd>' + (data.has_key ? 'Set' : 'None') + '</dd></dl>' +
        '<p class="small mut">These come from the server environment. Change them there and restart the server.</p>' :
        '<div class="ai-presets" role="group" aria-label="Fill in a common address">' + PRESETS.map(([label, url]) => '<button type="button" class="btn ghost sm" data-url="' + url + '">' + label + '</button>').join('') + '</div>' +
        '<div class="form-grid"><label class="field">Address<input type="text" inputmode="url" name="base_url" required maxlength="300" autocomplete="off" spellcheck="false" placeholder="https://ai.example.org/v1" value="' + esc(data.base_url) + '"></label>' +
        '<label class="field">API key<input type="password" name="api_key" maxlength="2000" autocomplete="new-password" spellcheck="false" placeholder="' + (data.has_key ? 'Saved. Leave empty to keep it.' : 'Often not needed for a local server') + '"></label>' +
        '<label class="field">Model<input type="text" name="model" maxlength="200" autocomplete="off" spellcheck="false" list="ai-models" value="' + esc(data.model) + '"><datalist id="ai-models"></datalist></label></div>' +
        (data.has_key ? '<label class="ai-check"><input type="checkbox" name="clear_key"><span>No key needed (removes the saved key)</span></label>' : '') +
        '<p class="small mut">The address is reached from the EventMarshal server, not from this browser. If EventMarshal runs in a container and the model on the same computer, use host.docker.internal instead of localhost.</p>';

      const say = (message, bad = false) => {
        const line = root.querySelector('#ai-status');
        line.textContent = message;
        line.classList.toggle('error', bad);
      };
      const draw = (message = '', bad = false) => {
        const off = data.managed_by === 'off';
        root.innerHTML = '<section class="card" id="ai-settings"><div class="row"><h2 class="grow">AI connection</h2>' +
          '<span class="pill ' + (data.connected ? 'ok">Connected' : 'warn">Not set up') + '</span></div>' +
          '<p class="mut">One connection for every AI feature. It works with any server that speaks the OpenAI API: on this computer, on your network, through a gateway or directly at a provider. Without it, everything else still works.</p>' +
          (off ? '<p>AI is switched off for this server.</p>' :
            (data.problem ? '<p class="error" role="alert">' + esc(data.problem) + '</p>' : '') + '<form id="ai-form">' + connection() + switches() +
            '<p class="small mut">AI runs only when someone asks for it. The text for that request goes to the address above, such as a judge\'s notes, a transcript or event details. Results are drafts for a person to check.</p>' +
            '<p id="ai-status" role="status"></p><div class="row section-tools"><button class="btn" type="submit" id="ai-save">Save and test</button>' +
            '<button class="btn ghost" type="button" id="ai-test">' + (data.managed_by === 'admin' ? 'Find models' : 'Test connection') + '</button>' +
            (data.managed_by === 'admin' && data.base_url ? '<button class="btn ghost" type="button" id="ai-remove">Remove connection</button>' : '') + '</div></form>') + '</section>';
        if (off) return;
        say(message, bad);
        const form = root.querySelector('#ai-form'), field = name => form.elements[name];
        const values = () => data.managed_by === 'environment' ? {} : {base_url: field('base_url').value, api_key: field('api_key').value,
          model: field('model').value, clear_key: field('clear_key')?.checked === true};
        const features = () => Object.fromEntries([...form.querySelectorAll('[data-feature]:not(:disabled)')].map(box => [box.dataset.feature, box.checked]));
        const run = async (label, work) => {
          if (this.busy) return;
          this.busy = true;
          const buttons = [...form.querySelectorAll('button')];
          buttons.forEach(button => { button.disabled = true; });
          say(label);
          try { await work(); } catch (error) { if (live()) say(error.message, true); }
          finally { this.busy = false; buttons.forEach(button => { button.disabled = false; }); }
        };
        const offer = names => { const list = root.querySelector('#ai-models'); if (list) list.replaceChildren(...names.map(name => Object.assign(document.createElement('option'), {value: name}))); };

        form.addEventListener('input', () => { this.dirty = true; });
        form.querySelectorAll('[data-url]').forEach(button => button.onclick = () => {
          field('base_url').value = button.dataset.url;
          this.dirty = true;
          field(button.dataset.url.startsWith('https') ? 'api_key' : 'model').focus();
        });
        root.querySelector('#ai-test').onclick = () => {
          if (field('base_url') && !field('base_url').reportValidity()) return;
          // Looking for models should not depend on the model typed so far.
          run('Asking the AI server…', async () => {
            const result = await post(PATH, {...values(), ...(data.managed_by === 'admin' ? {model: ''} : {}), action: 'test'});
            if (!live()) return;
            offer(result.models);
            if (field('model') && result.models.length === 1 && !field('model').value) { field('model').value = result.models[0]; this.dirty = true; }
            say(result.message, !result.ok);
          });
        };
        form.onsubmit = event => {
          event.preventDefault();
          run('Saving…', async () => {
            data = await post(PATH, {...values(), action: 'save', revision: data.revision, features: features()});
            this.dirty = false;
            if (!live()) return;
            onSaved?.();
            draw('Saved. Asking the model for a short answer…');
            let result;
            try { result = await post(PATH, {base_url: data.base_url, model: data.model, action: 'test'}); }
            catch (error) { result = {ok: false, models: [], message: error.message}; }
            if (!live()) return;
            offer(result.models);
            say(result.ok ? 'Saved. ' + result.message : 'Saved, but the test failed. ' + result.message, !result.ok);
          });
        };
        const remove = root.querySelector('#ai-remove');
        if (remove) remove.onclick = () => {
          if (!confirm('Remove the AI connection and its saved key?')) return;
          run('Removing…', async () => {
            data = await post(PATH, {action: 'remove', revision: data.revision});
            this.dirty = false;
            if (!live()) return;
            onSaved?.();
            draw('AI connection removed.');
          });
        };
      };
      draw();
    }
  };
  EM.aiSettings = settings;
})();
