// Whatever colours a design asks for, the room screen stays dark and readable.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const window = {};
vm.runInNewContext(fs.readFileSync(path.join(root, 'static/live-theme.js'), 'utf8'), {window, document: {}});
const theme = window.EM.liveTheme;

const source = fs.readFileSync(path.join(root, 'event_design.py'), 'utf8');
const templates = [...source.matchAll(/^ {4}'(\w+)': _template\([^#]*'(#\w{6})', '(#\w{6})', '(#\w{6})'/gm)].map(m => ({background: m[2], accent: m[3], accent2: m[4]}));
assert(templates.length >= 8, 'every template is checked');
const awkward = ['#ffffff', '#000000', '#ff0000', '#0000ff', '#ffff00', '#7f7f7f', '#00ff00', '#200040'];
for (const design of [...templates, ...awkward.flatMap(background => awkward.map(accent => ({background, accent, accent2: background})))]) {
  const p = theme.palette(design), label = JSON.stringify(design);
  assert(theme.luminance(p['--bg1']) <= .0225, 'dark background ' + label);
  for (const ink of ['--ink', '--mut', '--c1', '--c2']) for (const surface of ['--bg1', '--glass', '--glass2'])
    assert(theme.contrast(p[ink], p[surface]) >= 4.5, ink + ' on ' + surface + ' ' + label);
  assert(theme.contrast(p['--on1'], p['--c1']) >= 4.5, 'text on the accent ' + label);
}

const listed = name => source.match(new RegExp('^' + name + ' = \\(([\\s\\S]*?)\\)', 'm'))[1].match(/'(\w+)'/g).map(x => x.slice(1, -1));
assert.deepEqual([...theme.icons].sort(), listed('ICONS').filter(x => x !== 'auto').sort(), 'the server and the screen know the same graphics');
for (const name of listed('BACKDROPS')) assert(name === 'plain' || theme.backdrop(name).length > 20, name);

for (const [title, icon] of [['Registration and coffee', 'arrival'], ['Coffee break', 'coffee'], ['Lunch', 'lunch'], ['Opening keynote', 'keynote'], ['Welcome', 'welcome'],
  ['Audience quiz · Round 2', 'quiz'], ['Pitches · Track A', 'pitch'], ['Awards and closing', 'awards'], ['Panel: building in public', 'panel'], ['Q&A', 'question'], ['', 'star']])
  assert.equal(theme.guess(title), icon, title);
const item = {title: 'Coffee break', min: 20, do: ['Back at 11:45.']};
assert.deepEqual({...theme.section({sections: []}, item, 0)}, {icon: 'coffee', layout: 'countdown'});
assert.deepEqual({...theme.section({sections: [{icon: 'music', layout: 'hero'}]}, item, 0)}, {icon: 'music', layout: 'hero'});
assert.equal(theme.section({sections: []}, {...item, min: 0}, 0).layout, 'hero', 'no countdown without a length');
console.log('Room screen themes stay dark, readable and in step with the server.');
