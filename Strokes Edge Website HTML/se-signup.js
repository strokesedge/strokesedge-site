/* StrokesEdge on-site signup.
   One signup door: the dialog (any element with data-signup) is the site's own free
   account signup. It posts email + password to /account/signup on the accounts
   Worker, which creates the account and sets the session cookie; the visitor is
   then sent to /account. The one signup includes the free weekly newsletter
   (accounts are queued into the newsletter list by the accounts sync).
   Inline hosts (any element with data-signup-inline) still embed the Substack
   form, unchanged. Elements keep their normal href, so links still work with
   JavaScript off. Deep link: /#subscribe opens the dialog.
   Config below. */
(function () {
  'use strict';
  var SUBSTACK = 'https://strokesedge.substack.com';
  var EMBED = SUBSTACK + '/embed';
  var SIGNUP_ENDPOINT = '/account/signup';

  var css = [
    '.se-dlg{border:1px solid rgba(0,230,118,.35);background:#0d1a14;color:#e8efe9;padding:0;width:min(520px,calc(100vw - 24px));max-height:calc(100vh - 24px);overflow:auto;border-radius:4px;font-family:Outfit,Helvetica Neue,sans-serif;font-weight:300}',
    '.se-dlg::backdrop{background:rgba(3,6,4,.82)}',
    '.se-dlg-in{padding:28px 26px 24px}',
    '.se-dlg h2{margin:0 0 10px;font:800 30px/1 Archivo,Arial,sans-serif;font-stretch:108%;letter-spacing:-.02em;text-transform:none}',
    '.se-dlg h2 em{font:italic 400 1.05em/1 "Instrument Serif",Georgia,serif;color:#00e676;letter-spacing:0}',
    '.se-dlg p{margin:0 0 16px;font-size:16px;line-height:1.6;color:#b9c9bf}',
    '.se-dlg .se-x{position:absolute;right:10px;top:8px;background:none;border:0;color:#8da398;font:400 26px/1 Outfit,sans-serif;cursor:pointer;padding:8px 12px}',
    '.se-dlg .se-x:hover{color:#e8efe9}',
    '.se-frame{display:block;width:100%;height:430px;border:0;background:#fff;border-radius:2px}',
    '.se-form label{display:block;margin:0 0 14px;font:500 12px/1.4 "DM Mono",monospace;letter-spacing:.08em;text-transform:uppercase;color:#8da398}',
    '.se-form input{display:block;width:100%;margin-top:6px;padding:12px 14px;background:#0a1a11;border:1px solid rgba(0,230,118,.35);border-radius:2px;color:#e8efe9;font:400 16px/1.4 Outfit,sans-serif;text-transform:none;letter-spacing:0;box-sizing:border-box}',
    '.se-form input:focus{outline:2px solid #00e676;outline-offset:1px}',
    '.se-form .se-go{display:block;width:100%;margin-top:6px;padding:14px 16px;background:#00e676;color:#031008;border:0;border-radius:2px;font:600 15px/1.2 Outfit,sans-serif;cursor:pointer}',
    '.se-form .se-go:hover,.se-form .se-go:active,.se-form .se-go:focus,.se-form .se-go:visited{background:#00e676;color:#031008}',
    '.se-form .se-go:focus-visible{outline:2px solid #e8efe9;outline-offset:2px}',
    '.se-form .se-go[disabled]{opacity:.55;cursor:default}',
    '.se-form .se-err{margin:0 0 12px;font-size:14px;line-height:1.5;color:#e05252}',
    '.se-dlg .se-alt{margin:14px 0 0;font:400 12px/1.5 "DM Mono",monospace;letter-spacing:.06em;color:#8da398}',
    '.se-dlg .se-alt a{color:#00e676}',
    '.se-inline{background:#fff;border-radius:2px;min-height:430px}',
    '.se-inline .se-frame{height:430px}',
    '@media(max-width:640px){.se-dlg-in{padding:24px 16px 18px}.se-frame,.se-inline,.se-inline .se-frame{height:470px;min-height:470px}}'
  ].join('');
  var st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  function track(name, params) {
    try { if (typeof window.gtag === 'function') window.gtag('event', name, params || {}); } catch (e) {}
  }

  function frame(host) {
    if (host.querySelector('iframe')) return;
    var f = document.createElement('iframe');
    f.className = 'se-frame';
    f.src = EMBED;
    f.title = 'Subscribe to the StrokesEdge newsletter';
    f.setAttribute('loading', 'lazy');
    f.setAttribute('scrolling', 'no');
    host.appendChild(f);
  }

  var dlg = null;
  function build() {
    dlg = document.createElement('dialog');
    dlg.className = 'se-dlg';
    dlg.setAttribute('aria-label', 'Create your free StrokesEdge account');
    dlg.innerHTML =
      '<div class="se-dlg-in">' +
      '<button class="se-x" type="button" aria-label="Close">×</button>' +
      '<h2>Create your free <em>account.</em></h2>' +
      '<p>One signup for the free account, the tools and the tracker, with the free weekly newsletter included.</p>' +
      '<form class="se-form" novalidate>' +
      '<label>Email<input type="email" name="email" autocomplete="email" required placeholder="you@example.com"></label>' +
      '<label>Password<input type="password" name="password" autocomplete="new-password" required placeholder="Choose a password"></label>' +
      '<p class="se-err" role="alert" hidden></p>' +
      '<button class="se-go" type="submit">Create free account</button>' +
      '</form>' +
      '<p class="se-alt">Already have an account? <a href="/account">Sign in</a>.</p>' +
      '</div>';
    document.body.appendChild(dlg);
    dlg.querySelector('.se-x').addEventListener('click', function () { dlg.close(); });
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener('close', function () {
      if (location.hash === '#subscribe' && history.replaceState) history.replaceState(null, '', location.pathname + location.search);
    });
    var form = dlg.querySelector('.se-form');
    var err = dlg.querySelector('.se-err');
    var go = dlg.querySelector('.se-go');
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var email = form.elements.email.value.trim();
      var password = form.elements.password.value;
      function fail(message) {
        err.textContent = message;
        err.hidden = false;
        go.disabled = false;
        go.textContent = 'Create free account';
      }
      if (!email || !password) { fail('Enter your email and a password.'); return; }
      err.hidden = true;
      go.disabled = true;
      go.textContent = 'Creating your account…';
      fetch(SIGNUP_ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email, password: password })
      }).then(function (res) {
        if (res.ok) {
          track('signup_submit', { page: location.pathname });
          window.location.href = '/account';
          return;
        }
        return res.json().catch(function () { return null; }).then(function (data) {
          var reason = data && (data.reason || data.error);
          if (reason === 'account_exists') {
            fail('That email already has an account. Use the Sign in link below instead.');
            return;
          }
          if (reason === 'password_too_short') {
            fail('That password is too short. Use 8 characters or more.');
            return;
          }
          var raw = data && (data.error || data.message);
          var usable = (res.status === 400 || res.status === 409 || res.status === 422) && raw && /\s/.test(raw) ? raw : null;
          fail(usable || 'Could not create your account. Check the email and password and try again.');
        });
      }).catch(function () {
        fail('Could not create your account. Check your connection and try again.');
      });
    });
  }

  function open(source) {
    if (typeof HTMLDialogElement === 'undefined') { window.location.href = '/account'; return; }
    if (!dlg) build();
    if (!dlg.open) dlg.showModal();
    track('signup_open', { source: source || 'unknown', page: location.pathname });
  }

  document.addEventListener('click', function (e) {
    var el = e.target.closest ? e.target.closest('[data-signup]') : null;
    if (!el || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    open(el.getAttribute('data-signup') || el.textContent.trim().slice(0, 30));
  });

  function inline() {
    var hosts = document.querySelectorAll('[data-signup-inline]');
    if (!hosts.length) return;
    hosts.forEach(function (h) { h.classList.add('se-inline'); });
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          if (en.isIntersecting) { frame(en.target); io.unobserve(en.target); }
        });
      }, { rootMargin: '300px' });
      hosts.forEach(function (h) { io.observe(h); });
    } else {
      hosts.forEach(frame);
    }
  }

  function init() {
    inline();
    if (location.hash === '#subscribe') open('hash');
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  window.addEventListener('hashchange', function () { if (location.hash === '#subscribe') open('hash'); });
})();

