#!/usr/bin/env node
// Model-free web sweep for apogee:qa: crawls a locally running site with Playwright (navigation
// only: no clicks, no form submits) and prints the mechanical bugs it finds as one JSON object
// (contract: references/findings.md, "The sweep's JSON"). Progress and warnings go to stderr.
//
// Usage:
//   node sweep.mjs --start <url> [--start <url>...] [--project <dir>] [--max-pages N]
//                  [--ignore <regex>...] [--not-found-marker <text>...] [--allow-host <host>...]
//                  [--state <storage-state.json>] [--timeout <ms per navigation>]
//   node sweep.mjs --test      (pure-function self-tests, no Playwright needed)
//
// Playwright is resolved at runtime from the tested project, then from the global npm root.
// Exit codes: 0 for `ok` and `not-covered`, 2 for usage errors and a refused host.

import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PLAYWRIGHT_PACKAGES = ['playwright', '@playwright/test', 'playwright-core'];
const DESTRUCTIVE_WORDS = [
  'logout', 'log-out', 'log_out', 'logoff', 'signout', 'sign-out', 'sign_out', 'signoff',
  'delete', 'remove', 'destroy',
];
const DEV_SERVER_PATHS = ['/__vite', '/@vite', '/_next/webpack-hmr', '/sockjs-node', '/__webpack_hmr', 'hot-update'];
const DEFAULT_NOT_FOUND_MARKERS = ['404', 'Not Found', 'Page not found'];
const PLACEHOLDER_WORDS = ['undefined', 'NaN', 'TODO'];
const SIGNATURE_CAP = 200;
const OVERFLOW_TOLERANCE_PX = 1;
const DESKTOP_VIEWPORT = { width: 1280, height: 720 };
const MOBILE_VIEWPORT = { width: 375, height: 667 };
const IDLE_WAIT_CAP_MS = 3000;

const CHECK_CLASSES = {
  console: 'error',
  pageerror: 'error',
  requestfailed: 'http',
  response: 'http',
  'soft-404': 'navigation',
  'dead-link': 'navigation',
  'broken-image': 'navigation',
  overflow: 'overflow',
  placeholder: 'error',
};

const USAGE = `usage: node sweep.mjs --start <url> [--start <url>...] [--project <dir>] [--max-pages N]
                  [--ignore <regex>...] [--not-found-marker <text>...] [--allow-host <host>...]
                  [--state <storage-state.json>] [--timeout <ms>]
       node sweep.mjs --test`;

/**
 * @typedef {{class: string, check: string, page: string, target: string, signature: string, detail: string}} Finding
 * @typedef {{status: number | null, error: string | null}} Outcome
 * @typedef {{start: string[], project: string, maxPages: number, ignore: RegExp[], notFoundMarkers: string[],
 *            allowHosts: string[], state: string | null, timeout: number, test: boolean}} Options
 */

/**
 * @param {string[]} argv
 * @returns {Options}
 */
function parseArgs(argv) {
  /** @type {Options} */
  const opts = {
    start: [], project: '.', maxPages: 50, ignore: [], notFoundMarkers: [],
    allowHosts: [], state: null, timeout: 15000, test: false,
  };
  const positiveInt = (flag, value) => {
    if (!/^[1-9]\d*$/.test(value)) throw new Error(`${flag} needs a positive integer, got "${value}"`);
    return Number(value);
  };
  for (let i = 0; i < argv.length; i++) {
    const flag = argv[i];
    if (flag === '--test') {
      opts.test = true;
      continue;
    }
    const known = ['--start', '--project', '--max-pages', '--ignore', '--not-found-marker', '--allow-host', '--state', '--timeout'];
    if (!known.includes(flag)) throw new Error(`unknown argument "${flag}"`);
    if (i + 1 >= argv.length) throw new Error(`${flag} needs a value`);
    const value = argv[++i];
    switch (flag) {
      case '--start':
        if (normalizeUrl(value) === null) throw new Error(`--start needs an http(s) URL, got "${value}"`);
        opts.start.push(value);
        break;
      case '--project': opts.project = value; break;
      case '--max-pages': opts.maxPages = positiveInt(flag, value); break;
      case '--timeout': opts.timeout = positiveInt(flag, value); break;
      case '--ignore':
        try {
          opts.ignore.push(new RegExp(value));
        } catch (err) {
          throw new Error(`--ignore is not a valid regex: ${err.message}`);
        }
        break;
      case '--not-found-marker': opts.notFoundMarkers.push(value); break;
      case '--allow-host': opts.allowHosts.push(value); break;
      case '--state': opts.state = value; break;
    }
  }
  if (!opts.test && opts.start.length === 0) throw new Error('at least one --start is required');
  return opts;
}

