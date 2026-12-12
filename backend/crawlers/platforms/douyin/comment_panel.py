"""The page-side scripts 抖音's comment walk runs: the panel read, the expander marks, the popup closer.

They live apart from :mod:`crawlers.platforms.douyin.comments` because they are the only part of that
walk written in JavaScript; everything beside them decides what a comment means. The split is the same
one ``douyin/overlay.py`` made for the post reader, and it is what kept this walk inside its size budget
when the media columns were added.
"""

import re

#: douyin's reply expander is a real ``button`` whose ONLY reliable opener is a native click — a
#: synthetic ``.click()`` does not move React's delegated handler (measured on the real profile).
#: The opener is matched by its “展开N条回复” TEXT, not the class alone: after a real expand the same
#: slot reads “收起”, so the text is both the proof it opened and the guard against a re-click that
#: would collapse it again. Each thread is stamped ``data-dy-tried`` so it is attempted ONCE — a comment
#: that is deleted/hidden only pops “评论已删除 / 不可见” and never renders, so retrying it would hang the
#: walk; it is skipped for good and its parent keeps the site's declared count.
EXPAND_RE = re.compile(r'展开\s*\d+\s*条回复')

#: One round trip for the whole mounted panel: each TOP-LEVEL ``[data-e2e="comment-item"]`` as
#: ``{own, replies}``. A reply is itself a ``[data-e2e="comment-item"]`` nested inside the parent's
#: ``.replyContainer``; those are SKIPPED as parents (``it.closest``) and read only via the parent's
#: ``replies`` — otherwise they double-file and their innerText line order (timestamp before the
#: author) produces malformed rows with a blank region (both live bugs this guards). ``own`` is the
#: parent's LIVE ``innerText``; ``replies`` is each ``.replyContainer``'s text. Chrome's ``innerText``
#: on a detached ``cloneNode`` is empty, so the parent is read from the rendered element directly.
THREADS_JS = r"""
    // The comment's site id (`cid`) when the rendered item prints one. Only an EXPLICIT comment id is
    // trusted: `data-comment-id` or `id="comment-<digits>"`. A bare `data-id` is deliberately not
    // read — on a page that decorates every node it may be the video or the author, and one shared
    // value would collapse a whole panel into a single ledger row. Blank means the site printed
    // none, and the content key answers instead.
    function ownId(el) {
      if (!el) return '';
      var raw = String(el.getAttribute('data-comment-id') || '');
      if (/^\d{6,}$/.test(raw)) return raw;
      var hit = /^comment-(\d{6,})$/.exec(String(el.id || ''));
      return hit ? hit[1] : '';
    }
    var items = document.querySelectorAll('[data-e2e="comment-item"]');
    // A comment's own media, read off the elements the site draws it with (measured 2026-12-13 on a
    // real panel): a picture is an ``<img>`` whose URL carries ``biz_tag=aweme_comment`` and is
    // rendered as a thumbnail, while an emoji is drawn small, and the author's face is excluded by
    // its avatar container / URL. Rendered size is the discriminator because the URL tag alone can
    // also label a sticker: a 20px image is an emoji, a 120px one is a picture the comment posted.
    function mediaOf(scope) {
      var out = {pictures: [], emoji: false, video: false};
      if (!scope) return out;
      var imgs = scope.querySelectorAll('img[src]');
      for (var i = 0; i < imgs.length; i++) {
        var el = imgs[i];
        var src = el.getAttribute('src') || '';
        if (!src || el.closest('[class*="avatar"]') || src.indexOf('aweme-avatar') >= 0) continue;
        var box = el.getBoundingClientRect();
        var big = box.width > 40 && box.height > 40;
        if (big && src.indexOf('aweme_comment') >= 0) out.pictures.push(src);
        else if (!big) out.emoji = true;
      }
      out.video = !!scope.querySelector('video');
      return out;
    }
    var out = [];
    Array.prototype.forEach.call(items, function (it) {
      if (it.closest('[class*="replyContainer"]')) return;  // a reply: read under its parent, not as a thread
      // A container holding MORE than one reply item gives no unambiguous id for its merged text:
      // leave it blank and let the content identity decide, rather than attributing reply A to B.
      var reps = Array.prototype.map.call(it.querySelectorAll('[class*="replyContainer"]'), function (r) {
        var nested = r.querySelectorAll('[data-e2e="comment-item"]');
        return {
          text: (r.innerText || '').trim(),
          id: nested.length === 1 ? ownId(nested[0]) : '',
          media: mediaOf(r)
        };
      });
      out.push({ own: (it.innerText || '').trim(), id: ownId(it), replies: reps, media: mediaOf(it) });
    });
    return out;
    """

#: Stamps the expander's comment-item with ``data-dy-tried`` and reports whether THIS is a first try,
#: so a thread is clicked ONCE and never re-clicked — a second click while its signed reply request is
#: still loading can COLLAPSE it, which is what made a big thread re-open/lose-loop. False = already tried.
MARK_JS = r"""
    var it = arguments[0].closest('[data-e2e="comment-item"]');
    if (!it) { arguments[0].setAttribute('data-dy-tried', '1'); return true; }
    if (it.hasAttribute('data-dy-tried')) return false;
    it.setAttribute('data-dy-tried', '1');
    return true;
    """

#: True only if some “展开N条回复” belongs to a comment-item NOT yet tried. The walk keeps going while an
#: untried thread remains but STOPS once every thread has been tried — even a thread that will not open —
#: otherwise one stubborn “展开” that never flips would block the exit forever.
UNTRIED_JS = r"""
    var re = /展开\s*\d+\s*条回复/;
    var btns = document.querySelectorAll('button');
    for (var i = 0; i < btns.length; i++) {
      if (!re.test((btns[i].innerText || '').trim())) continue;
      var it = btns[i].closest('[data-e2e="comment-item"]');
      if (it && it.hasAttribute('data-dy-tried')) continue;
      return true;
    }
    return false;
    """

#: A failed “展开N条回复” pops a semi-ui toast/modal (评论已删除 / 该评论不可见) — a comment that is gone
#: or hidden on the web frontend, which is genuinely UNCRAWLABLE and must be skipped, not retried (the
#: ``data-dy-tried`` mark already guarantees one try, no retry). This only clears the popup so it can't
#: cover the panel; it never re-clicks. Douyin ships semi-ui (``.semi-modal``/``.semi-toast`` — the same
#: library the probe's DOM showed via ``semi-avatar``/``semi-icon``), so the close control is real, not guessed.
POPUP_CLOSE_JS = r"""
    var popups = document.querySelectorAll('.semi-modal, [role="dialog"], .semi-toast, [class*="semi-toast"]');
    var visible = [];
    Array.prototype.forEach.call(popups, function (p) {
      var r = p.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) visible.push(p);
    });
    if (!visible.length) return 'none';
    var close = null;
    visible.forEach(function (p) {
      var c = p.querySelector('.semi-modal-close, [aria-label*="关闭"], [aria-label*="Close"], button[class*="close"]');
      if (!close && c) close = c;
    });
    if (close) { close.click(); return 'closed'; }
    return 'present';
    """
