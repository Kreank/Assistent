"""PowerPoint ohne Fremdpaket -- wie docx_bauen und xlsx_bauen.

python-pptx nachzuziehen hiesse einen Image-Neubau mit 1,5 GB CUDA-Raedern
(siehe bericht/blaetter). Eine .pptx ist ein ZIP mit XML; was wir
brauchen, ist ueberschaubar: Textkaesten, Rechtecke, Bilder, Tabellen,
Sprechernotizen.

Die Folien sind ECHTE Folien mit echtem Text -- man kann sie in
PowerPoint weiterbearbeiten. Nur Diagramme kommen als Bild: Ein
natives Diagramm braeuchte eine eingebettete Excel-Mappe, und ohne die
meldet PowerPoint beim Bearbeiten einen Fehler.

Koordinaten werden in "Punkten" einer 1280 x 720 grossen Folie
angegeben -- derselbe Massstab wie die HTML-Folien. EMU rechnet _e().
"""
import io
import zipfile
from xml.sax.saxutils import escape as _esc

BREITE, HOEHE = 1280, 720
_EMU = 12192000 // BREITE          # 9525 EMU je Punkt

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
SCHRIFT = "Segoe UI"


def _e(px: float) -> int:
    return int(round(px * _EMU))


def _x(text) -> str:
    """XML-sicherer Text -- auch ohne Steuerzeichen, die PowerPoint
    sonst mit "Datei beschaedigt" quittiert."""
    s = "".join(ch for ch in str(text) if ch in "\t\n" or ord(ch) >= 32)
    return _esc(s, {'"': "&quot;"})


