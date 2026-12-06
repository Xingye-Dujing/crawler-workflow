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

### `browser.collect`

Read a search’s top hits (or the URLs given) into ONE dataset with columns 标题/链接/摘要/正文/来源/抓取时间/正文哈希/字数, so the canvas can tokenise and analyse them. At most eight pages per call, one page’s text capped; a wall, an empty page or a timeout is reported in `failed`, never stored as a row. Use browser_open for a single page; a corpus larger than this belongs in a canvas source node.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | no | Search for this and read the top hits. |
| `urls` | array | no | Read these pages instead of searching (at most eight). |
| `limit` | integer | no | default `5` |
| `site` | string | no | One search source id (bing, baidu, google). |
| `name` | string | no | Dataset name; defaults to the query. |

- CLI: `cixi browser collect [--query <query>] [--urls <urls>] [--limit <limit>] [--site <site>] [--name <name>] --json`
- MCP tool: `browser_collect`
- HTTP: `POST /api/operations/browser/collect`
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

### `browser.sources`

List the pages the AI browser actually read most recently — URL, title, fetch time, text length and the text’s SHA-256, newest first. Use it to cite what you read or to check before claiming a source. It is not a search: an empty list means nothing has been read yet.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `limit` | integer | no | default `20` |

- CLI: `cixi browser sources [--limit <limit>] --json`
- MCP tool: `browser_sources`
- HTTP: `POST /api/operations/browser/sources`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
