---
name: cixi-browser
description: >-
  Search the public web and read one page in this machine’s real Chrome, with a screenshot the user can open.
---

# browser

**When to use.** Search the public web and read one page in this machine’s real Chrome, with a screenshot the user can open.

**When not to.** Not a crawler and not a way around a login wall: it reads what a person sees, one page at a time, and refuses a private address or a captcha by name.

## Operations

### `browser.act`

One interaction with the page that is open: click, type, press, scroll, back or wait. Use it only when reading was not enough (load more, a cookie banner, a search box); it changes state. Targets a clickable element by the number browser_open returned — every read renumbers them.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `action` | string | yes |  |
| `target` | string | no | Element number from browser_open (click/type/press). |
| `value` | string | no | Text for type; enter/escape/tab for press; seconds or screens for scroll/wait. |

- CLI: `cixi browser act <action> [--target <target>] [--value <value>] --json`
- MCP tool: `browser_act`
- HTTP: `POST /api/operations/browser/act`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `browser.open`

Open one http(s) page in the real browser and read it: title, final address, visible text and a numbered list of clickable elements. Use it on a search hit or a URL the user gave, one page per call. Too slow for a page fetch_url already reads, and it never bypasses a login wall.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `url` | string | yes | An http(s) URL to open. |
| `max_chars` | integer | no |  |
| `screenshot` | boolean | no | Also take one viewport screenshot and return its shot id. |

- CLI: `cixi browser open <url> [--max-chars <max_chars>] [--screenshot] --json`
- MCP tool: `browser_open`
- HTTP: `POST /api/operations/browser/open`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `browser.screenshot`

Take a PNG of the page that is open — the viewport, the whole page, or one numbered element — and keep it as evidence the user can see and open. Use it when layout or an image matters, or when the text could not be read. It costs a screenshot, not a model call; never for a page whose text already answered the question.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `full` | boolean | no | Capture the whole page instead of the viewport. |
| `element` | integer | no |  |

- CLI: `cixi browser screenshot [--full] [--element <element>] --json`
- MCP tool: `browser_screenshot`
- HTTP: `POST /api/operations/browser/screenshot`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `browser.search`

Search the public web with a real Chrome and return a few hits with titles, links and snippets. Use it when the provider search is unavailable or the site must answer a person, not an API. It never reads the pages: call browser_open on a hit. Never for the user’s own data.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes | What to search for, at most 128 characters. |
| `limit` | integer | no | default `8` |
| `site` | string | no | One source id (bing, baidu, google). Omit to use this language’s order. |

- CLI: `cixi browser search <query> [--limit <limit>] [--site <site>] --json`
- MCP tool: `browser_search`
- HTTP: `POST /api/operations/browser/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