class Folie:
    """Eine Folie, die man mit Formen befuellt."""

    def __init__(self, grund: str):
        self.grund = grund
        self.formen: list[str] = []
        self.bilder: list[tuple[str, bytes]] = []   # (endung, bytes)
        self.notiz = ""
        self._id = 1

    def _neue_id(self) -> int:
        self._id += 1
        return self._id

    # --- Text ---------------------------------------------------------
    @staticmethod
    def lauf(text, groesse, farbe, fett=False, schrift=SCHRIFT) -> str:
        # groesse in PUNKT (pt), wie in PowerPoint selbst.
        return (f'<a:r><a:rPr lang="de-DE" sz="{int(groesse * 100)}" '
                f'b="{1 if fett else 0}" dirty="0">'
                f'<a:solidFill><a:srgbClr val="{farbe}"/></a:solidFill>'
                f'<a:latin typeface="{schrift}"/><a:cs typeface="{schrift}"/>'
                f'</a:rPr><a:t>{_x(text)}</a:t></a:r>')

    @staticmethod
    def absatz(laeufe: str, ausrichtung="l", punkt=None, ebene=0,
               abstand_nach=0, zeilen=None) -> str:
        """punkt: None (kein Aufzaehlungszeichen) oder (zeichen, farbe)."""
        teile = [f'<a:pPr algn="{ausrichtung}"']
        if punkt:
            einzug = 26 + ebene * 26
            teile.append(f' marL="{_e(einzug)}" indent="{_e(-22)}" lvl="{ebene}"')
        teile.append(">")
        if zeilen:
            teile.append(f'<a:lnSpc><a:spcPct val="{int(zeilen * 100000)}"/></a:lnSpc>')
        if abstand_nach:
            teile.append(f'<a:spcAft><a:spcPts val="{int(abstand_nach * 100)}"/></a:spcAft>')
        if punkt:
            zeichen, farbe = punkt
            teile.append(f'<a:buClr><a:srgbClr val="{farbe}"/></a:buClr>'
                         f'<a:buFont typeface="Arial"/><a:buChar char="{_x(zeichen)}"/>')
        else:
            teile.append("<a:buNone/>")
        teile.append("</a:pPr>")
        return f'<a:p>{"".join(teile)}{laeufe}<a:endParaRPr lang="de-DE" dirty="0"/></a:p>'

    def text(self, x, y, b, h, absaetze: list, anker="t", fuellung=None,
             rand=None, rund=False, innen=0):
        if not absaetze:
            absaetze = [self.absatz("")]
        nr = self._neue_id()
        geo = "roundRect" if rund else "rect"
        fuell = (f'<a:solidFill><a:srgbClr val="{fuellung}"/></a:solidFill>'
                 if fuellung else "<a:noFill/>")
        linie = (f'<a:ln w="9525"><a:solidFill><a:srgbClr val="{rand}"/>'
                 '</a:solidFill></a:ln>' if rand else "<a:ln><a:noFill/></a:ln>")
        rundung = ('<a:avLst><a:gd name="adj" fmla="val 6000"/></a:avLst>'
                   if rund else "<a:avLst/>")
        i = _e(innen)
        self.formen.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{nr}" name="Text {nr}"/>'
            '<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{_e(x)}" y="{_e(y)}"/>'
            f'<a:ext cx="{_e(b)}" cy="{_e(h)}"/></a:xfrm>'
            f'<a:prstGeom prst="{geo}">{rundung}</a:prstGeom>{fuell}{linie}</p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square" lIns="{i}" tIns="{i}" '
            f'rIns="{i}" bIns="{i}" anchor="{anker}" rtlCol="0">'
            '<a:normAutofit/></a:bodyPr><a:lstStyle/>'
            + "".join(absaetze) + "</p:txBody></p:sp>")

    def kasten(self, x, y, b, h, farbe, rund=False):
        nr = self._neue_id()
        geo = "roundRect" if rund else "rect"
        self.formen.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{nr}" name="Form {nr}"/>'
            '<p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{_e(x)}" y="{_e(y)}"/>'
            f'<a:ext cx="{_e(b)}" cy="{_e(h)}"/></a:xfrm>'
            f'<a:prstGeom prst="{geo}"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{farbe}"/></a:solidFill>'
            '<a:ln><a:noFill/></a:ln></p:spPr></p:sp>')

    def bild(self, x, y, b, h, daten: bytes, endung: str, pixel=None):
        """Bild einpassen (Seitenverhaeltnis bleibt), mittig im Feld."""
        if pixel and pixel[0] and pixel[1]:
            pw, ph = pixel
            s = min(b / pw, h / ph)
            nb, nh = pw * s, ph * s
            x, y, b, h = x + (b - nb) / 2, y + (h - nh) / 2, nb, nh
        self.bilder.append((endung, daten))
        rid = f"rId{len(self.bilder) + 1}"      # rId1 ist das Layout
        nr = self._neue_id()
        self.formen.append(
            f'<p:pic><p:nvPicPr><p:cNvPr id="{nr}" name="Bild {nr}"/>'
            '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/>'
            f'</p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/>'
            '<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr><a:xfrm><a:off x="{_e(x)}" y="{_e(y)}"/>'
            f'<a:ext cx="{_e(b)}" cy="{_e(h)}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')

    def tabelle(self, x, y, b, kopf: list, zeilen: list, farben: dict,
                rechts: set, groesse=15):
        spalten = max([len(kopf)] + [len(z) for z in zeilen] + [1])
        breite = _e(b / spalten)
        zeilenhoehe = groesse * 2.2

        def zelle(text, kopfzeile, rechtsb):
            fa = farben["leise"] if kopfzeile else farben["text"]
            lauf = self.lauf(text, groesse * (0.85 if kopfzeile else 1),
                             fa, fett=kopfzeile)
            linie = farben["akzent"] if kopfzeile else farben["kante"]
            dicke = 19050 if kopfzeile else 9525
            return ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>'
                    + self.absatz(lauf, "r" if rechtsb else "l")
                    + '</a:txBody><a:tcPr marL="91440" marR="91440" '
                    'marT="45720" marB="45720" anchor="ctr">'
                    '<a:lnL w="0"><a:noFill/></a:lnL><a:lnR w="0"><a:noFill/></a:lnR>'
                    '<a:lnT w="0"><a:noFill/></a:lnT>'
                    f'<a:lnB w="{dicke}"><a:solidFill><a:srgbClr val="{linie}"/>'
                    '</a:solidFill></a:lnB><a:noFill/></a:tcPr></a:tc>')

        reihen = []
        alle = ([list(kopf)] if kopf else []) + [list(z) for z in zeilen]
        for i, z in enumerate(alle):
            z = (z + [""] * spalten)[:spalten]
            ist_kopf = bool(kopf) and i == 0
            reihen.append(f'<a:tr h="{_e(zeilenhoehe)}">' + "".join(
                zelle(t, ist_kopf, k in rechts) for k, t in enumerate(z)) + "</a:tr>")
        nr = self._neue_id()
        h = zeilenhoehe * len(alle)
        self.formen.append(
            f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{nr}" '
            f'name="Tabelle {nr}"/><p:cNvGraphicFramePr><a:graphicFrameLocks '
            'noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            f'<p:xfrm><a:off x="{_e(x)}" y="{_e(y)}"/><a:ext cx="{breite * spalten}" '
            f'cy="{_e(h)}"/></p:xfrm><a:graphic><a:graphicData '
            'uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            '<a:tbl><a:tblPr firstRow="1"/><a:tblGrid>'
            + "".join(f'<a:gridCol w="{breite}"/>' for _ in range(spalten))
            + "</a:tblGrid>" + "".join(reihen)
            + "</a:tbl></a:graphicData></a:graphic></p:graphicFrame>")

    def xml(self) -> str:
        return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<p:sld {NS}><p:cSld><p:bg><p:bgPr><a:solidFill>'
                f'<a:srgbClr val="{self.grund}"/></a:solidFill><a:effectLst/>'
                '</p:bgPr></p:bg><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
                '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
                '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
                '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                + "".join(self.formen)
                + '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/>'
                '</p:clrMapOvr></p:sld>')