/* Dropdown nav behaviour (added Nov 17, 2026): click/tap toggle for touch, Escape and outside click close. Hover and keyboard focus are handled in CSS. */
(function () {
  'use strict';
  function closeAll(except) {
    document.querySelectorAll('.nav-drop.open').forEach(function (d) {
      if (d === except) return;
      d.classList.remove('open');
      var b = d.querySelector('.nav-drop-btn');
      if (b) b.setAttribute('aria-expanded', 'false');
    });
  }
  document.querySelectorAll('.nav-drop-btn').forEach(function (btn) {
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      var drop = btn.closest('.nav-drop');
      var was = drop.classList.contains('open');
      closeAll(drop);
      drop.classList.toggle('open', !was);
      btn.setAttribute('aria-expanded', String(!was));
    });
  });
  document.addEventListener('click', function () { closeAll(null); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeAll(null); });
})();

/* Account link state (Dec 11, 2026): every [data-se-signin] element reads
   "Sign in" and becomes "Account" when a session is live. Runs sitewide
   from here so individual pages no longer need their own copy. */
(function(){var ls=document.querySelectorAll('[data-se-signin]');if(!ls.length)return;
fetch('/account/me',{credentials:'same-origin'}).then(function(r){return r.ok?r.json():null}).then(function(me){
if(me&&me.signedIn){for(var i=0;i<ls.length;i++)ls[i].textContent='Account';}
}).catch(function(){});})();