/**
 * Canonical form for the visited set, and the address that is requested: http(s) only, no
 * fragment, sorted query. The path is kept as written: `/docs` and `/docs/` can answer
 * differently. Null when the input is not an http(s) URL.
 * @param {string} input
 * @param {string} [base]
 * @returns {string | null}
 */
function normalizeUrl(input, base) {
  let url;
  try {
    url = new URL(input, base);
  } catch {
    return null;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
  url.hash = '';
  url.searchParams.sort();
  if ([...url.searchParams].length === 0) url.search = '';
  return url.href;
}

/**
 * @param {string} pathname
 * @returns {boolean}
 */
function isDestructivePath(pathname) {
  return pathname.split('/').some((segment) => {
    const lower = segment.toLowerCase();
    return DESTRUCTIVE_WORDS.some((word) => lower.startsWith(word));
  });
}

/**
 * Same-origin, non-destructive, normalised, de-duplicated link targets found on a page.
 * @param {string[]} hrefs
 * @param {string} pageUrl
 * @param {Set<string>} origins
 * @returns {string[]}
 */
function extractLinks(hrefs, pageUrl, origins) {
  const links = new Set();
  for (const href of hrefs) {
    const normalized = normalizeUrl(href, pageUrl);
    if (normalized === null) continue;
    const url = new URL(normalized);
    if (!origins.has(url.origin) || isDestructivePath(url.pathname)) continue;
    links.add(normalized);
  }
  return [...links];
}

/**
 * @param {string} url
 * @returns {string}
 */
function urlPath(url) {
  try {
    return new URL(url).pathname;
  } catch {
    return url;
  }
}

/**
 * @param {string} url
 * @returns {string}
 */
function stripQuery(url) {
  return url.replace(/\?[^#]*/, '').replace(/#.*/, '');
}

/**
 * @param {{url: string, errorText: string, resourceType: string}} request
 * @returns {boolean}
 */
function isNoiseRequest({ url, errorText, resourceType }) {
  if (errorText.includes('ERR_ABORTED')) return true;
  if (resourceType === 'websocket' || resourceType === 'eventsource') return true;
  if (/^wss?:/i.test(url)) return true;
  const pathname = urlPath(url);
  return DEV_SERVER_PATHS.some((fragment) => pathname.includes(fragment));
}

/**
 * @param {string} target
 * @param {RegExp[]} ignore
 * @returns {boolean}
 */
function matchesIgnore(target, ignore) {
  return ignore.some((re) => re.test(target));
}

/**
 * @param {number} status
 * @param {string} method
 * @param {string} url
 * @returns {string}
 */
function responseSignature(status, method, url) {
  return `${status} ${method.toUpperCase()} ${urlPath(url)}`;
}

/**
 * @param {string} text
 * @returns {string}
 */
function consoleSignature(text) {
  const withoutQueries = text.replace(/(https?:\/\/[^\s?#'"]*)\?[^\s#'"]*/g, '$1');
  return withoutQueries.replace(/\s+/g, ' ').trim().slice(0, SIGNATURE_CAP);
}

/**
 * @param {string} text
 * @param {string[]} markers
 * @returns {string | null} the first marker found, case-insensitively
 */
function findNotFoundMarker(text, markers) {
  const lower = text.toLowerCase();
  return markers.find((marker) => {
    // A numeric marker must stand alone: "404" is not in "Order #14045".
    if (/^\d+$/.test(marker)) return new RegExp(`(?<!\\d)${marker}(?!\\d)`).test(text);
    return lower.includes(marker.toLowerCase());
  }) ?? null;
}

/**
 * One entry per distinct token. Lorem ipsum matches case-insensitively, the rest as whole words
 * with exact case.
 * @param {string} text
 * @returns {{token: string, context: string}[]}
 */
function findPlaceholders(text) {
  const rules = [
    { token: 'lorem ipsum', re: /lorem ipsum/i },
    { token: '[object Object]', re: /\[object Object\]/ },
    ...PLACEHOLDER_WORDS.map((word) => ({ token: word, re: new RegExp(`(?<!\\w)${word}(?!\\w)`) })),
  ];
  const found = [];
  for (const { token, re } of rules) {
    const match = re.exec(text);
    if (match === null) continue;
    const context = text.slice(Math.max(0, match.index - 30), match.index + match[0].length + 30);
    found.push({ token, context: context.replace(/\s+/g, ' ').trim() });
  }
  return found;
}

/**
 * @param {string} check
 * @returns {string}
 */
function classFor(check) {
  const cls = CHECK_CLASSES[check];
  if (cls === undefined) throw new Error(`unknown check "${check}"`);
  return cls;
}

/**
 * @param {string} check
 * @param {string} page
 * @param {string} target
 * @param {string} signature
 * @param {string} detail
 * @returns {Finding}
 */
function makeFinding(check, page, target, signature, detail) {
  return { class: classFor(check), check, page, target, signature, detail };
}

/**
 * Keeps the first finding per (check, target, signature).
 * @param {Finding[]} findings
 * @returns {Finding[]}
 */
function dedupeFindings(findings) {
  const seen = new Set();
  return findings.filter((f) => {
    const key = JSON.stringify([f.check, f.target, f.signature]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/**
 * @param {unknown} err a Playwright navigation error
 * @returns {string}
 */
function navigationErrorText(err) {
  const message = err instanceof Error ? err.message : String(err);
  if (err instanceof Error && err.name === 'TimeoutError') return 'timeout';
  return message.match(/net::\w+/)?.[0] ?? message.split('\n')[0];
}

/**
 * @param {unknown} err a Playwright navigation error
 * @returns {boolean} true when the navigation ended because the response is a download
 */
function isDownloadAbort(err) {
  const message = err instanceof Error ? err.message : String(err);
  return /net::ERR_ABORTED|Download is starting/.test(message);
}

/**
 * @param {Outcome} outcome
 * @returns {boolean}
 */
function isDeadOutcome(outcome) {
  return outcome.error !== null || (outcome.status ?? 0) >= 400;
}

/**
 * @param {string} page
 * @param {{text: string, url: string}} message
 * @returns {Finding}
 */
function consoleFinding(page, { text, url }) {
  const target = url ? stripQuery(url) : page;
  return makeFinding('console', page, target, consoleSignature(text), text.slice(0, 500));
}

/**
 * @param {string} page
 * @param {{message: string, stack?: string}} error
 * @returns {Finding}
 */
function pageErrorFinding(page, { message, stack }) {
  const detail = (stack ?? message).split('\n').slice(0, 3).join(' | ');
  return makeFinding('pageerror', page, page, consoleSignature(message), detail);
}

/**
 * @param {string} page
 * @param {{url: string, method: string, errorText: string, resourceType: string}} request
 * @param {RegExp[]} ignore
 * @returns {Finding | null}
 */
function requestFailedFinding(page, request, ignore) {
  if (isNoiseRequest(request) || matchesIgnore(request.url, ignore)) return null;
  const signature = `${request.method.toUpperCase()} ${urlPath(request.url)} ${request.errorText}`.trim();
  return makeFinding('requestfailed', page, request.url, signature, request.errorText || 'request failed');
}

/**
 * @param {string} page
 * @param {{url: string, method: string, status: number}} response
 * @param {RegExp[]} ignore
 * @returns {Finding | null}
 */
function responseFinding(page, { url, method, status }, ignore) {
  if (status < 400 || matchesIgnore(url, ignore)) return null;
  return makeFinding('response', page, url, responseSignature(status, method, url), `status ${status}`);
}

/**
 * @param {string} page
 * @param {number | null} status
 * @param {{title: string, h1: string}} dom
 * @param {string[]} markers
 * @returns {Finding | null}
 */
function softNotFoundFinding(page, status, { title, h1 }, markers) {
  if (status !== 200) return null;
  for (const [where, text] of [['title', title], ['h1', h1]]) {
    const marker = findNotFoundMarker(text, markers);
    if (marker !== null) {
      return makeFinding('soft-404', page, page, `soft-404: ${marker}`, `${where} "${text.trim().slice(0, 100)}" answered 200`);
    }
  }
  return null;
}

/**
 * @param {string} page
 * @param {string} imageUrl
 * @returns {Finding}
 */
function brokenImageFinding(page, imageUrl) {
  return makeFinding('broken-image', page, imageUrl, `broken image ${urlPath(imageUrl)}`, 'naturalWidth 0');
}

/**
 * @param {string} page
 * @param {string} text
 * @returns {Finding[]}
 */
function placeholderFindings(page, text) {
  return findPlaceholders(text).map(({ token, context }) =>
    makeFinding('placeholder', page, page, `placeholder: ${token}`, context));
}

/**
 * @param {string} page
 * @param {string} link
 * @param {Outcome} outcome
 * @returns {Finding}
 */
function deadLinkFinding(page, link, outcome) {
  const what = outcome.error !== null ? outcome.error : String(outcome.status);
  const detail = outcome.error !== null ? `failed: ${outcome.error}` : `status ${outcome.status}`;
  return makeFinding('dead-link', page, link, `dead link ${what} ${urlPath(link)}`, detail);
}

/**
 * @param {string} page
 * @param {number} scrollWidth
 * @param {number} clientWidth
 * @returns {Finding | null}
 */
function overflowFinding(page, scrollWidth, clientWidth) {
  if (scrollWidth - clientWidth <= OVERFLOW_TOLERANCE_PX) return null;
  return makeFinding('overflow', page, page, `horizontal overflow at ${MOBILE_VIEWPORT.width}px`,
    `scrollWidth ${scrollWidth} > clientWidth ${clientWidth}`);
}

/**
 * @param {Array<(id: string) => unknown>} requires
 * @param {(message: string) => void} warn
 * @returns {{chromium: unknown} | null} the first loaded package that exposes `chromium`
 */
function findPlaywright(requires, warn) {
  for (const requireFrom of requires) {
    for (const name of PLAYWRIGHT_PACKAGES) {
      try {
        const loaded = requireFrom(name);
        if (loaded && loaded.chromium) return loaded;
      } catch (err) {
        if (err.code !== 'MODULE_NOT_FOUND') warn(`could not load ${name}: ${String(err.message).split('\n')[0]}`);
      }
    }
  }
  return null;
}

/**
 * @param {string} projectDir
 * @returns {Array<(id: string) => unknown>}
 */
function requireSources(projectDir) {
  const sources = [createRequire(path.join(path.resolve(projectDir), 'package.json'))];
  try {
    const root = execFileSync('npm', ['root', '-g'], {
      encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 10000,
    }).trim();
    if (root) {
      sources.push(createRequire(path.join(root, 'package.json')));
      // A global @playwright/cli keeps its own playwright under its node_modules.
      sources.push(createRequire(path.join(root, '@playwright', 'cli', 'package.json')));
    }
  } catch {
    // npm missing or failing only means there is no global root to try
  }
  return sources;
}

/**
 * @param {Options} opts
 * @returns {{status: number, stderr: string}}
 */
function runHostGuard(opts) {
  const script = path.join(path.dirname(fileURLToPath(import.meta.url)), 'hostguard.py');
  const flags = opts.allowHosts.flatMap((host) => ['--allow-host', host]);
  const result = spawnSync('python3', [script, ...flags, ...opts.start], { encoding: 'utf8' });
  if (result.error) return { status: 2, stderr: `host guard could not run: ${result.error.message}\n` };
  return { status: result.status ?? 2, stderr: result.stderr ?? '' };
}

/**
 * @param {string} message
 */
function warn(message) {
  process.stderr.write(`${message}\n`);
}

/**
 * @param {string} base
 * @param {string} reason
 */
function printNotCovered(base, reason) {
  process.stdout.write(`${JSON.stringify({ status: 'not-covered', reason, base, pages: 0, findings: [] })}\n`);
}

/** Runs inside the page: everything the per-page checks need, in one round trip. */
function collectDom() {
  const clone = document.body ? document.body.cloneNode(true) : null;
  if (clone) for (const el of clone.querySelectorAll('script,style,noscript,code,pre,template')) el.remove();
  return {
    title: document.title,
    h1: document.querySelector('h1')?.textContent ?? '',
    text: clone ? clone.textContent ?? '' : '',
    images: [...document.images]
      .filter((img) => img.complete && img.naturalWidth === 0 && img.currentSrc && !img.currentSrc.startsWith('data:'))
      .map((img) => img.currentSrc),
    links: [...document.querySelectorAll('a[href]')].map((a) => a.href).filter((href) => typeof href === 'string'),
  };
}

/**
 * @typedef {{findings: Finding[], pages: number, outcomes: Map<string, Outcome>,
 *            linksByPage: Map<string, string[]>, loaded: string[]}} CrawlState
 */

/**
 * A plain GET outside any page, for addresses that are not navigated to.
 * @param {any} context
 * @param {string} url
 * @param {number} timeout
 * @returns {Promise<Outcome>}
 */
async function probeUrl(context, url, timeout) {
  try {
    const res = await context.request.get(url, { timeout, failOnStatusCode: false });
    return { status: res.status(), error: null };
  } catch (err) {
    return { status: null, error: navigationErrorText(err) };
  }
}

/**
 * Loads one page, records its findings into `state` and returns the links to follow.
 * @param {any} context
 * @param {string} url
 * @param {Options} opts
 * @param {Set<string>} origins
 * @param {CrawlState} state
 * @returns {Promise<string[]>}
 */
async function visitPage(context, url, opts, origins, state) {
  const markers = opts.notFoundMarkers.length > 0 ? opts.notFoundMarkers : DEFAULT_NOT_FOUND_MARKERS;
  const add = (finding) => {
    if (finding !== null) state.findings.push(finding);
  };
  const page = await context.newPage();
  page.on('console', (msg) => {
    if (msg.type() === 'error') add(consoleFinding(url, { text: msg.text(), url: msg.location().url }));
  });
  page.on('pageerror', (err) => add(pageErrorFinding(url, err)));
  page.on('requestfailed', (req) => add(requestFailedFinding(url, {
    url: req.url(), method: req.method(), errorText: req.failure()?.errorText ?? '', resourceType: req.resourceType(),
  }, opts.ignore)));
  page.on('response', (res) => add(responseFinding(url, {
    url: res.url(), method: res.request().method(), status: res.status(),
  }, opts.ignore)));

  try {
    state.pages++;
    let response;
    try {
      response = await page.goto(url, { timeout: opts.timeout, waitUntil: 'load' });
    } catch (err) {
      const error = navigationErrorText(err);
      if (isDownloadAbort(err)) {
        // A link to a file answers without becoming a page: its status decides, not the abort,
        // and the dead-link pass reports it when that status is an error.
        state.outcomes.set(url, await probeUrl(context, url, opts.timeout));
        return [];
      }
      state.outcomes.set(url, { status: null, error });
      add(requestFailedFinding(url, { url, method: 'GET', errorText: error, resourceType: 'document' }, opts.ignore));
      return [];
    }
    const status = response ? response.status() : 200;
    state.outcomes.set(url, { status, error: null });
    const finalUrl = normalizeUrl(page.url()) ?? url;
    // A redirect's destination is checked once, under its own address, and only inside the app.
    if (finalUrl !== url) return origins.has(new URL(finalUrl).origin) ? [finalUrl] : [];
    if (status >= 400) return [];

    await page.waitForLoadState('networkidle', { timeout: Math.min(opts.timeout, IDLE_WAIT_CAP_MS) })
      .catch((err) => {
        if (err.name !== 'TimeoutError') throw err;
      });
    const dom = await page.evaluate(collectDom);
    state.loaded.push(url);
    add(softNotFoundFinding(url, status, dom, markers));
    for (const image of dom.images) add(brokenImageFinding(url, image));
    for (const finding of placeholderFindings(url, dom.text)) add(finding);
    const links = extractLinks(dom.links, url, origins);
    state.linksByPage.set(url, links);
    return links;
  } catch (err) {
    warn(`warning: ${url}: ${String(err.message).split('\n')[0]}`);
    return [];
  } finally {
    await page.close();
  }
}

/**
 * @param {any} context
 * @param {Options} opts
 * @param {Set<string>} origins
 * @param {CrawlState} state
 * @returns {Promise<void>}
 */
async function crawl(context, opts, origins, state) {
  const queue = opts.start.map((s) => normalizeUrl(s));
  const known = new Set(queue);
  while (queue.length > 0 && state.pages < opts.maxPages) {
    const url = queue.shift();
    for (const link of await visitPage(context, url, opts, origins, state)) {
      if (known.has(link)) continue;
      known.add(link);
      queue.push(link);
    }
  }
  if (queue.length > 0) warn(`max pages (${opts.maxPages}) reached: ${queue.length} links left unvisited`);

  for (const [page, links] of state.linksByPage) {
    for (const link of links) {
      if (matchesIgnore(link, opts.ignore)) continue;
      if (!state.outcomes.has(link)) state.outcomes.set(link, await probeUrl(context, link, opts.timeout));
      const outcome = state.outcomes.get(link);
      if (isDeadOutcome(outcome)) state.findings.push(deadLinkFinding(page, link, outcome));
    }
  }
}

/**
 * @param {any} browser
 * @param {Options} opts
 * @param {CrawlState} state
 * @returns {Promise<void>}
 */
async function overflowPass(browser, opts, state) {
  const context = await browser.newContext({
    viewport: MOBILE_VIEWPORT, isMobile: true, ...(opts.state ? { storageState: opts.state } : {}),
  });
  try {
    for (const url of state.loaded) {
      const page = await context.newPage();
      try {
        await page.goto(url, { timeout: opts.timeout, waitUntil: 'load' });
        const { scrollWidth, clientWidth } = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
        }));
        const finding = overflowFinding(url, scrollWidth, clientWidth);
        if (finding !== null) state.findings.push(finding);
      } catch (err) {
        warn(`warning: overflow check of ${url}: ${String(err.message).split('\n')[0]}`);
      } finally {
        await page.close();
      }
    }
  } finally {
    await context.close();
  }
}

/**
 * @param {Options} opts
 * @returns {Promise<number>} exit code
 */
async function runSweep(opts) {
  const guard = runHostGuard(opts);
  if (guard.status !== 0) {
    process.stderr.write(guard.stderr);
    return 2;
  }
  if (opts.state !== null && !existsSync(opts.state)) {
    warn(`error: --state file not found: ${opts.state}`);
    return 2;
  }
  const base = opts.start[0];
  const playwright = findPlaywright(requireSources(opts.project), warn);
  if (playwright === null) {
    printNotCovered(base, `Playwright not found (tried ${PLAYWRIGHT_PACKAGES.join(', ')} from ${path.resolve(opts.project)} and the global npm root)`);
    return 0;
  }
  let browser;
  try {
    browser = await playwright.chromium.launch({ headless: true });
  } catch (err) {
    printNotCovered(base, `browser could not launch: ${String(err.message).split('\n')[0]}`);
    return 0;
  }

  /** @type {CrawlState} */
  const state = { findings: [], pages: 0, outcomes: new Map(), linksByPage: new Map(), loaded: [] };
  let stopped = null;
  try {
    const origins = new Set(opts.start.map((s) => new URL(s).origin));
    const context = await browser.newContext({
      viewport: DESKTOP_VIEWPORT, ...(opts.state ? { storageState: opts.state } : {}),
    });
    try {
      await crawl(context, opts, origins, state);
    } finally {
      await context.close();
    }
    await overflowPass(browser, opts, state);
  } catch (err) {
    warn(`error: sweep stopped early: ${err.stack ?? err}`);
    stopped = String(err.message ?? err).split('\n')[0];
  } finally {
    await browser.close();
  }
  // A sweep that did not run to its end must not read as a clean one.
  if (stopped !== null) {
    printNotCovered(base, `sweep stopped early after ${state.pages} pages: ${stopped}`);
    return 0;
  }
  const result = { status: 'ok', base, pages: state.pages, findings: dedupeFindings(state.findings) };
  process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
  return 0;
}

/**
 * @returns {boolean} true when every group passed
 */
function runTests() {
  const groups = {
    'args: parsing': () => {
      const a = parseArgs(['--start', 'http://localhost:3000', '--start', 'http://localhost:3000/b',
        '--ignore', 'favicon', '--ignore', '\\.map$', '--not-found-marker', 'Oops', '--allow-host', 'dev.test',
        '--max-pages', '5', '--timeout', '2000', '--state', 's.json', '--project', '/p']);
      assert.deepEqual(a.start, ['http://localhost:3000', 'http://localhost:3000/b']);
      assert.deepEqual(a.ignore.map((r) => r.source), ['favicon', '\\.map$']);
      assert.deepEqual(a.notFoundMarkers, ['Oops']);
      assert.deepEqual(a.allowHosts, ['dev.test']);
      assert.equal(a.maxPages, 5);
      assert.equal(a.timeout, 2000);
      assert.equal(a.state, 's.json');
      assert.equal(a.project, '/p');
    },
    'args: defaults': () => {
      const a = parseArgs(['--start', 'http://localhost:3000']);
      assert.equal(a.maxPages, 50);
      assert.equal(a.timeout, 15000);
      assert.equal(a.project, '.');
      assert.equal(a.state, null);
      assert.deepEqual(a.ignore, []);
      assert.equal(a.test, false);
      assert.equal(parseArgs(['--test']).test, true);
    },
    'args: errors': () => {
      assert.throws(() => parseArgs(['--bogus']), /unknown argument/);
      assert.throws(() => parseArgs([]), /--start is required/);
      assert.throws(() => parseArgs(['--start']), /needs a value/);
      assert.throws(() => parseArgs(['--start', 'ftp://x/']), /http\(s\) URL/);
      assert.throws(() => parseArgs(['--start', 'http://a/', '--max-pages', '0']), /positive integer/);
      assert.throws(() => parseArgs(['--start', 'http://a/', '--ignore', '(']), /valid regex/);
    },
    'url: normalisation': () => {
      assert.equal(normalizeUrl('http://localhost:3000'), 'http://localhost:3000/');
      assert.equal(normalizeUrl('http://localhost:3000/a/#top'), 'http://localhost:3000/a/');
      assert.equal(normalizeUrl('http://localhost:3000/a#top'), 'http://localhost:3000/a');
      assert.equal(normalizeUrl('http://localhost:3000/a?b=2&a=1'), 'http://localhost:3000/a?a=1&b=2');
      assert.equal(normalizeUrl('/x/', 'http://localhost:3000/a/b'), 'http://localhost:3000/x/');
      assert.equal(normalizeUrl('http://localhost:3000/a?'), 'http://localhost:3000/a');
      assert.equal(normalizeUrl('mailto:a@b.c'), null);
      assert.equal(normalizeUrl('javascript:void(0)'), null);
      assert.equal(normalizeUrl('tel:+123'), null);
      assert.equal(normalizeUrl('not a url'), null);
    },
    'url: same-origin link filter': () => {
      const origins = new Set(['http://localhost:3000']);
      const links = extractLinks([
        '/a#x', 'http://localhost:3000/a/', 'http://localhost:3000/b?z=1&y=2', 'http://other.test/c',
        'http://localhost:4000/d', 'mailto:a@b.c', 'tel:123', 'javascript:void(0)', '/logout',
      ], 'http://localhost:3000/', origins);
      assert.deepEqual(links, ['http://localhost:3000/a', 'http://localhost:3000/a/', 'http://localhost:3000/b?y=2&z=1']);
    },
    'url: destructive paths': () => {
      for (const p of ['/logout', '/Sign-Out', '/signout', '/users/sign_out', '/log-out', '/logoff', '/users/1/delete',
        '/removed-items', '/api/destroy-all', '/a/LOGOUT/b']) {
        assert.equal(isDestructivePath(p), true, p);
      }
      for (const p of ['/', '/products', '/blog/deletion', '/undelete', '/login', '/settings/logs']) {
        assert.equal(isDestructivePath(p), false, p);
      }
    },
    'requests: noise filter': () => {
      const base = { url: 'http://localhost:3000/api', errorText: 'net::ERR_FAILED', resourceType: 'fetch' };
      assert.equal(isNoiseRequest(base), false);
      assert.equal(isNoiseRequest({ ...base, errorText: 'net::ERR_ABORTED' }), true);
      assert.equal(isNoiseRequest({ ...base, resourceType: 'websocket' }), true);
      assert.equal(isNoiseRequest({ ...base, resourceType: 'eventsource' }), true);
      assert.equal(isNoiseRequest({ ...base, url: 'ws://localhost:3000/socket' }), true);
      for (const p of ['/__vite_ping', '/@vite/client', '/_next/webpack-hmr', '/sockjs-node/info', '/__webpack_hmr', '/app.abc.hot-update.json']) {
        assert.equal(isNoiseRequest({ ...base, url: `http://localhost:3000${p}` }), true, p);
      }
      assert.equal(requestFailedFinding('p', { ...base, errorText: 'net::ERR_ABORTED', method: 'GET' }, []), null);
    },
    'requests: ignore regex': () => {
      assert.equal(matchesIgnore('http://x/favicon.ico', [/favicon/]), true);
      assert.equal(matchesIgnore('http://x/api', [/favicon/]), false);
      assert.equal(matchesIgnore('http://x/api', []), false);
      assert.equal(responseFinding('p', { url: 'http://x/favicon.ico', method: 'GET', status: 404 }, [/favicon/]), null);
      assert.equal(responseFinding('p', { url: 'http://x/ok', method: 'GET', status: 399 }, []), null);
      const failed = { url: 'http://x/a.map', method: 'GET', errorText: 'net::ERR_FAILED', resourceType: 'fetch' };
      assert.equal(requestFailedFinding('p', failed, [/\.map$/]), null);
      assert.equal(requestFailedFinding('p', failed, []).signature, 'GET /a.map net::ERR_FAILED');
    },
    'signatures: response': () => {
      assert.equal(responseSignature(500, 'get', 'http://localhost:3000/api/orders?page=2'), '500 GET /api/orders');
      const f = responseFinding('http://localhost:3000/orders', { url: 'http://localhost:3000/api/orders?page=2', method: 'GET', status: 500 }, []);
      assert.equal(f.signature, '500 GET /api/orders');
      assert.equal(f.target, 'http://localhost:3000/api/orders?page=2');
      assert.equal(f.detail, 'status 500');
    },
    'signatures: console': () => {
      assert.equal(consoleSignature('Failed to load http://x/a.js?v=12345 with 3 retries'), 'Failed to load http://x/a.js with 3 retries');
      assert.equal(consoleSignature('Uncaught "foo" at line 42'), 'Uncaught "foo" at line 42');
      assert.equal(consoleSignature('x'.repeat(500)).length, 200);
      assert.equal(consoleSignature('a\n  b'), 'a b');
      const f = consoleFinding('http://x/', { text: 'boom', url: 'http://x/app.js?v=1' });
      assert.equal(f.target, 'http://x/app.js');
      assert.equal(consoleFinding('http://x/', { text: 'boom', url: '' }).target, 'http://x/');
    },
    'navigation: error text': () => {
      const timeout = new Error('page.goto: Timeout 100ms exceeded.');
      timeout.name = 'TimeoutError';
      assert.equal(navigationErrorText(timeout), 'timeout');
      assert.equal(navigationErrorText(new Error('page.goto: net::ERR_CONNECTION_REFUSED at http://x/\nCall log:')), 'net::ERR_CONNECTION_REFUSED');
      assert.equal(navigationErrorText(new Error('first line\nsecond')), 'first line');
    },
    'soft-404: markers': () => {
      assert.equal(findNotFoundMarker('Page Not Found - Site', DEFAULT_NOT_FOUND_MARKERS), 'Not Found');
      assert.equal(findNotFoundMarker('Error 404', DEFAULT_NOT_FOUND_MARKERS), '404');
      assert.equal(findNotFoundMarker('Order #14045', DEFAULT_NOT_FOUND_MARKERS), null);
      assert.equal(findNotFoundMarker('Invoice 40412', DEFAULT_NOT_FOUND_MARKERS), null);
      assert.equal(findNotFoundMarker('PAGE NOT FOUND', ['page not found']), 'page not found');
      assert.equal(findNotFoundMarker('Welcome', DEFAULT_NOT_FOUND_MARKERS), null);
      assert.equal(findNotFoundMarker('Oops', DEFAULT_NOT_FOUND_MARKERS), null);
      assert.equal(softNotFoundFinding('p', 200, { title: 'Home', h1: 'Not found' }, DEFAULT_NOT_FOUND_MARKERS).detail.startsWith('h1'), true);
      assert.equal(softNotFoundFinding('p', 404, { title: '404', h1: '' }, DEFAULT_NOT_FOUND_MARKERS), null);
    },
    'placeholders: tokens': () => {
      const tokens = (text) => findPlaceholders(text).map((p) => p.token);
      assert.deepEqual(tokens('Hello LOREM Ipsum dolor'), ['lorem ipsum']);
      assert.deepEqual(tokens('Price: undefined'), ['undefined']);
      assert.deepEqual(tokens('Total NaN items'), ['NaN']);
      assert.deepEqual(tokens('Hi [object Object]!'), ['[object Object]']);
      assert.deepEqual(tokens('TODO: fix'), ['TODO']);
      assert.deepEqual(tokens('undefined undefined undefined'), ['undefined']);
      assert.deepEqual(tokens('undefinedBehaviour'), []);
      assert.deepEqual(tokens('todo list, nan bread, Banana, NaNo, TODOs'), []);
      assert.deepEqual(tokens('x undefined, y NaN'), ['undefined', 'NaN']);
      assert.equal(placeholderFindings('p', 'Price: undefined')[0].signature, 'placeholder: undefined');
    },
    'class mapping': () => {
      const expected = {
        console: 'error', pageerror: 'error', requestfailed: 'http', response: 'http', 'soft-404': 'navigation',
        'dead-link': 'navigation', 'broken-image': 'navigation', overflow: 'overflow', placeholder: 'error',
      };
      for (const [check, cls] of Object.entries(expected)) assert.equal(classFor(check), cls, check);
      assert.throws(() => classFor('nope'), /unknown check/);
      assert.equal(brokenImageFinding('p', 'http://x/i.png?v=1').class, 'navigation');
      assert.equal(pageErrorFinding('p', { message: 'bad' }).class, 'error');
    },
    'overflow and dead links': () => {
      assert.equal(overflowFinding('p', 376, 375), null);
      assert.equal(overflowFinding('p', 375, 375), null);
      assert.equal(overflowFinding('p', 377, 375).detail, 'scrollWidth 377 > clientWidth 375');
      assert.equal(isDeadOutcome({ status: 404, error: null }), true);
      assert.equal(isDeadOutcome({ status: 200, error: null }), false);
      assert.equal(isDeadOutcome({ status: null, error: 'timeout' }), true);
      assert.equal(deadLinkFinding('p', 'http://x/gone?a=1', { status: 404, error: null }).signature, 'dead link 404 /gone');
      assert.equal(deadLinkFinding('p', 'http://x/gone', { status: null, error: 'timeout' }).detail, 'failed: timeout');
    },
    'findings: dedupe': () => {
      const a = makeFinding('response', 'http://x/1', 'http://x/api', '500 GET /api', 'status 500');
      const b = makeFinding('response', 'http://x/2', 'http://x/api', '500 GET /api', 'status 500');
      const c = makeFinding('console', 'http://x/2', 'http://x/api', '500 GET /api', 'x');
      const d = makeFinding('response', 'http://x/2', 'http://x/api', '404 GET /api', 'status 404');
      const out = dedupeFindings([a, b, c, d]);
      assert.deepEqual(out, [a, c, d]);
      assert.equal(out[0].page, 'http://x/1');
    },
    'playwright: resolution order': () => {
      const calls = [];
      const missing = (label) => (id) => {
        calls.push(`${label}:${id}`);
        throw Object.assign(new Error('nope'), { code: 'MODULE_NOT_FOUND' });
      };
      const fake = { chromium: {} };
      const hit = (id) => {
        if (id === '@playwright/test') return fake;
        throw Object.assign(new Error('nope'), { code: 'MODULE_NOT_FOUND' });
      };
      assert.equal(findPlaywright([missing('project'), hit], () => {}), fake);
      assert.deepEqual(calls, ['project:playwright', 'project:@playwright/test', 'project:playwright-core']);
      assert.equal(findPlaywright([missing('project')], () => {}), null);
      const warnings = [];
      const broken = () => {
        throw new Error('syntax error in module');
      };
      assert.equal(findPlaywright([broken], (m) => warnings.push(m)), null);
      assert.equal(warnings.length, 3);
    },
  };
  let failed = false;
  for (const [name, body] of Object.entries(groups)) {
    try {
      body();
      process.stdout.write(`ok   ${name}\n`);
    } catch (err) {
      failed = true;
      process.stdout.write(`FAIL ${name}: ${String(err.message).split('\n')[0]}\n`);
    }
  }
  return !failed;
}

/**
 * @returns {Promise<number>} exit code
 */
async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (err) {
    warn(`error: ${err.message}\n${USAGE}`);
    return 2;
  }
  if (opts.test) return runTests() ? 0 : 1;
  return runSweep(opts);
}

process.exitCode = await main();
