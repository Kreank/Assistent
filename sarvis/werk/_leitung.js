/* Die Leitung -- steht vor JEDEM Werkbank-Baustein (werk/__init__.py
   haengt sie davor, der Hash deckt beides).

   Ein Baustein hat kein Netz (connect-src 'none'). Was er Sarvis sagen
   will -- welche Folie offen ist, was auf dem Whiteboard steht --, geht
   an die Oberflaeche, die ihn umgibt; die prueft es und schickt es ueber
   den Draht weiter. Umgekehrt reicht die Oberflaeche Sarvis' Befehle
   herein. Der Baustein selbst spricht nie mit dem Server.

   Zwei Wege hinaus, je nach Umgebung:
     im Rahmen der Weboberflaeche   window.parent.postMessage
     in der WebView der App         window.SarvisWerk.postMessage
                                    (von der App eingehaengt)
   Gibt es keinen von beiden (Druck, Vorschaubild, Browser-Tab), bleibt
   alles still -- die Seite funktioniert trotzdem.

   Format, in beide Richtungen ein flaches Objekt:
     hinaus  {werk: "stand", daten: {...}}
     herein  {werk: "befehl", befehl: "...", daten: {...}} */
(function () {
  'use strict';
  var hoerer = [];
  var app = window.SarvisWerk;
  var imRahmen = window.parent && window.parent !== window;

  function melden(daten) {
    var nachricht = { werk: 'stand', daten: daten || {} };
    try {
      if (app && typeof app.postMessage === 'function') app.postMessage(JSON.stringify(nachricht));
      else if (imRahmen) window.parent.postMessage(nachricht, '*');
    } catch (e) { /* niemand hoert zu -- auch gut */ }
  }

  function annehmen(m) {
    if (typeof m === 'string') { try { m = JSON.parse(m); } catch (e) { return; } }
    if (!m || m.werk !== 'befehl' || typeof m.befehl !== 'string') return;
    hoerer.forEach(function (f) { try { f(m.befehl, m.daten || {}); } catch (e) { /* weiter */ } });
  }

  window.addEventListener('message', function (e) {
    // Nur von der umgebenden Oberflaeche (oder der App), nie von einem
    // anderen Fenster, das zufaellig eine Referenz auf uns hat.
    if (imRahmen && e.source !== window.parent) return;
    if (!imRahmen && !app) return;
    annehmen(e.data);
  });
  if (app && 'onmessage' in app) app.onmessage = function (e) { annehmen(e && e.data); };

  window.Werk = Object.freeze({
    melden: melden,
    hoeren: function (f) { if (typeof f === 'function') hoerer.push(f); },
    verbunden: !!(app || imRahmen)
  });
})();
