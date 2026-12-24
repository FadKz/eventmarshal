/* Experimental Engagement Hub player. The server feature flag remains off by default. */
(function () {
  'use strict';
  const path = '/api/engagement/player';
  let generation = 0, reading = false, sending = false, currentKey = '', dismissed = '', timer, updateClock;
  let surveyKey = '', surveySending = false;
  const RATING = ['1', '2', '3', '4', '5'], SCORE = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10'];

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function clear() {
    generation++; reading = false; sending = false; currentKey = ''; dismissed = '';
    clearInterval(timer); timer = undefined; updateClock = undefined;
    const root = document.getElementById('engagement-player');
    if (root) root.replaceChildren();
    surveyKey = ''; surveySending = false;
    document.getElementById('engagement-surveys')?.remove();
    const score = document.getElementById('engagement-score');
    if (score) { score.replaceChildren(); score.hidden = true; }
  }

  function render(data, api, stamp, keepOpen = false) {
    const root = document.getElementById('engagement-player');
    if (!root) return;
    const score = document.getElementById('engagement-score');
    if (score) {
      score.hidden = !data.score;
      score.textContent = data.score ? `Your quiz: ${data.score.earned} of ${data.score.available} points so far` : '';
    }
    const run = data.question, delivery = run?.delivery, question = run?.questions?.[0];
    if (!delivery || !question) { clearInterval(timer); timer = undefined; updateClock = undefined; root.replaceChildren(); currentKey = ''; return; }
    const key = `${delivery.id}:${delivery.status}:${!!data.answered}`;
    if (key === currentKey) { if (updateClock) updateClock(delivery.ends_at, data.now); return; }
    const sameDelivery = currentKey.startsWith(`${delivery.id}:`) && !data.answered && ['open','paused'].includes(delivery.status);
    // An open sheet stays open until the next question, so the attendee sees the answer when it is shown.
    const previousDialogOpen = currentKey.startsWith(`${delivery.id}:`) && !!root.querySelector('dialog[open]');
    const previousChoices = sameDelivery ? [...root.querySelectorAll('input[name=engagement-answer]:checked')].map(input => input.value) : [];
    const previousText = sameDelivery ? root.querySelector('.engagement-choices textarea')?.value : undefined;
    currentKey = key;
    clearInterval(timer); timer = undefined; updateClock = undefined;
    root.replaceChildren();
    const reopen = node('button', 'Open event question', 'engagement-reopen btn');
    reopen.type = 'button';
    const dialog = node('dialog', null, 'engagement-dialog');
    dialog.setAttribute('aria-labelledby', 'engagement-title');
    const panel = node('div', null, 'engagement-panel');
    const header = node('header', null, 'engagement-header');
    const eyebrow = node('p', run.kind === 'quiz' ? 'EVENT QUIZ' : 'EVENT POLL', 'engagement-eyebrow');
    const title = node('h2', run.title); title.id = 'engagement-title';
    const close = node('button', 'Return to event', 'btn ghost'); close.type = 'button';
    close.addEventListener('click', () => { dismissed = delivery.id; dialog.close(); reopen.hidden = false; reopen.focus(); });
    header.append(eyebrow, title, close); panel.append(header);
    if (run.description) panel.append(node('p', run.description, 'engagement-description'));
    if (run.progress?.total > 1) panel.append(node('p', `Question ${run.progress.position} of ${run.progress.total}`, 'engagement-progress'));
    const status = node('p', '', 'engagement-status'); status.setAttribute('role', 'status');
    if (delivery.status === 'revealed') status.textContent = data.answered ? 'Here is the answer.' : 'You did not answer this question.';
    else if (data.answered) status.textContent = 'Answer saved.';
    else if (delivery.status === 'paused') status.textContent = 'The event team paused this question. Please wait.';
    else if (delivery.status !== 'open' || (delivery.ends_at != null && data.now >= delivery.ends_at)) status.textContent = 'This question is closed.';
    else status.textContent = delivery.ends_at == null ? 'Open until the event team closes it.' : 'Answer before the timer ends.';
    panel.append(status);
    const prompt = node('h3', question.prompt, 'engagement-prompt'); panel.append(prompt);
    if (run.result) panel.append(node('p', `Your result: ${run.result.earned} of ${run.result.available} points.`, 'engagement-result'));
    if (delivery.status === 'revealed' && question.correct?.length) {
      panel.append(node('p', `Correct answer: ${question.correct.map(index => question.options[index]).join(', ')}`, 'engagement-result'));
    }
    if (delivery.status === 'revealed' && question.explanation) panel.append(node('p', question.explanation, 'engagement-result'));
    const form = node('form', null, 'engagement-form');
    const choices = node('fieldset', null, 'engagement-choices');
    choices.append(node('legend', question.type === 'multi' ? 'Select all that apply' : 'Your answer'));
    const inputs = [];
    if (['single', 'true_false', 'multi', 'rating', 'nps'].includes(question.type)) {
      const options = question.type === 'rating' ? RATING : question.type === 'nps' ? SCORE : question.options;
      if (question.type === 'nps') choices.classList.add('engagement-scale');
      options.forEach((option, index) => {
        const label = node('label', null, 'engagement-choice');
        const input = node('input'); input.type = question.type === 'multi' ? 'checkbox' : 'radio';
        input.name = 'engagement-answer'; input.value = String(question.type === 'rating' ? index + 1 : index);
        input.checked = data.answered ? (Array.isArray(data.selection) ? data.selection.includes(Number(input.value)) : data.selection === Number(input.value)) : previousChoices.includes(input.value);
        label.append(input, node('span', option)); choices.append(label); inputs.push(input);
      });
    } else if (question.type === 'text') {
      const input = node('textarea'); input.maxLength = 1000; input.rows = 4;
      if (data.answered && typeof data.selection === 'string') input.value = data.selection;
      else if (previousText !== undefined) input.value = previousText;
      input.setAttribute('aria-label', 'Your answer'); choices.append(input); inputs.push(input);
    }
    form.append(choices);
    const submit = node('button', 'Submit answer', 'btn engagement-submit'); submit.type = 'submit';
    const closed = data.answered || delivery.status !== 'open' || (delivery.ends_at != null && data.now >= delivery.ends_at);
    inputs.forEach(input => { input.disabled = closed; }); submit.disabled = closed;
    form.append(submit); panel.append(form); dialog.append(panel); root.append(reopen, dialog);
    if (!closed && delivery.ends_at != null) {
      let started = performance.now(), deadline = delivery.ends_at, serverNow = data.now;
      const clock = node('p', '', 'engagement-timer');
      panel.insertBefore(clock, prompt);
      const tick = () => {
        const remaining = Math.max(0, Math.ceil(deadline - serverNow - (performance.now() - started) / 1000));
        clock.textContent = `${remaining} seconds remaining`;
        if (!remaining) {
          clearInterval(timer); timer = undefined;
          inputs.forEach(input => { input.disabled = true; }); submit.disabled = true;
          status.textContent = 'Time is up. Waiting for the event team.';
        } else {
          inputs.forEach(input => { input.disabled = false; }); submit.disabled = sending;
          if (!sending) status.textContent = 'Answer before the timer ends.';
        }
      };
      tick(); timer = setInterval(tick, 500);
      updateClock = (newDeadline, now) => {
        deadline = newDeadline; serverNow = now; started = performance.now(); tick();
        if (!timer && deadline > serverNow) timer = setInterval(tick, 500);
      };
    }
    reopen.hidden = true;
    reopen.addEventListener('click', () => { reopen.hidden = true; dialog.showModal(); });
    dialog.addEventListener('cancel', () => { dismissed = delivery.id; reopen.hidden = false; });
    const editing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '');
    if (dismissed !== delivery.id && ((!closed && !data.answered) || keepOpen || previousDialogOpen) && !editing && !document.querySelector('dialog[open]')) dialog.showModal();
    else reopen.hidden = false;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (sending || stamp !== generation) return;
      const selected = inputs.filter(input => input.checked);
      let choice;
      if (question.type === 'text') choice = inputs[0].value.trim();
      else if (question.type === 'multi') choice = selected.map(input => Number(input.value));
      else choice = selected.length ? Number(selected[0].value) : null;
      if (choice === null || choice === '' || (Array.isArray(choice) && !choice.length)) {
        status.textContent = 'Choose an answer before submitting.'; return;
      }
      sending = true; submit.disabled = true; status.textContent = 'Sending your answer…';
      try {
        await api(path, {body:{run_id:run.id, delivery_id:delivery.id, choice}});
        if (stamp !== generation) return;
        data.answered = true; data.selection = choice; currentKey = ''; render(data, api, stamp, true);
      } catch (error) {
        if (stamp !== generation) return;
        status.textContent = error?.message || 'Connection interrupted. You can retry the same answer.';
        submit.disabled = false;
      } finally { if (stamp === generation) sending = false; }
    });
  }

  // Self-paced surveys and session ratings: one card per open survey, answered
  // in one go. Unsent answers survive refreshes until the set of surveys changes.
  function surveyRoot() {
    let root = document.getElementById('engagement-surveys');
    if (root) return root;
    const anchor = document.getElementById('engagement-questions') || document.getElementById('engagement-player');
    if (!anchor) return null;
    root = node('div', null, 'engagement-surveys'); root.id = 'engagement-surveys';
    anchor.before(root);
    return root;
  }

  function surveyField(survey, question, index) {
    const field = node('fieldset', null, 'engagement-survey-question');
    const legend = node('legend', question.prompt);
    if (question.required) legend.append(node('span', ' (required)', 'small mut'));
    field.append(legend);
    const name = `survey-${survey.id}-${index}`, saved = survey.answers?.[question.id];
    if (question.type === 'text') {
      const input = node('textarea'); input.maxLength = 1000; input.rows = 3; input.name = name;
      input.setAttribute('aria-label', question.prompt);
      if (typeof saved === 'string') input.value = saved;
      field.append(input);
      return field;
    }
    const options = question.type === 'rating' ? RATING : question.type === 'nps' ? SCORE : question.options;
    const choices = node('div', null, 'engagement-choices' + (question.type === 'nps' || question.type === 'rating' ? ' engagement-scale' : ''));
    if (question.type === 'nps') field.append(node('p', '0 is not at all likely, 10 is extremely likely.', 'small mut'));
    if (question.type === 'rating') field.append(node('p', '1 is poor, 5 is excellent.', 'small mut'));
    options.forEach((option, position) => {
      const value = question.type === 'rating' ? position + 1 : position;
      const label = node('label', null, 'engagement-choice');
      const input = node('input'); input.type = question.type === 'multi' ? 'checkbox' : 'radio';
      input.name = name; input.value = String(value);
      input.checked = Array.isArray(saved) ? saved.includes(value) : saved === value;
      label.append(input, node('span', option)); choices.append(label);
    });
    field.append(choices);
    return field;
  }

  function surveyAnswers(form, survey) {
    const answers = {};
    survey.questions.forEach((question, index) => {
      const name = `survey-${survey.id}-${index}`;
      if (question.type === 'text') {
        const text = form.elements[name].value.trim(); if (text) answers[question.id] = text; return;
      }
      const picked = [...form.querySelectorAll(`input[name="${name}"]:checked`)].map(input => Number(input.value));
      if (!picked.length) return;
      answers[question.id] = question.type === 'multi' ? picked : picked[0];
    });
    return answers;
  }

  function renderSurveys(surveys, api, stamp) {
    const list = Array.isArray(surveys) ? surveys : [];
    const key = list.map(item => `${item.id}:${item.submitted}`).join('|');
    if (key === surveyKey && document.getElementById('engagement-surveys')) return;
    if (surveySending) return;
    surveyKey = key;
    if (!list.length) { document.getElementById('engagement-surveys')?.remove(); return; }
    const root = surveyRoot();
    if (!root) return;
    root.replaceChildren(...list.map(survey => {
      const card = node('section', null, 'card event-section engagement-survey');
      card.setAttribute('aria-labelledby', `survey-title-${survey.id}`);
      card.append(node('p', survey.test === 'warmup' ? 'WARM-UP' : survey.test === 'post' ? 'POST-TEST' : survey.agenda_item_id ? 'SESSION RATING' : 'SURVEY', 'engagement-eyebrow'));
      const title = node('h2', survey.title); title.id = `survey-title-${survey.id}`; title.tabIndex = -1; card.append(title);
      if (survey.description) card.append(node('p', survey.description));
      if (survey.closes_at && !survey.submitted) {
        const until = new Date(survey.closes_at * 1000).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
        card.append(node('p', `Open until ${until}.`, 'small mut'));
      }
      const intro = survey.test === 'warmup' ? 'A warm-up: it does not score. Answer what you can; the same questions come back later.'
        : survey.test === 'post' ? 'Your answers score points for the quiz leaderboard.' : 'Your answers are anonymous to the event team.';
      const status = node('p', survey.submitted ? 'Thank you. Your answers were sent.' : intro, 'small mut');
      status.setAttribute('role', 'status');
      const form = node('form', null, 'engagement-survey-form');
      survey.questions.forEach((question, index) => form.append(surveyField(survey, question, index)));
      const submit = node('button', 'Send answers', 'btn engagement-submit'); submit.type = 'submit';
      form.append(submit);
      if (survey.submitted) form.querySelectorAll('input, textarea, button').forEach(input => { input.disabled = true; });
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (surveySending || stamp !== generation || survey.submitted) return;
        const answers = surveyAnswers(form, survey);
        const missing = survey.questions.find(question => question.required && !(question.id in answers));
        if (missing) { status.textContent = `Answer “${missing.prompt}” before sending.`; return; }
        if (!Object.keys(answers).length) { status.textContent = 'Answer at least one question before sending.'; return; }
        surveySending = true; submit.disabled = true; status.textContent = 'Sending your answers…';
        try {
          await api(path, {body:{run_id:survey.id, answers}});
          if (stamp !== generation) return;
          survey.submitted = true; survey.answers = answers; surveySending = false; surveyKey = '';
          renderSurveys(list, api, stamp);
          document.getElementById(`survey-title-${survey.id}`)?.focus?.();
        } catch (error) {
          if (stamp !== generation) return;
          surveySending = false; submit.disabled = false;
          status.textContent = error?.message || 'Connection interrupted. You can send the same answers again.';
        }
      });
      card.append(status, form);
      return card;
    }));
  }

  async function refresh(api) {
    if (reading || sending || document.hidden) return;
    reading = true;
    const stamp = generation;
    try {
      const data = await api(path);
      if (stamp === generation) { render(data, api, stamp); renderSurveys(data.surveys, api, stamp); }
    } catch (error) {
      if (stamp === generation && error?.status === 404) clear();
    } finally { if (stamp === generation) reading = false; }
  }

  window.EngagementPlayer = {refresh, clear};
})();