# --- Das Paket drumherum ---------------------------------------------------

_LEERER_BAUM = ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
                '<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/>'
                '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" '
                'cy="0"/></a:xfrm></p:grpSpPr></p:spTree>')

_FARBTABELLE = ('bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
                'accent2="accent2" accent3="accent3" accent4="accent4" '
                'accent5="accent5" accent6="accent6" hlink="hlink" '
                'folHlink="folHlink"')


def _thema(name: str, akzent: str) -> str:
    farben = [("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "15202B"),
              ("lt2", "E8EEF5"), ("accent1", akzent), ("accent2", "FFB347"),
              ("accent3", "B47CFF"), ("accent4", "5BD69A"),
              ("accent5", "FF788C"), ("accent6", "7E9EC8"),
              ("hlink", "0A7C8F"), ("folHlink", "7E9EC8")]
    clr = "".join(f'<a:{n}><a:srgbClr val="{v}"/></a:{n}>' for n, v in farben)

    def schrift(art):
        return (f'<a:{art}><a:latin typeface="{SCHRIFT}"/><a:ea typeface=""/>'
                f'<a:cs typeface=""/></a:{art}>')
    voll = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    linie = ('<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/>'
             '</a:solidFill></a:ln>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            f'name="{name}"><a:themeElements><a:clrScheme name="Sarvis">{clr}'
            '</a:clrScheme><a:fontScheme name="Sarvis">'
            f'{schrift("majorFont")}{schrift("minorFont")}</a:fontScheme>'
            '<a:fmtScheme name="Sarvis"><a:fillStyleLst>' + voll * 3
            + '</a:fillStyleLst><a:lnStyleLst>' + linie * 3
            + '</a:lnStyleLst><a:effectStyleLst>'
            + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
            + '</a:effectStyleLst><a:bgFillStyleLst>' + voll * 3
            + '</a:bgFillStyleLst></a:fmtScheme></a:themeElements>'
            '<a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')


def _rels(eintraege: list) -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<Relationships xmlns="{_PKG}">'
            + "".join(f'<Relationship Id="{i}" Type="'
                      f'{t if t.startswith("http") else _REL + "/" + t}" '
                      f'Target="{z}"/>' for i, t, z in eintraege)
            + "</Relationships>")


