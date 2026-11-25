/* Folien -- Werkbank-Baustein. Macht aus der fertigen, untereinander
   stehenden Folienreihe einen Vortrag zum Durchblaettern.

   Regeln fuer jeden Baustein (sarvis/werk/__init__.py):
   - nichts aus Daten per innerHTML; nur Klassen setzen und textContent
   - kein Netz, kein eval, keine Inline-Handler
   - ohne dieses Skript ist die Seite trotzdem vollstaendig lesbar */
(function () {
  'use strict';
  var body = document.body;
  var folien = Array.prototype.slice.call(document.querySelectorAll('.folie'));
  if (!folien.length) return;
  var jetzt = 0;
  var steuer = document.querySelector('.steuer');
  var stand = document.querySelector('.steuer .stand');
  var balken = document.querySelector('.fortschritt');
  var notizplatz = document.querySelector('.notizplatz');

  body.classList.add('js', 'vortrag');
  if (steuer) steuer.hidden = false;

  function zeigen(nr, ohneEingang) {
    nr = Math.max(0, Math.min(folien.length - 1, nr));
    folien[jetzt].classList.remove('jetzt');
    jetzt = nr;
    var f = folien[jetzt];
    f.classList.add('jetzt');
    if (!ohneEingang) {
      var b = f.querySelector('.buehne');
      if (b) { b.classList.remove('eingang'); void b.offsetWidth; b.classList.add('eingang'); }
    }
    if (stand) stand.textContent = (jetzt + 1) + ' / ' + folien.length;
    if (balken) balken.style.width = ((jetzt + 1) / folien.length * 100) + '%';
    if (notizplatz) {
      var n = f.querySelector('.notiz');
      notizplatz.textContent = n ? n.textContent : 'Keine Notizen zu dieser Folie.';
      f.after(notizplatz);
    }
    try { history.replaceState(null, '', '#' + (jetzt + 1)); } catch (e) { /* opaker Ursprung */ }
    if (body.classList.contains('uebersicht')) f.scrollIntoView({ block: 'nearest' });
    melden();
  }

  // Sarvis sieht mit: welche Folie offen ist und in welcher Ansicht.
  function melden() {
    var f = folien[jetzt];
    window.Werk.melden({
      folie: jetzt + 1, von: folien.length,
      titel: f.getAttribute('data-titel') || '',
      ansicht: body.classList.contains('uebersicht') ? 'uebersicht' : 'vortrag',
      notizen: body.classList.contains('mitnotiz')
    });
  }

  // Und kann eingreifen: "spring auf Folie 3", "zeig die Uebersicht".
  window.Werk.hoeren(function (befehl, daten) {
    if (befehl === 'gehe') {
      var nr = parseInt(daten.folie, 10);
      if (!isNaN(nr)) { if (body.classList.contains('uebersicht')) uebersicht(false); zeigen(nr - 1); }
    } else if (befehl === 'weiter') weiter();
    else if (befehl === 'zurueck') zurueck();
    else if (befehl === 'uebersicht') uebersicht(daten.an !== false);
    else if (befehl === 'notizen') { body.classList.toggle('mitnotiz', daten.an !== false); zeigen(jetzt, true); }
  });

  function weiter() { zeigen(jetzt + 1); }
  function zurueck() { zeigen(jetzt - 1); }

  function uebersicht(an) {
    var soll = an === undefined ? !body.classList.contains('uebersicht') : an;
    body.classList.toggle('uebersicht', soll);
    body.classList.toggle('vortrag', !soll);
    if (soll) folien[jetzt].scrollIntoView({ block: 'center' });
    melden();
  }

  function vollbild() {
    var d = document;
    try {
      if (d.fullscreenElement) d.exitFullscreen();
      else if (d.documentElement.requestFullscreen) d.documentElement.requestFullscreen();
    } catch (e) { /* im Rahmen ohne Erlaubnis: dann eben nicht */ }
  }

  function notizen() { body.classList.toggle('mitnotiz'); zeigen(jetzt, true); }

  var aktionen = { weiter: weiter, zurueck: zurueck, uebersicht: function () { uebersicht(); },
                   vollbild: vollbild, notizen: notizen };
  document.querySelectorAll('.steuer [data-tun]').forEach(function (k) {
    k.addEventListener('click', function (e) {
      e.stopPropagation();
      var f = aktionen[k.getAttribute('data-tun')];
      if (f) f();
    });
  });

  document.addEventListener('keydown', function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    switch (e.key) {
      case 'ArrowRight': case 'ArrowDown': case 'PageDown': case ' ': case 'Enter':
        if (body.classList.contains('uebersicht') && e.key === 'Enter') { uebersicht(false); break; }
        weiter(); break;
      case 'ArrowLeft': case 'ArrowUp': case 'PageUp': case 'Backspace': zurueck(); break;
      case 'Home': zeigen(0); break;
      case 'End': zeigen(folien.length - 1); break;
      case 'f': case 'F': vollbild(); break;
      case 'o': case 'O': case 'Escape':
        if (e.key === 'Escape' && !body.classList.contains('uebersicht')) return;
        uebersicht(); break;
      case 'n': case 'N': notizen(); break;
      default: return;
    }
    e.preventDefault();
  });

  // Tippen: rechtes Drittel weiter, linkes zurueck. In der Uebersicht
  // springt ein Tipp auf die Folie.
  folien.forEach(function (f, i) {
    f.addEventListener('click', function (e) {
      if (body.classList.contains('uebersicht')) { zeigen(i, true); uebersicht(false); return; }
      if (e.target.closest && e.target.closest('a')) return;
      var r = f.getBoundingClientRect();
      if (e.clientX - r.left < r.width / 3) zurueck(); else weiter();
    });
  });

  // Wischen
  var startX = null, startY = 0;
  document.addEventListener('touchstart', function (e) {
    if (e.touches.length !== 1) { startX = null; return; }
    startX = e.touches[0].clientX; startY = e.touches[0].clientY;
  }, { passive: true });
  document.addEventListener('touchend', function (e) {
    if (startX === null || body.classList.contains('uebersicht')) return;
    var dx = e.changedTouches[0].clientX - startX;
    var dy = e.changedTouches[0].clientY - startY;
    startX = null;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.4) {
      if (dx < 0) weiter(); else zurueck();
    }
  }, { passive: true });

  // Die Leiste blendet sich nach drei Sekunden Ruhe aus.
  var uhr = null;
  function wach() {
    body.classList.remove('ruhe');
    clearTimeout(uhr);
    uhr = setTimeout(function () {
      if (body.classList.contains('vortrag')) body.classList.add('ruhe');
    }, 3000);
  }
  ['mousemove', 'touchstart', 'keydown'].forEach(function (ev) {
    document.addEventListener(ev, wach, { passive: true });
  });

  var start = parseInt((location.hash || '').slice(1), 10);
  zeigen(isNaN(start) ? 0 : start - 1, false);
  wach();
})();
