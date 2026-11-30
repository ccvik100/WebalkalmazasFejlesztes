# MeetingNotesWeb – különálló HTML5 frontend

Nyisd meg a START_HTML5.bat fájlt helyi kipróbáláshoz. A program forrása önálló `index.html`, `css/site.css`, `js/app.js` és `js/config.js` fájl. **Nem kerül be az ASP.NET API wwwroot mappájába.** A publikus `js/config.js` csak a MeetingNotesAPI címet tartalmazhatja.

A későbbi Blazor Server kliens ugyanezt a REST API-t használhatja, de külön alkalmazás lesz.

Ha az összesítés hibázik az OmegaAI v1.7-ben, válaszd a hibás megbeszélést és kattints az „Összesítő folytatása” gombra. A munkasor és a részeredmények követése megmarad.


## HTML5 ui3: Törlés és régi bejegyzések

- A **Feldolgozott megbeszélések** és az **Áttekintés** listában minden tétel mellett látható **Törlés** gomb van, valamint a megnyitott tétel fejlécénél is.
- A Törlés megerősítés után a meglévő `DELETE /api/meetings/{id}` API-végpontot hívja. Siker esetén a szerver a feldolgozást és a hangfájlt törli, a HTML pedig eltávolítja a tételt a listáról. **A futó feldolgozást előbb meg kell szakítani.**
- Ha a régi bejegyzéshez a szerver `404`, `405` vagy `410` választ ad, a felület külön jóváhagyással **csak a jelen böngésző listájából rejti el**. A háttérben lévő adatbázist ez nem módosítja. A jobb felső `Elrejtett bejegyzések visszaállítása` gombbal a helyi szűrés törölhető. Másik böngészőn az elrejtés nem érvényes.
- Beszélőprofiloknál a `Not Found` / `HTTP 404` hibára pontosabb magyarázat jelenik meg. **Ha a háttérben futó Python OmegaAI vagy a .NET API nem tartalmazza a `/v1/persons` illetve `/api/people` végpontot, azt kizárólag a HTML nem tudja megjavítani**; a megfelelő egykulcsos szerververziónak is futnia kell.
- A HTML5 UI verziója: `v1.7.4-rc2-single-key-ui3`. Ha frissítés után a képernyőn még `ui1` szerepel, a böngésző régi `index.html` fájlt vagy másik HTML-könyvtárat szolgál ki. Frissíts Ctrl+F5-tel, és ellenőrizd a webkiszolgáló gyökérkönyvtárát.
- A csomag **nem módosítja az API-t, az OmegaAI-t, az SQLite-adatbázisokat vagy a kulcsokat**.
