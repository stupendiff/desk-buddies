/**
 * The maker's inbox for stupendiff's Claude Code plugins (todo-buddy, lowkeys, ...).
 * One script, one Sheet, two tabs:
 *   Feedback  a note someone chose to send (kind 'feedback', or no kind at all)
 *   Adoption  an anonymous count sent on install or update, only by people who said yes
 *             at setup (kind 'adoption')
 *
 * Deploy (once, from your Google account):
 *   1. Make a Google Sheet. Extensions → Apps Script. Paste this file over Code.gs. Save.
 *   2. Deploy → New deployment → type: Web app. Execute as: Me. Who has access: Anyone.
 *   3. Copy the Web app URL (ends in /exec). That goes in each plugin as FEEDBACK_URL.
 *
 * After pasting a new version of this file over the old one:
 *   Save, then Deploy → Manage deployments → edit (the pencil) → Version: New version → Deploy.
 *   The URL stays the same, so no plugin needs changing. Until you do this, the old
 *   version keeps answering.
 *
 * The URL ends up in public repos, so anyone could post to it. Hence: every field is
 * trimmed and capped, cells can't be read as formulas, and more than RATE_PER_MINUTE posts
 * in a minute (feedback and adoption together) are turned away. Apps Script never sees
 * the sender's IP address.
 */
const FEEDBACK_SHEET = 'Feedback';
const ADOPTION_SHEET = 'Adoption';
const MAX_MESSAGE = 2000;
const RATE_PER_MINUTE = 30;
const EVENTS = ['install', 'update'];

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (body.kind === 'adoption') return adoption(body);
    return feedback(body);
  } catch (err) {
    return reply({ ok: false, error: 'bad request' });
  }
}

/** A note someone chose to send. Plugins that send no kind (todo-buddy) land here too. */
function feedback(body) {
  const message = String(body.message || '').trim().slice(0, MAX_MESSAGE);
  if (!message) return reply({ ok: false, error: 'empty' });
  if (!allowed()) return reply({ ok: false, error: 'busy' });

  const sheet = tab(FEEDBACK_SHEET, ['When', 'Plugin', 'Version', 'macOS', 'Message']);
  sheet.appendRow([new Date(), cell(body.plugin, 40), cell(body.version, 20),
                   cell(body.os, 20), cell(message, MAX_MESSAGE)]);
  return reply({ ok: true });
}

/** An anonymous install or update count. No words, names or file contents ever come here. */
function adoption(body) {
  const event = String(body.event || '').trim();
  if (EVENTS.indexOf(event) < 0) return reply({ ok: false, error: 'bad event' });
  if (!allowed()) return reply({ ok: false, error: 'busy' });

  const sheet = tab(ADOPTION_SHEET,
    ['When', 'Plugin', 'Version', 'Event', 'Install id', 'macOS', 'Timezone', 'Country']);
  sheet.appendRow([new Date(), cell(body.plugin, 40), cell(body.version, 20), cell(event, 20),
                   cell(body.install_id, 40), cell(body.os, 20), cell(body.timezone, 40),
                   cell(body.country, 8)]);
  return reply({ ok: true });
}

/** One shared rate limit for every kind of post. */
function allowed() {
  const cache = CacheService.getScriptCache();
  const count = Number(cache.get('posts') || 0);
  if (count >= RATE_PER_MINUTE) return false;
  cache.put('posts', String(count + 1), 60);
  return true;
}

/** The named tab, made if missing, with its header row if it is empty. */
function tab(name, headers) {
  const book = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = book.getSheetByName(name) || book.insertSheet(name);
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(headers);
    sheet.setFrozenRows(1);
  }
  return sheet;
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
