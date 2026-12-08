/* Sarvis im Browser.
 *
 * Die Zeichenroutinen sind keine Neuerfindung, sondern eine Uebersetzung
 * von hud.py: dasselbe Raster 660x548, dieselbe Mitte bei 330/222,
 * derselbe Ring mit 58, derselbe Kranz mit 176, dieselben fuenf Farben.
 * Was dort QPainter tat, tut hier ein Canvas. Der Grund ist nicht
 * Nostalgie: Sarvis soll auf dem Handy nicht wie ein anderes Programm
 * aussehen als am Rechner.
 */
'use strict';

// --- Aus hud.py uebernommen ------------------------------------------
const BREITE = 660, HOEHE = 548;
const MITTE = { x: 330, y: 222 };
const RADIUS = 58;      // der Ring
const KRANZ = 176;      // Abstand der Werkzeuge von der Mitte
const BALKEN = 72;      // Striche rund um den Ring
const VERLAUF_LAENGE = BALKEN / 2;
const ICON = 17;

const FARBEN = {
  ruhig:   [126, 158, 200],
  hoert:   [0, 229, 255],
  denkt:   [180, 124, 255],
  spricht: [255, 179, 71],
  fragt:   [255, 120, 140],
};
const BESCHRIFTUNG = {
  ruhig: 'bereit', hoert: 'hört zu', denkt: 'denkt nach',
  spricht: 'spricht', fragt: 'wartet auf dich',
};
// Reihenfolge UND Lage wie config.WERKZEUGE. Die Lage ist kein
// Beiwerk: Ein Werkzeug, das noch nicht gebaut ist, wird nur blass
// angedeutet -- sonst behauptet der Kranz eine Faehigkeit, die es
// nicht gibt. Solange alles "bereit" ist, sieht man keinen
// Unterschied; genau deshalb faellt das Fehlen erst auf, wenn es zu
// spaet ist.
const WERKZEUG_BEREIT = 0.95;   // gebaut und nutzbar   (config.py)
const WERKZEUG_GEPLANT = 0.65;  // kommt noch, angedeutet
const WERKZEUGE = [
  ['Timer', 'bereit'], ['Gedächtnis', 'bereit'], ['Telegram', 'bereit'],
  ['Websuche', 'bereit'], ['Programme', 'bereit'], ['Musik', 'bereit'],
  ['Dateien', 'bereit'], ['Projekte', 'bereit'], ['Aufträge', 'bereit'],
  ['Kalender', 'bereit'], ['E-Mail', 'bereit'], ['Aufgaben', 'bereit'],
  ['Kontakte', 'bereit'], ['Drive', 'bereit'], ['Tabellen', 'bereit'],
  ['Entwicklung', 'bereit'], ['Finanzen', 'bereit'],
];


// --- Zustand ----------------------------------------------------------
const S = {
  zustand: 'ruhig', pegel: 0, geglaettet: 0, verlauf: new Array(VERLAUF_LAENGE).fill(0),
  untertitel: '', wer: 'sarvis', hervor: 0, nachhoeren: 0, nachhoerenGanz: 1,
  glut: new Map(), hintergrund: [], hgGesamt: 0, hgSeit: 0, hgFertig: false,
  // Was gerade ohne Rueckfrage durchgeht. Steht da, solange es gilt --
  // eine Freigabe, die man nicht sieht, ist keine Zusage mehr, sondern
  // eine Gewohnheit. Der Rest laeuft hier herunter, damit die Anzeige
  // von selbst verschwindet, statt eine abgelaufene weiter zu behaupten.
  freigabe: '', freigabeRest: 0,
  tick: 0, verbunden: false,
};
WERKZEUGE.forEach(([name]) => S.glut.set(name, 0));

const rgb = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
const mischen = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));

// =====================================================================
// Zeichnen
// =====================================================================
const leinwand = document.getElementById('ring');
const p = leinwand.getContext('2d');
let skala = 1, versatzX = 0, versatzY = 0;

/* Eingepasst wird der INHALT, nicht das Raster.
 *
 * hud.py rechnet in 660x548, aber gemalt wird darin nur ein Kreis von
 * 176 Radius plus Beschriftung -- gut 470x460. Wer das ganze Raster
 * einpasst, bekommt auf einem hochkant gehaltenen Handy einen winzigen
 * Ring mit viel Schwarz darum: Der Platz geht an Flaeche verloren, die
 * nie bemalt wird.
 *
 * Also der Ausschnitt, in dem wirklich etwas steht -- und ein Deckel
 * nach oben, damit der Ring am grossen Bildschirm nicht ins Alberne
 * waechst. */
// 176 Kranzradius + 15 Abstand + bis zu 90 fuer das laengste Wort
// ("ENTWICKLUNG") ergeben 281 je Seite. Gemessen wurde das nicht
// geschaetzt: Bei 472 stand "PROGRAMME" halb ausserhalb des Bildes.
const INHALT_B = 580, INHALT_H = 470;
const INHALT_X = MITTE.x - INHALT_B / 2, INHALT_Y = MITTE.y - INHALT_H / 2 + 24;
const SKALA_MAX = 1.6;

function messen() {
  const dpr = window.devicePixelRatio || 1;
  // Das Canvas selbst messen, nicht seinen Elternteil. Hochkant ist es
  // ein Flex-Kind und damit KLEINER als die Bühne --
  // gemessen wurde der Ring dadurch zur Ellipse gestreckt, weil die
  // Pixelmaße des Canvas nicht mehr zu seiner Fläche im Layout passten.
  const b = leinwand.getBoundingClientRect();
  if (b.width < 2 || b.height < 2) return;
  leinwand.width = Math.round(b.width * dpr);
  leinwand.height = Math.round(b.height * dpr);
  skala = Math.min(b.width / INHALT_B, b.height / INHALT_H, SKALA_MAX) * dpr;
  versatzX = leinwand.width / 2 - MITTE.x * skala;
  versatzY = leinwand.height / 2 - (INHALT_Y + INHALT_H / 2) * skala;
}
window.addEventListener('resize', messen);
if (window.ResizeObserver) new ResizeObserver(messen).observe(leinwand);

function malen() {
  const farbeAus = () => {
    if (S.zustand === 'ruhig' && S.nachhoeren > 0) {
      // Der ruhige Ring zieht sich Richtung Cyan, je mehr Nachhoerfenster
      // noch offen ist -- damit man SIEHT, dass kein Weckwort noetig ist.
      const anteil = 0.30 + 0.35 * (S.nachhoeren / S.nachhoerenGanz);
      return mischen(FARBEN.ruhig, FARBEN.hoert, anteil);
    }
    return FARBEN[S.zustand] || FARBEN.ruhig;
  };
  const farbe = farbeAus();
  const atem = 0.5 + 0.5 * Math.sin(S.tick * 1.6);
  const staerke = (S.zustand === 'hoert' || S.zustand === 'spricht')
    ? S.geglaettet : Math.max(atem * 0.25, S.geglaettet);

  p.setTransform(1, 0, 0, 1, 0, 0);
  p.clearRect(0, 0, leinwand.width, leinwand.height);
  p.setTransform(skala, 0, 0, skala, versatzX, versatzY);

  untergrund(staerke);
  kranz(farbe);
  schein(farbe, staerke);
  if (S.zustand === 'denkt' || S.zustand === 'fragt') boegen(farbe);
  else striche(farbe);
  ring(farbe, staerke);
  kern(farbe, staerke);
  zustandswort(farbe);
  if (S.freigabe) freigabewort();
}

function untergrund(staerke) {
  // Ohne diese Scheibe ist helle Schrift auf hellem Grund unlesbar.
  const r = KRANZ * 1.85, ry = r * 0.92;
  p.save(); p.translate(MITTE.x, MITTE.y); p.scale(1, ry / r);
  const v = p.createRadialGradient(0, 0, 0, 0, 0, r);
  const f = 1.30 * (0.8 + 0.2 * staerke);
  [[0, 178], [0.45, 146], [0.72, 74], [1, 0]].forEach(([s, a]) =>
    v.addColorStop(s, `rgba(6,10,20,${Math.min(255, a * f) / 255})`));
  p.fillStyle = v; p.beginPath(); p.arc(0, 0, r, 0, 6.2832); p.fill();
  p.restore();
}

function kranz(farbe) {
  const n = WERKZEUGE.length;
  WERKZEUGE.forEach(([name, lage], i) => {
    const w = -Math.PI / 2 + 2 * Math.PI * i / n;
    const cx = MITTE.x + Math.cos(w) * KRANZ, cy = MITTE.y + Math.sin(w) * KRANZ;
    let glut = S.glut.get(name) || 0;
    if (name === 'Entwicklung' && (S.hintergrund.length || S.hgFertig)) {
      const puls = 0.5 + 0.5 * Math.sin(S.tick * 2.4);
      glut = Math.max(glut, 0.30 + 0.40 * puls);
    }
    // Die Lage steckt allein in der Deckkraft -- "wird nur blass
    // angedeutet". An der Farbe zu drehen brauchte es nicht: Ein
    // geplantes Werkzeug bekommt nie eine Glut, weil es nie laeuft.
    const grund = lage === 'bereit' ? WERKZEUG_BEREIT : WERKZEUG_GEPLANT;
    const kraft = Math.min(1, grund + glut * 0.9);
    const c = glut > 0.02 ? farbe : [150, 168, 196];

    // Speiche nach innen
    p.strokeStyle = rgb(c, kraft * 0.35); p.lineWidth = 1;
    p.beginPath();
    p.moveTo(MITTE.x + Math.cos(w) * (KRANZ - 30), MITTE.y + Math.sin(w) * (KRANZ - 30));
    p.lineTo(MITTE.x + Math.cos(w) * (KRANZ - 17), MITTE.y + Math.sin(w) * (KRANZ - 17));
    p.stroke();

    if (glut > 0.02) {
      // Ein Schein HINTER dem Zeichen: eine duenne Linie hat zu wenig
      // Flaeche, um aus dem Augenwinkel aufzufallen.
      const v = p.createRadialGradient(cx, cy, 0, cx, cy, ICON * 1.6);
      v.addColorStop(0, rgb(c, Math.min(1, 0.5 * glut)));
      v.addColorStop(1, rgb(c, 0));
      p.fillStyle = v; p.beginPath(); p.arc(cx, cy, ICON * 1.6, 0, 6.2832); p.fill();
    }
    p.fillStyle = rgb(c, kraft);
    p.beginPath(); p.arc(cx, cy, 2.6 + glut * 3.0, 0, 6.2832); p.fill();

    // Beschriftung nach aussen, gesperrt und in Grossbuchstaben
    p.save();
    p.font = '600 8px "Segoe UI",system-ui,sans-serif';
    p.textAlign = Math.cos(w) < -0.3 ? 'right' : (Math.cos(w) > 0.3 ? 'left' : 'center');
    p.textBaseline = 'middle';
    saum(name.toUpperCase(),
      cx + Math.cos(w) * 15, cy + Math.sin(w) * 19 - 2, rgb(c, kraft));
    p.restore();
  });
}

function schein(farbe, staerke) {
  const r = RADIUS * (2.6 + staerke * 0.8);
  const v = p.createRadialGradient(MITTE.x, MITTE.y, 0, MITTE.x, MITTE.y, r);
  v.addColorStop(0, rgb(farbe, 0.20 + 0.28 * staerke));
  v.addColorStop(0.45, rgb(farbe, Math.round(40 * (0.4 + staerke)) / 255));
  v.addColorStop(1, rgb(farbe, 0));
  p.fillStyle = v; p.beginPath(); p.arc(MITTE.x, MITTE.y, r, 0, 6.2832); p.fill();
}

function striche(farbe) {
  // 72 Striche, an der Senkrechten gespiegelt: links und rechts gleich.
  p.lineCap = 'round'; p.lineWidth = 2.2;
  for (let i = 0; i < BALKEN; i++) {
    const idx = i < VERLAUF_LAENGE ? i : BALKEN - 1 - i;
    const wert = S.verlauf[idx] || 0;
    const w = -Math.PI / 2 + 2 * Math.PI * i / BALKEN;
    const laenge = 5 + wert * 46;
    p.strokeStyle = rgb(farbe, 0.30 + 0.55 * Math.min(1, wert * 1.6));
    p.beginPath();
    p.moveTo(MITTE.x + Math.cos(w) * (RADIUS + 7), MITTE.y + Math.sin(w) * (RADIUS + 7));
    p.lineTo(MITTE.x + Math.cos(w) * (RADIUS + 7 + laenge),
             MITTE.y + Math.sin(w) * (RADIUS + 7 + laenge));
    p.stroke();
  }
}

function boegen(farbe) {
  // Beim Nachdenken kein Ausschlag, sondern drei kreisende Boegen.
  p.lineCap = 'round'; p.lineWidth = 2.4;
  [[RADIUS + 16, 1.0, 110, 0.55], [RADIUS + 28, -0.7, 70, 0.42],
   [RADIUS + 40, 0.45, 40, 0.29]].forEach(([r, tempo, spanne, alpha]) => {
    const start = (S.tick * tempo * 200) % 360;
    p.strokeStyle = rgb(farbe, alpha);
    p.beginPath();
    p.arc(MITTE.x, MITTE.y, r, -start * Math.PI / 180,
          (-start - spanne) * Math.PI / 180, true);
    p.stroke();
  });
}

function ring(farbe, staerke) {
  p.strokeStyle = rgb(farbe, 0.85); p.lineWidth = 2;
  p.beginPath(); p.arc(MITTE.x, MITTE.y, RADIUS + staerke * 5, 0, 6.2832); p.stroke();
}

function kern(farbe, staerke) {
  const r = 6 + staerke * 9;
  const v = p.createRadialGradient(MITTE.x, MITTE.y, 0, MITTE.x, MITTE.y, r * 2.2);
  v.addColorStop(0, rgb(farbe, 0.9)); v.addColorStop(1, rgb(farbe, 0));
  p.fillStyle = v; p.beginPath(); p.arc(MITTE.x, MITTE.y, r * 2.2, 0, 6.2832); p.fill();
  p.fillStyle = 'rgba(235,245,255,.9)';
  p.beginPath(); p.arc(MITTE.x, MITTE.y, r * 0.45, 0, 6.2832); p.fill();
}

function zustandswort(farbe) {
  let wort = BESCHRIFTUNG[S.zustand] || '';
  if (S.zustand === 'ruhig' && S.nachhoeren > 0) wort = 'hört noch zu';
  p.save();
  p.font = '8px "Segoe UI",system-ui,sans-serif';
  p.textAlign = 'center'; p.textBaseline = 'middle';
  saum(wort.toUpperCase().split('').join(' '),
       MITTE.x, MITTE.y + RADIUS + 83, rgb(farbe, 0.92));
  p.restore();
}

/* Was gerade ohne Rueckfrage durchgeht -- gesperrte Versalschrift in
 * einer Farbe, die zu keinem Zustand gehoert: Die Freigabe laeuft
 * weiter, egal ob er zuhoert, denkt oder schweigt.
 *
 * UNTER dem Kranz, nicht dicht unter dem Ring wie in hud.py. Dort
 * (RADIUS+100) kreuzt die Zeile auf halber Hoehe den Kranz: Auf y 380
 * sitzen die Werkzeuge bei x 252 und 407, ihre Beschriftungen gehen
 * nach aussen, und dazwischen bleiben 155 Punkte fuer einen Text, der
 * gemessen 291 breit ist. Gerendert und angesehen -- "frei: Dateien
 * lesen ..." lag quer ueber E-MAIL und PROJEKTE. Genau der Fall, den
 * hud.py im Kommentar zum Hintergrund beschreibt ("drei Texte
 * uebereinander, keiner davon lesbar"); er trifft die Freigabe dort
 * ebenso, faellt nur selten auf, weil selten eine anliegt.
 *
 * KRANZ+30 liegt unter dem tiefsten Werkzeug (y 395) und ueber dem
 * Untertitel, der ohnehin ein eigenes Element unter der Buehne ist.
 * Damit steht die ganze Breite zur Verfuegung. */
function freigabewort() {
  p.save();
  p.font = '7px "Segoe UI",system-ui,sans-serif';
  p.textAlign = 'center'; p.textBaseline = 'middle';
  saum(gesperrt(freigabeKuerzen(S.freigabe.toUpperCase())),
       MITTE.x, MITTE.y + KRANZ + 30, 'rgba(255,186,92,.88)');
  p.restore();
}

// Gesperrt wird ueber eingeschobene Leerzeichen -- letterSpacing kennt
// die Leinwand erst seit Chrome 99 und Safari 17.4, und ein stiller
// Rueckfall auf ungesperrt saehe aus wie ein anderer Text.
const gesperrt = (t) => t.split('').join(' ');

// Der Text kommt vom Server und kann lang werden ("frei: Dateien lesen
// in dem Ordner websearch · 5 min +2"). Gesperrt ist er doppelt so
// breit. Lieber sichtbar abschneiden als ueber den Rand hinausschreiben
// -- ein stummer Schnitt am Rand sieht aus wie der ganze Text. hud.py
// laesst Qt am Rechteck schneiden und hat deshalb keine Marke.
const FREIGABE_BREITE = BREITE - 120;
function freigabeKuerzen(text) {
  if (p.measureText(gesperrt(text)).width <= FREIGABE_BREITE) return text;
  let t = text;
  while (t.length > 1
         && p.measureText(gesperrt(t + '…')).width > FREIGABE_BREITE) {
    t = t.slice(0, -1);
  }
  return t + '…';
}

function saum(text, x, y, farbe) {
  // Fuenfmal dunkel versetzt, dann einmal in Farbe -- derselbe Saum wie
  // in hud.py. Er ist der Grund, warum die Schrift ueber jedem
  // Untergrund lesbar bleibt.
  p.fillStyle = 'rgba(4,8,16,.55)';
  [[-1, 0], [1, 0], [0, -1], [0, 1], [1, 1]].forEach(([dx, dy]) =>
    p.fillText(text, x + dx, y + dy));
  p.fillStyle = farbe; p.fillText(text, x, y);
}

function schlag() {
  S.tick += 0.016;
  // Steigend schneller als fallend: Der Ring soll sofort ausschlagen,
  // aber nicht flackern.
  const k = S.pegel > S.geglaettet ? 0.45 : 0.12;
  S.geglaettet += (S.pegel - S.geglaettet) * k;
  S.verlauf.push((S.zustand === 'hoert' || S.zustand === 'spricht')
    ? S.geglaettet
    : Math.max(S.geglaettet, (S.verlauf[S.verlauf.length - 1] || 0) * 0.85));
  if (S.verlauf.length > VERLAUF_LAENGE) S.verlauf.shift();
  S.glut.forEach((v, k2) => { if (v > 0.001) S.glut.set(k2, v * 0.975); });
  if (S.hervor > 0) S.hervor -= 0.016;
  if (S.nachhoeren > 0) S.nachhoeren -= 0.016;
  if (S.freigabe) {
    S.freigabeRest -= 0.016;
    if (S.freigabeRest <= 0) S.freigabe = '';
  }
  malen();
  requestAnimationFrame(schlag);
}

const sicher = t => String(t == null ? '' : t)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

// =====================================================================
// Eine angebotene Seite
// =====================================================================
/* Sarvis schickt "browser", wenn er dem Nutzer eine Seite zeigen will --
 * eine Route, ein Suchergebnis, einen Kalender. Am Rechner oeffnet hud.py
 * dafuer ein eingebautes Fenster. Hier gibt es das nicht, und
 * window.open() ist KEIN Ersatz: Ohne vorausgegangenen Klick blockiert
 * jeder Browser das Popup, und zwar stumm -- Sarvis sagt dann "die Route
 * liegt auf deinem Bildschirm", und da liegt nichts. Ein Zuruf ist kein
 * Klick.
 *
 * Also wird die Seite ANGEBOTEN statt geoeffnet: eine Leiste mit einem
 * Knopf. Der Klick entsteht dort, wo er entstehen muss, und geht immer
 * auf.
 *
 * WAS DRAUFSTEHT, ist nicht die Adresse. Eine Google-Maps-Adresse ist
 * 120 Zeichen Query-String und sagt weniger als nichts:
 *   maps/dir/?api=1&destination=Leipzig&travelmode=transit
 * Draufsteht deshalb, was fuer eine Seite es ist ("Google Maps") und
 * worum es geht ("Route nach Leipzig"). Die ganze Adresse haengt am
 * title, fuer den Fall, dass jemand sie doch sehen will. */
const SEITEN_NAMEN = {
  'google.com': 'Google', 'google.de': 'Google',
  'youtube.com': 'YouTube', 'youtu.be': 'YouTube',
  'wikipedia.org': 'Wikipedia', 'openstreetmap.org': 'OpenStreetMap',
  'github.com': 'GitHub', 'bahn.de': 'Deutsche Bahn',
  'amazon.de': 'Amazon', 'ebay.de': 'eBay',
  'hero-software.de': 'HERO', 'tech-artist.de': 'tech-artist',
};

function seiteBenennen(adresse) {
  let u;
  try { u = new URL(String(adresse)); } catch (e) { return { ort: String(adresse), dazu: '' }; }
  const host = u.hostname.replace(/^www\./, '');
  let ort = host;
  // Von hinten aufloesen, damit auch maps.google.com und
  // login.hero-software.de ihren Namen bekommen.
  for (let h = host; h.includes('.'); h = h.slice(h.indexOf('.') + 1)) {
    if (SEITEN_NAMEN[h]) { ort = SEITEN_NAMEN[h]; break; }
  }
  if (/(^|\.)google\.[a-z.]+$/.test(host) && u.pathname.startsWith('/maps'))
    ort = 'Google Maps';

  const q = u.searchParams;
  const ziel = q.get('destination') || q.get('daddr');
  const suche = q.get('q') || q.get('query') || q.get('search_query') || q.get('text');
  let dazu = '';
  if (ziel) dazu = 'Route nach ' + ziel;
  else if (suche) dazu = suche;
  else {
    // Sonst der letzte Wegabschnitt -- aber nur, wenn er wie ein Wort
    // aussieht. Eine Kennung wie /a7f3c1e9b2d4 ist keine Auskunft.
    const teile = u.pathname.split('/').filter(Boolean);
    let letzt = teile.length ? teile[teile.length - 1] : '';
    try { letzt = decodeURIComponent(letzt); } catch (e) { /* roh lassen */ }
    if (letzt && letzt.length <= 48 && /[a-zA-ZäöüÄÖÜß]{3}/.test(letzt)
      && !/^[0-9a-f]{12,}$/i.test(letzt))
      dazu = letzt.replace(/\.\w{2,5}$/, '').replace(/[-_+]/g, ' ');
  }
  if (dazu.length > 64) dazu = dazu.slice(0, 63) + '…';
  return { ort, dazu };
}

function seiteZeigen(adresse) {
  const el = document.getElementById('seite');
  adresse = String(adresse || '');
  // Nur, was ein Browser auch oeffnen soll. Ein javascript:-Ziel in
  // einem href waere ein fremder Befehl an einem Knopf, den der Nutzer
  // fuer harmlos haelt.
  if (!/^https?:\/\//i.test(adresse)) { seiteZu(); return; }
  const wie = seiteBenennen(adresse);
  el.querySelector('.ort').textContent = wie.ort;
  el.querySelector('.dazu').textContent = wie.dazu;
  const knopf = el.querySelector('.auf');
  knopf.href = adresse;
  knopf.title = adresse;
  el.classList.add('an');
}

function seiteZu() {
  document.getElementById('seite').classList.remove('an');
}

// =====================================================================
// Das Blatt -- was gelesen statt gehoert wird
// =====================================================================
/* Drei Sorten in einem Kasten, weil es fuer den Nutzer eine Sache ist:
 *
 *   markdown  der Text kommt MIT der Nachricht und wird hier gesetzt
 *   html      ein ganzer Bericht, geholt von /blatt/<kennung>
 *   datei     dasselbe, aber als Knopf zum Herunterladen
 *
 * WARUM DER MARKDOWN-WANDLER HIER STEHT UND NICHT AUF DEM SERVER
 *
 * Der Server koennte fertiges HTML schicken -- er hat den Wandler
 * ohnehin (werkzeuge/markdown_lesen.py, fuer PDF und Word). Dann kaeme
 * aber HTML ueber den Draht, das hier in innerHTML landet, und die
 * Sicherheit des Blattes haenge an einer Datei auf der anderen Seite
 * der Leitung. So haengt sie an dieser Funktion: Es gibt hier keinen
 * Pfad, auf dem ein Zeichen aus der Nachricht ununtersucht in den Baum
 * kommt. Jeder Text geht durch sicher(), jedes Tag entsteht hier.
 *
 * Der Preis sind zwei Wandler statt einem. Sie muessen dieselbe
 * Teilmenge koennen, nicht denselben Code sein -- und die Teilmenge
 * steht in beiden Dateien im Kopf. */

/* Was als Linkziel durchgeht. Dieselbe Liste wie in markdown_lesen.py
 * und aus demselben Grund wie bei seiteZeigen: Ein javascript:-Ziel in
 * einem href ist ein fremder Befehl an einem Knopf, den der Nutzer
 * fuer harmlos haelt. */
const ZIEL_OK = /^(https?:\/\/|mailto:|tel:)/i;

/* Inline-Auszeichnung. Code zuerst: Was in Ruecktikken steht, ist
 * woertlich und darf nicht noch einmal nach Sternchen abgesucht
 * werden -- sonst wird aus `a*b*c` ein Kursivsatz mitten im Code. */
/* Das Bild VOR dem Link, sonst frisst der Link die Klammern und das
 * Ausrufezeichen bleibt einzeln stehen. Bilder werden nicht geladen,
 * sondern benannt -- siehe markdown_lesen.py, dieselbe Begruendung. */
const INLINE = /(`[^`\n]+`)|(!\[[^\]\n]*\]\([^)\s]+\))|(\[[^\]\n]+\]\([^)\s]+\))|(\*\*[^*\n]+\*\*|__[^_\n]+__)|(~~[^~\n]+~~)|(\*[^*\n]+\*|_[^_\n]+_)|(==[^=\n]+==)/g;

function mdInline(zeile) {
  let aus = '', zuletzt = 0, t;
  INLINE.lastIndex = 0;
  while ((t = INLINE.exec(zeile)) !== null) {
    if (t.index > zuletzt) aus += sicher(zeile.slice(zuletzt, t.index));
    const roh = t[0];
    if (t[1]) {
      aus += `<code>${sicher(roh.slice(1, -1))}</code>`;
    } else if (t[2]) {
      const schnitt = roh.indexOf('](');
      const bez = roh.slice(2, schnitt).trim();
      const ziel = roh.slice(schnitt + 2, -1);
      // Skizzen aus Handschrift-Notizen (07.12.2026): eigenes Bild des
      // Servers, wird mit dem Schlüssel nachgeladen (bilderLaden).
      const skizze = /^sarvis-bild:([A-Za-z0-9_-]{1,80})$/.exec(ziel);
      aus += skizze
        ? `<img class="skizze" data-sarvis-bild="${attr(skizze[1])}" alt="${attr(bez || 'Skizze')}">`
        : `<em>${sicher('[' + (bez || 'Bild') + ']')}</em>`;
    } else if (t[3]) {
      const schnitt = roh.indexOf('](');
      const text = roh.slice(1, schnitt), ziel = roh.slice(schnitt + 2, -1);
      // Nicht wegwerfen, nur entschaerfen: Der Nutzer soll sehen, was
      // dastand -- er soll es nur nicht anklicken koennen.
      aus += ZIEL_OK.test(ziel)
        ? `<a href="${sicher(ziel).replace(/"/g, '&quot;')}" target="_blank" rel="noopener noreferrer">${sicher(text)}</a>`
        : sicher(`${text} (${ziel})`);
    } else if (t[4]) {
      aus += `<strong>${sicher(roh.slice(2, -2))}</strong>`;
    } else if (t[5]) {
      aus += `<s>${sicher(roh.slice(2, -2))}</s>`;
    } else if (t[6]) {
      aus += `<em>${sicher(roh.slice(1, -1))}</em>`;
    } else {
      // ==Wort== = unsicher gelesen (Handschrift), gelb markiert.
      aus += `<mark title="Unsicher gelesen">${sicher(roh.slice(2, -2))}</mark>`;
    }
    zuletzt = t.index + roh.length;
  }
  if (zuletzt < zeile.length) aus += sicher(zeile.slice(zuletzt));
  return aus;
}

