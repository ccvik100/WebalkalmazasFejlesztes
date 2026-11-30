/**
 * GDE_Meeting_Notes - kulonallo HTML5 frontend, API-cim valasztasa.
 * Helyi hasznalat: a frontenddel AZONOS hostnevet hasznaljuk az API-nal
 * (localhost -> localhost, 127.0.0.1 -> 127.0.0.1), hogy a
 * HttpOnly bejelentkezesi es CSRF-sutik helyben is mukodjenek.
 * Eles hasznalat: a MeetingNotes weboldal a kulonallo HTTPS API-t hivja.
 * Ide SOHA ne irj API-kulcsot, jelszot vagy SQL-kapcsolati adatot.
 */
(() => {
  'use strict';
  const host = window.location.hostname.toLowerCase();
  let apiBaseUrl = '';

  if (host === 'meetingnotes.omegacode.cloud') {
    apiBaseUrl = 'https://meetingnotesapi.omegacode.cloud';
  } else if (host === '127.0.0.1') {
    apiBaseUrl = 'http://127.0.0.1:5200';
  } else if (host === 'localhost') {
    apiBaseUrl = 'http://localhost:5200';
  }

  // Az ismeretlen hosthoz nem kapcsolunk automatikusan az eles API-ra.
  // Ebben az esetben a js/app.js attekintheto hibauzenetet jelenit meg.
  window.MeetingNotesConfig = Object.freeze({ apiBaseUrl });
})();
