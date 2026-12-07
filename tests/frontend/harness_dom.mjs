/* Minimal browser world for running the REAL frontend JS under plain node.
 *
 * Why hand-rolled instead of jsdom: this repo is a Python project with a
 * zero-build-step rule — no package.json, nothing to npm-install. The only
 * browser surface the tested code paths actually touch is a registry of stub
 * elements, captured event handlers, and a resolved fetch. That is small
 * enough to fake faithfully, and faithful enough that a regression in the
 * real files (not in a mirror copy) fails the test.
 */
import { readFileSync } from 'node:fs';

/* Selector subset the product code actually uses: comma alternatives, and
 * compounds of `tag`, `#id`, `.class`, `[attr]` / `[attr="v"]` and `:not(…)`.
 *
 * A real matcher is what makes the delegated-click and repaint code testable at
 * all: canvas.js finds its connection paths with
 * `.conn-line:not(.temp)` and its ports with `[data-node="x"][data-port="out"]`,
 * and an answer of `null` for every selector would let those functions be
 * deleted from the file without a single test noticing. */
function _matchesPart(el, part) {
    if (!part) return false;
    const tokens = String(part).match(/\[[^\]]*\]|:not\([^)]*\)|[.#]?[\w-]+/g) || [];
    return tokens.every((token) => {
        if (token[0] === '.') return el.classList ? el.classList.contains(token.slice(1)) : false;
        if (token[0] === '#') return el.id === token.slice(1);
        if (token.startsWith(':not(')) return !_matchesPart(el, token.slice(5, -1));
        if (token[0] === '[') {
            const inner = token.slice(1, -1);
            /* All the attribute operators a page uses, not just `=`: `[onclick*="toggle()"]` is how
               the panel host finds the hand-written button it must hide, and reading `*=` as part
               of the name made that lookup answer nothing at all. */
            const parsed = inner.match(/^([^=~^$*|]+?)\s*([*^$~]?=)\s*(.*)$/);
            const raw = String(parsed ? parsed[1] : inner).trim();
            const isData = raw.startsWith('data-');
            const key = isData ? _camelize(raw.slice(5)) : _camelize(raw);
            /* A `[data-port="out"]` selector addresses `dataset.port`, not
               `dataset.dataPort` — the prefix the author writes is the prefix the
               browser strips. A plain `[value="ollama"]` addresses the ATTRIBUTE, and
               this stub keeps attributes where the browser keeps them: both
               `setAttribute` and the markup parser write `el[key]`. Reading only
               `dataset` made every non-data attribute answer "no match", so a product
               query that looks an option up by value seemed to run while it was
               matching nothing at all. */
            let held;
            if (isData) held = el.dataset ? el.dataset[key] : undefined;
            else held = el[key] !== undefined ? el[key] : el.dataset ? el.dataset[key] : undefined;
            if (!parsed) return held !== undefined;
            const operator = parsed[2];
            const want = parsed[3].replace(/^["']|["']$/g, '');
            const heldText = String(held === undefined ? '' : held);
            if (operator === '*=') return heldText.includes(want);
            if (operator === '^=') return heldText.startsWith(want);
            if (operator === '$=') return heldText.endsWith(want);
            if (operator === '~=') return heldText.split(/\s+/).includes(want);
            return heldText === want;
        }
        return String(el.tagName || '').toUpperCase() === token.toUpperCase();
    });
}

function _camelize(name) {
    return String(name).replace(/-([a-z])/g, (_m, c) => c.toUpperCase());
}

/**
 * Put real `<option>` children on a select, built element by element.
 *
 * A test's own setup is not the place to parse a markup string: `innerHTML` would make
 * the fixture depend on the same parser the product is under test uses, and a scanner
 * (rightly) asks who put data into that string. Nothing here is data — but building the
 * element is both shorter to reason about and the shape the browser actually has, which
 * is what `.options` and `[value="…"]` are now derived from.
 */
export function addOptions(doc, select, values) {
    values.forEach((value) => {
        const option = doc.createElement('option');
        option.value = value;
        select.appendChild(option);
    });
    return select;
}

/* Attach `child` under `parent`, carrying the document's element index with it.
 * The index is what makes page-wide `querySelectorAll` work, and a node built by
 * `innerHTML` is as findable as one built by `createElement`.
 *
 * Ids come along too: markup the product wrote must be what `getElementById` answers with,
 * otherwise the placeholder this stub hands out for an unknown id — empty, detached, with
 * no dataset — is what the product re-reads, and a "is my holder still the one on the
 * page?" check could never be answered here. It can be answered in a browser, which is
 * the asymmetry that let a panel write into a holder nobody displays. */
function _adopt(child, parent) {
    child.parentElement = parent;
    child.parentNode = parent;
    const world = parent && parent._world;
    if (parent) child.__registry = parent.__registry;
    if (!world) return child;
    child._world = world;
    child.__unregister = parent.__unregister;
    for (const node of [child, ..._descendants(child, [])]) {
        if (!world.includes(node)) world.push(node);
        node._world = world;
        node.__unregister = parent.__unregister;
        node.__registry = parent.__registry;
        if (node.id && node.__registry) node.__registry.set(node.id, node);
    }
    return child;
}

export function matches(el, selector) {
    return String(selector).split(',').some((part) => _matchesPart(el, part.trim()));
}

function _descendants(el, into) {
    (el.children || []).forEach((child) => {
        into.push(child);
        _descendants(child, into);
    });
    return into;
}

/* Parse the markup the product writes into `innerHTML` into real descendants.
 *
 * Without this, `el.innerHTML = '<div class="node-port" data-port="in">'` left the
 * element childless, so `querySelectorAll('.node-port')` could only ever answer
 * with fabricated stubs that carry no class and no dataset. Every function that
 * finds its way around by selector — the port hit-test, the connection repaint,
 * the fold's content/action lookup — was therefore unreachable from a harness, and
 * deleting them would not have turned a test red.
 *
 * The templates in this codebase are hand-written, closed and attribute-simple, so
 * a tag/attribute scanner is enough; it deliberately ignores anything it is not
 * shown, and a malformed fragment yields no children rather than a wrong guess.
 *
 * `innerHTML` itself stays exactly the string the product assigned, so the tests
 * that assert "nothing unescaped reached the markup" keep their meaning.
 */
const _VOID_TAGS = new Set(['br', 'hr', 'img', 'input', 'source', 'path', 'circle', 'rect', 'use', 'line']);

/* HTML's boolean attributes carry no value: `<div hidden>`, `<details open>`, `<input disabled>`.
 * The scanner must accept them — and it must set `true`, not `''` — because a bare attribute that
 * failed to parse silently took its WHOLE element with it: `'<div class="ai-status" hidden>'`
 * produced the div's children directly under its grandparent, so `querySelector('.ai-status')`
 * answered nothing while the row was visibly there in the string. */
const _BOOLEAN_ATTRS = new Set([
    'hidden',
    'open',
    'disabled',
    'checked',
    'selected',
    'multiple',
    'readonly',
    'required',
    'autofocus',
]);

function _parseMarkup(html) {
    const roots = [];
    const stack = [];
    const tagRe =
        /<\/?([a-zA-Z][\w-]*)((?:\s+[a-zA-Z_:][\w:.-]*(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s">]+))?)*)\s*(\/?)>|([^<]+)/g;
    let match;
    while ((match = tagRe.exec(String(html))) !== null) {
        if (match[4] !== undefined) {
            const text = match[4];
            if (text.trim() && stack.length) stack[stack.length - 1]._text += text;
            continue;
        }
        const closing = match[0][1] === '/';
        const name = match[1];
        if (closing) {
            for (let i = stack.length - 1; i >= 0; i -= 1) {
                if (stack[i].tagName === name.toUpperCase()) {
                    stack.length = i;
                    break;
                }
            }
            continue;
        }
        const el = makeEl(name);
        const attrRe = /([a-zA-Z_:][\w:.-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s">]+)))?/g;
        let attr;
        while ((attr = attrRe.exec(match[2] || '')) !== null) {
            const key = attr[1];
            const value = attr[2] ?? attr[3] ?? attr[4];
            if (key === 'class') el.className = value ?? '';
            else if (key === 'id') el.id = value ?? '';
            /* `data-port` is read back as `dataset.port`, in the attribute and in
               the selector alike — so the prefix has to come off both ways. */
            else if (key.startsWith('data-')) el.dataset[_camelize(key.slice(5))] = value ?? '';
            else if (value === undefined) el[key] = _BOOLEAN_ATTRS.has(key.toLowerCase()) ? true : '';
            else el[key] = value;
        }
        const parent = stack[stack.length - 1];
        if (parent) {
            el.parentElement = parent;
            el.parentNode = parent;
            parent.children.push(el);
        } else {
            roots.push(el);
        }
        if (!match[3] && !_VOID_TAGS.has(name.toLowerCase())) stack.push(el);
    }
    return roots;
}

export function makeEl(tag = 'div', id = '') {
    const el = {
        tagName: String(tag).toUpperCase(),
        id,
        style: {},
        dataset: {},
        children: [],
        value: '',
        checked: false,
        _html: '',
        title: '',
        placeholder: '',
        disabled: false,
        offsetLeft: 10,
        offsetTop: 20,
        offsetWidth: 120,
        offsetHeight: 60,
        scrollTop: 0,
        scrollHeight: 0,
        clientHeight: 600,
        parentElement: null,
        parentNode: null,
        _classes: new Set(),
        _text: '',
    };
    /* A style object that only stores plain assignments breaks the moment product
       code reaches for the CSS custom-property API — which is how the corner
       radius setting is applied (`setProperty('--radius', …)`). */
    el.style.getPropertyValue = function (name) {
        return this[name] === undefined ? '' : String(this[name]);
    };
    el.style.setProperty = function (name, value) {
        this[name] = value;
    };
    el.style.removeProperty = function (name) {
        delete this[name];
    };
    /* Assigning innerHTML rebuilds the subtree, exactly as a browser does, so the
       selectors the product uses afterwards resolve against what it just wrote.
       Attributes become plain fields — an `onclick="…"` in a template is stored as
       a string and never wrapped in a function, which is what lets a test assert
       that no inline handler exists without the harness running one.
       The children it replaces are DETACHED first: a browser stops answering
       `element.parentElement` (and the id lookup) for markup it dropped, and the
       run panel's detail toggle asks exactly that question after a refresh. */
    Object.defineProperty(el, 'innerHTML', {
        get: () => el._html,
        set: (v) => {
            el.children.forEach((child) => {
                child.parentElement = null;
                child.parentNode = null;
                if (child.__unregister) child.__unregister(child);
            });
            el._html = v === null || v === undefined ? '' : String(v);
            el.children = [];
            el._text = '';
            el._subs = {};
            _parseMarkup(el._html).forEach((child) => {
                el.children.push(child);
                _adopt(child, el);
            });
        },
        configurable: true,
    });
    /* Assigning textContent replaces every descendant in a real browser — which
       is exactly how the panel clears a list before rebuilding it. A plain field
       would let the stub keep stale children and report a duplicate-render bug
       that does not exist (and hide a real one that does). */
    Object.defineProperty(el, 'textContent', {
        get: () => el._text,
        set: (v) => {
            /* Clear the document-wide registry too, or a detached row stays findable by
               querySelector/getElementById and a harness can pass against phantom nodes. */
            el.children.forEach((child) => {
                child.parentElement = null;
                child.parentNode = null;
                if (child.__unregister) child.__unregister(child);
            });
            el._text = v === null || v === undefined ? '' : String(v);
            el.children = [];
        },
        configurable: true,
    });
    el.classList = {
        add: (...cs) => cs.forEach((c) => el._classes.add(c)),
        remove: (...cs) => cs.forEach((c) => el._classes.delete(c)),
        contains: (c) => el._classes.has(c),
        /* The two-argument form is the one the product uses to state a desired
           condition rather than flip one, so honouring only the first would make
           a restore fold an unfold (and vice versa) in the harness alone. */
        toggle: (c, force) => {
            const want = force === undefined ? !el._classes.has(c) : !!force;
            if (want) el._classes.add(c);
            else el._classes.delete(c);
            return want;
        },
    };
    /* `Array.from(element.classList)` is how the app reads the body's classes back
       out when it saves the background, so an non-iterable stub silently reported
       "no bg class" and the draft captured the fallback instead of the truth. */
    el.classList[Symbol.iterator] = function* () {
        yield* el._classes;
    };
    Object.defineProperty(el, 'className', {
        get: () => Array.from(el._classes).join(' '),
        set: (v) => {
            el._classes = new Set(String(v).split(/\s+/).filter(Boolean));
        },
    });
    el.appendChild = (child) => {
        /* The browser MOVES a node that is already in the tree; it never keeps a second copy.
           This stub used to push unconditionally, so a product that re-orders its children (a
           keyed transcript, a docked panel) looked duplicated here and only here. */
        if (child && child.parentElement === el) return child;
        if (child && child.parentElement && child.parentElement.removeChild) child.parentElement.removeChild(child);
        el.children.push(child);
        /* Ancestry has to be real, not faked per test: code that delegates a
           click by walking up to the nearest `.node` (which is how the canvas
           avoids inline handlers) cannot be tested at all while `closest`
           answers null for everything. */
        _adopt(child, el);
        return child;
    };
    el.removeChild = (child) => {
        const i = el.children.indexOf(child);
        if (i >= 0) el.children.splice(i, 1);
        child.parentElement = null;
        child.parentNode = null;
        if (child.__unregister) child.__unregister(child);
        return child;
    };
    /* The dialog shell puts its close button at the TOP of the box (DOM order = visual order),
       so a stub without insertBefore made the real showClose path throw inside the harness. */
    el.insertBefore = (child, reference) => {
        if (child && child !== reference && child.parentElement && child.parentElement.removeChild) {
            child.parentElement.removeChild(child);
        }
        const i = reference ? el.children.indexOf(reference) : -1;
        if (i >= 0) el.children.splice(i, 0, child);
        else el.children.push(child);
        _adopt(child, el);
        return child;
    };
    /* `contains` is the relation both popups in this app are built on: CustomSelect and the
       account-candidate list hang off <body> (a panel that scrolls would clip them), so
       "did this click land inside the panel" is answered by walking the ancestry the stub
       already keeps — never by assuming a body-level popup belongs to the panel that opened
       it. A missing `contains` used to make any harness that reached `ownsPopup` throw. */
    el.contains = (other) => {
        for (let node = other; node; node = node.parentElement || node.parentNode) {
            if (node === el) return true;
        }
        return false;
    };
    /* Connected means "reachable from the page", and in this stub the page is the body.
       `CustomSelect.refreshAll` prunes instances whose wrapper is gone, so the answer has
       to change when an element is removed — a stub that always said true would let it
       keep painting a popup nobody can see. */
    Object.defineProperty(el, 'isConnected', {
        get: () => {
            for (let node = el; node; node = node.parentElement || node.parentNode) {
                if (node.__isBody) return true;
            }
            return false;
        },
        configurable: true,
    });
    /* Real descendants only. `innerHTML` is parsed into a real subtree (see
       _parseMarkup), so the markup the product writes is what its own selectors
       find — and a query that matches nothing answers with nothing. An earlier
       revision invented a child on a miss, which quietly turned "the old
       connection paths were removed" into a phantom path that no assertion could
       tell apart from a real one. */
    el.querySelectorAll = (sel) => _descendants(el, []).filter((child) => matches(child, sel));
    el.querySelector = (sel) => el.querySelectorAll(sel)[0] || null;
    /* The sibling accessors a browser has on every element. Product code inserts a parsed card with
       `appendChild(holder.firstElementChild)`; a stub without it appended `undefined` and the error
       looked like the product's. Derived from the real children, never invented. */
    Object.defineProperty(el, 'firstElementChild', {
        get: () => el.children[0] || null,
        configurable: true,
    });
    Object.defineProperty(el, 'lastElementChild', {
        get: () => el.children[el.children.length - 1] || null,
        configurable: true,
    });
    /* `<select>.options` is the one collection product code reads to ask "is this value
       even on this list" — `openCookieDialog` and `useCookieAccount` refuse to write a
       platform the panel does not hold, and `LLMSettings` decides which transports exist.
       Without it every such guard answered "no", so a test could only ever prove the
       refusal path. Derived from the real children (never a fabricated list): an empty
       select still has no options, exactly as in the browser. */
    Object.defineProperty(el, 'options', {
        get: () => _descendants(el, []).filter((child) => child.tagName === 'OPTION'),
        configurable: true,
    });
    /* Listeners are kept, not dropped: some handlers (the canvas right-click
       menu) hang off a specific element rather than the document, and a harness
       that cannot fire them would have to fake the surrounding logic by hand. */
    el._events = {};
    el.addEventListener = (type, fn) => {
        (el._events[type] ||= []).push(fn);
    };
    el.removeEventListener = (type, fn) => {
        el._events[type] = (el._events[type] || []).filter((f) => f !== fn);
    };
    el.insertAdjacentHTML = () => {};
    el.setAttribute = (k, v) => {
        if (String(k).startsWith('data-')) el.dataset[_camelize(String(k).slice(5))] = String(v);
        else el[k] = v;
    };
    /* A browser answers `getAttribute`/`hasAttribute` for `data-*` exactly as it answers for any
       other attribute; the stub keeps those in `dataset`, so both spellings must read the same
       place. Product code asks `hasAttribute('data-ai-conversation')` before reading the id. */
    el.getAttribute = (k) => {
        if (String(k).startsWith('data-')) {
            const held = el.dataset[_camelize(String(k).slice(5))];
            return held === undefined ? null : held;
        }
        return el[k] === undefined ? null : el[k];
    };
    el.hasAttribute = (k) => el.getAttribute(k) !== null;
    /* The mirror of `setAttribute`: a product that stamps a key and later clears it (a panel button
       that becomes a literal title) must not lose the whole render to a missing DOM method. */
    el.removeAttribute = (k) => {
        const name = String(k);
        if (name.startsWith('data-')) delete el.dataset[_camelize(name.slice(5))];
        else el[name] = undefined;
    };
    el.focus = () => {
        /* The dialog's close-button and the lexicon search both rebuild their element and then
           need the caret back on it; a no-op focus made "did it return" unmeasurable. */
        el.__focused = true;
    };
    el.blur = () => {};
    el.select = () => {};
    el.click = () => dispatchOn(el, 'click');
    el.remove = () => {
        if (el.__unregister) el.__unregister(el);
        if (el.parentElement) el.parentElement.removeChild(el);
    };
    /* A real sibling insert, into the parent the element is actually under. A no-op here
       made "did the row land in the live table?" unanswerable — which is precisely the
       bug it has to be able to show: a panel that captured a row before an await and
       inserted under it afterwards put the detail into a detached subtree, and the page
       showed nothing. */
    el.after = (child) => {
        const parent = el.parentElement;
        if (!parent || !child) return child;
        const i = parent.children.indexOf(el);
        if (i < 0) return child;
        parent.children.splice(i + 1, 0, child);
        _adopt(child, parent);
        return child;
    };
    /* A real parent chain, so delegated handlers — "find the `.node` this click
       landed inside" — are the shipped code path rather than an unenterable one. */
    el.matches = (sel) => matches(el, sel);
    el.closest = (sel) => {
        for (let node = el; node; node = node.parentElement) {
            if (matches(node, sel)) return node;
        }
        return null;
    };
    el.scrollIntoView = () => {};
    el.getBoundingClientRect = () => ({ left: 0, top: 0, right: 120, bottom: 60, width: 120, height: 60 });
    return el;
}

/** A document whose getElementById never returns null.
 *
 * `world` is the flat list of every element the document handed out. Document-wide
 * `querySelectorAll` needs it: `selectNode` clears `.node.selected` from the whole
 * page and `updateConnections` repaints every path, neither of which is reachable
 * from a single root the harness holds. Removing an element takes it out of the
 * list, so "the old paths are gone" is an observation rather than an assumption.
 */
export function makeDocument() {
    const registry = new Map();
    const handlers = { document: {}, window: {} };
    const world = [];
    const register = (el) => {
        if (!world.includes(el)) world.push(el);
        el._world = world;
        el.__unregister = unregisterTree;
        el.__registry = registry;
        return el;
    };
    const unregisterTree = (el) => {
        const doomed = new Set([el, ..._descendants(el, [])]);
        for (let i = world.length - 1; i >= 0; i -= 1) {
            if (doomed.has(world[i])) world.splice(i, 1);
        }
        /* Out of the id table too: a browser does not answer getElementById for markup it
           no longer holds. Without this, a row the panel removed still resolved by id, and
           "is this detail already open?" — which is exactly how the run-detail toggle
           decides what to do — read a gone row as an open one. */
        for (const node of doomed) {
            if (node.id && registry.get(node.id) === node) registry.delete(node.id);
        }
    };
    /* Ids a scenario has decided do NOT exist. Auto-creation is what lets a
       scenario skip building the whole page, but it also makes "is this element
       already there?" unanswerable — and code branches on exactly that (the run
       detail row toggles by testing for its own id). Listing an id here restores
       the browser's real answer for it. */
    const absent = new Set();
    const byId = (id) => {
        if (absent.has(id)) return null;
        if (!registry.has(id)) registry.set(id, register(makeEl('div', id)));
        return registry.get(id);
    };
    const body = byId('__body');
    body.__isBody = true;
    body.dataset.lang = 'en';
    const find = (sel, root) => world.filter((el) => (root === undefined || el === root || _descendants(root, []).includes(el)) && matches(el, sel));
    const doc = {
        body,
        documentElement: makeEl('html'),
        registry,
        world,
        absent,
        getElementById: byId,
        /* Empty the page without replacing the document object.
         *
         * A harness that wants a clean canvas between scenarios cannot install a
         * *new* document here: the sandbox's `requestAnimationFrame` and the
         * product's own captured references both outlive that swap, so the frames
         * of scenario two would land in scenario one's queue and the assertions
         * would read elements no listener can see. Clearing in place is the
         * difference between a fresh page and a split one. */
        __reset() {
            world.length = 0;
            registry.clear();
            absent.clear();
            for (const key of Object.keys(handlers.document)) delete handlers.document[key];
            for (const key of Object.keys(handlers.window)) delete handlers.window[key];
            body.children = [];
            Object.keys(body.dataset).forEach((k) => delete body.dataset[k]);
            Object.keys(body._events).forEach((k) => delete body._events[k]);
            body.classList.remove(...Array.from(body._classes));
            register(body);
            body.dataset.lang = 'en';
        },
        createElement: (tag) => {
            const el = register(makeEl(tag));
            let ownId = '';
            /* The browser makes an element findable by getElementById the
               moment its id is set (canvas.addNode relies on exactly this);
               mirror that, or the two APIs would speak about different
               objects and the title-stamping tests would fake their result. */
            Object.defineProperty(el, 'id', {
                get: () => ownId,
                set: (v) => {
                    ownId = v;
                    if (v) registry.set(v, el);
                },
                configurable: true,
            });
            return el;
        },
        /* The connection layer is SVG, built through the namespaced factory;
           without it `startConnection` cannot even be entered. */
        createElementNS: (_ns, tag) => doc.createElement(tag),
        querySelector: (sel) => find(sel)[0] || null,
        querySelectorAll: (sel) => find(sel),
        addEventListener: (type, fn) => (handlers.document[type] ||= []).push(fn),
        removeEventListener: () => {},
        /* An element pulled out of the tree stops matching page-wide queries. */
        __unregister: unregisterTree,
    };
    return { doc, handlers, byId, world, register, unregisterTree };
}

/** Fire a mousedown through every captured document listener. */
export function dispatchMousedown(handlers, target) {
    (handlers.document.mousedown || []).forEach((fn) => fn({ type: 'mousedown', target, preventDefault() {}, stopPropagation() {} }));
}

/** Fire an event through every captured *document* listener.
 *
 * The canvas drags, the connection drop and the context-menu actions all hang off
 * `document.addEventListener`, so a harness that can only fire on one element
 * cannot reach them at all — and `dispatchOn(el, …)` on the document object itself
 * silently finds nothing, because the document keeps its handlers in its own table.
 */
export function dispatchDocument(handlers, type, ev = {}) {
    const event = { type, preventDefault() {}, stopPropagation() {}, target: { closest: () => null }, ...ev };
    (handlers.document[type] || []).forEach((fn) => fn(event));
    return event;
}

/** Fire an event through every captured *window* listener.
 *
 * `window.addEventListener('resize', …)` lands in a different table from both the
 * document's and any element's, so a harness that only has the other two cannot
 * reach a resize handler at all.
 */
export function dispatchWindow(handlers, type, ev = {}) {
    const event = { type, preventDefault() {}, stopPropagation() {}, ...ev };
    (handlers.window[type] || []).forEach((fn) => fn(event));
    return event;
}

/** Fire an event on one stub element, the way a real click lands on it. */
export function dispatchOn(el, type, ev = {}) {
    const event = { type, preventDefault() {}, stopPropagation() {}, target: { closest: () => null }, ...ev };
    ((el && el._events && el._events[type]) || []).forEach((fn) => fn(event));
    return event;
}

/** Make `window` the script's own global, once the context exists.
 *
 * In a browser `window === globalThis`, so `var resumeBar = {…}` is reachable as
 * `window.resumeBar` and every `if (window.X)` guard behaves. Pointing
 * `sandbox.window` at the host object instead leaves those lookups blind to the
 * script's own bindings, so a guard that is true in the browser read as false
 * here — the harness then tested a branch no user ever sees.
 */
export function fixWindow(vm, sandbox) {
    vm.runInContext('globalThis.window = globalThis;', sandbox);
}

/**
 * Read a JSON fixture the pytest driver wrote and passed as an argument.
 *
 * The crawl matrix is generated by the backend (`crawl_capabilities.as_dict()`),
 * so a harness must be handed that exact payload rather than a copy checked into
 * tests/frontend — a copy is how the panel and the executor would drift back
 * apart the moment a platform changes.
 */
export function readJson(path) {
    if (!path) return null;
    return JSON.parse(readFileSync(path, 'utf8'));
}

/**
 * Event target with an explicit ancestry: closest(sel) answers for every
 * comma-separated part of sel, so "#dashboard-panel, #history-panel" matches
 * when any ancestor is in the chain. The popup-close logic branches purely on
 * this — it is the whole contract of the outside-click guards.
 */
export function makeTarget(ancestors) {
    const set = new Set(ancestors);
    return {
        closest: (sel) => {
            const parts = String(sel).split(',').map((s) => s.trim());
            for (const p of parts) {
                if (set.has(p)) return { _sel: p };
            }
            return null;
        },
    };
}

/** Drain the frames the sandbox has been holding.
 *
 * `requestAnimationFrame` queues rather than runs: the canvas repaints
 * (connections, transform) through rAF, so a callback that never fires leaves
 * `updateConnections` a function no test has ever entered — while a callback that
 * fires the instant it is scheduled can turn one repaint into a loop the scenario
 * never asked for. A test that cares flushes explicitly.
 */
export function flushFrames(sandbox) {
    const pending = sandbox.__frames.splice(0);
    pending.forEach((fn) => fn());
    return pending.length;
}

/** Empty the page, keeping the same document object. See `doc.__reset`. */
export function resetWorld(sandbox) {
    sandbox.document.__reset();
    sandbox.__frames.length = 0;
    return sandbox;
}

export function baseSandbox() {
    const { doc, handlers, byId } = makeDocument();
    const stored = {};
    /* Kept as its own object rather than read back off `sandbox`: a harness
       builds its world with `{...baseSandbox()}`, which copies `fetch` but not
       the object it closes over, so a route written to the copy would never be
       seen. Shared by reference, seeding a payload works from either side. */
    const routes = {};
    const sandbox = {
        console,
        JSON,
        Math,
        Number,
        String,
        Boolean,
        Array,
        Object,
        Date,
        RegExp,
        Promise,
        Map,
        Set,
        Error,
        TypeError,
        setTimeout: (fn) => setTimeout(fn, 0),
        /* A real handle, so the product's own debounce cancellation works. With a no-op
           ``clearTimeout`` a queued autosave from one scenario ran in the next one and wrote a
           draft the next scenario had just deleted — the load-dependent flip of
           ``draftStored``. The handle is Node's Timeout, which is what ``clearTimeout`` takes. */
        clearTimeout: (handle) => clearTimeout(handle),
        setInterval: () => 0,
        clearInterval: () => {},
        requestAnimationFrame: (fn) => {
            sandbox.__frames.push(fn);
            return sandbox.__frames.length;
        },
        cancelAnimationFrame: () => {},
        document: doc,
        localStorage: {
            getItem: (k) => (k in stored ? stored[k] : null),
            setItem: (k, v) => {
                stored[k] = String(v);
            },
            removeItem: (k) => delete stored[k],
        },
        fetch: (url) => {
            /* The Data Source panel is rendered from the server's crawl matrix, so
               a harness that opens one has to answer that endpoint with something
               real: `__routes` maps a URL fragment to a payload. Anything else
               keeps the old `{ok:true}` reply, which the product reads as "the
               server answered nothing usable" — the honest failure path, not a
               throw inside its own catch. */
            const hit = Object.keys(routes).filter((frag) => String(url).indexOf(frag) >= 0)[0];
            const payload = hit ? routes[hit] : { ok: true };
            return Promise.resolve({
                ok: true,
                status: 200,
                json: () => Promise.resolve(payload),
                /* `fetchJSON` reads text and parses it; a reply without `text()` reads as a server
                   failure, which the run gate would surface as "could not validate". */
                text: () => Promise.resolve(JSON.stringify(payload)),
            });
        },
        /* The same object the `fetch` above reads, handed out so a harness can
           seed `/api/capabilities` (or any other endpoint) before driving code
           that calls it. */
        __routes: routes,
        alert: () => {},
        confirm: () => true,
        prompt: () => null,
        /* A computed style that always answers '' would make every
           `getComputedStyle(…).getPropertyValue('--radius')` read as "unset", so a
           setting the page writes through style.setProperty could never be read
           back. Falling through to the element's own declarations keeps that loop
           honest; `__computed` lets a scenario pin a stylesheet value the stub has
           no way to know. */
        getComputedStyle: (el) => {
            const own = (el && el.style) || {};
            const pinned = sandbox.__computed || {};
            return {
                getPropertyValue: (name) => {
                    const value = pinned[name] !== undefined ? pinned[name] : own[name];
                    return value === undefined || value === null ? '' : String(value);
                },
                getPropertyValueName: () => '',
                right: pinned.right !== undefined ? pinned.right : own.right || 'auto',
                top: own.top || 'auto',
                transform: own.transform || 'none',
            };
        },
        /* A record-only observer: the browser fires resize callbacks on its own and
           the stub has no layout to watch, so a scenario says WHEN one happened via
           `__fireResizes()`. Product code guards on `typeof ResizeObserver`, so an
           environment without it keeps the old behaviour. */
        ResizeObserver: globalThis.ResizeObserver,
        matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
        URLSearchParams,
        URL: { createObjectURL: () => 'blob:stub', revokeObjectURL: () => {} },
        /* The upload panel builds a FormData over a File list. Faking the two
           constructors is enough to *enter* those functions — what they put in
           the body is the assertion, not what a server would do with it. */
        FormData: class FormData {
            constructor() {
                this.entries = [];
            }

            append(key, value) {
                this.entries.push([key, value]);
            }
        },
        File: class File {
            constructor(name, size) {
                this.name = name;
                this.size = size || 0;
                this.type = '';
            }
        },
        Blob: class Blob {
            constructor(parts, options) {
                this.parts = parts;
                this.type = (options && options.type) || '';
                this.size = String(parts || '').length;
            }
        },
        __frames: [],
        __handlers: handlers,
        __byId: byId,
        __stored: stored,
    };
    sandbox.window = sandbox;
    sandbox.innerWidth = 1920;
    sandbox.innerHeight = 1080;
    sandbox.devicePixelRatio = 1;
    sandbox.addEventListener = (type, fn) => (handlers.window[type] ||= []).push(fn);
    sandbox.removeEventListener = () => {};
    sandbox.location = { href: 'http://localhost:5000/', pathname: '/', search: '', origin: 'http://localhost:5000' };
    /* index.html's first inline <script> defines the subpath helpers before any module
       boots; the harness mirrors the same formula off `location.pathname`, so this
       root-path sandbox gets the identity and a harness that rewrites `pathname` to
       `/crawler/…` gets the prefix — the same decision the shipped page makes. */
    sandbox.__CRAWLER_BASE__ = '';
    sandbox.__cu = function (p) {
        const path = this && this.location && this.location.pathname;
        const base = typeof path === 'string' && path.indexOf('/crawler') === 0 ? '/crawler' : '';
        return base + p;
    };
    sandbox.navigator = { clipboard: { writeText: () => Promise.resolve() }, userAgent: 'node-harness' };
    sandbox.echarts = {
        init: () => ({ setOption() {}, resize() {}, on() {}, dispose() {}, showLoading() {}, hideLoading() {} }),
        registerTheme() {},
    };
    return sandbox;
}

