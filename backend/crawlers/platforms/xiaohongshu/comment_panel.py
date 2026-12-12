"""The page-side scripts 小红书's comment walk runs: one panel read, its fingerprint, the login closers.

They live apart from :mod:`crawlers.platforms.xiaohongshu.comments` because they are the only part of
the walk that is JavaScript: everything else there decides what a comment means. Keeping them here is
what let the walk add the media columns without crossing its own size budget, and it gives the browser
tier one module to evolve when the panel's layout moves.
"""

#: One page-side round trip per screen: the whole panel as data.
#:
#: Structural selectors only — ``data-v-*`` attributes are per-deploy build hashes and are never
#: used. ``.parent-comment`` is the measured wrapper; the ``.comment-item:not(.comment-item-sub)``
#: fallback keeps an older layout readable rather than returning an empty panel.
PANEL_JS = r"""
return (function () {
  var root = document.querySelector('.comments-container');
  if (!root) { return {mounted: false}; }
  var text = function (el) { return ((el && el.innerText) || '').replace(/\s+/g, ' ').trim(); };
  var visible = function (el) {
    if (!el) { return false; }
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  function one(card) {
    if (!card) { return null; }
    var linkEl = card.querySelector('.author a, .author-wrapper a, .avatar a[href*="/user/profile/"]');
    var locEl = card.querySelector('.date .location');
    var dateEl = card.querySelector('.date');
    var dateText = '';
    if (dateEl) {
      var spans = dateEl.querySelectorAll('span');
      for (var i = 0; i < spans.length; i++) {
        if (spans[i].classList.contains('location')) { continue; }
        var piece = text(spans[i]);
        if (piece) { dateText = piece; break; }
      }
      if (!dateText) { dateText = text(dateEl); }
    }
    return {
      id: card.getAttribute('id') || '',
      author: text(card.querySelector('.author-wrapper .name, .name')),
      href: linkEl ? (linkEl.getAttribute('href') || '') : '',
      body: text(card.querySelector('.content')),
      date: dateText,
      region: text(locEl),
      likes: text(card.querySelector('.like .count, .like-wrapper .count')),
      replies: text(card.querySelector('.reply .count')),
      // The card's own media, read from the elements the site renders it with. Measured
      // 2026-12-13 on a real panel: an emoji is an ``<img class="note-content-emoji">`` inside
      // ``.content`` (its innerText is empty, so the text alone cannot see it), a comment's
      // picture sits in ``.comment-picture`` (``.img-box img.inner``), and a video comment renders
      // a real ``<video>``. Scoping pictures to ``.comment-picture`` keeps the author's avatar out.
      emoji: !!card.querySelector('.content .note-content-emoji'),
      pictures: Array.prototype.map.call(card.querySelectorAll('.comment-picture img[src]'), function (el) {
        return el.getAttribute('src') || '';
      }).filter(Boolean),
      video: !!card.querySelector('video')
    };
  }
  var parents = Array.prototype.slice.call(root.querySelectorAll('.parent-comment'));
  var holders = parents.length ? parents : Array.prototype.slice.call(
    root.querySelectorAll('.comment-item:not(.comment-item-sub)')
  );
  var cards = holders.map(function (holder) {
    var own = (holder.classList && holder.classList.contains('comment-item'))
      ? holder
      : holder.querySelector('.comment-item:not(.comment-item-sub)');
    var subs = Array.prototype.slice.call(holder.querySelectorAll('.comment-item-sub'));
    return {
      own: one(own),
      subs: subs.map(one).filter(Boolean),
      has_replies: !!holder.querySelector('.reply-container')
    };
  }).filter(function (card) { return !!card.own; });
  var openers = Array.prototype.slice.call(root.querySelectorAll('.reply-container .show-more')).map(
    function (el) {
      var holder = el.closest('.parent-comment');
      var own = holder ? holder.querySelector('.comment-item:not(.comment-item-sub)') : null;
      return {card: own ? (own.getAttribute('id') || '') : '', text: text(el)};
    }
  );
  return {
    mounted: true,
    total: text(root.querySelector('.total')),
    login_modal: visible(root.querySelector('.login-modal')) || visible(document.querySelector('.login-modal')),
    login_gate: visible(root.querySelector('.comments-login')) || visible(document.querySelector('.comments-login')),
    ended: /THE END|没有更多|到底/.test(text(root.querySelector('.end-container')) || ''),
    cards: cards,
    openers: openers
  };
})();
"""

#: The mounted card ids, in order — the panel's own fingerprint. Scrolling that changes nothing here
#: bought nothing, and that (not a round budget) is what ends the walk.
PANEL_KEY_JS = r"""
return (function () {
  var root = document.querySelector('.comments-container');
  if (!root) { return ''; }
  return Array.prototype.map.call(root.querySelectorAll('.comment-item'), function (el) {
    return el.getAttribute('id') || '';
  }).join('|');
})();
"""

#: The note's own login dialog, dismissed through its own control. Measured: an anonymous panel is
#: covered by ``.reds-mask`` and every click on a 展开 control answers ``element click intercepted``,
#: so the dialog is closed before the panel is read. Nothing is hidden or manipulated — the control
#: the site renders is the one clicked, and a dialog with no close control is left alone.
LOGIN_CLOSE_JS = r"""
return (function () {
  var modal = document.querySelector('.login-modal');
  if (!modal) { return ''; }
  var r = modal.getBoundingClientRect();
  if (!r.width) { return ''; }
  var close = modal.querySelector('[class*="close"], [aria-label*="关闭"], [aria-label*="close"]');
  if (!close) { return 'no-control'; }
  close.click();
  return 'closed';
})();
"""