const MD_UEBER = /^(#{1,6})\s+(.*)$/;
// Die Einrueckung wird mitgelesen (Gruppe 1) -- daraus wird die Stufe.
const MD_PUNKT = /^([ \t]*)[-*+]\s+(.*)$/;
const MD_ZAHL = /^([ \t]*)(\d{1,3})[.)]\s+(.*)$/;
// Mehrfache > gelten als ein Zitat: ein stehengebliebenes ">" ist
// schlechter als eine nicht dargestellte Verschachtelung.
const MD_ZITAT = /^\s*>+\s?(.*)$/;
const MD_HAKEN = /^\[([ xX])\]\s+(.*)$/;
const HAKEN_AN = '\u2611', HAKEN_AUS = '\u2610';
const STUFE_BREITE = 2, STUFEN_TIEF = 2;

// Wie weit eine Zeile eingerueckt ist. Tabulator zaehlt vier, nicht
// acht -- Schreiber mischen Tabulator und zwei Leerzeichen.
function einzug(zeile) {
  const roh = zeile.slice(0, zeile.length - zeile.replace(/^[ \t]+/, '').length);
  return (roh.match(/ /g) || []).length + (roh.match(/\t/g) || []).length * 4;
}
const MD_LINIE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const MD_ZAUN = /^\s*```+\s*(\w*)\s*$/;
const MD_TRENN = /^\s*\|?[\s:|-]+\|[\s:|-]*$/;

function mdZellen(zeile) {
  let roh = zeile.trim();
  if (roh.startsWith('|')) roh = roh.slice(1);
  if (roh.endsWith('|')) roh = roh.slice(0, -1);
  return roh.split('|').map(z => mdInline(z.trim()));
}

/* Eine Liste samt ihrer Unterebenen.
 *
 * Verschachtelt wird richtig, also INNERHALB des vorigen <li> -- ein
 * <ul> als Geschwister waere zwar auch eingerueckt, aber
 * Vorleseprogramme lesen es dann als eigene Liste vor, und die
 * Zugehoerigkeit ist weg. Gleiche Bauart wie _liste_html in
 * werkzeuge/markdown_lesen.py; beide muessen dasselbe koennen. */
function listeHtml(punkte, geordnet) {
  const tag = geordnet ? 'ol' : 'ul';
  const aus = [`<${tag}>`];
  let stufe = 0, offen = false;
  for (const p of punkte) {
    const ziel = p.stufe || 0;
    while (ziel > stufe) {
      // Ohne offenes <li> zuerst eines aufmachen: Eine Liste, die mit
      // einem Unterpunkt beginnt, waere ungueltiges HTML.
      if (!offen) { aus.push('<li>'); offen = true; }
      aus.push(`<${tag}>`); stufe++; offen = false;
    }
    while (ziel < stufe) {
      if (offen) { aus.push('</li>'); offen = false; }
      aus.push(`</${tag}></li>`); stufe--;
    }
    if (offen) aus.push('</li>');
    const marke = p.haken == null ? ''
      : `<span class="haken">${p.haken ? HAKEN_AN : HAKEN_AUS}</span> `;
    aus.push(`<li>${marke}${p.html}`);
    offen = true;
  }
  if (offen) aus.push('</li>');
  while (stufe > 0) { aus.push(`</${tag}></li>`); stufe--; }
  aus.push(`</${tag}>`);
  return aus.join('');
}

function markdown(text) {
  const zeilen = String(text == null ? '' : text)
    .replace(/\r\n?/g, '\n').split('\n');
  const aus = [];
  let absatz = [];
  const absatzZu = () => {
    if (absatz.length) { aus.push(`<p>${mdInline(absatz.join(' '))}</p>`); absatz = []; }
  };

  for (let i = 0; i < zeilen.length; i++) {
    const zeile = zeilen[i];

    const zaun = MD_ZAUN.exec(zeile);
    if (zaun) {
      absatzZu();
      const inhalt = [];
      i++;
      while (i < zeilen.length && !MD_ZAUN.test(zeilen[i])) inhalt.push(zeilen[i++]);
      // Ein Codeblock ohne schliessenden Zaun ist kein Fehler, sondern
      // ein Modell, dem die Zeichen ausgegangen sind. Was da ist, wird
      // gezeigt.
      aus.push(`<pre><code>${sicher(inhalt.join('\n'))}</code></pre>`);
      continue;
    }
    if (!zeile.trim()) { absatzZu(); continue; }
    if (MD_LINIE.test(zeile)) { absatzZu(); aus.push('<hr>'); continue; }

    const ueber = MD_UEBER.exec(zeile);
    if (ueber) {
      absatzZu();
      const stufe = Math.min(ueber[1].length, 3);
      aus.push(`<h${stufe}>${mdInline(ueber[2].trim())}</h${stufe}>`);
      continue;
    }

    // Eine Tabelle erkennt man erst an der ZWEITEN Zeile: Die erste
    // sieht aus wie jede andere mit Strichen darin.
    if (zeile.includes('|') && i + 1 < zeilen.length && MD_TRENN.test(zeilen[i + 1])) {
      absatzZu();
      const kopf = mdZellen(zeile);
      i += 2;
      const reihen = [];
      while (i < zeilen.length && zeilen[i].includes('|') && zeilen[i].trim()) {
        reihen.push(mdZellen(zeilen[i++]));
      }
      i--;
      aus.push('<div class="tabelle"><table><thead><tr>'
        + kopf.map(z => `<th>${z}</th>`).join('')
        + '</tr></thead><tbody>'
        + reihen.map(r => '<tr>' + r.map(z => `<td>${z}</td>`).join('') + '</tr>').join('')
        + '</tbody></table></div>');
      continue;
    }

    const zitat = MD_ZITAT.exec(zeile);
    if (zitat) {
      absatzZu();
      const teile = [zitat[1]];
      while (i + 1 < zeilen.length && MD_ZITAT.test(zeilen[i + 1])) {
        teile.push(MD_ZITAT.exec(zeilen[++i])[1]);
      }
      aus.push(`<blockquote>${mdInline(teile.join(' ').trim())}</blockquote>`);
      continue;
    }

    const punkt = MD_PUNKT.exec(zeile), zahl = MD_ZAHL.exec(zeile);
    if (punkt || zahl) {
      absatzZu();
      // Die Sorte der ERSTEN Zeile bestimmt die Liste. Ein nummerierter
      // Unterpunkt unter einer Aufzaehlung bleibt derselbe Block --
      // sonst zerfaellt die Liste in drei, sobald jemand mischt.
      const geordnet = !!zahl;
      const grund = einzug(zeile);
      const punkte = [];
      while (i < zeilen.length) {
        const p = MD_PUNKT.exec(zeilen[i]) || MD_ZAHL.exec(zeilen[i]);
        if (!p) break;
        let roh = p[p.length - 1];
        const stufe = Math.max(0, Math.min(
          Math.floor((einzug(zeilen[i]) - grund) / STUFE_BREITE), STUFEN_TIEF));
        let haken = null;
        const kasten = MD_HAKEN.exec(roh.trim());
        if (kasten) { haken = kasten[1].toLowerCase() === 'x'; roh = kasten[2]; }
        punkte.push({ html: mdInline(roh.trim()), stufe, haken });
        i++;
      }
      i--;
      aus.push(listeHtml(punkte, geordnet));
      continue;
    }

    absatz.push(zeile.trim());
  }
  absatzZu();
  return aus.join('');
}

/* Wie gross ist die Datei -- in etwas, das man vorlesen koennte. */
function menge(bytes) {
  const b = Number(bytes) || 0;
  if (!b) return '';
  if (b < 1024) return b + ' Bytes';
  if (b < 1024 * 1024) return Math.round(b / 1024) + ' KB';
  return (b / (1024 * 1024)).toFixed(1).replace('.', ',') + ' MB';
}

let blattJetzt = '';

const VORSCHAU_OK = /^https:\/\/test\.tech-artist\.de\/(vorschau|offen)\/[a-z0-9-]+\/$/;

function blattZeigen(m) {
  const el = document.getElementById('blatt');
  const kennung = String(m.kennung || '');
  if (!kennung) return;
  const sorte = String(m.sorte || 'markdown');
  const text = el.querySelector('.text');
  const rahmen = el.querySelector('.rahmen');
  const laden = el.querySelector('.laden');

  el.querySelector('.titel').textContent = String(m.titel || 'Blatt');
  blattJetzt = kennung;

  // Immer erst alles zurueck auf null. Sonst steht beim Wechsel von
  // einer Datei zu einem Text noch der Download-Knopf da und laedt das
  // Vorige herunter -- ein Knopf, der etwas anderes tut, als daneben
  // steht.
  text.innerHTML = '';
  rahmen.hidden = true;
  rahmen.removeAttribute('src');
  const vrahmen = el.querySelector('.vorschaurahmen');
  vrahmen.hidden = true;
  vrahmen.removeAttribute('src');
  const wraum = el.querySelector('.werkraumrahmen');
  wraum.hidden = true;
  wraum.removeAttribute('src');
  laden.hidden = true;
  laden.removeAttribute('href');
  laden.removeAttribute('target');
  laden.removeAttribute('rel');
  laden.setAttribute('download', '');
  laden.textContent = 'Herunterladen';
  const weiter = el.querySelector('.weiterbauen');
  weiter.hidden = true;
  weiter.disabled = false;
  weiter.textContent = 'Im Werkraum weiterbauen';

  if (sorte === 'markdown') {
    el.querySelector('.dazu').textContent = '';
    text.innerHTML = markdown(m.inhalt);
    text.scrollTop = 0;
  } else if (sorte === 'html') {
    el.querySelector('.dazu').textContent = 'Bericht';
    // Nur ein Pfad auf DIESEN Server. Eine fremde Adresse in diesem
    // Rahmen waere eine fremde Seite mit unserem Aussehen -- der Draht
    // ist authentifiziert, aber was ueber ihn kommt, ist Modellausgabe.
    const adresse = String(m.adresse || '');
    if (!adresse.startsWith('/blatt/')) { blattZu(); return; }
    rahmen.src = adresse;
    rahmen.hidden = false;
    // Berichte mit Diagramm oder Tabelle: Zahlen an den Werkmeister
    // geben (06.12.2026). Die Zahlen hat der Server, wir schicken nur die
    // Kennung.
    if (m.weiterbauen) {
      weiter.hidden = false;
      weiter.onclick = () => weiterbauen(kennung, weiter);
    }
  } else if (sorte === 'datei') {
    const name = String(m.datei || 'datei');
    const gross = menge(m.bytes);
    el.querySelector('.dazu').textContent = gross ? `${name} · ${gross}` : name;
    const adresse = String(m.adresse || '');
    if (!adresse.startsWith('/blatt/')) { blattZu(); return; }
    laden.href = adresse;
    laden.setAttribute('download', name);
    laden.hidden = false;
    // Ein PDF liesse sich rahmen -- aber nicht in einem sandbox-iframe
    // ohne Skripte, denn Chromes eigener Betrachter ist selbst eine
    // Anwendung. Also ehrlich: ein Satz und ein Knopf.
    // Ein Bild zeigen wir gleich -- ein <img> fuehrt nichts aus, und
    // die Adresse ist dieselbe wie die zum Herunterladen.
    const bild = BILD_ENDUNG.test(name)
      ? `<img class="vorschau" alt="" src="${attr(adresse)}">` : '';
    text.innerHTML = bild + `<p>Diese Datei liegt für dich bereit. `
      + `<strong>${sicher(name)}</strong>${gross ? ' · ' + sicher(gross) : ''}</p>`
      + `<p>Du findest sie auch später oben unter „Ablage“.</p>`;
    // Die Liste nachziehen, damit sie dort sofort steht.
    setTimeout(dateienLaden, 300);
  } else if (sorte === 'werkraum') {
    // Ein Werkstueck aus dem Werkraum (sarvis/werkzeuge/werkraum.py). Nur
    // der signierte Eintritt dort, keine andere Adresse.
    const adresse = String(m.adresse || '');
    if (!WERKRAUM_OK.test(adresse)) { blattZu(); return; }
    el.querySelector('.dazu').textContent = 'Werkraum';
    laden.href = adresse;
    laden.removeAttribute('download');
    laden.target = '_blank';
    laden.rel = 'noopener';
    laden.textContent = 'Groß öffnen';
    laden.hidden = false;
    wraum.src = adresse;
    wraum.hidden = false;
  } else if (sorte === 'seite') {
    // Eine Webseiten-Vorschau (werkzeuge/vorschau.py). Nicht gerahmt --
    // der Rahmen laesst keine Skripte zu, und eine React-Seite ohne
    // Skripte ist weiss. Also ein Knopf, der sie in einem neuen Tab
    // oeffnet. Nur unsere beiden Vorschau-Orte, keine fremde Adresse.
    const adresse = String(m.adresse || '');
    if (!VORSCHAU_OK.test(adresse)) { blattZu(); return; }
    el.querySelector('.dazu').textContent = 'Webseite';
    laden.href = adresse;
    laden.removeAttribute('download');
    laden.target = '_blank';
    laden.rel = 'noopener';
    laden.textContent = 'Im Browser öffnen';
    laden.hidden = false;
    // Die Seite selbst, eingebettet. Der Knopf daneben bleibt fuer den
    // grossen Tab -- und fuer /vorschau/ mit Passwort, falls der Browser
    // die Anmeldung im Rahmen nicht anbietet.
    const vrahmen = el.querySelector('.vorschaurahmen');
    vrahmen.src = adresse;
    vrahmen.hidden = false;
  } else {
    // Unbekannte Sorte: still ueberspringen, wie ueberall am Draht.
    return;
  }

  el.hidden = false;
  clearTimeout(el._uhr);
  const sek = Number(m.sekunden) || 0;
  if (sek > 0) el._uhr = setTimeout(() => blattWeg(kennung), sek * 1000);
  panelMerken(m);   // Reiter in der Arbeitsfläche (Dateiende)
}

async function weiterbauen(kennung, knopf) {
  knopf.disabled = true;
  knopf.textContent = 'Geht an den Werkmeister …';
  let r, a = {};
  try {
    r = await fetch('/blatt/weiterbauen', { method: 'POST', cache: 'no-store',
      headers: mitSchluessel({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ schluessel: kennung }) });
    a = await r.json();
  } catch { r = null; }
  if (!r || !r.ok) {
    knopf.disabled = false;
    knopf.textContent = 'Im Werkraum weiterbauen';
    hinweis((a && a.fehler) || 'Der Werkraum ist gerade nicht erreichbar.');
    return;
  }
  // Das Werkstueck kommt gleich als eigenes Blatt (sorte werkraum).
  knopf.textContent = 'Werkmeister baut';
}

function blattWeg(kennung) {
  // Nur zumachen, wenn das gemeinte Blatt auch das offene ist. Sonst
  // reisst eine abgelaufene Uhr das Blatt weg, das inzwischen ein
  // anderes ist.
  if (kennung && blattJetzt && kennung !== blattJetzt) return;
  blattZu();
}

function blattZu() {
  const el = document.getElementById('blatt');
  clearTimeout(el._uhr);
  el.hidden = true;
  blattJetzt = '';
  // Die Quelle wirklich loesen und nicht nur verstecken: Ein
  // verborgener Rahmen laedt sonst weiter und haelt die Seite im
  // Speicher. Dieselbe Ueberlegung wie beim Radio.
  const rahmen = el.querySelector('.rahmen');
  rahmen.hidden = true;
  rahmen.removeAttribute('src');
  const vrahmen = el.querySelector('.vorschaurahmen');
  vrahmen.hidden = true;
  vrahmen.removeAttribute('src');
  const wraum = el.querySelector('.werkraumrahmen');
  wraum.hidden = true;
  wraum.removeAttribute('src');
  el.querySelector('.text').innerHTML = '';
}

// Der Werkraum: nur der signierte Eintritt, sonst nichts (seit 25.11.2026).
const WERKRAUM_OK = /^https:\/\/werkraum\.tech-artist\.de\/eintritt\?[A-Za-z0-9=&._%-]+$/;


function hintergrundZeigen() {
  const kasten = document.getElementById('hintergrund');
  const leiste = document.getElementById('hgleiste');
  if (!S.hintergrund.length && !S.hgFertig) {
    kasten.classList.remove('an'); leiste.hidden = true; return;
  }
  // Dieselbe Auskunft schmal über der Eingabe -- in der Verlaufsansicht
  // ist die Bühne mit ihrer Ecke nicht zu sehen.
  const zahl = Math.max(S.hgGesamt, S.hintergrund.length);
  leiste.hidden = false;
  // Die Farbe steht in index.html (#hgleiste, .fertig) -- dort passt
  // sie sich dem hellen und dunklen Erscheinungsbild an.
  leiste.classList.toggle('fertig', S.hgFertig);
  leiste.textContent = S.hgFertig ? 'Im Hintergrund: fertig'
    : `Im Hintergrund${zahl > 1 ? ' · ' + zahl : ''}: ${S.hintergrund.join(' · ')}`;
  kasten.classList.add('an');
  // Die WIRKLICHE Zahl, nicht die der angezeigten Zeilen.
  const gesamt = Math.max(S.hgGesamt, S.hintergrund.length);
  const farbe = S.hgFertig ? [120, 226, 140]
    : (S.hgSeit < 90 ? [255, 104, 104] : [255, 176, 72]);
  kasten.style.color = rgb(farbe, 0.95);
  kasten.innerHTML = `<div class="kopf">im Hintergrund${gesamt > 1 ? ' · ' + gesamt : ''}</div>`
    + S.hintergrund.slice(0, 3).map(z => `<div class="zeile">${sicher(z)}</div>`).join('');
}

// =====================================================================
// Die Leitung
// =====================================================================
let draht = null, schluessel = localStorage.getItem('sarvis-schluessel') || '';
let wiederIn = 1000;

function lage(text, an) {
  document.getElementById('lage').textContent = text;
  document.getElementById('ampel').classList.toggle('an', !!an);
  document.getElementById('reden').disabled = !an;
  S.verbunden = !!an;
  const fern = document.getElementById('fernsicht');
  if (fern) fern.disabled = !an;
  // Verbindung weg heißt: Es kommen keine Bilder mehr, und ein Klick
  // ginge ins Leere. Den Live-Betrieb DANN weiterlaufen zu lassen wäre
  // die schlimmste Variante -- ein stehendes Bild, das noch aussieht,
  // als wäre es live. Der Server hat unterdessen ohnehin abgeschaltet
  // (server.py ruft fernsicht.weg beim Verbindungsende).
  //
  // `live` steht weiter unten und ist hier trotzdem gültig: lage() wird
  // erst aus verbinden() heraus gerufen, und das steht am Dateiende.
  if (!an && live) fernsichtAus(true);
}

function verbinden() {
  const wo = (location.protocol === 'https:' ? 'wss://' : 'ws://')
    + location.host + '/draht';
  lage('verbindet …', false);
  bereit = false;
  draht = new WebSocket(wo);

  draht.onopen = () => draht.send(JSON.stringify({
    schluessel,
    // Nur ein Geraet mit grossem Bildschirm bekommt Browser-Fragen.
    kann_browser: window.innerWidth >= 900,
    // Was diese Oberfläche über das Anzeigen hinaus kann. `kann_rechner`
    // fehlt hier mit Absicht -- ein Browser darf keine Programme starten.
    // Ein Audio-Element für einen Radiostream hat er sehr wohl, und
    // Sarvis fragt danach, bevor er einen Sender losschickt.
    kann: ['kann_radio', 'kann_ablage_zeigen'],
  }));

  draht.onmessage = e => {
    let m; try { m = JSON.parse(e.data); } catch { return; }
    empfangen(m);
  };

  draht.onclose = ev => {
    if (ev.code === 4401) {          // Schlüssel gilt nicht
      localStorage.removeItem('sarvis-schluessel');
      document.getElementById('torhinweis').textContent =
        'Dieser Schlüssel gilt nicht. Leg auf dem Server ein Gerät an.';
      document.getElementById('tor').classList.remove('weg');
      lage('kein Zugang', false);
      return;
    }
    bereit = false;
    lage('getrennt', false);
    setTimeout(verbinden, wiederIn);
    wiederIn = Math.min(wiederIn * 1.6, 20000);   // nicht im Kreis hämmern
  };
}

function empfangen(m) {
  switch (m.art) {
    case 'willkommen':
      wiederIn = 1000;
      bereit = true;
      lage('verbunden', true);
      warteschlangeLeeren();
      document.getElementById('geraet').textContent = m.geraet || '';
      document.getElementById('tor').classList.add('weg');
      localStorage.setItem('sarvis-schluessel', schluessel);
      // Nach jeder (Wieder-)Verbindung den Verlauf neu holen: Was kam,
      // während die Leitung weg war, steht nur auf dem Server.
      F.geladen = '';
      dateienLaden();
      geteiltAbholen();
      blattAusAdresse();
      pushStand();
      hsNachVerbinden();
      break;
    case 'faeden':   faedenZeigen(m); break;
    case 'eintrag':  eintragZeigen(m); break;
    // Ablage mit Ordnern (07.12.2026): neu holen bzw. Sarvis führt hin.
    case 'ablage_geaendert': ablageGeaendert(); break;
    // Handschrift (07.12.2026): Karte mit Vorschlägen.
    case 'handschrift': hsKarte(m); break;
    case 'befehl':
      if (m.befehl === 'ablage_zeigen') ablageZeigen(m);
      break;
    case 'zustand':
      if (m.strom) break;            // gehört einem Vorgang, nicht dem Ring
      liveZustand(m.zustand);
      if (m.zustand !== S.zustand) {
        S.zustand = m.zustand;
        if (m.zustand === 'hoert') {
          S.verlauf.fill(0);
          S.untertitel = ''; zeigeUntertitel();
        }
      }
      break;
    case 'pegel':
      // Solange wir selbst aufnehmen, gilt UNSER Pegel. Der Server
      // kennt ihn nicht -- das Mikrofon steht hier. Ohne diese
      // Bedingung überschreibt eine Meldung von dort den Ausschlag,
      // und der Ring steht still, während man redet.
      if (!nimmtAuf) S.pegel = Math.max(0, Math.min(1, Number(m.pegel) || 0));
      break;
    case 'sprache_stand':
      // Antwort auf sprache_ende. Die Web-Oberfläche schickt lange
      // Aufnahmen in einem Zug -- fehlt etwas, sagt sie es wenigstens.
      if (m.ok === false) {
        S.zustand = 'ruhig'; S.wer = 'sarvis'; S.hervor = 4;
        S.untertitel = 'Die Sprachnachricht kam unvollständig an. '
          + 'Bitte noch einmal aufnehmen.';
        zeigeUntertitel();
      }
      break;
    case 'untertitel':
      if (m.strom) break;
      S.untertitel = m.text || ''; S.wer = m.wer || 'sarvis'; S.hervor = 4;
      zeigeUntertitel();
      if (m.wer === 'sarvis') liveText(m.text || '');
      break;
    case 'nachhoeren':
      S.nachhoeren = Number(m.sekunden) || 0;
      S.nachhoerenGanz = Math.max(0.1, S.nachhoeren);
      break;
    case 'werkzeug':
      if (m.aktiv) S.glut.set(m.name, 1.0);
      break;
    case 'freigabe':
      // Leerer Text heisst: nichts steht mehr frei. Der Server schickt
      // ihn bei jeder Aenderung neu -- die Minutenzahl IM Text friert
      // also nur ein, wenn nichts passiert, und dann laeuft ohnehin
      // der Rest darunter ab.
      S.freigabe = m.text || '';
      S.freigabeRest = Number(m.sekunden) || 0;
      break;
    case 'hintergrund':
      S.hintergrund = m.zeilen || [];
      S.hgGesamt = Number(m.gesamt) || S.hintergrund.length;
      S.hgSeit = Number(m.seit) || 0;
      S.hgFertig = !!m.fertig;
      hintergrundZeigen();
      break;
    // Nicht oeffnen, sondern anbieten -- siehe seiteZeigen().
    case 'blatt':      blattZeigen(m); break;
    case 'blatt_weg':  blattWeg(m.kennung); break;
    case 'browser':    seiteZeigen(m.adresse); break;
    case 'web_bild':   blickZeigen(m); break;
    // Der Bildstrom. Kommt nur, solange wir ihn angefordert haben --
    // der Server schickt ihn an niemanden sonst.
    case 'schirm':     schirmBild(m); break;
    // Der Server hat abgeschaltet: Browser zu, Ruhezeit abgelaufen,
    // oder er konnte gar nicht erst anfangen. Immer ein Grund, den
    // Schalter zurückzulegen -- sonst behauptet er "läuft".
    case 'schirm_aus': fernsichtAus(true); break;
    case 'browser_zu': seiteZu(); break;
    case 'ton':        tonSpielen(m); break;
    case 'ton_stopp':  tonStopp(m.runde); break;
    // Radio: nicht der Ton selbst, nur die Adresse. Siehe radioAn().
    case 'radio':      radioAn(m); break;
    case 'radio_aus':  radioAus(); break;
    case 'horchen':
      // Während Sarvis redet oder eine Rückfrage läuft, braucht er den
      // Strom nicht. Ohne dieses Wort sendet die Oberfläche weiter, der
      // Rückstand läuft auf, und am Ende wirft der Deckel echte Sprache
      // weg -- ausgerechnet die, die nach dem Reden kommt.
      horchPause = !m.an;
      break;
  }
}

function zeigeUntertitel() {
  const el = document.getElementById('untertitel');
  el.textContent = S.untertitel;
  el.style.color = S.wer === 'du' ? 'rgba(232,241,253,.94)'
    : rgb(FARBEN[S.zustand] || FARBEN.ruhig, 0.92);
}

// Getippte Zeilen und Antwort-Knöpfe gehen NICHT mehr verloren, wenn die
// Leitung gerade weg ist. Vorher warf senden() sie stumm weg, während die
// Oberfläche sie schon als gesagt anzeigte. Gemessen 13.11.2026: Sascha
// tippt "ja" auf eine Rückfrage, das Handy hatte nach dem Aufwachen noch
// keine Verbindung, der Server sah nichts, die Frage lief ab ("Ich habe
// keine Antwort bekommen"). Zurufe warten jetzt bis zum nächsten
// 'willkommen' und gehen dann raus -- aber nur, wenn sie frisch sind.
let bereit = false;                 // erst nach 'willkommen' wirklich drin
const wartet = [];                  // {o, zeit}
const WARTET_HOECHSTENS = 90000;    // ältere Zurufe wären nicht mehr gemeint

function senden(o) {
  if (bereit && draht && draht.readyState === 1) {
    draht.send(JSON.stringify(o));
    return;
  }
  if (o.art === 'zuruf' || o.art === 'formular_antwort') {
    wartet.push({ o, zeit: Date.now() });
    // Steht die Leitung gar nicht, sofort neu verbinden statt auf den
    // nächsten Wiederholversuch zu warten.
    if (!draht || draht.readyState > 1) frischVerbinden();
  }
}

function warteschlangeLeeren() {
  const jetzt = Date.now();
  while (wartet.length) {
    const { o, zeit } = wartet.shift();
    if (jetzt - zeit <= WARTET_HOECHSTENS) draht.send(JSON.stringify(o));
  }
}

// Alte Leitung abhängen und sofort neu aufbauen. Das alte onclose darf
// danach nichts mehr anstoßen, sonst verbinden wir doppelt.
function frischVerbinden() {
  if (draht) {
    draht.onclose = null; draht.onmessage = null; draht.onopen = null;
    try { draht.close(); } catch {}
  }
  draht = null; bereit = false;
  wiederIn = 1000;
  verbinden();
}

// Ein Handy, das geschlafen hat, hält oft noch eine Leitung für "offen",
// die längst tot ist -- was man dann tippt, verschwindet im Nichts. Nach
// längerem Wegsein deshalb beim Zurückkommen gleich frisch verbinden.
let verstecktSeit = 0;
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { verstecktSeit = Date.now(); return; }
  if (verstecktSeit && Date.now() - verstecktSeit > 20000 && schluessel) {
    frischVerbinden();
  }
  verstecktSeit = 0;
});

// =====================================================================
// Ton: hin und zurück
// =====================================================================
let hoerer = null, quelle = null, knoten = null, gesammelt = [], nimmtAuf = false;
// Wie viele Werte davon der Vorlauf beisteuert -- siehe aufnahmeStop().
let vorlaufWerte = 0;

async function aufnahmeStart() {
  if (nimmtAuf) return;
  // SOFORT abgreifen, vor getUserMedia: Was danach im Ring liegt,
  // waere schon die Zeit NACH dem Tastendruck und ueberlappte mit
  // dem, was das Aufnahmemikrofon gleich selbst hoert.
  const vorn = vorlaufNehmen();
  vorlaufWerte = vorn.reduce((n, a) => n + a.length, 0);
  try {
    if (!hoerer) {
      // 16 kHz direkt anfordern -- dann muss nichts umgetastet werden,
      // und Whisper bekommt genau das, was es erwartet.
      hoerer = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    }
    if (hoerer.state === 'suspended') await hoerer.resume();
    const gewaehlt = localStorage.getItem('sarvis-mikro') || '';
    const strom = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(gewaehlt ? { deviceId: { exact: gewaehlt } } : {}),
        // Der Echo-Filter auf dem Server vergleicht TEXT, keine Wellen.
        // Was hier nicht unterdrückt wird, hört Sarvis von sich selbst.
        echoCancellation: true, noiseSuppression: true,
        // Aus: Die Weckwort-Schwelle ist ein absoluter Pegel und wird
        // von einer Verstärkungsautomatik wertlos gemacht.
        autoGainControl: false,
      },
    });
    quelle = hoerer.createMediaStreamSource(strom);
    knoten = hoerer.createScriptProcessor(2048, 1, 1);
    // Der Vorlauf steht VOR dem, was jetzt aufgenommen wird. Zwischen
    // beiden bleibt die Anlaufzeit des Mikrofons als Luecke stehen --
    // die ist nicht zurueckzuholen, solange die Aufnahme ein eigenes
    // Mikrofon oeffnet. Ein fehlendes Phonem verkraftet Whisper besser
    // als ein doppeltes, deshalb lieber die Luecke als ein Ueberlapp.
    gesammelt = vorn;
    knoten.onaudioprocess = e => {
      const d = e.inputBuffer.getChannelData(0);
      gesammelt.push(new Float32Array(d));
      let summe = 0; for (let i = 0; i < d.length; i++) summe += d[i] * d[i];
      S.pegel = Math.min(1, Math.pow(Math.sqrt(summe / d.length) / 0.14, 0.6));
    };
    quelle.connect(knoten); knoten.connect(hoerer.destination);
    // Wer zu reden anfängt, während Sarvis noch spricht, unterbricht
    // ihn -- und zwar SOFORT hier, ohne auf den Server zu warten. Der
    // schickt sein ton_stopp gleich hinterher; bis das ankommt, hätte
    // man sich sonst selbst zugehört.
    tonStopp(null);
    nimmtAuf = true;
    S.zustand = 'hoert';
    mikrofoneListen();      // jetzt gibt es auch Namen
  } catch (e) {
    lage('kein Mikrofon', S.verbunden);
  }
}

function aufnahmeStop() {
  if (!nimmtAuf) return;
  nimmtAuf = false; S.pegel = 0;
  try { quelle.disconnect(); knoten.disconnect(); } catch {}
  quelle.mediaStream && quelle.mediaStream.getTracks().forEach(t => t.stop());

  const gesamt = gesammelt.reduce((n, a) => n + a.length, 0);
  // Gemessen wird, was WIRKLICH gedrueckt wurde -- ohne den Vorlauf.
  // Sonst hebt er die Schwelle des Servers (0,4 s) aus: Ein
  // versehentliches Antippen kaeme mit 300 ms geschenkter Zeit
  // darueber und ginge als Aufnahme durch.
  if (gesamt - vorlaufWerte < 16000 * 0.4) { S.zustand = 'ruhig'; return; }

  const alles = new Int16Array(gesamt);
  let i = 0, spitze = 0;
  for (const stueck of gesammelt)
    for (let j = 0; j < stueck.length; j++) {
      const w = stueck[j];
      if (Math.abs(w) > spitze) spitze = Math.abs(w);
      alles[i++] = Math.max(-32768, Math.min(32767, w * 32768));
    }
  gesammelt = [];

  /* Es NICHT stillschweigend hinschicken, wenn nichts drin ist.
   *
   * Genau das ist passiert: 60 Sekunden Aufnahme kamen beim Server an,
   * Whisper war nach einer Zehntelsekunde fertig und verstand nichts,
   * und auf dem Bildschirm stand -- gar nichts. Man drückt dann fester
   * und länger, statt nachzusehen, ob das richtige Mikrofon anliegt.
   *
   * Die Schwelle ist bewusst niedrig: 0,01 trennt "gar kein Signal"
   * von "leise gesprochen". Wer bei 0,02 flüstert, soll durchkommen. */
  if (spitze < 0.01) {
    S.zustand = 'ruhig';
    S.wer = 'sarvis'; S.hervor = 4;
    S.untertitel = 'Da kam kein Ton an. Ist das richtige Mikrofon '
      + 'ausgewählt und nicht stummgeschaltet?';
    zeigeUntertitel();
    return;
  }
  /* Lange Aufnahmen in Stücken: Eine einzelne Nachricht darf
   * höchstens 16 MB groß sein (gut sechs Minuten). In Stücken zu je
   * 20 Sekunden gibt es keine Grenze, die man im Alltag trifft. */
  const STUECK = 16000 * 20;
  if (alles.length <= STUECK) {
    senden({ art: 'sprache', rate: 16000, daten: alsBase64(alles.buffer) });
  } else {
    const kennung = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
    let nr = 0;
    for (let a = 0; a < alles.length; a += STUECK, nr++)
      senden({ art: 'sprache_teil', kennung, nr, rate: 16000,
               daten: alsBase64(alles.slice(a, a + STUECK).buffer) });
    senden({ art: 'sprache_ende', kennung, stuecke: nr });
  }
  S.zustand = 'denkt';
  S.untertitel = ''; zeigeUntertitel();
}

function alsBase64(puffer) {
  const b = new Uint8Array(puffer);
  let s = '';
  for (let i = 0; i < b.length; i += 8192)
    s += String.fromCharCode.apply(null, b.subarray(i, i + 8192));
  return btoa(s);
}

let tonZeit = 0, tonRunde = -1;
const laufendeToene = new Set();

/* Sofort still -- der Gegenpart zum Abbruch auf dem Server.
 *
 * Reinreden ist bei Sarvis ausdrücklich erlaubt ("Wer einen Assistenten
 * nicht unterbrechen kann, wartet jedes Mal eine falsche Antwort zu Ende
 * ab"). Lokal genügte dafür ein sd.stop(): Wenn es zurückkehrt, ist es
 * still. Über Netz gibt es diese Garantie nicht -- der Server kann nur
 * ein Kommando absetzen, und was hier schon im AudioContext eingeplant
 * ist, läuft ohne dieses Zutun weiter.
 *
 * Deshalb zweierlei: alle eingeplanten Quellen abbrechen UND die Runde
 * hochsetzen, damit ein Satz, der beim Abbruch schon unterwegs war,
 * beim Eintreffen verworfen wird. */
function tonStopp(runde) {
  if (runde != null) tonRunde = Math.max(tonRunde, runde);
  laufendeToene.forEach(q => { try { q.stop(); } catch {} });
  laufendeToene.clear();
  tonZeit = hoerer ? hoerer.currentTime : 0;
  // Sarvis ist still -- also darf das Radio sofort wieder laut werden.
  // Auf den eingeplanten Zeitpunkt zu warten hieße, dass es nach einer
  // Unterbrechung noch sekundenlang leise bliebe, ohne dass jemand redet.
  radioLauter(0);
}

function tonSpielen(m) {
  if (!hoerer) hoerer = new (window.AudioContext || window.webkitAudioContext)();
  // Was aus einer alten Runde stammt, ist ungültig -- der Abbruch kann
  // schon unterwegs gewesen sein, als dieser Satz losgeschickt wurde.
  if (m.runde != null && m.runde < tonRunde) return;
  if (m.runde != null) tonRunde = m.runde;
  const roh = atob(m.daten || '');
  const zahlen = new Int16Array(roh.length / 2);
  for (let i = 0; i < zahlen.length; i++)
    zahlen[i] = (roh.charCodeAt(i * 2) | (roh.charCodeAt(i * 2 + 1) << 8)) << 16 >> 16;
  const puffer = hoerer.createBuffer(1, zahlen.length, m.rate || 22050);
  const ziel = puffer.getChannelData(0);
  for (let i = 0; i < zahlen.length; i++) ziel[i] = zahlen[i] / 32768;
  const q = hoerer.createBufferSource();
  q.buffer = puffer; q.connect(hoerer.destination);
  // Nahtlos anhängen, damit zwischen zwei Sätzen keine Lücke entsteht.
  tonZeit = Math.max(tonZeit, hoerer.currentTime);
  q.start(tonZeit); tonZeit += puffer.duration;
  laufendeToene.add(q);
  q.onended = () => laufendeToene.delete(q);
  // Das Radio duckt sich, solange gesprochen wird. Wann das ist, steht
  // genau hier und nirgends sonst: Der Server sagt nicht, wann er zu
  // reden aufhört -- er schickt Ton, und wie lange der dauert, weiß nur,
  // wer ihn eingeplant hat.
  radioDucken(tonZeit - hoerer.currentTime);
}

// =====================================================================
// Radio: der Ton, den nicht Sarvis macht
// =====================================================================
/* Ein Radiostream kommt NICHT über den Draht. Der Server schickt nur die
 * Adresse (`radio`), und das Audio-Element holt sich den Sender direkt.
 * Alles andere hieße: Der Server lädt stundenlang Musik herunter, um sie
 * unverändert weiterzureichen.
 *
 * Bewusst ein <audio> und kein AudioContext-Knoten. Der Kontext hier ist
 * mit 16 kHz für die Aufnahme angefordert; ein Sender in 44,1 kHz müsste
 * dafür umgetastet werden, und ein <audio> kann außerdem puffern,
 * nachladen und eine abgerissene Verbindung überstehen.
 *
 * Getrennt von der Sprachwiedergabe -- das ist der eigentliche Punkt.
 * Sarvis soll ÜBER das Radio reden können, nicht statt seiner. Also
 * leiser drehen, solange Ton ankommt, und danach wieder auf. Abwürgen
 * wäre einfacher und falsch: Wer nach der Uhrzeit fragt, will nicht,
 * dass die Musik aus ist. */
let radio = null, radioSoll = 1.0, radioHeben = null, radioBlende = null;
const RADIO_LEISE = 0.15;
const RADIO_ZUGABE = 0.35;   // Sekunden, bis wieder aufgedreht wird

function radioAn(m) {
  const url = String(m.url || '');
  if (!url) return;
  if (!radio) {
    radio = new Audio();
    radio.preload = 'none';
    // Kein crossOrigin: Wir lesen die Daten nicht, wir spielen sie nur
    // ab. Mit crossOrigin verlangte der Browser CORS-Kopfzeilen, die die
    // wenigsten Sender schicken -- und dann liefe gar nichts.
  }
  radio.src = url;
  radio.volume = laufendeToene.size ? RADIO_LEISE : radioSoll;
  radio.play().catch(() => {
    /* Autoplay-Sperre: Ohne eine Geste des Nutzers auf DIESER Seite gibt
     * der Browser keinen Ton frei. Das ist kein Fehler, den man melden
     * müsste -- es ist einer, den man nachholt. */
    const nachholen = () => radio && radio.play().catch(() => {});
    addEventListener('pointerdown', nachholen, { once: true });
    addEventListener('keydown', nachholen, { once: true });
  });
}

function radioAus() {
  clearTimeout(radioHeben);
  clearInterval(radioBlende);
  if (!radio) return;
  try { radio.pause(); } catch {}
  // src leeren und neu laden: Sonst zieht der Browser den Stream im
  // Hintergrund weiter -- unhörbar, aber Tag und Nacht.
  radio.removeAttribute('src');
  try { radio.load(); } catch {}
}

/* Leiser, solange geredet wird -- und von selbst wieder lauter.
 *
 * `sekunden` ist, wie lange der eingeplante Ton noch dauert. Ein Timer
 * und keine Rückmeldung des Servers: Der weiß gar nicht, wann sein Satz
 * hier verklungen ist. Kommt der nächste Satz früher, schiebt er den
 * Termin einfach weiter. */
function radioDucken(sekunden) {
  if (!radio || radio.paused) return;
  radioBlenden(RADIO_LEISE);
  clearTimeout(radioHeben);
  radioHeben = setTimeout(() => radioBlenden(radioSoll),
    (Math.max(0, sekunden) + RADIO_ZUGABE) * 1000);
}

function radioLauter(verzoegerung) {
  clearTimeout(radioHeben);
  if (!radio || radio.paused) return;
  radioHeben = setTimeout(() => radioBlenden(radioSoll), verzoegerung * 1000);
}

/* Über 200 ms blenden statt springen. Ein Sprung klingt nach Störung;
 * ein Übergang klingt nach Absicht. HTMLMediaElement.volume kann keine
 * Rampe, also von Hand in Schritten. */
function radioBlenden(ziel) {
  clearInterval(radioBlende);
  if (!radio) return;
  const schritte = 8, von = radio.volume, weg = ziel - von;
  let i = 0;
  radioBlende = setInterval(() => {
    i++;
    if (!radio) { clearInterval(radioBlende); return; }
    radio.volume = Math.max(0, Math.min(1, von + weg * (i / schritte)));
    if (i >= schritte) clearInterval(radioBlende);
  }, 25);
}

// =====================================================================
// Mithören: „Hey Sarvis" ohne Tastendruck
// =====================================================================
/* Das Mikrofon bleibt offen, und was es hört, geht blockweise zum
 * Server. Dort läuft dieselbe Erkennung wie früher lokal: erst der
 * Sprach-Erkenner (billig, auf der CPU), und nur wenn wirklich jemand
 * redet, Whisper.
 *
 * Was hier NICHT passiert, ist die Erkennung selbst. Die Schwellen sind
 * mühsam vermessen (sarvis 1,00 · jarvis 0,83 · service 0,62), und sie
 * gehören an EINE Stelle — nicht in jede Oberfläche einzeln, wo sie
 * dreimal auseinanderlaufen.
 *
 * Gebündelt wird auf etwa eine Viertelsekunde. Einzeln zu senden wären
 * acht Nachrichten je Sekunde, nur für Rahmen-Overhead; länger zu
 * sammeln würde das Weckwort träge machen. */
let horchQuelle = null, horchKnoten = null, horcht = false;
let horchPuffer = [], horchPause = false;
const HORCH_BUENDEL = 4096;   // ≈ 256 ms bei 16 kHz

/* Der Vorlauf -- die letzten Millisekunden VOR dem Tastendruck.
 *
 * Menschen druecken die Sprechtaste eine Silbe zu spaet, und
 * aufnahmeStart() oeffnet danach erst das Mikrofon. Beides zusammen
 * frisst regelmaessig das erste Wort. DRAHT.md verlangt deshalb einen
 * Ringpuffer, aus dem beim Loslassen die Zeit davor mitgeht.
 *
 * Gespeist wird er aus dem Mithoer-Strom, weil DER schon laeuft: Ein
 * eigenes Mikrofon nur fuer den Vorlauf hiesse, es dauerhaft offen zu
 * halten -- die Lampe im Tab an, ohne dass jemand zuhoert. Ohne
 * Mithoeren gibt es also keinen Vorlauf; das ist der ehrliche Preis
 * und kein Fehler.
 *
 * Gefuellt wird nur, wenn ohnehin gesendet wuerde -- nicht waehrend
 * horchPause. Sonst stuende Sarvis' eigene Stimme im Vorlauf, und der
 * Echo-Filter auf dem Server vergleicht Text: Er merkt es erst,
 * nachdem Whisper es als Frage des Nutzers gelesen hat. */
const VORLAUF_WERTE = 4800;   // 300 ms bei 16 kHz
let vorlauf = [];

function vorlaufSchieben(block) {
  vorlauf.push(block);
  let summe = vorlauf.reduce((n, a) => n + a.length, 0);
  // Vorn abwerfen, bis es wieder passt. Ein angebrochener Block wird
  // beschnitten statt ganz verworfen -- sonst schwankt der Vorlauf
  // zwischen 170 und 300 ms, je nachdem, wann die Taste faellt.
  while (vorlauf.length > 1 && summe - vorlauf[0].length >= VORLAUF_WERTE) {
    summe -= vorlauf.shift().length;
  }
  if (summe > VORLAUF_WERTE) {
    vorlauf[0] = vorlauf[0].subarray(summe - VORLAUF_WERTE);
  }
}

// Nimmt den Vorlauf heraus und leert ihn -- zweimal dasselbe Stueck
// waere ein Echo im eigenen Satz.
function vorlaufNehmen() {
  const s = vorlauf; vorlauf = [];
  return s;
}

async function horchenStart() {
  if (horcht) return;
  try {
    if (!hoerer) hoerer = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    if (hoerer.state === 'suspended') await hoerer.resume();
    const gewaehlt = localStorage.getItem('sarvis-mikro') || '';
    const strom = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(gewaehlt ? { deviceId: { exact: gewaehlt } } : {}),
        echoCancellation: true, noiseSuppression: true, autoGainControl: false,
      },
    });
    horchQuelle = hoerer.createMediaStreamSource(strom);
    horchKnoten = hoerer.createScriptProcessor(2048, 1, 1);
    horchPuffer = [];
    horchKnoten.onaudioprocess = e => {
      // Während des Push-to-talk und während Sarvis redet: nichts
      // schicken. Sonst hört er sich selbst zu, und der Rückstand
      // läuft auf.
      if (nimmtAuf || horchPause) { horchPuffer = []; return; }
      const block = new Float32Array(e.inputBuffer.getChannelData(0));
      vorlaufSchieben(block);
      horchPuffer.push(block);
      const summe = horchPuffer.reduce((n, a) => n + a.length, 0);
      if (summe < HORCH_BUENDEL) return;
      const alles = new Int16Array(summe);
      let i = 0;
      for (const st of horchPuffer)
        for (let k = 0; k < st.length; k++)
          alles[i++] = Math.max(-32768, Math.min(32767, st[k] * 32768));
      horchPuffer = [];
      senden({ art: 'strom', rate: 16000, daten: alsBase64(alles.buffer) });
    };
    horchQuelle.connect(horchKnoten);
    horchKnoten.connect(hoerer.destination);
    horcht = true;
    document.getElementById('mithoeren').classList.add('laeuft');
    mikrofoneListen();
  } catch (e) {
    document.getElementById('horchen').checked = false;
    lage('Mikrofon abgelehnt', S.verbunden);
  }
}

function horchenStop() {
  if (!horcht) return;
  horcht = false; horchPuffer = []; vorlauf = [];
  try {
    horchQuelle.disconnect(); horchKnoten.disconnect();
    horchQuelle.mediaStream.getTracks().forEach(t => t.stop());
  } catch {}
  document.getElementById('mithoeren').classList.remove('laeuft');
}

document.getElementById('horchen').addEventListener('change', e => {
  localStorage.setItem('sarvis-horchen', e.target.checked ? '1' : '');
  e.target.checked ? horchenStart() : horchenStop();
});

/* Ein Blick in Sarvis' Browser.
 *
 * Bewusst ohne Zeitablauf: Ein Bild sieht man sich an. Was von selbst verschwindet, während man
 * darauf schaut, ist ärgerlicher als eines, das man wegtippen muss. */
function blickZeigen(m) {
  const kasten = document.getElementById('blick');
  const bild = document.getElementById('blickbild');
  if (!m.daten) return;
  // Ein Standbild verdrängt den Live-Strom nicht: Wer zusieht, will
  // weiter zusehen, und das Einzelbild wäre nach einer Achtelsekunde
  // ohnehin überschrieben.
  if (live) return;
  bild.src = 'data:image/webp;base64,' + m.daten;
  bild.alt = m.titel || m.adresse || 'Seite';
  kasten.querySelector('.titel').textContent = m.titel || '(ohne Titel)';
  // Nur der Wirt, nicht die ganze Adresse: Ein Query-String mit
  // sechzig Zeichen sagt weniger als der Name der Seite.
  let ort = m.adresse || '';
  try { ort = new URL(ort).host + new URL(ort).pathname; } catch {}
  kasten.querySelector('.ort').textContent = ort.slice(0, 90);
  kasten.hidden = false;
}

document.getElementById('blattzu').addEventListener('click', blattZu);

/* Escape macht zu, was oben liegt. Erst das Blatt, dann der Blick --
   die Reihenfolge ist die der Stapelung, sonst schliesst eine Taste
   etwas im Hintergrund, waehrend vorn noch etwas steht. */
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (!document.getElementById('blatt').hidden) { blattZu(); return; }
});

document.getElementById('blickzu').addEventListener('click', () => {
  if (live) { fernsichtAus(); return; }   // Zumachen heißt hier: abschalten
  const kasten = document.getElementById('blick');
  kasten.hidden = true;
  // Das Bild wirklich freigeben. Ein 1280er WebP als data-URI hängt
  // sonst im Speicher, und bei jedem Blick kommt eines dazu.
  document.getElementById('blickbild').removeAttribute('src');
});

// =====================================================================
// Fernsicht: zusehen UND eingreifen
// =====================================================================
/* Auf dem alten Rechner war Sarvis' Browser DER Browser -- er machte
 * ihn auf, man sah hinein und klickte selbst weiter, wenn er nicht
 * weiterkam. Auf dem Server sind es zwei geworden. Das hier näht sie
 * wieder zusammen: Bilder herein ("schirm"), Klicks und Tasten hinaus.
 *
 * ANTEILE, KEINE PIXEL. Was hinausgeht, sind Zahlen zwischen 0 und 1.
 * Der Server rechnet sie mit seiner Fenstergröße in Pixel um. Andersherum
 * müsste die Oberfläche wissen, wie groß Sarvis' Fenster ist, UND ihre
 * eigene Skalierung dazurechnen -- die kennt aber nur sie, und sie
 * ändert sich bei jedem Ziehen am Fensterrand.
 *
 * NICHT AUFS HANDY. Der Schalter steht unter 700 Punkten Breite auf
 * display:none (index.html, mit Begründung). Dort führt der bessere Weg
 * über die Art `browser`: Sarvis schickt die Adresse, und die Seite geht
 * im eigenen Browser auf -- lesbar, mit richtiger Tastatur. */
let live = false;

const SONDERTASTEN = new Set(['Enter', 'Backspace', 'Tab', 'Escape', 'Delete',
  'ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown',
  'Home', 'End', 'PageUp', 'PageDown']);

/* Getippte Zeichen werden kurz gesammelt.
 *
 * Wer "Wärmepumpe" tippt, löst zehn Tastendrücke aus. Zehn Nachrichten
 * wären zehn Rahmen für zusammen zehn Zeichen -- der Draht bestünde
 * dann fast nur aus Umschlag. 60 ms sind kürzer, als ein Mensch
 * zwischen zwei Anschlägen braucht, und deshalb unbemerkt. Eine
 * Sondertaste leert den Puffer SOFORT, sonst überholte "Enter" den Text
 * davor und die Suchmaske bekäme ein leeres Feld abgeschickt. */
let tippPuffer = '', tippUhr = null;

function tippLeeren() {
  if (tippUhr) { clearTimeout(tippUhr); tippUhr = null; }
  if (!tippPuffer) return;
  senden({ art: 'taste', text: tippPuffer });
  tippPuffer = '';
}

const platz = document.querySelector('#blick .bildplatz');

function fernsichtAn() {
  if (live || !S.verbunden) return;
  live = true;
  const kasten = document.getElementById('blick');
  kasten.hidden = false;
  kasten.classList.add('live');
  kasten.querySelector('.titel').textContent = 'Sarvis’ Browser';
  kasten.querySelector('.ort').textContent =
    'Klicken, tippen und scrollen wirkt dort drüben.';
  const perle = document.getElementById('liveperle');
  perle.hidden = false; perle.classList.add('pause');
  perle.textContent = 'wartet';
  const knopf = document.getElementById('fernsicht');
  knopf.classList.add('an'); knopf.textContent = 'Mitsehen beenden';
  document.getElementById('blickzu').textContent = 'Beenden';
  senden({ art: 'schirm_an', an: true });
  platz.focus();
}

function fernsichtAus(vomServer) {
  if (!live) return;
  live = false;
  tippPuffer = '';
  if (tippUhr) { clearTimeout(tippUhr); tippUhr = null; }
  // Nur sagen, wenn WIR aufhören. Kommt das "schirm_aus" vom Server
  // (Browser zugemacht, Ruhezeit abgelaufen), wäre die Antwort darauf
  // ein Echo ins Leere.
  if (!vomServer) senden({ art: 'schirm_an', an: false });
  const kasten = document.getElementById('blick');
  kasten.classList.remove('live');
  const knopf = document.getElementById('fernsicht');
  knopf.classList.remove('an'); knopf.textContent = 'Browser mitsehen';
  document.getElementById('blickzu').textContent = 'Schließen';
  document.getElementById('liveperle').hidden = true;
  if (vomServer) {
    /* Das letzte Bild bleibt stehen, ABER es ist nicht mehr bedienbar:
     * An `live` hängt jeder Handler. Genau so herum -- wer gerade
     * hinsah, soll sehen, wo es endete, aber nicht in ein Bild klicken,
     * hinter dem keine Seite mehr steht.
     *
     * Kam nie ein Bild, ist der Grund ein anderer und die Meldung
     * auch: Sarvis hatte gar keine Seite offen. Der Kasten bleibt dann
     * trotzdem stehen -- ein Schalter, den man umlegt und bei dem
     * sichtbar nichts passiert, ist die schlechteste Antwort. */
    const hatBild = !!document.getElementById('blickbild').getAttribute('src');
    kasten.querySelector('.titel').textContent =
      hatBild ? 'Sarvis’ Browser' : 'Kein Bild';
    kasten.querySelector('.ort').textContent = hatBild
      ? 'Der Browser ist zu — das hier ist ein Standbild.'
      : 'Sarvis hat gerade keine Seite offen. Es gibt nichts mitzusehen.';
  } else {
    kasten.hidden = true;
    document.getElementById('blickbild').removeAttribute('src');
  }
}

function schirmBild(m) {
  if (!live || !m.daten) return;
  document.getElementById('blickbild').src =
    'data:image/jpeg;base64,' + m.daten;
  const perle = document.getElementById('liveperle');
  if (perle.classList.contains('pause')) {
    perle.classList.remove('pause'); perle.textContent = 'live';
  }
}

/* Wo im BILD wurde geklickt -- als Anteil.
 *
 * Nicht so einfach, wie es aussieht: Das Bild sitzt mit object-fit
 * contain im Kasten und füllt ihn fast nie ganz aus. Wer nur
 * getBoundingClientRect nimmt, rechnet die schwarzen Ränder mit und
 * trifft je nach Seitenverhältnis um bis zu hundert Punkte daneben --
 * und zwar gleichmäßig, was es besonders unangenehm macht: Es sieht
 * aus, als säßen die Knöpfe der Seite woanders, nicht als läge die
 * Rechnung falsch.
 *
 * Also der wirklich gemalte Ausschnitt: eine Skala für beide Achsen,
 * die kleinere gewinnt (das IST contain), der Rest ist Rand, und der
 * Rand liegt zu gleichen Teilen auf beiden Seiten (object-position:
 * center, gesetzt in #blick.live). */
function bildAnteil(ev) {
  const bild = document.getElementById('blickbild');
  const r = bild.getBoundingClientRect();
  const nb = bild.naturalWidth, nh = bild.naturalHeight;
  if (!nb || !nh || !r.width || !r.height) return null;
  const skal = Math.min(r.width / nb, r.height / nh);
  const bb = nb * skal, bh = nh * skal;
  const x = (ev.clientX - (r.left + (r.width - bb) / 2)) / bb;
  const y = (ev.clientY - (r.top + (r.height - bh) / 2)) / bh;
  if (x < 0 || x > 1 || y < 0 || y > 1) return null;   // auf den Rand geklickt
  const pr = platz.getBoundingClientRect();
  return { x, y, px: ev.clientX - pr.left, py: ev.clientY - pr.top };
}

/* Der Mauszeiger fehlt im Bild -- Chrome zeichnet ihn nicht mit. Ohne
 * irgendeine Rückmeldung weiß niemand, ob sein Klick angekommen ist,
 * und klickt ein zweites Mal; bei einem Absende-Knopf ist das genau
 * einmal zu viel. Also ein Ring an der Klickstelle. */
function klickringZeigen(px, py) {
  const ring = document.getElementById('klickring');
  ring.hidden = true;
  ring.style.left = px + 'px';
  ring.style.top = py + 'px';
  // Erzwungenes Neuberechnen: Sonst läuft die Animation beim zweiten
  // Klick auf dieselbe Stelle gar nicht -- der Browser sieht keine
  // Änderung und startet sie nicht neu.
  void ring.offsetWidth;
  ring.hidden = false;
}

platz.addEventListener('pointerdown', ev => {
  if (!live) return;
  const a = bildAnteil(ev);
  if (!a) return;
  ev.preventDefault();
  // Erst der Ring, dann das Senden: Die Rückmeldung soll am Finger
  // hängen und nicht an der Netzlaufzeit.
  klickringZeigen(a.px, a.py);
  platz.focus();
  senden({
    art: 'klick', x: a.x, y: a.y,
    knopf: ev.button === 2 ? 'rechts' : ev.button === 1 ? 'mitte' : 'links',
  });
});

// Das Kontextmenü des EIGENEN Browsers gehört hier nicht hin: Ein
// Rechtsklick ist für die Seite dort drüben gemeint.
platz.addEventListener('contextmenu', ev => { if (live) ev.preventDefault(); });

platz.addEventListener('wheel', ev => {
  if (!live) return;
  const a = bildAnteil(ev);
  if (!a) return;
  ev.preventDefault();
  // `hoch` zählt nach OBEN, deltaY zählt nach unten. Das Vorzeichen
  // dreht hier und nicht auf dem Server: Dort steht der Name, hier
  // steht der Browser, der es andersherum meint.
  senden({ art: 'rollen', x: a.x, y: a.y, hoch: -ev.deltaY });
}, { passive: false });

platz.addEventListener('keydown', ev => {
  if (!live) return;
  // Modifikatoren bleiben HIER. Strg+R soll diese Seite neu laden und
  // nicht die dort drüben, F12 die eigenen Werkzeuge öffnen. Wer die
  // Tastenkürzel der fremden Seite braucht, klickt sie an.
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (SONDERTASTEN.has(ev.key)) {
    ev.preventDefault();
    tippLeeren();                       // erst der Text, dann die Taste
    senden({ art: 'taste', sonder: ev.key });
    return;
  }
  if (ev.key.length !== 1) return;      // Shift, F5, CapsLock …
  ev.preventDefault();
  tippPuffer += ev.key;
  if (!tippUhr) tippUhr = setTimeout(tippLeeren, 60);
});

document.getElementById('fernsicht').addEventListener('click', () => {
  live ? fernsichtAus() : fernsichtAn();
});

// =====================================================================
// Bedienung
// =====================================================================
const reden = document.getElementById('reden');
['pointerdown'].forEach(e => reden.addEventListener(e, ev => {
  ev.preventDefault(); reden.classList.add('haelt');
  reden.setPointerCapture && reden.setPointerCapture(ev.pointerId);
  aufnahmeStart();
}));
['pointerup', 'pointercancel', 'pointerleave'].forEach(e =>
  reden.addEventListener(e, () => {
    reden.classList.remove('haelt'); aufnahmeStop();
  }));

/* Am Rechner tut die Leertaste dasselbe wie die Fläche.
 *
 * Nicht, während in Sarvis' Browser getippt wird. Sonst hieße jedes
 * Leerzeichen in "Wärmepumpe Vaillant" gleichzeitig: Aufnahme an. Die
 * Bedingung ist bewusst am FOKUS und nicht an `live` -- wer den
 * Bildstrom nur ansieht, ohne hineingeklickt zu haben, soll die
 * Leertaste behalten. */
const tipptDrueben = () =>
  document.activeElement === document.querySelector('#blick .bildplatz');

document.addEventListener('keydown', e => {
  if (e.code === 'Space' && !e.repeat && !tipptDrueben()
      && document.activeElement.tagName !== 'INPUT') {
    e.preventDefault(); reden.classList.add('haelt'); aufnahmeStart();
  }
});
document.addEventListener('keyup', e => {
  if (e.code === 'Space' && !tipptDrueben()
      && document.activeElement.tagName !== 'INPUT') {
    reden.classList.remove('haelt'); aufnahmeStop();
  }
});

document.getElementById('tippen').addEventListener('submit', e => {
  e.preventDefault();
  const feld = document.getElementById('zeile');
  const text = feld.value.trim();
  if (!text) return;
  senden({ art: 'zuruf', text });
  S.untertitel = text; S.wer = 'du'; S.hervor = 4; zeigeUntertitel();
  feld.value = '';
});

document.getElementById('anmelden').addEventListener('click', () => {
  schluessel = document.getElementById('schluessel').value.trim();
  if (!schluessel) return;
  document.getElementById('torhinweis').textContent = 'verbindet …';
  if (draht) draht.close();
  verbinden();
});
document.getElementById('schluessel').addEventListener('keydown', e => {
  if (e.key === 'Enter') document.getElementById('anmelden').click();
});

/* Welche Mikrofone es gibt.
 *
 * Die Namen bekommt man erst NACH der ersten Erlaubnis -- vorher liefert
 * der Browser leere Beschriftungen, aus Sorge, dass eine Seite Geräte
 * zum Wiedererkennen benutzt. Deshalb wird die Liste nach der ersten
 * Aufnahme noch einmal geholt. */
async function mikrofoneListen() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
  let geraete;
  try { geraete = await navigator.mediaDevices.enumerateDevices(); }
  catch { return; }
  const mikros = geraete.filter(g => g.kind === 'audioinput');
  const feld = document.getElementById('mikro');
  if (mikros.length < 2) { feld.classList.remove('zeigen'); return; }
  const gewaehlt = localStorage.getItem('sarvis-mikro') || '';
  feld.innerHTML = '<option value="">Mikrofon: Standard</option>'
    + mikros.map((m, i) =>
        `<option value="${m.deviceId}"${m.deviceId === gewaehlt ? ' selected' : ''}>`
        + `${sicher(m.label || 'Mikrofon ' + (i + 1))}</option>`).join('');
  feld.classList.add('zeigen');
}

document.getElementById('mikro').addEventListener('change', e => {
  localStorage.setItem('sarvis-mikro', e.target.value);
  // Den alten Strom fallen lassen, damit die neue Wahl beim nächsten
  // Drücken wirklich greift.
  if (hoerer) { try { hoerer.close(); } catch {} hoerer = null; }
});

// --- Los --------------------------------------------------------------
messen();
mikrofoneListen();
if (localStorage.getItem('sarvis-horchen')) {
  document.getElementById('horchen').checked = true;
  // Erst nach der Verbindung -- ohne Draht ginge das Senden ins Leere.
  setTimeout(() => { if (S.verbunden) horchenStart(); }, 1500);
}
requestAnimationFrame(schlag);
if (schluessel) { document.getElementById('tor').classList.add('weg'); verbinden(); }
// An der WURZEL registriert -- unter /dabei/ reichte er nur bis /dabei/
// und sah das Teilen aus dem Android-Menue nie (POST /teilen).
if ('serviceWorker' in navigator)
{
  navigator.serviceWorker.register('/waechter.js', { scope: '/' }).catch(() => {});
  // Den alten unter /dabei/ abmelden -- er speicherte jede Antwort.
  navigator.serviceWorker.getRegistrations().then(alle => alle
    .filter(r => r.scope.endsWith('/dabei/')).forEach(r => r.unregister()))
    .catch(() => {});
  // Antippen einer Mitteilung bei offenem Fenster (waechter.js).
  navigator.serviceWorker.addEventListener('message', e => {
    const m = e.data || {};
    if (m.art !== 'oeffnen' || typeof m.ziel !== 'string') return;
    const such = new URL(m.ziel, location.origin).searchParams;
    if (such.get('blatt')) ablageHolen(such.get('blatt'));
  });
}

/* Eine Mitteilung mit Ziel (seit 06.12.2026, der Überblick) öffnet die App
 * als /?blatt=<kennung>. Nach der Anmeldung das Blatt aus der Ablage holen. */
function blattAusAdresse() {
  const such = new URLSearchParams(location.search);
  const kennung = such.get('blatt');
  if (!kennung) return;
  history.replaceState(null, '', '/');
  ablageHolen(kennung);
}

// =====================================================================
// Dateien: hin (Büroklammer, Einfügen, Ziehen, Teilen) und her (Ablage)
// =====================================================================
const BILD_ENDUNG = /\.(jpe?g|png|gif|webp|bmp)$/i;
const FEHLER_DATEI = {
  401: 'kein Zugang — Schlüssel prüfen',
  413: 'zu groß',
  415: 'diese Art Datei nimmt er nicht',
};

function hinweis(text) {
  S.untertitel = text; S.wer = 'du'; S.hervor = 4; zeigeUntertitel();
}

/* Eine Datei hochladen, mit Fortschritt. XMLHttpRequest statt fetch,
 * weil nur er den Upload-Fortschritt meldet -- bei 40 MB über Mobilfunk
 * ist "es passiert nichts" sonst nicht von "es hängt" zu unterscheiden. */
function einsHochladen(datei) {
  return new Promise(fertig => {
    const x = new XMLHttpRequest();
    x.open('POST', '/datei');
    x.setRequestHeader('X-Sarvis-Schluessel', schluessel);
    x.upload.onprogress = e => {
      if (e.lengthComputable && e.total > 300000)
        hinweis(`Schicke ${datei.name} … ${Math.round(e.loaded / e.total * 100)} %`);
    };
    x.onload = () => {
      let a = {}; try { a = JSON.parse(x.responseText); } catch {}
      if (x.status === 200 && a.gut) { fertig(true); return; }
      const warum = FEHLER_DATEI[x.status] || a.fehler || `Fehler ${x.status}`;
      const dazu = a.endung ? ` (${a.endung})` : '';
      hinweis(`${datei.name}: ${warum}${dazu}`);
      fertig(false);
    };
    x.onerror = () => { hinweis(`${datei.name}: Verbindung abgebrochen`); fertig(false); };
    const form = new FormData();
    form.append('datei', datei, datei.name || 'datei');
    x.send(form);
  });
}

async function hochladen(dateien) {
  const liste = Array.from(dateien || []).filter(d => d && d.size !== undefined);
  if (!liste.length) return;
  if (!schluessel) { hinweis('Erst verbinden, dann schicken.'); return; }
  let gut = 0;
  for (const d of liste) {
    hinweis(`Schicke ${d.name} …`);
    if (await einsHochladen(d)) gut++;
  }
  if (gut) {
    const was = gut === 1 ? liste[0].name : `${gut} Dateien`;
    hinweis(`${was} ist bei Sarvis — frag ihn einfach dazu.`);
    document.getElementById('zeile').focus();
  }
  dateienLaden();
}

// Büroklammer
document.getElementById('anhang').addEventListener('click', () =>
  document.getElementById('dateiwahl').click());
document.getElementById('dateiwahl').addEventListener('change', e => {
  hochladen(e.target.files);
  e.target.value = '';      // dieselbe Datei zweimal hintereinander geht sonst nicht
});

// Einfügen (Strg+V) -- ein Bildschirmfoto direkt an Sarvis.
document.addEventListener('paste', e => {
  const dateien = e.clipboardData && e.clipboardData.files;
  if (dateien && dateien.length) { e.preventDefault(); hochladen(dateien); }
});

// Ziehen und Loslassen am Rechner.
let ziehTiefe = 0;
const ziehfeld = document.getElementById('ziehfeld');
const hatDateien = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
document.addEventListener('dragenter', e => {
  if (!hatDateien(e)) return;
  e.preventDefault(); ziehTiefe++; ziehfeld.hidden = false;
});
document.addEventListener('dragover', e => { if (hatDateien(e)) e.preventDefault(); });
document.addEventListener('dragleave', e => {
  if (!hatDateien(e)) return;
  if (--ziehTiefe <= 0) { ziehTiefe = 0; ziehfeld.hidden = true; }
});
document.addEventListener('drop', e => {
  if (!hatDateien(e)) return;
  e.preventDefault(); ziehTiefe = 0; ziehfeld.hidden = true;
  hochladen(e.dataTransfer.files);
});

/* Teilen aus dem Android-Menü. Der Service Worker hat die Dateien in
 * einen eigenen Zwischenspeicher gelegt (er kennt den Schlüssel nicht,
 * der liegt hier im localStorage) -- jetzt holen wir sie ab und
 * schicken sie mit Schlüssel hoch. */
async function geteiltAbholen() {
  const such = new URLSearchParams(location.search);
  if (!such.has('geteilt')) return;
  history.replaceState(null, '', '/');
  if (such.get('geteilt') === 'verpasst') {
    hinweis('Das Teilen kam nicht durch — bitte noch einmal teilen.');
    return;
  }
  if (!('caches' in window)) return;
  const lager = await caches.open('sarvis-teilen');
  const schluesselListe = await lager.keys();
  const dateien = []; let text = '';
  for (const anfrage of schluesselListe) {
    const antwort = await lager.match(anfrage);
    if (antwort) {
      if (antwort.headers.get('X-Text')) text = await antwort.text();
      else {
        const name = decodeURIComponent(antwort.headers.get('X-Name') || 'geteilt');
        const blob = await antwort.blob();
        dateien.push(new File([blob], name, { type: blob.type }));
      }
    }
    await lager.delete(anfrage);
  }
  // Erst fragen, dann hochladen. Der Service Worker nimmt JEDEN POST auf
  // /teilen an -- auch einen, den eine fremde Webseite per Formular
  // ausloest. Ohne Nachfrage landeten deren Dateien als "von dir" im
  // Eingang und damit vor Sarvis (Review 19.11.).
  if (dateien.length) {
    const namen = dateien.slice(0, 8).map(d => '• ' + d.name).join('\n')
      + (dateien.length > 8 ? `\n… und ${dateien.length - 8} weitere` : '');
    const ja = window.confirm(
      `${dateien.length === 1 ? 'Diese Datei' : `Diese ${dateien.length} Dateien`} `
      + `an Sarvis schicken?\n\n${namen}`);
    if (ja) await hochladen(dateien);
    else hinweis('Geteilte Dateien verworfen.');
  }
  // Geteilter Text oder Link: ins Eingabefeld, damit man noch sagen
  // kann, was damit passieren soll -- nicht blind abschicken.
  if (text) { const z = document.getElementById('zeile'); z.value = text; z.focus(); }
}

/* Die Ablage -- seit 11.11.2026 alles, was Sarvis erzeugt hat: Blätter,
 * Berichte, Dateien. Kommt von GET /ablage (gespraeche.py). Die alte
 * Dateiliste (GET /dateien) gibt es für andere Apps weiter. */
let ablageDaten = { eintraege: [], von_dir: [] };
let ablageFilter = '';
const zeitDeutsch = sek => {
  const d = new Date(sek * 1000), heute = new Date();
  const uhr = d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === heute.toDateString() ? `heute ${uhr}`
    : d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' }) + ' ' + uhr;
};
// Für Attributwerte: sicher() lässt Anführungszeichen stehen.
const attr = t => sicher(t).replace(/"/g, '&quot;');
const mitSchluessel = (mehr) => Object.assign({ 'X-Sarvis-Schluessel': schluessel }, mehr || {});

async function dateienLaden() {
  if (!schluessel) return;
  try {
    const a = await fetch('/ablage', { headers: mitSchluessel(), cache: 'no-store' });
    if (!a.ok) return;
    ablageDaten = await a.json();
  } catch { return; }
  // "Neu" zählt nur Dateien und Berichte -- ein Blatt hat man gerade im
  // Verlauf gesehen, das ist keine Nachricht.
  const gesehen = Number(localStorage.getItem('sarvis-dateien-gesehen') || 0);
  const neu = (ablageDaten.eintraege || [])
    .filter(d => d.sorte !== 'markdown' && d.seit > gesehen).length;
  const marke = document.getElementById('dateienneu');
  marke.textContent = neu; marke.hidden = !neu;
}

/* Symbole im Material-Stil (24er Raster), als Inline-SVG -- keine
 * Schrift, kein Netz. Nur für das Rendern von Listen und Karten. */
const SYM_PFADE = {
  blatt: 'M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z',
  bericht: 'M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zM9 17H7v-7h2v7zm4 0h-2V7h2v10zm4 0h-2v-4h2v4z',
  datei: 'M6 2c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6H6zm7 7V3.5L18.5 9H13z',
  seite: 'M11.99 2C6.47 2 2 6.48 2 12s4.47 10 9.99 10C17.52 22 22 17.52 22 12S17.52 2 11.99 2zm6.93 6h-2.95a15.65 15.65 0 0 0-1.38-3.56A8.03 8.03 0 0 1 18.92 8zM12 4.04c.83 1.2 1.48 2.53 1.91 3.96h-3.82c.43-1.43 1.08-2.76 1.91-3.96zM4.26 14C4.1 13.36 4 12.69 4 12s.1-1.36.26-2h3.38c-.08.66-.14 1.32-.14 2s.06 1.34.14 2H4.26zm.82 2h2.95c.32 1.25.78 2.45 1.38 3.56A7.987 7.987 0 0 1 5.08 16zm2.95-8H5.08a7.987 7.987 0 0 1 4.33-3.56A15.65 15.65 0 0 0 8.03 8zM12 19.96c-.83-1.2-1.48-2.53-1.91-3.96h3.82c-.43 1.43-1.08 2.76-1.91 3.96zM14.34 14H9.66c-.09-.66-.16-1.32-.16-2s.07-1.35.16-2h4.68c.09.65.16 1.32.16 2s-.07 1.34-.16 2zm.25 5.56c.6-1.11 1.06-2.31 1.38-3.56h2.95a8.03 8.03 0 0 1-4.33 3.56zM16.36 14c.08-.66.14-1.32.14-2s-.06-1.34-.14-2h3.38c.16.64.26 1.31.26 2s-.1 1.36-.26 2h-3.38z',
  anhang: 'M16.5 6v11.5c0 2.21-1.79 4-4 4s-4-1.79-4-4V5a2.5 2.5 0 0 1 5 0v10.5c0 .55-.45 1-1 1s-1-.45-1-1V6H10v9.5a2.5 2.5 0 0 0 5 0V5c0-2.21-1.79-4-4-4S7 2.79 7 5v12.5c0 3.04 2.46 5.5 5.5 5.5s5.5-2.46 5.5-5.5V6h-1.5z',
  stift: 'M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a.996.996 0 0 0 0-1.41l-2.34-2.34a.996.996 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z',
  archiv: 'M20.54 5.23l-1.39-1.68C18.88 3.21 18.47 3 18 3H6c-.47 0-.88.21-1.16.55L3.46 5.23C3.17 5.57 3 6.02 3 6.5V19c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V6.5c0-.48-.17-.93-.46-1.27zM12 17.5L6.5 12H10v-2h4v2h3.5L12 17.5zM5.12 5l.81-1h12l.94 1H5.12z',
  zurueck: 'M20.55 5.22l-1.39-1.68C18.88 3.21 18.47 3 18 3H6c-.47 0-.88.21-1.15.55L3.46 5.22C3.17 5.57 3 6.01 3 6.5V19c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2V6.5c0-.49-.17-.93-.45-1.28zM12 9.5l5.5 5.5H14v2h-4v-2H6.5L12 9.5zM5.12 5l.82-1h12l.93 1H5.12z',
  runter: 'M16.59 8.59L12 13.17 7.41 8.59 6 10l6 6 6-6z',
  verlauf: 'M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H5.17L4 17.17V4h16v12z',
  ring: 'M7 18h2V6H7v12zm4 4h2V2h-2v20zm-8-8h2v-4H3v4zm12 4h2V6h-2v12zm4-8v4h2v-4h-2z',
  werkraum: 'M7 14c-1.66 0-3 1.34-3 3 0 1.31-1.16 2-2 2 .92 1.22 2.49 2 4 2 2.21 0 4-1.79 4-4 0-1.66-1.34-3-3-3zm13.71-9.37l-1.34-1.34a.996.996 0 0 0-1.41 0L9 12.25 11.75 15l8.96-8.96a.996.996 0 0 0 0-1.41z',
  zu: 'M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z',
  schild: 'M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm-2 16l-4-4 1.41-1.41L10 14.17l6.59-6.59L18 9l-8 8z',
};
const sym = name => `<svg class="sym" viewBox="0 0 24 24" aria-hidden="true"><path d="${SYM_PFADE[name]}"/></svg>`;
/* =====================================================================
 * Die Ablage mit Ordnern (seit 07.12.2026) -- ein Ort für alles.
 * Vertrag: einsatz/AENDERUNG-APP-ABLAGE-ORDNER-2026-12-07.md.
 *   Start:    Hauptordner als Karten, Unsortiert/Papierkorb (nur > 0),
 *             darunter „Zuletzt“ (10 neueste)
 *   Ordner:   Brotkrumen, Unterordner zuerst, dann Einträge (neueste zuerst)
 *   Suche und Filter quer über alles, Notizen lesen/bearbeiten/neu.
 * Fremdtext geht nur durch sicher()/attr() bzw. den eigenen Markdown-
 * Wandler -- nie roh in innerHTML.
 * ===================================================================== */
const ABLAGE_ZEICHEN = { markdown: sym('blatt'), html: sym('bericht'), datei: sym('datei'),
  notiz: sym('stift'), formular: sym('verlauf') };
const SORTE_NAME = { notiz: 'Notiz', markdown: 'Blatt', html: 'Bericht', datei: 'Datei',
  formular: 'Formular' };
const ORDNER_SYM = '<svg class="sym" viewBox="0 0 24 24"><path d="M10 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z"/></svg>';
const A = {
  ort: '',            // '' Start · 'o:<pfad>' Ordner · 'unsortiert' · 'papierkorb' · 's:<pfad>' Server-Dateien
  suche: '', filter: '', baum: null, liste: [], vonDir: [], server: null,
  notiz: null,        // {schluessel, titel, inhalt, ordner, geaendert, neu, bearbeiten}
  formular: null, laedt: false,
  wahl: null,         // Mehrfachauswahl: Set der Schlüssel, null = aus
};
const ablageEl = document.getElementById('ablage');
const ablageListe = ablageEl.querySelector('.liste');

/* GET mit Rückfall auf den letzten Stand (offline lesbar halten). */
async function ablageGet(pfad) {
  const merk = 'sarvis-ablage:' + pfad;
  try {
    const r = await fetch(pfad, { headers: mitSchluessel(), cache: 'no-store' });
    const a = await r.json();
    if (!r.ok) throw Object.assign(new Error(a.fehler || r.status), { status: r.status });
    try { localStorage.setItem(merk, JSON.stringify(a)); } catch { /* voll: egal */ }
    return a;
  } catch (f) {
    if (f.status) throw f;
    const alt = localStorage.getItem(merk);
    if (alt) { A.offline = true; return JSON.parse(alt); }
    throw f;
  }
}

async function ablagePost(pfad, koerper) {
  const r = await fetch(pfad, { method: 'POST', cache: 'no-store',
    headers: mitSchluessel({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(koerper) });
  let a = {};
  try { a = await r.json(); } catch { /* leer */ }
  return { status: r.status, ok: r.ok, a };
}

const ortName = p => p ? p.split('/').join(' › ') : 'Unsortiert';
const ordnerPfad = () => A.ort.startsWith('o:') ? A.ort.slice(2) : '';

function baumKnoten(pfad) {
  let ebene = (A.baum && A.baum.ordner) || [], gefunden = null;
  const teile = pfad.split('/');
  for (let i = 0; i < teile.length; i++) {
    const p = teile.slice(0, i + 1).join('/');
    gefunden = ebene.find(k => k.pfad.toLowerCase() === p.toLowerCase());
    if (!gefunden) return null;
    ebene = gefunden.unter;
  }
  return gefunden;
}

function alleOrdner() {
  const raus = [];
  const gehen = l => l.forEach(k => { raus.push(k); gehen(k.unter || []); });
  gehen((A.baum && A.baum.ordner) || []);
  return raus;
}

/* Laden, was der aktuelle Ort braucht -- dann malen. */
async function ablageLaden() {
  if (!schluessel) return;
  A.laedt = true; A.offline = false;
  try {
    if (A.ort.startsWith('s:')) {
      const p = A.ort.slice(2);
      A.server = await ablageGet('/ordner' + (p ? '?pfad=' + encodeURIComponent(p) : ''));
    } else {
      A.baum = await ablageGet('/ablage/ordner');
      const q = new URLSearchParams();
      if (A.filter && A.filter !== 'dir') q.set('sorte', A.filter);
      if (A.suche) q.set('suche', A.suche);
      // Suchen geht quer über alles (Vertrag) -- egal, in welchem Ordner man steht.
      if (A.suche) { /* kein Ort */ }
      else if (A.ort.startsWith('o:')) q.set('ordner', ordnerPfad());
      else if (A.ort === 'unsortiert') q.set('unsortiert', '1');
      else if (A.ort === 'papierkorb') q.set('papierkorb', '1');
      const a = await ablageGet('/ablage' + (q.toString() ? '?' + q : ''));
      A.liste = a.eintraege || [];
      A.vonDir = a.von_dir || [];
    }
  } catch (f) {
    A.fehler = f.status === 400 ? (f.message || 'Ungültig') : 'Die Ablage ist gerade nicht erreichbar.';
  }
  A.laedt = false;
  ablageMalen();
  A.fehler = '';
}

function eintragZeile(d) {
  const name = sicher(d.titel || d.datei || 'Ohne Titel');
  const art = d.sorte === 'html' ? 'html' : d.sorte === 'markdown' ? 'markdown'
    : d.sorte === 'notiz' ? 'notiz' : d.sorte === 'formular' ? 'formular' : 'datei';
  const unter = [];
  if (d.auszug && d.auszug !== d.titel) unter.push(sicher(d.auszug));
  else if (!A.ort.startsWith('o:') || A.suche) unter.push(sicher(ortName(d.ordner)));
  if (d.faden_titel && !d.auszug) unter.push(`aus „${sicher(d.faden_titel)}“`);
  const groesse = ['html', 'datei'].includes(d.sorte) && d.bytes ? menge(d.bytes) + '<br>' : '';
  const korb = d.geloescht != null;
  const wahl = A.wahl ? (A.wahl.has(d.schluessel) ? ' gewaehlt' : '') : null;
  if (wahl != null) {
    return `<div class="eintrag waehlbar${wahl}${d.vorhanden ? '' : ' weg'}">`
      + `<button type="button" class="datei" data-waehle="${attr(d.schluessel)}" aria-pressed="${wahl ? 'true' : 'false'}">`
      + `<span class="kasten" aria-hidden="true">${wahl ? '✓' : ''}</span>`
      + `<span class="art s-${art}">${ABLAGE_ZEICHEN[d.sorte] || ABLAGE_ZEICHEN.datei}</span>`
      + `<span class="name">${name}<small>${SORTE_NAME[d.sorte] || ''}${unter.length ? ' · ' + unter.join(' · ') : ''}</small></span>`
      + `<span class="neben">${zeitDeutsch(korb ? d.geloescht : d.seit)}</span></button></div>`;
  }
  return `<div class="eintrag${d.vorhanden ? '' : ' weg'}">`
    + `<button type="button" class="datei" data-schluessel="${attr(d.schluessel)}" data-sorte="${attr(d.sorte)}"`
    + `${d.vorhanden && !korb ? '' : ' disabled'}>`
    + `<span class="art s-${art}">${ABLAGE_ZEICHEN[d.sorte] || ABLAGE_ZEICHEN.datei}</span>`
    + `<span class="name">${name}<small>${SORTE_NAME[d.sorte] || ''}${unter.length ? ' · ' + unter.join(' · ') : ''}</small></span>`
    + `<span class="neben">${d.vorhanden ? groesse : 'nicht mehr da<br>'}${zeitDeutsch(korb ? d.geloescht : d.seit)}</span>`
    + `</button>`
    + (korb ? `<button type="button" class="pille" data-wieder="${attr(d.schluessel)}">Wiederherstellen</button>`
      : `<button type="button" class="symbolknopf mehr" data-menue="${attr(d.schluessel)}" title="Aktionen" aria-label="Aktionen">`
        + `<svg class="sym" viewBox="0 0 24 24"><path d="M12 8c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z"/></svg></button>`)
    + `</div>`;
}

/* Was die Liste gerade zeigt -- "Alle" wählt genau das. */
function sichtbar() {
  if (A.filter === 'dir' || A.notiz || A.formular || A.ort.startsWith('s:')) return [];
  return A.ort === '' && !A.suche && !A.filter ? A.liste.slice(0, 10) : A.liste;
}

function krumenMalen() {
  const k = ablageEl.querySelector('.krumen');
  let h = `<button type="button" data-ort="">Ablage</button>`;
  if (A.ort.startsWith('o:')) {
    const teile = ordnerPfad().split('/');
    teile.forEach((t, i) => {
      h += ` › <button type="button" data-ort="o:${attr(teile.slice(0, i + 1).join('/'))}">${sicher(t)}</button>`;
    });
  } else if (A.ort === 'unsortiert') h += ' › <span>Unsortiert</span>';
  else if (A.ort === 'papierkorb') h += ' › <span>Papierkorb</span>';
  else if (A.ort.startsWith('s:')) h = '<span>Server-Dateien</span>';
  k.innerHTML = h;
  k.hidden = !A.ort;
}

function ablageMalen() {
  if (ablageEl.hidden) return;
  krumenMalen();
  const leiste = ablageEl.querySelector('.ordnertun');
  const suchen = ablageEl.querySelector('.suchfeld');
  const filter = ablageEl.querySelector('.filter');
  const server = A.ort.startsWith('s:');
  suchen.hidden = server || !!A.notiz || !!A.formular;
  filter.hidden = server || !!A.notiz || !!A.formular || A.ort === 'papierkorb';
  document.getElementById('ablagewo').textContent = A.offline ? 'Offline — letzter Stand'
    : server ? 'Was auf dem Server liegt (nur ansehen)'
    : 'Notizen, Blätter, Berichte, Dateien — in Ordnern';
  if (A.notiz) { leiste.innerHTML = ''; notizMalen(); return; }
  if (A.formular) { leiste.innerHTML = ''; formularMalen(); return; }
  if (server) { leiste.innerHTML = ''; serverMalen(); return; }

  // Aktionen am Ort
  let tun = '';
  if (A.wahl) {
    const n = A.wahl.size;
    tun = `<span class="wahlzahl">${n} ausgewählt</span>`
      + `<button type="button" class="pille" data-tun="w-alle">Alle</button>`
      + (A.ort === 'papierkorb'
        ? `<button type="button" class="pille primaer" data-tun="w-wieder"${n ? '' : ' disabled'}>Wiederherstellen</button>`
        : `<button type="button" class="pille" data-tun="w-verschieben"${n ? '' : ' disabled'}>Verschieben …</button>`
          + `<button type="button" class="pille gefahr" data-tun="w-loeschen"${n ? '' : ' disabled'}>Löschen</button>`)
      + `<button type="button" class="pille" data-tun="w-fertig">Fertig</button>`;
    leiste.innerHTML = tun;
  } else {
  if (A.ort === '' || A.ort.startsWith('o:') || A.ort === 'unsortiert')
    tun += `<button type="button" class="pille primaer" data-tun="notiz">${sym('stift')}Neue Notiz</button>`
      + `<button type="button" class="pille" data-tun="handschrift">${sym('stift')}Handschrift</button>`;
  if (A.ort.startsWith('o:')) {
    const k = baumKnoten(ordnerPfad());
    if (ordnerPfad().split('/').length < 3)
      tun += `<button type="button" class="pille" data-tun="unterordner">Neuer Unterordner</button>`;
    if (k && !k.haupt) {
      tun += `<button type="button" class="pille" data-tun="umbenennen">Umbenennen</button>`
        + `<button type="button" class="pille" data-tun="loeschen">Ordner löschen</button>`;
    }
  }
  if (sichtbar().length) tun += `<button type="button" class="pille" data-tun="auswaehlen">Auswählen</button>`;
  leiste.innerHTML = tun;
  }

  let html = A.fehler ? `<div class="leer">${sicher(A.fehler)}</div>` : '';
  const liste = A.liste;
  if (A.filter === 'dir') {
    const hin = A.vonDir || [];
    html += '<h3>Von dir geschickt</h3>' + (hin.length ? hin.map(d =>
      `<div class="datei"><span class="art s-dir">${sym('anhang')}</span><span class="name">${sicher(d.datei)}</span>`
      + `<span class="neben">${menge(d.bytes)}<br>${zeitDeutsch(d.seit)}</span></div>`).join('')
      : '<div class="leer">Noch nichts — Büroklammer im Eingabefeld, Einfügen oder Teilen.</div>');
  } else if (A.suche) {
    html += `<h3>Treffer für „${sicher(A.suche)}“</h3>`
      + (liste.length ? liste.map(eintragZeile).join('') : '<div class="leer">Nichts gefunden.</div>');
  } else if (A.ort === '') {
    const b = A.baum || { ordner: [], unsortiert: 0, papierkorb: 0 };
    if (!A.filter) {
      html += '<div class="kacheln">' + b.ordner.map(k =>
        `<button type="button" class="kachel" data-ort="o:${attr(k.pfad)}">${ORDNER_SYM}`
        + `<span class="kname">${sicher(k.name)}</span><span class="kzahl">${k.gesamt}</span></button>`).join('')
        + (b.unsortiert ? `<button type="button" class="kachel still" data-ort="unsortiert">${ORDNER_SYM}`
          + `<span class="kname">Unsortiert</span><span class="kzahl">${b.unsortiert}</span></button>` : '')
        + (b.papierkorb ? `<button type="button" class="kachel still" data-ort="papierkorb">${sym('archiv')}`
          + `<span class="kname">Papierkorb</span><span class="kzahl">${b.papierkorb}</span></button>` : '')
        + '</div>';
      html += '<h3>Zuletzt</h3>' + (liste.length ? liste.slice(0, 10).map(eintragZeile).join('')
        : '<div class="leer">Hier liegt noch nichts. Sag einfach „notier dir …“ oder „zeig mir das als Blatt“.</div>');
    } else {
      html += liste.length ? liste.map(eintragZeile).join('') : '<div class="leer">Davon gibt es noch nichts.</div>';
    }
  } else {
    const k = A.ort.startsWith('o:') ? baumKnoten(ordnerPfad()) : null;
    if (k && k.unter.length && !A.filter) {
      html += '<div class="kacheln klein">' + k.unter.map(u =>
        `<button type="button" class="kachel" data-ort="o:${attr(u.pfad)}">${ORDNER_SYM}`
        + `<span class="kname">${sicher(u.name)}</span><span class="kzahl">${u.gesamt}</span></button>`).join('') + '</div>';
    }
    if (A.ort === 'papierkorb') html += '<div class="leer">Gelöschtes liegt hier 30 Tage, dann ist es weg.</div>';
    html += liste.length ? liste.map(eintragZeile).join('')
      : (k && k.unter.length ? '' : '<div class="leer">Dieser Ordner ist leer.</div>');
  }
  ablageListe.innerHTML = html;
}

function serverMalen() {
  const s = A.server || {};
  let h = A.fehler ? `<div class="leer">${sicher(A.fehler)}</div>` : '';
  if (s.wurzeln) {
    h += s.wurzeln.map(w => `<button type="button" class="datei" data-server="${attr(w.pfad)}">`
      + `<span class="art s-dir">${ORDNER_SYM}</span><span class="name">${sicher(w.name)}<small>${sicher(w.pfad)}</small></span></button>`).join('');
  } else if (s.eintraege) {
    h += `<h3>${sicher(s.pfad || '')}</h3>`;
    if (s.oben) h += `<button type="button" class="datei" data-server="${attr(s.oben)}"><span class="art s-dir">${sym('zurueck')}</span><span class="name">Eine Ebene höher</span></button>`;
    else h += `<button type="button" class="datei" data-server=""><span class="art s-dir">${sym('zurueck')}</span><span class="name">Alle Orte</span></button>`;
    h += s.eintraege.map(d => d.ordner && !d.geschuetzt
      ? `<button type="button" class="datei" data-server="${attr(d.pfad)}"><span class="art s-dir">${ORDNER_SYM}</span><span class="name">${sicher(d.name)}</span></button>`
      : `<div class="datei${d.geschuetzt ? ' weg' : ''}"><span class="art s-dir">${d.ordner ? ORDNER_SYM : sym('datei')}</span>`
        + `<span class="name">${sicher(d.name)}</span><span class="neben">${d.ordner ? '' : menge(d.bytes) + '<br>'}${d.geaendert ? zeitDeutsch(d.geaendert) : ''}</span></div>`).join('');
    if (s.mehr) h += '<div class="leer">… und weitere.</div>';
  }
  ablageListe.innerHTML = h;
}

// --- Notiz: lesen, bearbeiten, neu -----------------------------------------
const HAKEN_ZEILE = /^\s*(?:[-*+]|\d{1,3}[.)])\s+\[([ xX])\]\s/;

function hakenZeilen(text) {
  // Welche Zeile gehört zum n-ten Kästchen? Wie markdown(): nicht in Codezäunen.
  const raus = []; let zaun = false;
  String(text || '').split('\n').forEach((z, i) => {
    if (MD_ZAUN.test(z)) { zaun = !zaun; return; }
    if (!zaun && HAKEN_ZEILE.test(z)) raus.push(i);
  });
  return raus;
}

function notizMalen() {
  const n = A.notiz;
  let h = '';
  if (n.bearbeiten) {
    h = `<div class="notiz bearbeiten">`
      + `<input class="ntitel" type="text" maxlength="200" placeholder="Titel" value="${attr(n.titel)}">`
      + `<textarea class="ninhalt" rows="14" placeholder="Text — Markdown geht: - Punkt, - [ ] zum Abhaken, # Überschrift">${sicher(n.inhalt)}</textarea>`
      + `<div class="ntun"><button type="button" class="pille primaer" data-n="speichern">Speichern</button>`
      + `<button type="button" class="pille" data-n="abbrechen">Abbrechen</button>`
      + `<span class="klein">${n.neu ? 'Neue Notiz in ' + sicher(ortName(n.ordner)) + (n.ordner ? '' : ' — Sarvis sortiert sie gleich ein') : ''}</span></div></div>`;
  } else {
    h = `<div class="notiz">`
      + `<div class="nkopf"><div class="ntitelzeile">${sicher(n.titel)}</div>`
      + `<div class="klein">${sicher(ortName(n.ordner))} · geändert ${zeitDeutsch(n.geaendert)}</div></div>`
      + `<div class="text">${markdown(n.inhalt)}</div>`
      + `<div class="ntun"><button type="button" class="pille primaer" data-n="bearbeiten">${sym('stift')}Bearbeiten</button>`
      + (n.handschrift ? `<button type="button" class="pille" data-n="original">Original${n.handschrift > 1 ? ' (' + n.handschrift + ' Seiten)' : ''}</button>`
        + `<button type="button" class="pille" data-n="weiterschreiben">Weiterschreiben</button>` : '')
      + `<button type="button" class="pille" data-n="verschieben">Verschieben</button>`
      + `<button type="button" class="pille" data-n="loeschen">Löschen</button>`
      + `<button type="button" class="pille" data-n="zu">Zurück</button></div></div>`;
  }
  ablageListe.innerHTML = h;
  bilderLaden(ablageListe);
  if (!n.bearbeiten) {
    ablageListe.querySelectorAll('.text .haken').forEach((el, i) => {
      el.dataset.nr = String(i); el.classList.add('tippbar');
      el.setAttribute('role', 'checkbox'); el.tabIndex = 0;
    });
  } else {
    const f = ablageListe.querySelector(n.neu ? '.ntitel' : '.ninhalt');
    if (f) f.focus();
  }
}

async function notizOeffnen(schl) {
  let r;
  try {
    r = await ablagePost('/ablage/oeffnen', { schluessel: schl });
  } catch {
    const alt = localStorage.getItem('sarvis-ablage-notiz:' + schl);
    if (!alt) { hinweis('Die Ablage ist gerade nicht erreichbar.'); return; }
    r = { ok: true, a: JSON.parse(alt) };
    A.offline = true;
  }
  if (!r.ok) { hinweis(r.a.fehler || 'Diese Notiz gibt es nicht mehr.'); return; }
  try { localStorage.setItem('sarvis-ablage-notiz:' + schl, JSON.stringify(r.a)); } catch { /* egal */ }
  A.notiz = { schluessel: schl, titel: r.a.titel, inhalt: r.a.inhalt || '', ordner: r.a.ordner || '',
              geaendert: r.a.geaendert, neu: false, bearbeiten: false,
              handschrift: Number(r.a.handschrift) || 0 };
  ablageMalen();
}

async function notizSpeichern(erzwingen) {
  const n = A.notiz;
  const titel = (ablageListe.querySelector('.ntitel') || {}).value;
  const inhalt = (ablageListe.querySelector('.ninhalt') || {}).value;
  if (titel != null) { n.titel = titel; n.inhalt = inhalt; }
  if (!String(n.titel || '').trim()) { hinweis('Die Notiz braucht einen Titel.'); return; }
  let r;
  try {
    r = n.neu
      ? await ablagePost('/ablage/notiz', { titel: n.titel, inhalt: n.inhalt, ordner: n.ordner })
      : await ablagePost('/ablage/notiz/aendern', { schluessel: n.schluessel, titel: n.titel,
          inhalt: n.inhalt, stand: erzwingen != null ? erzwingen : n.geaendert });
  } catch { hinweis('Nicht gespeichert — keine Verbindung.'); return; }
  if (r.status === 409) {
    // Inzwischen geändert (z. B. hat Sarvis etwas angehängt): fragen, was gilt.
    const meine = confirm('Die Notiz wurde inzwischen geändert.\n\nJetzt steht drin:\n'
      + String(r.a.inhalt || '').slice(0, 600)
      + '\n\nOK = deine Fassung speichern · Abbrechen = den neuen Stand übernehmen');
    if (meine) { await notizSpeichern(r.a.geaendert); return; }
    Object.assign(n, { titel: r.a.titel || n.titel, inhalt: r.a.inhalt || '', geaendert: r.a.geaendert,
                       bearbeiten: false });
    ablageMalen();
    return;
  }
  if (!r.ok) { hinweis(r.a.fehler || `Fehler ${r.status}`); return; }
  if (n.neu) { n.schluessel = r.a.schluessel; n.ordner = r.a.ordner; n.neu = false; }
  n.geaendert = r.a.geaendert || n.geaendert;
  n.bearbeiten = false;
  ablageMalen();
}

async function hakenUmschalten(nr) {
  const n = A.notiz;
  const zeilen = n.inhalt.split('\n');
  const i = hakenZeilen(n.inhalt)[nr];
  if (i == null) return;
  zeilen[i] = zeilen[i].replace(/\[([ xX])\]/, (_, x) => x.trim() ? '[ ]' : '[x]');
  const vorher = n.inhalt;
  n.inhalt = zeilen.join('\n');
  ablageMalen();
  let r;
  try {
    r = await ablagePost('/ablage/notiz/aendern', { schluessel: n.schluessel, inhalt: n.inhalt,
                                                   stand: n.geaendert });
  } catch { n.inhalt = vorher; ablageMalen(); hinweis('Nicht gespeichert — keine Verbindung.'); return; }
  if (r.status === 409) {
    Object.assign(n, { inhalt: r.a.inhalt || '', titel: r.a.titel || n.titel, geaendert: r.a.geaendert });
    ablageMalen();
    hinweis('Die Notiz hatte sich geändert — hier ist der neue Stand. Bitte noch einmal tippen.');
    return;
  }
  if (r.ok) n.geaendert = r.a.geaendert;
}

// --- Formular aus der Ablage: zum Nachlesen ---------------------------------
function formularMalen() {
  const e = A.formular;
  const d = e.daten || {};
  ablageListe.innerHTML = `<div class="notiz">`
    + (d.offen ? '<div class="leer">Noch offen — beantworte es im Gespräch, in dem es kam.</div>' : '')
    + formularKarte(Object.assign({}, e, { daten: Object.assign({}, d, { offen: false }) }))
    + `<div class="ntun"><button type="button" class="pille" data-n="zu">Zurück</button></div></div>`;
}

// --- Einträge öffnen ----------------------------------------------------------
/* Ein Stück aus der Ablage holen. Die Adresse unter /blatt/ läuft nach
 * 7 bzw. 30 Tagen ab -- mit Schlüssel bekommt sie hier eine neue Frist. */
async function ablageHolen(schl, sorte) {
  if (sorte === 'notiz' || String(schl).startsWith('nz-')) { notizOeffnen(schl); return; }
  let r;
  try { r = await ablagePost('/ablage/oeffnen', { schluessel: schl }); }
  catch { hinweis('Die Ablage ist gerade nicht erreichbar.'); return; }
  const a = r.a;
  if (r.status === 410) { hinweis('Diese Datei liegt nicht mehr da.'); return; }
  if (!r.ok) { hinweis(a.fehler || `Fehler ${r.status}`); return; }
  if (a.sorte === 'formular') { A.formular = a.eintrag || {}; ablageMalen(); return; }
  ablageEl.hidden = true;
  blattZeigen({ kennung: schl, sorte: a.sorte === 'html' ? 'html'
    : a.sorte === 'markdown' ? 'markdown' : 'datei',
    titel: a.titel, adresse: a.adresse, datei: a.datei, bytes: a.bytes, inhalt: a.inhalt,
    weiterbauen: !!a.weiterbauen });
}

// --- Ordnerwähler (Verschieben) -------------------------------------------------
function ordnerWaehlen(titel) {
  return new Promise(fertig => {
    const w = document.createElement('div');
    w.className = 'waehler';
    const knoepfe = alleOrdner().map(k =>
      `<button type="button" data-ziel="${attr(k.pfad)}" style="padding-left:${12 + 18 * (k.pfad.split('/').length - 1)}px">`
      + `${ORDNER_SYM}${sicher(k.name)}</button>`).join('');
    w.innerHTML = `<div class="wkarte"><div class="wtitel">${sicher(titel)}</div><div class="wliste">${knoepfe}`
      + `<button type="button" data-ziel="">${sym('archiv')}Unsortiert</button></div>`
      + `<div class="ntun"><button type="button" class="pille" data-neu="1">Neuer Ordner …</button>`
      + `<button type="button" class="pille" data-weg="1">Abbrechen</button></div></div>`;
    ablageEl.appendChild(w);
    w.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b && e.target !== w) return;
      if (b && b.dataset.neu) {
        const p = prompt('Neuer Ordner (z. B. „Privat/Garten“):', ordnerPfad() ? ordnerPfad() + '/' : 'Privat/');
        if (!p) return;
        w.remove(); fertig(p.trim()); return;
      }
      w.remove();
      fertig(b && b.dataset.ziel != null ? b.dataset.ziel : null);
    });
  });
}

let rueckgaengig = null;
function rueckgaengigZeigen(text, tun) {
  const el = ablageEl.querySelector('.rueck');
  clearTimeout(rueckgaengig);
  el.innerHTML = `<span>${sicher(text)}</span><button type="button">Rückgängig</button>`;
  el.hidden = false;
  el.querySelector('button').onclick = () => { el.hidden = true; clearTimeout(rueckgaengig); tun(); };
  rueckgaengig = setTimeout(() => { el.hidden = true; }, 3000);
}

async function eintragTun(was, schl) {
  const d = A.liste.find(x => x.schluessel === schl) || (A.notiz && A.notiz.schluessel === schl
    ? { schluessel: schl, titel: A.notiz.titel, sorte: 'notiz' } : null);
  if (!d) return;
  if (was === 'oeffnen') { ablageHolen(schl, d.sorte); return; }
  if (was === 'verschieben') {
    const ziel = await ordnerWaehlen(`„${d.titel || d.datei}“ verschieben nach …`);
    if (ziel == null) return;
    const r = await ablagePost('/ablage/verschieben', { schluessel: schl, ordner: ziel });
    if (!r.ok) { hinweis(r.a.fehler || `Fehler ${r.status}`); return; }
    if (A.notiz && A.notiz.schluessel === schl) A.notiz.ordner = r.a.ordner;
    hinweis(`Liegt jetzt in ${ortName(r.a.ordner)}.`);
    ablageLaden();
    return;
  }
  if (was === 'umbenennen') {
    const t = prompt('Neuer Titel:', d.titel || '');
    if (!t || t === d.titel) return;
    const r = await ablagePost('/ablage/umbenennen', { schluessel: schl, titel: t });
    if (!r.ok) hinweis(r.a.fehler || `Fehler ${r.status}`);
    ablageLaden();
    return;
  }
  if (was === 'loeschen') {
    const r = await ablagePost('/ablage/loeschen', { schluessel: schl });
    if (!r.ok) { hinweis(r.a.fehler || `Fehler ${r.status}`); return; }
    if (A.notiz && A.notiz.schluessel === schl) A.notiz = null;
    ablageLaden();
    rueckgaengigZeigen(`„${d.titel || d.datei || 'Eintrag'}“ im Papierkorb`, async () => {
      await ablagePost('/ablage/wiederherstellen', { schluessel: schl });
      ablageLaden();
    });
  }
}

function menueZeigen(knopf, schl) {
  ablageEl.querySelectorAll('.menue').forEach(m => m.remove());
  const m = document.createElement('div');
  m.className = 'menue';
  m.innerHTML = ['oeffnen:Öffnen', 'verschieben:Verschieben …', 'umbenennen:Umbenennen …', 'loeschen:Löschen']
    .map(x => { const [k, t] = x.split(':'); return `<button type="button" data-was="${k}">${t}</button>`; }).join('');
  knopf.parentElement.appendChild(m);
  m.addEventListener('click', e => {
    const b = e.target.closest('button[data-was]');
    m.remove();
    if (b) eintragTun(b.dataset.was, schl);
  });
}

async function wahlTun(was) {
  if (was === 'auswaehlen') { A.wahl = new Set(); ablageMalen(); return; }
  if (was === 'w-fertig') { A.wahl = null; ablageMalen(); return; }
  if (was === 'w-alle') {
    const alle = sichtbar().map(d => d.schluessel);
    A.wahl = alle.every(k => A.wahl.has(k)) ? new Set() : new Set(alle);
    ablageMalen(); return;
  }
  const schl = [...A.wahl];
  if (!schl.length) return;
  let r;
  if (was === 'w-verschieben') {
    const ziel = await ordnerWaehlen(`${schl.length} Einträge verschieben nach …`);
    if (ziel == null) return;
    r = await ablagePost('/ablage/mehrere', { tun: 'verschieben', schluessel: schl, ordner: ziel });
    if (r.ok || r.status === 200) hinweis(`${r.a.erledigt} verschoben nach ${ortName(r.a.ordner)}.`);
  } else if (was === 'w-loeschen') {
    r = await ablagePost('/ablage/mehrere', { tun: 'loeschen', schluessel: schl });
    if (r.a && r.a.erledigt) rueckgaengigZeigen(`${r.a.erledigt} im Papierkorb`, async () => {
      await ablagePost('/ablage/mehrere', { tun: 'wiederherstellen', schluessel: schl });
      ablageLaden();
    });
  } else if (was === 'w-wieder') {
    r = await ablagePost('/ablage/mehrere', { tun: 'wiederherstellen', schluessel: schl });
    if (r.a && r.a.erledigt) hinweis(`${r.a.erledigt} wiederhergestellt.`);
  }
  if (r && r.a && r.a.fehler && r.a.fehler.length) hinweis(`${r.a.fehler.length} ging nicht: ${r.a.fehler[0].fehler}`);
  else if (r && !r.ok && r.a && typeof r.a.fehler === 'string') hinweis(r.a.fehler);
  A.wahl = null;
  ablageLaden();
}

async function ordnerTun(was) {
  if (was === 'auswaehlen' || was.startsWith('w-')) { wahlTun(was); return; }
  const p = ordnerPfad();
  if (was === 'handschrift') { schreibblattAuf({ ordner: p }); return; }
  if (was === 'notiz') {
    A.notiz = { schluessel: '', titel: '', inhalt: '', ordner: p, geaendert: 0, neu: true, bearbeiten: true };
    ablageMalen();
    return;
  }
  let r;
  if (was === 'unterordner') {
    const name = prompt(`Neuer Unterordner in ${ortName(p)}:`);
    if (!name) return;
    r = await ablagePost('/ablage/ordner', { tun: 'anlegen', pfad: p + '/' + name.trim() });
    if (r.ok) { A.ort = 'o:' + r.a.pfad; }
  } else if (was === 'umbenennen') {
    const name = prompt(`Neuer Name für „${p.split('/').pop()}“ (mit „/“ auch an einen anderen Ort):`,
                        p.split('/').pop());
    if (!name) return;
    r = await ablagePost('/ablage/ordner', { tun: 'umbenennen', pfad: p, neu: name.trim() });
    if (r.ok) A.ort = 'o:' + r.a.pfad;
  } else if (was === 'loeschen') {
    if (!confirm(`Ordner „${ortName(p)}“ löschen?\nNichts geht verloren: Der Inhalt wandert eine Ebene höher.`)) return;
    r = await ablagePost('/ablage/ordner', { tun: 'loeschen', pfad: p });
    if (r.ok) A.ort = r.a.inhalt_nach ? 'o:' + r.a.inhalt_nach : 'unsortiert';
  }
  if (r && !r.ok) hinweis(r.a.fehler || `Fehler ${r.status}`);
  ablageLaden();
}

function ablageGehe(ort) {
  A.ort = ort; A.notiz = null; A.formular = null; A.wahl = null;
  if (!ort.startsWith('o:')) { A.suche = ''; ablageEl.querySelector('#ablagesuche').value = ''; }
  ablageEl.querySelector('.platz').scrollTop = 0;
  ablageMalen();
  ablageLaden();
}

function ablageAuf() {
  ablageEl.hidden = false;
  ablageMalen();
  ablageLaden();
  dateienLaden();
  // Ab jetzt gilt alles bis hierhin als gesehen.
  const neuestes = Math.max(0, ...(ablageDaten.eintraege || []).map(d => d.seit));
  if (neuestes) localStorage.setItem('sarvis-dateien-gesehen', String(neuestes));
  document.getElementById('dateienneu').hidden = true;
}

/* Draht: Sarvis führt hin ({"art":"befehl","befehl":"ablage_zeigen"}). */
function ablageZeigen(m) {
  A.ort = m.ordner ? 'o:' + m.ordner : ''; A.suche = ''; A.filter = '';
  A.notiz = null; A.formular = null;
  ablageEl.querySelector('#ablagesuche').value = '';
  ablageEl.querySelectorAll('.filter button').forEach(x => x.classList.toggle('an', !x.dataset.sorte));
  ablageAuf();
  if (m.schluessel) ablageHolen(m.schluessel, String(m.schluessel).startsWith('nz-') ? 'notiz' : '');
}

/* Draht: {"art":"ablage_geaendert"} -- offene Ansicht neu holen (gebündelt). */
let ablageNeuUhr = 0;
function ablageGeaendert() {
  dateienLaden();
  if (ablageEl.hidden) return;
  clearTimeout(ablageNeuUhr);
  ablageNeuUhr = setTimeout(async () => {
    if (A.notiz && A.notiz.bearbeiten) return;      // nichts unter den Fingern wegziehen
    if (A.notiz && A.notiz.schluessel) { notizOeffnen(A.notiz.schluessel); return; }
    ablageLaden();
  }, 300);
}

document.getElementById('dateienknopf').addEventListener('click', () => {
  if (!ablageEl.hidden) { ablageEl.hidden = true; return; }
  ablageAuf();
});
document.getElementById('ablagezu').addEventListener('click', () => { ablageEl.hidden = true; });
document.getElementById('serverdateien').addEventListener('click', () => {
  A.notiz = null; A.formular = null; A.ort = 's:';
  ablageEl.hidden = false;
  ablageMalen(); ablageLaden();
  if (typeof schubladeZu === 'function') schubladeZu();
});
ablageEl.querySelector('.filter').addEventListener('click', e => {
  const b = e.target.closest('button[data-sorte]');
  if (!b) return;
  A.filter = b.dataset.sorte;
  ablageEl.querySelectorAll('.filter button').forEach(x => x.classList.toggle('an', x === b));
  ablageLaden();
});
let ablageSucheUhr = 0;
ablageEl.querySelector('#ablagesuche').addEventListener('input', e => {
  clearTimeout(ablageSucheUhr);
  ablageSucheUhr = setTimeout(() => { A.suche = e.target.value.trim(); ablageLaden(); }, 250);
});
ablageEl.querySelector('.krumen').addEventListener('click', e => {
  const b = e.target.closest('button[data-ort]');
  if (b) ablageGehe(b.dataset.ort);
});
ablageEl.querySelector('.ordnertun').addEventListener('click', e => {
  const b = e.target.closest('button[data-tun]');
  if (b) ordnerTun(b.dataset.tun);
});
ablageListe.addEventListener('click', e => {
  const w = e.target.closest('button[data-waehle]');
  if (w && A.wahl) {
    const k = w.dataset.waehle;
    if (A.wahl.has(k)) A.wahl.delete(k); else A.wahl.add(k);
    ablageMalen(); return;
  }
  const ort = e.target.closest('button[data-ort]');
  if (ort) { ablageGehe(ort.dataset.ort); return; }
  const srv = e.target.closest('button[data-server]');
  if (srv) { A.ort = 's:' + srv.dataset.server; ablageLaden(); return; }
  const wieder = e.target.closest('button[data-wieder]');
  if (wieder) {
    ablagePost('/ablage/wiederherstellen', { schluessel: wieder.dataset.wieder }).then(ablageLaden);
    return;
  }
  const menue = e.target.closest('button[data-menue]');
  if (menue) { menueZeigen(menue, menue.dataset.menue); return; }
  const haken = e.target.closest('.haken.tippbar');
  if (haken && A.notiz) { hakenUmschalten(Number(haken.dataset.nr)); return; }
  const n = e.target.closest('button[data-n]');
  if (n) {
    const was = n.dataset.n;
    if (was === 'zu') { A.notiz = null; A.formular = null; ablageMalen(); ablageLaden(); }
    else if (was === 'bearbeiten') { A.notiz.bearbeiten = true; ablageMalen(); }
    else if (was === 'abbrechen') {
      if (A.notiz.neu) A.notiz = null; else A.notiz.bearbeiten = false;
      ablageMalen();
    } else if (was === 'speichern') notizSpeichern();
    else if (was === 'original') originaleZeigen(A.notiz.schluessel, A.notiz.handschrift);
    else if (was === 'weiterschreiben') schreibblattAuf({ notiz: A.notiz.schluessel });
    else if (was === 'verschieben' || was === 'loeschen') eintragTun(was, A.notiz.schluessel);
    return;
  }
  const b = e.target.closest('button[data-schluessel]');
  if (b && !b.disabled) ablageHolen(b.dataset.schluessel, b.dataset.sorte);
});
ablageListe.addEventListener('keydown', e => {
  const haken = e.target.closest('.haken.tippbar');
  if (haken && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); hakenUmschalten(Number(haken.dataset.nr)); }
});
// Lang drücken auf einen Eintrag = Mehrfachauswahl mit ihm starten
// (wie in Android üblich); einzelne Aktionen über ⋮.
let langUhr = 0;
ablageListe.addEventListener('pointerdown', e => {
  const b = e.target.closest('.eintrag button.datei');
  if (!b || A.wahl) return;
  langUhr = setTimeout(() => {
    const m = b.parentElement.querySelector('button[data-menue]');
    if (!m) return;
    A.wahl = new Set([m.dataset.menue]);
    ablageMalen();
    const neu = ablageListe.querySelector(`button[data-waehle="${CSS.escape(m.dataset.menue)}"]`);
    if (neu) neu.dataset.lang = '1';
  }, 550);
});
['pointerup', 'pointerleave', 'pointercancel'].forEach(art =>
  ablageListe.addEventListener(art, () => clearTimeout(langUhr)));
ablageListe.addEventListener('click', e => {
  const b = e.target.closest('.eintrag button.datei');
  if (b && b.dataset.lang) { delete b.dataset.lang; e.stopImmediatePropagation(); }
  else if (!b && A.wahl) { /* Klick ins Leere: Auswahl bleibt */ }
}, true);

// =====================================================================
// Handschrift (seit 07.12.2026): Schreibblatt, Karte, Original.
// Vertrag: einsatz/AENDERUNG-APP-HANDSCHRIFT-2026-12-07.md. Die App baut
// das Blatt nativ (S-Pen); das hier ist dieselbe Schnittstelle im
// Browser -- zum Benutzen ohne App und zum Prüfen.
// =====================================================================

/* Skizzen in Notizen: Bilder des Servers mit Schlüssel nachladen. */
const bildUrls = new Map();
async function bilderLaden(wurzel) {
  for (const img of wurzel.querySelectorAll('img[data-sarvis-bild]:not([src])')) {
    const name = img.dataset.sarvisBild;
    try {
      if (!bildUrls.has(name)) {
        const r = await fetch('/ablage/bild/' + encodeURIComponent(name), { headers: mitSchluessel() });
        if (!r.ok) throw new Error(r.status);
        bildUrls.set(name, URL.createObjectURL(await r.blob()));
      }
      img.src = bildUrls.get(name);
    } catch { img.replaceWith(Object.assign(document.createElement('em'), { textContent: '[Skizze – siehe Original]' })); }
  }
}

/* --- Originalseiten ansehen ------------------------------------------- */
const origEl = document.getElementById('originale');
async function originaleZeigen(schl, seiten) {
  const flaeche = origEl.querySelector('.flaeche');
  flaeche.innerHTML = '';
  origEl.querySelector('.wo').textContent = seiten > 1 ? `Original · ${seiten} Seiten` : 'Original';
  origEl.hidden = false;
  for (let i = 1; i <= Math.max(1, seiten); i++) {
    const img = document.createElement('img');
    img.alt = `Seite ${i}`;
    flaeche.appendChild(img);
    try {
      const r = await fetch(`/ablage/handschrift/${encodeURIComponent(schl)}?seite=${i}`, { headers: mitSchluessel() });
      if (!r.ok) throw new Error(r.status);
      img.src = URL.createObjectURL(await r.blob());
    } catch { img.replaceWith(Object.assign(document.createElement('div'), { className: 'leer', textContent: `Seite ${i} ist gerade nicht erreichbar.` })); }
  }
}
origEl.addEventListener('click', e => {
  if (e.target.closest('button[data-o="zu"]')) {
    origEl.hidden = true;
    origEl.querySelectorAll('img').forEach(i => i.src && URL.revokeObjectURL(i.src));
    origEl.querySelector('.flaeche').innerHTML = '';
    return;
  }
  const img = e.target.closest('img');
  if (img) img.classList.toggle('gross');            // Zoom: volle Größe ↔ eingepasst
});

/* --- Das Schreibblatt --------------------------------------------------- */
const sbEl = document.getElementById('schreibblatt');
const sbCanvas = sbEl.querySelector('canvas');
const sbCtx = sbCanvas.getContext('2d');
const SB_BREITE = 1200, SB_ZEILE = 64, SB_START = 1600, SB_MEHR = 600;
const SB_FARBEN = { '#1f1f23': 'tinte', '#1a4fd0': 'blau', '#d93025': 'rot' };
const SB = { striche: [], vorher: [], nachher: [], farbe: '#1f1f23', werkzeug: 'stift',
             hg: 'liniert', ordner: '', notiz: '', aktiv: null, stiftGesehen: false };

function schreibblattAuf(o) {
  Object.assign(SB, { striche: [], vorher: [], nachher: [], aktiv: null,
                      ordner: (o && o.ordner) || '', notiz: (o && o.notiz) || '' });
  sbCanvas.width = SB_BREITE; sbCanvas.height = SB_START;
  sbEl.querySelector('.wo').textContent = SB.notiz ? 'Neue Seite für diese Notiz'
    : SB.ordner ? 'Kommt nach ' + ortName(SB.ordner) : 'Sarvis sortiert es ein';
  sbEl.hidden = false;
  sbMalen();
}

function sbPapier(ctx, w, h, hg) {
  ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = '#cfdcee'; ctx.lineWidth = 2;
  ctx.beginPath();
  if (hg === 'liniert') {
    for (let y = 96; y < h; y += SB_ZEILE) { ctx.moveTo(0, y); ctx.lineTo(w, y); }
  } else if (hg === 'kariert') {
    ctx.lineWidth = 1;
    for (let x = 0; x < w; x += 40) { ctx.moveTo(x, 0); ctx.lineTo(x, h); }
    for (let y = 0; y < h; y += 40) { ctx.moveTo(0, y); ctx.lineTo(w, y); }
  }
  ctx.stroke();
}

function strichZeichnen(ctx, s) {
  const p = s.punkte;
  if (!p.length) return;
  ctx.save();
  ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  if (s.marker) { ctx.globalAlpha = 0.35; ctx.strokeStyle = '#ffd400'; }
  else ctx.strokeStyle = s.farbe;
  if (p.length === 1) {
    ctx.fillStyle = ctx.strokeStyle;
    ctx.beginPath(); ctx.arc(p[0].x, p[0].y, s.staerke / 2, 0, 7); ctx.fill();
  }
  for (let i = 1; i < p.length; i++) {
    ctx.lineWidth = s.marker ? s.staerke : s.staerke * (0.55 + 0.9 * (p[i].d || 0.5));
    ctx.beginPath(); ctx.moveTo(p[i - 1].x, p[i - 1].y); ctx.lineTo(p[i].x, p[i].y); ctx.stroke();
  }
  ctx.restore();
}

function sbMalen() {
  sbPapier(sbCtx, sbCanvas.width, sbCanvas.height, SB.hg);
  SB.striche.forEach(s => strichZeichnen(sbCtx, s));
  if (SB.aktiv) strichZeichnen(sbCtx, SB.aktiv);
  sbEl.querySelector('[data-s="hintergrund"]').textContent =
    { liniert: 'Liniert', kariert: 'Kariert', blanko: 'Blanko' }[SB.hg];
  sbEl.querySelector('[data-s="zurueck"]').disabled = !SB.vorher.length;
  sbEl.querySelector('[data-s="vor"]').disabled = !SB.nachher.length;
  sbEl.querySelectorAll('.farbe').forEach(b => b.classList.toggle('an',
    SB.werkzeug === 'stift' && b.dataset.farbe === SB.farbe));
  sbEl.querySelector('[data-s="marker"]').classList.toggle('an', SB.werkzeug === 'marker');
  sbEl.querySelector('[data-s="radierer"]').classList.toggle('an', SB.werkzeug === 'radierer');
}

function sbMerken() { SB.vorher.push(SB.striche.slice()); SB.nachher = []; if (SB.vorher.length > 100) SB.vorher.shift(); }

function sbPunkt(e) {
  const r = sbCanvas.getBoundingClientRect();
  const f = sbCanvas.width / r.width;
  return { x: Math.round((e.clientX - r.left) * f * 10) / 10, y: Math.round((e.clientY - r.top) * f * 10) / 10,
           d: e.pressure && e.pointerType !== 'mouse' ? Math.round(e.pressure * 100) / 100 : 0.5 };
}

function sbLaenger(bis) {
  if (bis < sbCanvas.height - 220) return;
  const neu = sbCanvas.height + SB_MEHR;
  sbCanvas.height = neu;   // leert die Fläche -- also alles neu malen
  sbMalen();
}

function sbRadieren(p) {
  const weg = SB.striche.filter(s => s.punkte.some(q => Math.hypot(q.x - p.x, q.y - p.y) < 16));
  if (!weg.length) return;
  if (!SB.radiertGemerkt) { sbMerken(); SB.radiertGemerkt = true; }
  SB.striche = SB.striche.filter(s => !weg.includes(s));
  sbMalen();
}

sbCanvas.addEventListener('pointerdown', e => {
  if (e.pointerType === 'pen') SB.stiftGesehen = true;
  // Handballen: Wer einmal mit dem Stift geschrieben hat, malt nicht mit dem Finger.
  if (e.pointerType === 'touch' && SB.stiftGesehen) return;
  if (e.button > 0 && e.pointerType === 'mouse') return;
  e.preventDefault();
  sbCanvas.setPointerCapture(e.pointerId);
  const p = sbPunkt(e);
  if (SB.werkzeug === 'radierer') { SB.radiertGemerkt = false; SB.aktiv = { radierer: true, punkte: [] }; sbRadieren(p); return; }
  SB.aktiv = { farbe: SB.farbe, staerke: SB.werkzeug === 'marker' ? 26 : 4, marker: SB.werkzeug === 'marker', punkte: [p] };
  sbMalen();
});
sbCanvas.addEventListener('pointermove', e => {
  if (!SB.aktiv) return;
  const ereignisse = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
  for (const ev of (ereignisse.length ? ereignisse : [e])) {
    const p = sbPunkt(ev);
    if (SB.aktiv.radierer) { sbRadieren(p); continue; }
    const vor = SB.aktiv.punkte[SB.aktiv.punkte.length - 1];
    if (Math.hypot(p.x - vor.x, p.y - vor.y) < 1.2) continue;
    SB.aktiv.punkte.push(p);
    strichZeichnen(sbCtx, { ...SB.aktiv, punkte: [vor, p] });
  }
});
function sbLoslassen() {
  const s = SB.aktiv;
  SB.aktiv = null;
  if (!s || s.radierer) return;
  sbMerken();
  SB.striche.push(s);
  sbLaenger(Math.max(...s.punkte.map(q => q.y)));
  sbMalen();
}
['pointerup', 'pointercancel', 'lostpointercapture'].forEach(a => sbCanvas.addEventListener(a, sbLoslassen));

/* Ganze beschriebene Fläche als EINE PNG: dunkel auf Weiß, Linien hell. */
function sbBild() {
  const unten = Math.max(600, ...SB.striche.flatMap(s => s.punkte.map(q => q.y + 80)));
  const h = Math.min(sbCanvas.height, Math.ceil(unten));
  const c = document.createElement('canvas');
  c.width = SB_BREITE; c.height = h;
  const ctx = c.getContext('2d');
  sbPapier(ctx, c.width, h, SB.hg);
  SB.striche.forEach(s => strichZeichnen(ctx, s));
  return c.toDataURL('image/png').split(',')[1];
}

function sbStriche() {
  return { version: 1, elemente: SB.striche.map((s, i) => ({
    id: 's' + (i + 1), typ: 'stift', farbe: s.marker ? '#ffd400' : (SB_FARBEN[s.farbe] || s.farbe),
    staerke: s.staerke, ...(s.marker ? { textmarker: true } : {}), punkte: s.punkte })) };
}

const HS_WARTET = 'sarvis-handschrift-wartet';
function neueKennung() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function hsSchicken(k) {
  const r = await fetch('/handschrift', { method: 'POST', cache: 'no-store',
    headers: mitSchluessel({ 'Content-Type': 'application/json' }), body: JSON.stringify(k) });
  let a = {};
  try { a = await r.json(); } catch { /* leer */ }
  return { status: r.status, a };
}

async function sbFertig() {
  if (!SB.striche.length) { sbEl.hidden = true; return; }
  const k = { kennung: neueKennung(), bild: sbBild(), striche: sbStriche(), hintergrund: SB.hg,
              erstellt: Date.now() / 1000 };
  if (SB.ordner) k.ordner = SB.ordner;
  if (SB.notiz) k.notiz = SB.notiz;
  sbEl.hidden = true;
  hsKarte({ kennung: k.kennung, zustand: 'liest', vorschlaege: [] });
  try {
    const r = await hsSchicken(k);
    if (r.status >= 400 && r.status < 500) { hsKarte({ kennung: k.kennung, zustand: 'fehler', vorschlaege: [], hinweis: r.a.fehler || 'Das Blatt wurde nicht angenommen.' }); return; }
    if (r.status >= 500) throw new Error(r.status);
    hsKarte(r.a);
  } catch {
    // Kein Netz: aufheben und später schicken -- die kennung macht es sicher.
    const liste = JSON.parse(localStorage.getItem(HS_WARTET) || '[]');
    liste.push(k);
    try { localStorage.setItem(HS_WARTET, JSON.stringify(liste)); }
    catch { hinweis('Kein Netz und kein Platz zum Aufheben – das Blatt ging verloren.'); return; }
    hsKarte({ kennung: k.kennung, zustand: 'liest', vorschlaege: [], hinweis: 'Kein Netz – geht von selbst raus, sobald Sarvis wieder erreichbar ist.' });
  }
}

async function hsWarteschlange() {
  let liste = JSON.parse(localStorage.getItem(HS_WARTET) || '[]');
  if (!liste.length) return;
  const rest = [];
  for (const k of liste) {
    try {
      const r = await hsSchicken(k);
      if (r.status >= 500) { rest.push(k); continue; }
      if (r.a && r.a.kennung) hsKarte(r.a);
    } catch { rest.push(k); }
  }
  localStorage.setItem(HS_WARTET, JSON.stringify(rest));
}

sbEl.querySelector('.sleiste').addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.farbe) { SB.farbe = b.dataset.farbe; SB.werkzeug = 'stift'; sbMalen(); return; }
  const was = b.dataset.s;
  if (was === 'verwerfen') {
    if (SB.striche.length && !confirm('Das Blatt verwerfen?')) return;
    sbEl.hidden = true;
  } else if (was === 'zurueck' && SB.vorher.length) {
    SB.nachher.push(SB.striche); SB.striche = SB.vorher.pop(); sbMalen();
  } else if (was === 'vor' && SB.nachher.length) {
    SB.vorher.push(SB.striche); SB.striche = SB.nachher.pop(); sbMalen();
  } else if (was === 'marker' || was === 'radierer') {
    SB.werkzeug = SB.werkzeug === was ? 'stift' : was; sbMalen();
  } else if (was === 'hintergrund') {
    SB.hg = { liniert: 'kariert', kariert: 'blanko', blanko: 'liniert' }[SB.hg]; sbMalen();
  } else if (was === 'laenger') {
    sbCanvas.height += SB_MEHR; sbMalen();
  } else if (was === 'fertig') sbFertig();
});
document.getElementById('handschriftknopf').addEventListener('click', () => schreibblattAuf({}));

/* --- Die Karte im Gespräch ---------------------------------------------- */
const hsEl = document.getElementById('hskarten');
const HS_ART = { termin: 'Termin', erinnerung: 'Erinnerung', aufgabe: 'Aufgabe',
                 nachricht: 'Nachrichtenentwurf', frage: 'Frage' };
const HS_ZEICHEN = '<svg class="sym" viewBox="0 0 24 24"><path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a.996.996 0 0 0 0-1.41l-2.34-2.34a.996.996 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/></svg>';
const hsStand = new Map();

function hsKarte(m) {
  if (!m || !m.kennung) return;
  hsStand.set(m.kennung, m);
  let el = hsEl.querySelector(`[data-kennung="${CSS.escape(m.kennung)}"]`);
  if (!el) {
    el = document.createElement('div');
    el.className = 'hskarte';
    el.dataset.kennung = m.kennung;
    hsEl.appendChild(el);
  }
  const n = m.notiz || {};
  const wo = `Notiz liegt in ${sicher(ortName(n.ordner || ''))}`;
  const oeffnen = n.schluessel ? `<button type="button" class="nein" data-hs="oeffnen">Notiz öffnen</button>` : '';
  let h = '';
  if (m.zustand === 'liest') {
    h = `<div class="kopf">${HS_ZEICHEN}Sarvis liest deine Notiz …<span class="welle" aria-hidden="true"><i></i><i></i><i></i></span></div>`
      + (m.hinweis ? `<div class="hinweis">${sicher(m.hinweis)}</div>` : '');
  } else if (m.zustand === 'fertig') {
    const v = m.vorschlaege || [];
    h = `<div class="kopf">${HS_ZEICHEN}${sicher(n.titel || 'Handschrift')}</div><div class="unter">${wo}</div>`
      + v.map(x => `<label><input type="checkbox" data-id="${attr(x.id)}"${x.haken ? ' checked' : ''}>`
        + `<span>${HS_ART[x.art] ? `<span class="art">${HS_ART[x.art]}</span>` : ''}${sicher(x.text)}</span></label>`).join('')
      + (m.hinweis ? `<div class="hinweis">${sicher(m.hinweis)}</div>` : '')
      + `<div class="knoepfe">`
      + (v.length ? `<button type="button" data-hs="ok">OK</button><button type="button" class="nein" data-hs="nichts">Nichts davon</button>`
        : `<button type="button" data-hs="nichts">OK</button>`)
      + oeffnen + `</div>`;
  } else if (m.zustand === 'fehler') {
    h = `<div class="kopf">${HS_ZEICHEN}Konnte deine Notiz nicht lesen</div>`
      + `<div class="hinweis">${sicher(m.hinweis || 'Das Original liegt in der Ablage.')}</div>`
      + `<div class="knoepfe"><button type="button" data-hs="nichts">OK</button>${oeffnen}</div>`;
  } else if (m.zustand === 'ausgefuehrt') {
    const erg = m.ergebnisse || [];
    if (!erg.length) { el.remove(); hsStand.delete(m.kennung); return; }
    h = `<div class="kopf">${HS_ZEICHEN}${sicher(n.titel || 'Handschrift')}</div><div class="unter">${wo}</div>`
      + erg.map(r => `<div class="erg${r.gut ? '' : ' schlecht'}">${r.gut ? '✓' : '✗'} ${sicher(r.text)}</div>`).join('')
      + `<div class="knoepfe"><button type="button" class="nein" data-hs="zu">Schließen</button>${oeffnen}</div>`;
  } else {
    h = `<div class="kopf">${HS_ZEICHEN}${sicher(n.titel || 'Handschrift')}</div>`;
  }
  el.innerHTML = h;
  if (typeof istUnten === 'function' && istUnten()) nachUnten();
}

async function hsAusfuehren(kennung, ja) {
  const el = hsEl.querySelector(`[data-kennung="${CSS.escape(kennung)}"]`);
  el && el.querySelectorAll('button').forEach(b => { b.disabled = true; });
  let r;
  try { r = await ablagePost(`/handschrift/${encodeURIComponent(kennung)}/ausfuehren`, { ja }); }
  catch { hinweis('Keine Verbindung – nichts ausgeführt.'); el && el.querySelectorAll('button').forEach(b => { b.disabled = false; }); return; }
  if (r.status === 200 || (r.status === 409 && r.a.ergebnisse)) {
    hsKarte({ ...(hsStand.get(kennung) || { kennung }), zustand: 'ausgefuehrt', ergebnisse: r.a.ergebnisse || [] });
  } else {
    hinweis(r.a.fehler || `Fehler ${r.status}`);
    el && el.querySelectorAll('button').forEach(b => { b.disabled = false; });
  }
}

hsEl.addEventListener('click', e => {
  const b = e.target.closest('button[data-hs]');
  if (!b) return;
  const karte = b.closest('.hskarte');
  const kennung = karte.dataset.kennung;
  const m = hsStand.get(kennung) || {};
  if (b.dataset.hs === 'ok') {
    hsAusfuehren(kennung, [...karte.querySelectorAll('input[data-id]:checked')].map(i => i.dataset.id));
  } else if (b.dataset.hs === 'nichts') hsAusfuehren(kennung, []);
  else if (b.dataset.hs === 'zu') { karte.remove(); hsStand.delete(kennung); }
  else if (b.dataset.hs === 'oeffnen' && m.notiz) ablageZeigen({ ordner: m.notiz.ordner, schluessel: m.notiz.schluessel });
});

/* Nach dem (Wieder-)Verbinden: Wartendes schicken, offene Karten holen. */
async function hsNachVerbinden() {
  await hsWarteschlange();
  try {
    const r = await fetch('/handschrift?offen=1', { headers: mitSchluessel(), cache: 'no-store' });
    if (r.ok) ((await r.json()).eintraege || []).forEach(hsKarte);
  } catch { /* egal */ }
}
window.addEventListener('online', () => { if (schluessel) hsWarteschlange(); });

// =====================================================================
// Gesprächsfäden und Verlauf (seit 11.11.2026)
// =====================================================================
/* Der Verlauf liegt auf dem Server (gespraeche.py) und kommt auf zwei
 * Wegen: GET /verlauf beim Verbinden und Wechseln, der Draht ("eintrag")
 * für alles, was danach geschieht. Dieselbe id heißt derselbe Eintrag mit
 * neuem Stand. Es gibt EINEN aktiven Faden für alle Oberflächen -- wer
 * wechselt, wechselt überall ("faeden"). */
const F = { aktiv: '', liste: [], wechselt: false, geladen: '', alle: [],
            mehr: false, treffer: [], archivAuf: false };
const eintraegeEl = document.getElementById('eintraege');
const verlaufEl = document.getElementById('verlauf');
const liveEl = document.getElementById('live');
const fadenTitel = f => (f && f.titel) || 'Neues Gespräch';
const uhrzeit = sek => new Date(sek * 1000)
  .toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
const tagVon = sek => new Date(sek * 1000).toDateString();

function tagName(sek) {
  const d = new Date(sek * 1000), heute = new Date();
  const gestern = new Date(); gestern.setDate(heute.getDate() - 1);
  if (d.toDateString() === heute.toDateString()) return 'Heute';
  if (d.toDateString() === gestern.toDateString()) return 'Gestern';
  return d.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });
}

function wannKurz(sek) {
  if (!sek) return '';
  const d = new Date(sek * 1000), heute = new Date();
  if (d.toDateString() === heute.toDateString()) return uhrzeit(sek);
  if ((heute - d) < 6 * 86400000) return d.toLocaleDateString('de-DE', { weekday: 'short' });
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

function istUnten() {
  return verlaufEl.scrollHeight - verlaufEl.scrollTop - verlaufEl.clientHeight < 80;
}
function nachUnten() {
  requestAnimationFrame(() => { verlaufEl.scrollTop = verlaufEl.scrollHeight; });
}

// --- Fäden -------------------------------------------------------------
function faedenZeigen(m) {
  F.liste = Array.isArray(m.liste) ? m.liste : [];
  F.wechselt = !!m.wechselt;
  const vorher = F.aktiv;
  F.aktiv = String(m.aktiv || '');
  const jetzt = F.liste.find(f => f.id === F.aktiv);
  const t = document.getElementById('fadentitel');
  t.textContent = F.wechselt ? 'wechselt …' : fadenTitel(jetzt);
  t.classList.toggle('wechselt', F.wechselt);
  document.title = jetzt && jetzt.titel ? `${jetzt.titel} · Sarvis` : 'Sarvis';
  fadenlisteMalen();
  if (F.aktiv && (F.aktiv !== vorher || F.geladen !== F.aktiv)) verlaufLaden();
}

function fadenZeile(f) {
  const zurueck = f.archiviert;
  // Wie eine Zeile in Gmail: Titel links, Zeit rechts; die beiden
  // Aktionen erscheinen beim Zeigen an der Stelle der Zeit (index.html).
  const wieviel = f.eintraege ? ` · ${f.eintraege} Einträge` : '';
  return `<div class="faden${f.id === F.aktiv ? ' aktiv' : ''}" data-faden="${attr(f.id)}" `
    + `title="${attr(fadenTitel(f) + wieviel)}">`
    + `<div class="name">${sicher(fadenTitel(f))}</div>`
    + `<div class="wann">${wannKurz(f.zuletzt)}</div>`
    + `<div class="tun"><button type="button" data-tun="umbenennen" title="Umbenennen" aria-label="Umbenennen">${sym('stift')}</button>`
    + `<button type="button" data-tun="${zurueck ? 'zurueck' : 'archivieren'}" `
    + `title="${zurueck ? 'Aus dem Archiv holen' : 'Archivieren'}" `
    + `aria-label="${zurueck ? 'Aus dem Archiv holen' : 'Archivieren'}">${sym(zurueck ? 'zurueck' : 'archiv')}</button></div>`
    + `</div>`;
}

function fadenlisteMalen() {
  const wort = document.getElementById('fadensuche').value.trim().toLowerCase();
  const passt = f => !wort || fadenTitel(f).toLowerCase().includes(wort);
  const offen = F.liste.filter(f => !f.archiviert && passt(f));
  const archiv = F.liste.filter(f => f.archiviert && passt(f));
  let html = offen.map(fadenZeile).join('')
    || `<div class="leer">${wort ? 'Kein Titel passt.' : 'Noch keine Gespräche.'}</div>`;
  if (archiv.length) {
    const auf = F.archivAuf || !!wort;
    html += `<h3 class="archivkopf${auf ? ' auf' : ''}">Archiv · ${archiv.length} ${sym('runter')}</h3>`
      + (auf ? archiv.map(fadenZeile).join('') : '');
  }
  if (wort.length >= 2 && F.treffer.length) {
    html += '<h3>Im Verlauf gefunden</h3>' + F.treffer.map(t =>
      `<div class="treffer" data-faden="${attr(t.faden)}">${sicher(t.text.slice(0, 120))}`
      + `<small>${sicher(t.faden_titel || 'Neues Gespräch')} · ${wannKurz(t.zeit)}</small></div>`).join('');
  }
  document.getElementById('fadenliste').innerHTML = html;
}

function schubladeAuf() {
  document.getElementById('faeden').classList.add('offen');
  document.getElementById('schleier').hidden = false;
}
function schubladeZu() {
  document.getElementById('faeden').classList.remove('offen');
  document.getElementById('schleier').hidden = true;
}

function umbenennen(kennung) {
  const f = F.liste.find(x => x.id === kennung);
  const titel = window.prompt('Wie soll das Gespräch heißen?', f ? f.titel : '');
  if (titel === null) return;
  senden({ art: 'faden_umbenennen', faden: kennung, titel: titel.trim() });
}

function fadenNeu() {
  senden({ art: 'faden_neu' });
  schubladeZu();
  document.getElementById('zeile').focus();
}

document.getElementById('faedenknopf').addEventListener('click', schubladeAuf);
document.getElementById('faedenzu').addEventListener('click', schubladeZu);
document.getElementById('schleier').addEventListener('click', schubladeZu);
document.getElementById('fadenneu').addEventListener('click', fadenNeu);
document.getElementById('fadenneu2').addEventListener('click', fadenNeu);
document.getElementById('fadentitel').addEventListener('click', () => {
  if (F.aktiv) umbenennen(F.aktiv);
});
document.getElementById('fadenliste').addEventListener('click', e => {
  if (e.target.closest('.archivkopf')) {
    F.archivAuf = !F.archivAuf; fadenlisteMalen(); return;
  }
  const knopf = e.target.closest('button[data-tun]');
  const zeile = e.target.closest('[data-faden]');
  if (!zeile) return;
  const kennung = zeile.dataset.faden;
  if (knopf) {
    const tun = knopf.dataset.tun;
    if (tun === 'umbenennen') umbenennen(kennung);
    else senden({ art: 'faden_archivieren', faden: kennung, an: tun === 'archivieren' });
    return;
  }
  if (kennung !== F.aktiv) senden({ art: 'faden_wechseln', faden: kennung });
  schubladeZu();
});

let sucheUhr = 0;
document.getElementById('fadensuche').addEventListener('input', e => {
  fadenlisteMalen();
  clearTimeout(sucheUhr);
  const wort = e.target.value.trim();
  if (wort.length < 2) { F.treffer = []; return; }
  sucheUhr = setTimeout(async () => {
    try {
      const r = await fetch('/suche?q=' + encodeURIComponent(wort),
                            { headers: mitSchluessel(), cache: 'no-store' });
      if (!r.ok) return;
      F.treffer = (await r.json()).treffer || [];
      fadenlisteMalen();
    } catch { /* still */ }
  }, 300);
});

// --- Verlauf -----------------------------------------------------------
async function verlaufLaden(vor) {
  if (!schluessel || !F.aktiv) return;
  const faden = F.aktiv;
  const q = new URLSearchParams({ faden, anzahl: '60' });
  if (vor) q.set('vor', String(vor));
  let a;
  try {
    const r = await fetch('/verlauf?' + q, { headers: mitSchluessel(), cache: 'no-store' });
    if (!r.ok) return;
    a = await r.json();
  } catch { return; }
  if (faden !== F.aktiv) return;          // inzwischen gewechselt
  const neu = a.eintraege || [];
  if (vor) {
    const vorher = verlaufEl.scrollHeight;
    F.alle = neu.concat(F.alle);
    F.mehr = !!a.mehr;
    alleMalen();
    verlaufEl.scrollTop += verlaufEl.scrollHeight - vorher;
    return;
  }
  // Was während des Ladens schon über den Draht kam, nicht verlieren.
  const hoechste = neu.length ? neu[neu.length - 1].id : 0;
  const spaeter = F.alle.filter(e => e.faden === faden && e.id > hoechste);
  F.alle = neu.concat(spaeter);
  F.mehr = !!a.mehr;
  F.geladen = faden;
  alleMalen();
  nachUnten();
}

function alleMalen() {
  eintraegeEl.innerHTML = '';
  let tag = '';
  for (const e of F.alle) {
    if (tagVon(e.zeit) !== tag) { tag = tagVon(e.zeit); eintraegeEl.appendChild(tagEl(e.zeit)); }
    eintraegeEl.appendChild(eintragEl(e));
  }
  document.getElementById('aelter').hidden = !F.mehr;
  leerPruefen();
}

function tagEl(sek) {
  const el = document.createElement('div');
  el.className = 'tag'; el.textContent = tagName(sek);
  return el;
}

function leerPruefen() {
  document.getElementById('vorschlaege').hidden = !(F.geladen === F.aktiv && !F.alle.length);
}

function eintragZeigen(m) {
  if (!m || m.faden !== F.aktiv) return;
  const e = { id: m.id, faden: m.faden, zeit: m.zeit, wer: m.wer, sorte: m.sorte,
              text: m.text || '', daten: m.daten || {}, geraet: m.geraet || '' };
  const i = F.alle.findIndex(x => x.id === e.id);
  if (i >= 0) {
    F.alle[i] = e;
    const alt = eintraegeEl.querySelector(`[data-id="${e.id}"]`);
    if (alt) alt.replaceWith(eintragEl(e));
    return;
  }
  const unten = istUnten();
  const letzt = F.alle[F.alle.length - 1];
  F.alle.push(e);
  if (!letzt || tagVon(letzt.zeit) !== tagVon(e.zeit)) eintraegeEl.appendChild(tagEl(e.zeit));
  eintraegeEl.appendChild(eintragEl(e));
  if (e.wer === 'sarvis' && (e.sorte === 'text' || e.sorte === 'meldung')) liveWeg();
  leerPruefen();
  if (unten || e.wer === 'du') nachUnten();
}

const AUSGANG = { ja: 'Du hast ja gesagt.', nein: 'Nicht ausgeführt.',
                  anders: 'Du wolltest es anders.', abgebrochen: 'Abgebrochen.' };

function klartext(md) {
  return String(md || '').replace(/```[\s\S]*?```/g, ' ')
    .replace(/[#>*_`~|]+/g, ' ').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^\s*[-+]\s+(\[[ x]\]\s*)?/gm, '· ').replace(/\s+/g, ' ').trim();
}