def bauen(folien: list, titel: str = "", akzent: str = "00E5FF") -> bytes:
    """Alle Folien zu einer .pptx. Gibt die Bytes zurueck."""
    puffer = io.BytesIO()
    z = zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED)
    n = len(folien)
    mit_notizen = any(f.notiz for f in folien)

    typen = ['<Default Extension="rels" ContentType="application/'
             'vnd.openxmlformats-package.relationships+xml"/>',
             '<Default Extension="xml" ContentType="application/xml"/>',
             '<Default Extension="jpeg" ContentType="image/jpeg"/>',
             '<Default Extension="png" ContentType="image/png"/>']
    pml = "application/vnd.openxmlformats-officedocument.presentationml"

    def ueber(teil, art):
        typen.append(f'<Override PartName="{teil}" ContentType="{art}"/>')
    ueber("/ppt/presentation.xml", f"{pml}.presentation.main+xml")
    ueber("/ppt/slideMasters/slideMaster1.xml", f"{pml}.slideMaster+xml")
    ueber("/ppt/slideLayouts/slideLayout1.xml", f"{pml}.slideLayout+xml")
    ueber("/ppt/theme/theme1.xml",
          "application/vnd.openxmlformats-officedocument.theme+xml")
    ueber("/ppt/presProps.xml", f"{pml}.presProps+xml")
    ueber("/ppt/viewProps.xml", f"{pml}.viewProps+xml")
    ueber("/ppt/tableStyles.xml", f"{pml}.tableStyles+xml")
    ueber("/docProps/core.xml",
          "application/vnd.openxmlformats-package.core-properties+xml")
    ueber("/docProps/app.xml",
          "application/vnd.openxmlformats-officedocument.extended-properties+xml")
    if mit_notizen:
        ueber("/ppt/notesMasters/notesMaster1.xml", f"{pml}.notesMaster+xml")
        ueber("/ppt/theme/theme2.xml",
              "application/vnd.openxmlformats-officedocument.theme+xml")
    for i in range(1, n + 1):
        ueber(f"/ppt/slides/slide{i}.xml", f"{pml}.slide+xml")
        if folien[i - 1].notiz:
            ueber(f"/ppt/notesSlides/notesSlide{i}.xml", f"{pml}.notesSlide+xml")

    z.writestr("[Content_Types].xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
               'content-types">' + "".join(typen) + "</Types>")
    z.writestr("_rels/.rels", _rels([
        ("rId1", "officeDocument", "ppt/presentation.xml"),
        ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/"
                 "metadata/core-properties", "docProps/core.xml"),
        ("rId3", "extended-properties", "docProps/app.xml")]))
    z.writestr("docProps/core.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
               'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/'
               'dc/elements/1.1/"><dc:title>' + _x(titel) + '</dc:title>'
               '<dc:creator>Sarvis</dc:creator></cp:coreProperties>')
    z.writestr("docProps/app.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<Properties xmlns="http://schemas.openxmlformats.org/'
               'officeDocument/2006/extended-properties"><Application>Sarvis'
               f'</Application><Slides>{n}</Slides></Properties>')

    pr = [("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
          ("rId2", "theme", "theme/theme1.xml"),
          ("rId3", "presProps", "presProps.xml"),
          ("rId4", "viewProps", "viewProps.xml"),
          ("rId5", "tableStyles", "tableStyles.xml")]
    if mit_notizen:
        pr.append(("rId6", "notesMaster", "notesMasters/notesMaster1.xml"))
    pr += [(f"rId{10 + i}", "slide", f"slides/slide{i}.xml")
           for i in range(1, n + 1)]
    z.writestr("ppt/_rels/presentation.xml.rels", _rels(pr))
    z.writestr("ppt/presentation.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<p:presentation {NS} saveSubsetFonts="1">'
               '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
               '</p:sldMasterIdLst>'
               + ('<p:notesMasterIdLst><p:notesMasterId r:id="rId6"/>'
                  '</p:notesMasterIdLst>' if mit_notizen else "")
               + '<p:sldIdLst>'
               + "".join(f'<p:sldId id="{255 + i}" r:id="rId{10 + i}"/>'
                         for i in range(1, n + 1))
               + '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/>'
               '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    z.writestr("ppt/presProps.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<p:presentationPr {NS}/>')
    z.writestr("ppt/viewProps.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<p:viewPr {NS}><p:gridSpacing cx="76200" cy="76200"/></p:viewPr>')
    z.writestr("ppt/tableStyles.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/'
               'drawingml/2006/main" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>')
    z.writestr("ppt/theme/theme1.xml", _thema("Sarvis", akzent))
    z.writestr("ppt/slideMasters/slideMaster1.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<p:sldMaster {NS}><p:cSld>{_LEERER_BAUM}</p:cSld>'
               f'<p:clrMap {_FARBTABELLE}/>'
               '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
               '</p:sldLayoutIdLst><p:txStyles><p:titleStyle/><p:bodyStyle/>'
               '<p:otherStyle/></p:txStyles></p:sldMaster>')
    z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels([
        ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"),
        ("rId2", "theme", "../theme/theme1.xml")]))
    z.writestr("ppt/slideLayouts/slideLayout1.xml",
               '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               f'<p:sldLayout {NS} type="blank" preserve="1">'
               f'<p:cSld name="Leer">{_LEERER_BAUM}</p:cSld>'
               '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels([
        ("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]))

    if mit_notizen:
        z.writestr("ppt/theme/theme2.xml", _thema("Notizen", akzent))
        z.writestr("ppt/notesMasters/notesMaster1.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                   f'<p:notesMaster {NS}><p:cSld>{_LEERER_BAUM}</p:cSld>'
                   f'<p:clrMap {_FARBTABELLE}/></p:notesMaster>')
        z.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", _rels([
            ("rId1", "theme", "../theme/theme2.xml")]))

    for i, f in enumerate(folien, 1):
        z.writestr(f"ppt/slides/slide{i}.xml", f.xml())
        rel = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]
        for k, (endung, daten) in enumerate(f.bilder, 1):
            name = f"bild{i}_{k}.{endung}"
            z.writestr(f"ppt/media/{name}", daten)
            rel.append((f"rId{k + 1}", "image", f"../media/{name}"))
        if f.notiz:
            rel.append((f"rId{len(f.bilder) + 2}", "notesSlide",
                        f"../notesSlides/notesSlide{i}.xml"))
            absaetze = "".join(
                f'<a:p><a:r><a:rPr lang="de-DE" sz="1200" dirty="0"/>'
                f'<a:t>{_x(zeile)}</a:t></a:r></a:p>'
                for zeile in str(f.notiz).splitlines() if zeile.strip()) \
                or '<a:p><a:endParaRPr lang="de-DE"/></a:p>'
            z.writestr(
                f"ppt/notesSlides/notesSlide{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<p:notes {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" '
                'name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notizen"/><p:cNvSpPr>'
                '<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" '
                'idx="1"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="685800" '
                'y="4400550"/><a:ext cx="5486400" cy="3600450"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/>{absaetze}</p:txBody></p:sp>'
                '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/>'
                '</p:clrMapOvr></p:notes>')
            z.writestr(f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels", _rels([
                ("rId1", "notesMaster", "../notesMasters/notesMaster1.xml"),
                ("rId2", "slide", f"../slides/slide{i}.xml")]))
        z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", _rels(rel))
    z.close()
    return puffer.getvalue()
