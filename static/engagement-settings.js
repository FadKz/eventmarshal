/* Admin: quiz availability in the Engagement Hub. It follows the Quiz switch in
   Event basics; this card only reports it. The deployment feature flag is separate. */
(function () {
  'use strict';
  const path = '/api/admin/engagement-settings';
  const node = (tag, text, className) => {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (className) item.className = className;
    return item;
  };
  async function mount(root, read) {
    const state = await read(path);
    if (!root.isConnected) return;
    const quiz = state.modules?.quiz ?? state.quiz_enabled !== false;
    const engagement = state.modules?.engagement !== false;
    root.replaceChildren(node('h2', 'Engagement Hub'));
    root.append(node('p', quiz ? 'Quizzes are on for this event.' : 'Quizzes are off for this event.'));
    root.append(node('p', engagement ? 'Polls, surveys, session ratings and audience questions are on.'
      : 'Polls, surveys, session ratings and audience questions are off.'));
    root.append(node('p', 'Change these with the Quiz and Audience engagement switches in Event basics.', 'small mut'));
  }
  window.EngagementSettings = {mount};
})();