// Adressen in einer Textblase anklickbar machen. Erst sicher(), dann
// verlinken -- es entsteht kein Tag aus der Nachricht selbst, nur <a>
// um eine https-Adresse, die schon entschaerft ist.
function verlinkt(text) {
  return sicher(text).replace(/https:\/\/[^\s<>"')\]]+/g, url => {
    const sauber = url.replace(/[.,;:!?]+$/, '');
    const rest = url.slice(sauber.length);
    return `<a href="${sauber}" target="_blank" rel="noopener noreferrer">${sauber}</a>${rest}`;
  });
}

// Offene Fragen eines Auftrags als Formular. Offen: Eingabefelder und
// "Absenden". Beantwortet: die Antworten zum Nachlesen.
function formularKarte(e) {
  const d = e.daten || {};
  const fragen = Array.isArray(d.fragen) ? d.fragen : [];
  const antworten = d.antworten || {};
  let h = `<div class="blase"><strong>${sicher(e.text || 'Fragen')}</strong>`;
  fragen.forEach((f, i) => {
    const nr = String(f.nr != null ? f.nr : i + 1);
    const titel = f.titel || f.frage || `Frage ${nr}`;
    const hinweis = f.titel ? (f.frage || '') : '';
    h += `<div class="feld"><label for="f-${e.id}-${sicher(nr)}">${sicher(nr)}. ${sicher(titel)}</label>`
      + (hinweis ? `<div class="hinweis">${sicher(hinweis)}</div>` : '');
    h += d.offen
      ? `<textarea id="f-${e.id}-${sicher(nr)}" data-nr="${sicher(nr)}" rows="1"
           placeholder="leer lassen = weiß ich noch nicht"></textarea>`
      : `<div class="antwort">${sicher(antworten[nr] || '— offen gelassen')}</div>`;
    h += `</div>`;
  });
  h += d.offen
    ? `<div class="knoepfe"><button type="button" data-formular="${e.id}">Absenden</button>`
      + `<span class="klein">Sarvis gibt es an den Arbeiter weiter.</span></div>`
    : `<div class="knoepfe"><span class="klein">Beantwortet und weitergegeben.</span></div>`;
  return h + `</div>`;
}

