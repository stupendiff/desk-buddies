/**
 * desk-buddies feedback: takes a message from a buddy's board and adds a row to this Sheet.
 *
 * Deploy (once, from your Google account):
 *   1. Make a Google Sheet. Extensions → Apps Script. Paste this file over Code.gs. Save.
 *   2. Deploy → New deployment → type: Web app. Execute as: Me. Who has access: Anyone.
 *   3. Copy the Web app URL (ends in /exec). That goes in the plugin as FEEDBACK_URL.
 * After editing this script: Deploy → Manage deployments → edit → Version: New version.
 * The URL stays the same.
 *
 * The URL ends up in a public repo, so anyone could post to it. Hence: messages are capped,
 * every field is trimmed, cells can't be read as formulas, and more than RATE_PER_MINUTE posts
 * in a minute are turned away.
 */
const SHEET_NAME = 'Feedback';
const MAX_MESSAGE = 2000;
const RATE_PER_MINUTE = 30;

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    const message = String(body.message || '').trim().slice(0, MAX_MESSAGE);
    if (!message) return reply({ ok: false, error: 'empty' });

    const cache = CacheService.getScriptCache();
    const count = Number(cache.get('posts') || 0);
    if (count >= RATE_PER_MINUTE) return reply({ ok: false, error: 'busy' });
    cache.put('posts', String(count + 1), 60);

    const book = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = book.getSheetByName(SHEET_NAME) || book.insertSheet(SHEET_NAME);
    if (sheet.getLastRow() === 0) {
      sheet.appendRow(['When', 'Plugin', 'Version', 'macOS', 'Message']);
      sheet.setFrozenRows(1);
    }
    sheet.appendRow([new Date(), cell(body.plugin, 40), cell(body.version, 20),
                     cell(body.os, 20), cell(message, MAX_MESSAGE)]);
    return reply({ ok: true });
  } catch (err) {
    return reply({ ok: false, error: 'bad request' });
  }
}

/** Trimmed, capped, and never a formula: a leading = + - @ gets a quote in front. */
function cell(value, max) {
  const s = String(value == null ? '' : value).trim().slice(0, max);
  return /^[=+\-@]/.test(s) ? "'" + s : s;
}

function reply(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