function blattKarte(e) {
  const d = e.daten || {};
  const art = d.sorte === 'werkraum' ? 'Werkstück' : d.sorte === 'html' ? 'Bericht' : d.sorte === 'datei' ? 'Datei'
    : d.sorte === 'seite' ? 'Webseite' : 'Blatt';
  const kopf = sicher(e.text || d.titel || d.datei || art);
  const vor = d.sorte === 'seite' ? String(d.adresse || '')
    : d.sorte === 'markdown' ? klartext(d.inhalt).slice(0, 240)
    : d.sorte === 'datei' ? [d.datei, menge(d.bytes)].filter(Boolean).join(' · ') : '';
  const zeichen = d.sorte === 'werkraum' ? ['seite', 'werkraum']
    : d.sorte === 'html' ? ['html', 'bericht'] : d.sorte === 'datei' ? ['datei', 'datei']
    : d.sorte === 'seite' ? ['seite', 'seite'] : ['markdown', 'blatt'];
  return `<div class="karte"><div class="zeile1">`
    + `<span class="dateisymbol s-${zeichen[0]}">${sym(zeichen[1])}</span>`
    + `<div class="kopftext"><div class="kopf">${kopf}</div><div class="art">${art}</div></div></div>`
    + (vor ? `<div class="vorschau">${sicher(vor)}</div>` : '')
    + `<div class="tun"><button type="button" data-oeffnen="${e.id}">`
    + `${d.sorte === 'datei' ? 'Holen' : 'Öffnen'}</button></div></div>`;
}

// Sarvis' Denken (seit 14.11.2026): eine zugeklappte Zeile über der
// Antwort, aufgeklappt die Schritte -- was er überlegt hat, welche
// Werkzeuge er benutzt hat, was dabei herauskam. Dieselbe id kommt
// mehrmals (live); ob sie aufgeklappt war, merkt sich offeneGedanken.
const offeneGedanken = new Set();

function denkenEl(e) {
  const d = e.daten || {};
  const schritte = Array.isArray(d.schritte) ? d.schritte : [];
  const el = document.createElement('div');
  el.dataset.id = e.id;
  el.className = 'e sarvis denken' + (d.fertig ? '' : ' laeuft')
    + (d.abgebrochen ? ' abgebrochen' : '');
  const auf = document.createElement('details');
  auf.open = offeneGedanken.has(e.id);
  auf.addEventListener('toggle', () => {
    if (auf.open) offeneGedanken.add(e.id); else offeneGedanken.delete(e.id);
  });
  const zeile = d.abgebrochen ? (e.text || 'Gedanken') + ' · abgebrochen' : (e.text || 'Gedanken');
  let h = `<summary><span class="punkt"></span>${sicher(zeile)}</summary><ol>`;
  for (const s of schritte) {
    if (s.art === 'gedanke') {
      const t = String(s.text || '').replace(/\*\*([^*]+)\*\*/g, '$1');
      h += `<li class="gedanke"><div class="was">Überlegt</div><div class="text">${sicher(t)}</div></li>`;
    } else if (s.art === 'werkzeug') {
      const stand = s.stand === 'fehler' ? 'fehler' : s.stand === 'fertig' ? 'fertig' : 'laeuft';
      h += `<li class="werkzeug ${stand}"><div class="was">${sicher(s.titel || 'Werkzeug')}</div>`
        + (s.text ? `<div class="text">${sicher(s.text)}</div>` : '')
        + (s.ergebnis ? `<div class="ergebnis">${sicher(s.ergebnis)}</div>` : '')
        + `</li>`;
    }
  }
  auf.innerHTML = h + '</ol>';
  el.appendChild(auf);
  return el;
}

function eintragEl(e) {
  if (e.sorte === 'denken') return denkenEl(e);
  const el = document.createElement('div');
  el.dataset.id = e.id;
  const d = e.daten || {};
  if (e.wer === 'system') {
    el.className = 'e system';
    el.textContent = e.text;
    return el;
  }
  el.className = `e ${e.wer === 'du' ? 'du' : 'sarvis'}`;
  let innen = '';
  if (e.sorte === 'frage') {
    el.classList.add('frage');
    innen = `<div class="blase">${sicher(e.text)}</div>` + (d.offen
      ? `<div class="knoepfe"><button type="button" data-antwort="Ja">Ja</button>`
        + `<button type="button" class="nein" data-antwort="Nein">Nein</button></div>`
      : `<div class="ausgang">${sicher(AUSGANG[d.entscheidung] || '')}</div>`);
  } else if (e.sorte === 'formular') {
    el.classList.add('formular');
    innen = formularKarte(e);
  } else if (e.sorte === 'blatt') {
    innen = blattKarte(e);
  } else if (e.sorte === 'datei') {
    innen = `<div class="karte"><div class="zeile1">`
      + `<span class="dateisymbol s-datei">${sym('anhang')}</span>`
      + `<div class="kopftext"><div class="kopf">${sicher(d.datei || e.text)}</div>`
      + `<div class="art">Geschickt${d.bytes ? ' · ' + menge(d.bytes) : ''}</div></div></div></div>`;
  } else {
    if (e.sorte === 'meldung') el.classList.add('meldung');
    if (e.sorte === 'auftrag') {
      el.classList.add('auftrag');
      el.classList.add('z-' + String((e.daten || {}).zustand || '').replace(/[^a-zä]/g, ''));
    }
    innen = `<div class="blase">${verlinkt(e.text)}</div>`;
  }
  el.innerHTML = innen;
  const zeit = document.createElement('div');
  zeit.className = 'zeit';
  zeit.innerHTML = uhrzeit(e.zeit)
    + (d.unterbrochen ? ' · <span class="unterbrochen">unterbrochen</span>' : '');
  el.appendChild(zeit);
  return el;
}

eintraegeEl.addEventListener('click', e => {
  const absenden = e.target.closest('button[data-formular]');
  if (absenden) {
    const karte = absenden.closest('.formular');
    const antworten = {};
    karte.querySelectorAll('textarea[data-nr]').forEach(t => {
      antworten[t.dataset.nr] = t.value.trim();
    });
    senden({ art: 'formular_antwort', eintrag: Number(absenden.dataset.formular), antworten });
    absenden.disabled = true;
    karte.querySelectorAll('textarea').forEach(t => { t.disabled = true; });
    return;
  }
  const antwort = e.target.closest('button[data-antwort]');
  if (antwort) {
    // Dieselbe Antwort, als wäre sie gesagt worden -- der Server sieht
    // einen gewöhnlichen Zuruf während der offenen Rückfrage.
    senden({ art: 'zuruf', text: antwort.dataset.antwort });
    antwort.parentElement.querySelectorAll('button').forEach(b => { b.disabled = true; });
    return;
  }
  const auf = e.target.closest('button[data-oeffnen]');
  if (!auf) return;
  const eintrag = F.alle.find(x => String(x.id) === auf.dataset.oeffnen);
  if (!eintrag) return;
  const d = eintrag.daten || {};
  if (d.sorte === 'seite' || d.sorte === 'werkraum') {
    // Werkraum: Der Eintritt im Verlauf ist laengst abgelaufen -- der
    // Werkraum laesst trotzdem herein, wenn sein Cookie noch gilt (30 Tage).
    blattZeigen({ kennung: d.kennung || ('verlauf-' + eintrag.id),
                  sorte: d.sorte, titel: eintrag.text || d.titel,
                  adresse: d.adresse });
  } else if (d.sorte === 'markdown') {
    blattZeigen({ kennung: 'verlauf-' + eintrag.id, sorte: 'markdown',
                  titel: eintrag.text || d.titel, inhalt: d.inhalt });
  } else if (d.kennung) {
    ablageHolen(d.kennung);
  }
});

document.getElementById('aelter').addEventListener('click', () => {
  if (F.alle.length) verlaufLaden(F.alle[0].id);
});

document.getElementById('vorschlaege').addEventListener('click', e => {
  const b = e.target.closest('button[data-satz]');
  if (!b) return;
  const z = document.getElementById('zeile');
  z.value = b.dataset.satz; z.focus();
});

// --- Was gerade gesprochen wird ---------------------------------------
function liveZustand(z) {
  if (z === 'denkt') {
    const unten = istUnten();
    liveEl.innerHTML = '<div class="blase punkte"><span></span><span></span><span></span></div>';
    liveEl.hidden = false;
    if (unten) nachUnten();
  } else if (z === 'ruhig' || z === 'hoert') {
    liveWeg();
  }
}
function liveText(text) {
  text = String(text || '').trim();
  if (!text) return;
  // Steht derselbe Satz schon als Eintrag da, nicht doppelt zeigen.
  const letzt = F.alle[F.alle.length - 1];
  if (letzt && letzt.wer === 'sarvis' && letzt.text.trim() === text) { liveWeg(); return; }
  const unten = istUnten();
  liveEl.innerHTML = `<div class="blase">${sicher(text)}</div>`;
  liveEl.hidden = false;
  if (unten) nachUnten();
}
function liveWeg() { liveEl.hidden = true; liveEl.innerHTML = ''; }

// --- Ansicht: Verlauf oder Ring ---------------------------------------
function ansicht(welche) {
  const ring = welche === 'ring';
  document.body.classList.toggle('ansicht-ring', ring);
  document.body.classList.toggle('ansicht-verlauf', !ring);
  const k = document.getElementById('ansichtknopf');
  k.innerHTML = ring ? sym('verlauf') : sym('ring');
  k.title = ring ? 'Zum Verlauf' : 'Zum Ring (Sprechansicht)';
  try { localStorage.setItem('sarvis-ansicht', ring ? 'ring' : 'verlauf'); } catch { /* egal */ }
  if (!ring) nachUnten();
}
document.getElementById('ansichtknopf').addEventListener('click', () =>
  ansicht(document.body.classList.contains('ansicht-ring') ? 'verlauf' : 'ring'));
// Wer freihändig mithört, schaut nicht auf Text -- dann der Ring.
document.getElementById('horchen').addEventListener('change', e => {
  if (e.target.checked) ansicht('ring');
});
ansicht(localStorage.getItem('sarvis-ansicht') || 'verlauf');

// =====================================================================
// Benachrichtigungen bei geschlossener App (Web Push)
// =====================================================================
const pushFeld = document.getElementById('push');
const pushProbe = document.getElementById('pushprobe');
function pushHinweis(text) { document.getElementById('pushhinweis').textContent = text; }
const PUSH_TEXT = 'Timer, Erinnerungen und fertige Aufträge — auch wenn die App zu ist.';

function bytesAus(b64) {
  const roh = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - b64.length % 4) % 4));
  return Uint8Array.from(roh, c => c.charCodeAt(0));
}
const pushMoeglich = () => 'serviceWorker' in navigator && 'PushManager' in window
  && 'Notification' in window;

async function pushStand() {
  if (!pushMoeglich()) {
    pushFeld.disabled = true;
    pushHinweis(/iPhone|iPad/.test(navigator.userAgent)
      ? 'Am iPhone geht das nur, wenn Sarvis auf dem Home-Bildschirm liegt (Teilen → Zum Home-Bildschirm).'
      : 'Dieser Browser kann keine Benachrichtigungen.');
    return;
  }
  try {
    const reg = await navigator.serviceWorker.ready;
    const abo = await reg.pushManager.getSubscription();
    const an = !!abo && Notification.permission === 'granted';
    pushFeld.checked = an;
    pushProbe.hidden = !an;
    if (an && schluessel) {
      // Dem Server sagen, dass es dieses Abo gibt -- falls er es
      // inzwischen verworfen hat (Gerät neu angelegt, Dienst meldete 410).
      await fetch('/push/abo', { method: 'POST', headers: mitSchluessel(
        { 'Content-Type': 'application/json' }), body: JSON.stringify(abo.toJSON()) });
    }
  } catch { /* bleibt aus */ }
}

async function pushAn() {
  pushHinweis('Einen Moment …');
  try {
    const erlaubt = await Notification.requestPermission();
    if (erlaubt !== 'granted') {
      pushFeld.checked = false;
      pushHinweis('Nicht erlaubt. In den Einstellungen des Browsers für diese Seite freigeben.');
      return;
    }
    const r = await fetch('/push/schluessel', { headers: mitSchluessel(), cache: 'no-store' });
    if (!r.ok) throw new Error('Schlüssel ' + r.status);
    const oeffentlich = (await r.json()).schluessel;
    const reg = await navigator.serviceWorker.ready;
    let abo = await reg.pushManager.getSubscription();
    // Ein Abo mit fremdem Server-Schlüssel taugt nicht -- neu anmelden.
    if (abo && abo.options && abo.options.applicationServerKey) {
      const alt = new Uint8Array(abo.options.applicationServerKey);
      const neu = bytesAus(oeffentlich);
      if (alt.length !== neu.length || alt.some((b, i) => b !== neu[i])) {
        await abo.unsubscribe(); abo = null;
      }
    }
    if (!abo) abo = await reg.pushManager.subscribe({
      userVisibleOnly: true, applicationServerKey: bytesAus(oeffentlich) });
    const a = await fetch('/push/abo', { method: 'POST', headers: mitSchluessel(
      { 'Content-Type': 'application/json' }), body: JSON.stringify(abo.toJSON()) });
    if (!a.ok) {
      const f = await a.json().catch(() => ({}));
      throw new Error(f.fehler || 'Server ' + a.status);
    }
    pushFeld.checked = true;
    pushProbe.hidden = false;
    pushHinweis('An. ' + PUSH_TEXT);
  } catch (e) {
    pushFeld.checked = false;
    pushProbe.hidden = true;
    pushHinweis('Ging nicht: ' + (e && e.message ? e.message : e));
  }
}

async function pushAus() {
  try {
    const reg = await navigator.serviceWorker.ready;
    const abo = await reg.pushManager.getSubscription();
    if (abo) {
      await fetch('/push/abmelden', { method: 'POST', headers: mitSchluessel(
        { 'Content-Type': 'application/json' }), body: JSON.stringify({ endpoint: abo.endpoint }) });
      await abo.unsubscribe();
    }
  } catch { /* aus ist aus */ }
  pushProbe.hidden = true;
  pushHinweis('Aus. ' + PUSH_TEXT);
}

pushFeld.addEventListener('change', () => (pushFeld.checked ? pushAn() : pushAus()));
pushProbe.addEventListener('click', async () => {
  pushHinweis('Schicke eine Probe …');
  try {
    const r = await fetch('/push/probe', { method: 'POST', headers: mitSchluessel() });
    const a = await r.json();
    pushHinweis(a.gesendet ? 'Probe ist raus — sie sollte gleich erscheinen.'
      : `Nichts angekommen (Fehler: ${a.fehler || 0}, entfernt: ${a.entfernt || 0}). Schalte es aus und wieder an.`);
  } catch { pushHinweis('Probe ging nicht raus.'); }
});

// =====================================================================
// Erscheinungsbild (seit 25.11.2026)
// =====================================================================
/* Dunkel ist Standard. "Hell" und "Wie das Gerät" wählt man unten in
 * der Seitenleiste; die Farben selbst stehen als Tokens in index.html.
 * Die Bühne mit dem Ring bleibt immer dunkel. */
const THEMA_FARBE = { dunkel: '#131314', hell: '#ffffff' };
function themaSetzen(wert) {
  if (!['dunkel', 'hell', 'system'].includes(wert)) wert = 'dunkel';
  document.documentElement.dataset.thema = wert;
  const hell = wert === 'hell'
    || (wert === 'system' && window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = hell ? THEMA_FARBE.hell : THEMA_FARBE.dunkel;
  const wahl = document.getElementById('thema');
  if (wahl) wahl.value = wert;
}
(() => {
  let gemerkt = 'dunkel';
  try { gemerkt = localStorage.getItem('sarvis-thema') || 'dunkel'; } catch { /* egal */ }
  themaSetzen(gemerkt);
  const wahl = document.getElementById('thema');
  if (wahl) wahl.addEventListener('change', () => {
    themaSetzen(wahl.value);
    try { localStorage.setItem('sarvis-thema', wahl.value); } catch { /* egal */ }
  });
  if (window.matchMedia) matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => {
    if (document.documentElement.dataset.thema === 'system') themaSetzen('system');
  });
})();

// =====================================================================
// Arbeitsfläche: Reiter der offenen Sachen (seit 25.11.2026)
// =====================================================================
/* Rechts neben dem Gespräch (am Handy über ihm) liegt, was man ansieht:
 * das Blatt und Sarvis' Browser. Wer zu sehen ist, entscheiden weiter
 * blattZeigen()/blattZu() und der Blick -- hier wird nur mitgeschrieben,
 * WAS offen ist, damit mehrere Sachen als Reiter darüber stehen und man
 * zurückwechseln kann. Ob die Fläche auf ist, macht CSS allein (:has). */
const PANEL = { reiter: [], zeigt: '', blatt: '' };
const PANEL_HOECHSTENS = 6;
const panelEl = document.getElementById('panel');
const reiterEl = document.getElementById('reiter');

function reiterMalen() {
  reiterEl.hidden = PANEL.reiter.length < 2;
  reiterEl.innerHTML = PANEL.reiter.map(r =>
    `<div class="reiter${r.schluessel === PANEL.zeigt ? ' an' : ''}" data-reiter="${attr(r.schluessel)}" `
    + `title="${attr(r.titel)}"><span class="nm">${sicher(r.titel)}</span>`
    + `<button type="button" class="x" data-reiter-zu="${attr(r.schluessel)}" aria-label="Schließen">${sym('zu')}</button></div>`
  ).join('');
  panelEl.dataset.zeigt = PANEL.zeigt === 'blick' ? 'blick' : (PANEL.zeigt ? 'blatt' : '');
}

function reiterSetzen(schluessel, titel, m) {
  const alt = PANEL.reiter.find(r => r.schluessel === schluessel);
  if (alt) { alt.titel = titel; if (m) alt.m = m; }
  else {
    PANEL.reiter.push({ schluessel, titel, m });
    if (PANEL.reiter.length > PANEL_HOECHSTENS) PANEL.reiter.shift();
  }
  PANEL.zeigt = schluessel;
  reiterMalen();
}

function reiterWeg(schluessel) {
  PANEL.reiter = PANEL.reiter.filter(r => r.schluessel !== schluessel);
  if (PANEL.zeigt !== schluessel) { reiterMalen(); return; }
  // Das Nächste zeigen: das zuletzt geöffnete, das noch da ist.
  const naechst = PANEL.reiter[PANEL.reiter.length - 1];
  PANEL.zeigt = '';
  reiterMalen();
  if (naechst) reiterZeigen(naechst.schluessel);
}

function reiterZeigen(schluessel) {
  const r = PANEL.reiter.find(x => x.schluessel === schluessel);
  if (!r) return;
  if (schluessel !== 'blick' && r.m && PANEL.blatt !== schluessel) {
    blattZeigen(r.m);          // ruft panelMerken() und setzt PANEL.zeigt
    return;
  }
  PANEL.zeigt = schluessel;
  reiterMalen();
}

// Aus blattZeigen(): ein Blatt ist aufgegangen.
function panelMerken(m) {
  const kennung = String(m.kennung || '');
  PANEL.blatt = kennung;
  reiterSetzen(kennung, String(m.titel || 'Blatt'), m);
}

// Zugehen merkt man am hidden-Attribut -- so bleiben blattZu(), Escape,
// blatt_weg, der Blick-Knopf und fernsichtAus() unberührt.
new MutationObserver(() => {
  const blatt = document.getElementById('blatt');
  if (blatt.hidden && PANEL.blatt) {
    const k = PANEL.blatt; PANEL.blatt = '';
    reiterWeg(k);
  }
}).observe(document.getElementById('blatt'), { attributes: true, attributeFilter: ['hidden'] });
new MutationObserver(() => {
  const blick = document.getElementById('blick');
  const offen = PANEL.reiter.some(r => r.schluessel === 'blick');
  if (!blick.hidden && !offen) reiterSetzen('blick', 'Sarvis’ Browser');
  else if (!blick.hidden && PANEL.zeigt !== 'blick' && live) reiterZeigen('blick');
  else if (blick.hidden && offen) reiterWeg('blick');
}).observe(document.getElementById('blick'), { attributes: true, attributeFilter: ['hidden', 'class'] });
// Ein neues Standbild holt den Browser nach vorn.
new MutationObserver(() => {
  if (!document.getElementById('blick').hidden && PANEL.zeigt !== 'blick') reiterZeigen('blick');
}).observe(document.getElementById('blickbild'), { attributes: true, attributeFilter: ['alt'] });

reiterEl.addEventListener('click', e => {
  const zu = e.target.closest('[data-reiter-zu]');
  if (zu) {
    const k = zu.dataset.reiterZu;
    if (k === 'blick') document.getElementById('blickzu').click();
    else if (k === PANEL.blatt) blattZu();
    else reiterWeg(k);
    return;
  }
  const r = e.target.closest('[data-reiter]');
  if (r) reiterZeigen(r.dataset.reiter);
});

/* Die Breite der Arbeitsfläche am linken Rand ziehen (nur am Rechner).
 * Gemerkt als Anteil, damit sie beim nächsten Fenster passt. */
(() => {
  const mitte = document.getElementById('mitte');
  const griff = document.getElementById('griff');
  try {
    const b = Number(localStorage.getItem('sarvis-panelbreite'));
    if (b >= 25 && b <= 80) mitte.style.setProperty('--panelbreite', b + '%');
  } catch { /* egal */ }
  let zieht = false;
  griff.addEventListener('pointerdown', e => {
    zieht = true; griff.setPointerCapture(e.pointerId); mitte.classList.add('zieht');
    e.preventDefault();
  });
  griff.addEventListener('pointermove', e => {
    if (!zieht) return;
    const r = mitte.getBoundingClientRect();
    const anteil = Math.max(25, Math.min(80, (r.right - e.clientX) / r.width * 100));
    mitte.style.setProperty('--panelbreite', anteil.toFixed(1) + '%');
  });
  const ende = () => {
    if (!zieht) return;
    zieht = false; mitte.classList.remove('zieht');
    try { localStorage.setItem('sarvis-panelbreite',
      parseFloat(mitte.style.getPropertyValue('--panelbreite')) || 56); } catch { /* egal */ }
  };
  griff.addEventListener('pointerup', ende);
  griff.addEventListener('pointercancel', ende);
})();

// =====================================================================
// Werkraum selbst öffnen (Seitenleiste)
// =====================================================================
/* POST /werkraum/eintritt mit Geräteschlüssel gibt einen frischen,
 * signierten 10-Minuten-Link zur Startseite (DRAHT.md, "Werkraum").
 * Gezeigt wird er wie ein werkraum-Blatt -- dieselbe Prüfung
 * (WERKRAUM_OK) in blattZeigen() gilt auch hier. */
document.getElementById('werkraumknopf').addEventListener('click', async () => {
  const knopf = document.getElementById('werkraumknopf');
  knopf.disabled = true;
  try {
    const r = await fetch('/werkraum/eintritt', { method: 'POST', cache: 'no-store',
      headers: mitSchluessel({ 'Content-Type': 'application/json' }), body: '{}' });
    const a = await r.json().catch(() => ({}));
    if (!r.ok || !a.adresse) { hinweis(a.fehler || `Der Werkraum ist gerade nicht erreichbar (${r.status}).`); return; }
    blattZeigen({ kennung: 'werkraum', sorte: 'werkraum', titel: 'Werkraum', adresse: a.adresse });
    schubladeZu();
  } catch {
    hinweis('Der Werkraum ist gerade nicht erreichbar.');
  } finally {
    knopf.disabled = false;
  }
});

// =====================================================================
// Statuszeile: was Sarvis gerade tut (statt Ring und Werkzeugkranz)
// =====================================================================
/* Gelesen wird nur, was die Leitung ohnehin in S schreibt: zustand,
 * geglaettet (Pegel), glut (Werkzeuglichter), freigabe, nachhoeren und
 * der Untertitel. Kein neuer Draht, kein neuer Zustand. Geschrieben wird
 * nur, wenn sich etwas ändert. */
const WERKZEUG_SATZ = {
  Timer: 'stellt einen Timer', 'Gedächtnis': 'erinnert sich', Telegram: 'schaut in Telegram',
  Websuche: 'sucht im Web', Programme: 'startet ein Programm', Musik: 'kümmert sich um Musik',
  Dateien: 'sieht in den Dateien nach', Projekte: 'schaut in die Projekte',
  'Aufträge': 'prüft die Aufträge', Kalender: 'liest den Kalender', 'E-Mail': 'liest E-Mails',
  Aufgaben: 'sieht die Aufgaben durch', Kontakte: 'sucht im Adressbuch', Drive: 'sucht in Drive',
  Tabellen: 'arbeitet in Tabellen', Entwicklung: 'arbeitet am Code', Finanzen: 'rechnet die Finanzen durch',
};
const ZUSTAND_SATZ = { hoert: 'Hört zu …', denkt: 'Denkt nach …', spricht: 'Spricht …',
                       fragt: 'Wartet auf deine Antwort' };
const statusEl = document.getElementById('status');
const statusWas = statusEl.querySelector('.was');
const freigabeEl = document.getElementById('freigabeleiste');
const bedienungEl = document.getElementById('bedienung');
let statusAlt = '', freigabeAlt = null;

function werkzeugJetzt() {
  let name = '', hoch = 0.12;
  S.glut.forEach((v, k) => { if (v > hoch) { hoch = v; name = k; } });
  return name;
}

function statusMalen() {
  const z = S.zustand in ZUSTAND_SATZ ? S.zustand : 'ruhig';
  const wz = werkzeugJetzt();
  let text = '';
  if (wz && z !== 'hoert' && z !== 'fragt') text = `Sarvis ${WERKZEUG_SATZ[wz] || 'nutzt ' + wz} …`;
  else if (z !== 'ruhig') text = ZUSTAND_SATZ[z];
  else if (S.nachhoeren > 0) text = 'Hört noch kurz zu – einfach weitersprechen';
  else if (S.hervor > 0 && S.wer === 'du' && S.untertitel) text = S.untertitel;
  const zust = text ? (wz && z === 'ruhig' ? 'denkt' : z) : 'ruhig';
  const schl = zust + '|' + text;
  if (schl !== statusAlt) {
    statusAlt = schl;
    statusEl.hidden = !text;
    statusEl.dataset.zustand = zust;
    statusWas.textContent = text;
    bedienungEl.dataset.zustand = z;
  }
  const pegel = z === 'hoert' ? Math.min(1, S.geglaettet * 1.6) : 0;
  bedienungEl.style.setProperty('--pegel', pegel.toFixed(2));
  if (S.freigabe !== freigabeAlt) {
    freigabeAlt = S.freigabe;
    freigabeEl.hidden = !S.freigabe;
    freigabeEl.innerHTML = S.freigabe ? sym('schild') + sicher('Ohne Rückfrage: ' + S.freigabe) : '';
    freigabeEl.title = S.freigabe || '';
  }
  requestAnimationFrame(statusMalen);
}
requestAnimationFrame(statusMalen);
