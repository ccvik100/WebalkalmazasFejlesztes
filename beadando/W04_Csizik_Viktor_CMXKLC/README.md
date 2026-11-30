# W04 Két megbeszélés összehasonlítása

Csizik Viktor · CMXKLC · Webalkalmazás-fejlesztés
A 2026. november 16-i feladatkiírás szerinti W04.

A Blazor alkalmazás két saját megbeszélés átiratát mutatja egymás mellett. A cím és az időpont mindkét oldalon látszik. A közös szavak zöld, a másik oldalon hiányzó szavak sárga jelölést kapnak. A kiinduló rendszer a mellékelt november 16-i tanári MeetingNotesAPI és HTML5 kliens. A saját bővítés a BlazorW04 mappában van.

## Gyors kipróbálás

.NET 10 SDK és böngésző szükséges. A csomag gyökeréből futtasd:

```sh
dotnet run --project BlazorW04 -- --Demo=true
```

Nyisd meg a http://127.0.0.1:3000 címet. Válaszd az Őszi gyűlés és Második gyűlés elemeket, majd az Összehasonlítás gombot. A demó adatai mesterségesek, és ezt az oldal jelzi. Az Azonos szöveg, HTML próba, Feldolgozás alatt és Hiányzó eredmény elemekkel a tesztesetek megismételhetők.

## Valódi rendszer beállítása

A Blazor a november 16-i, SQLite Identity bejelentkezést használó MeetingNotesAPI-val működik. Az itt mellékelt API forrása a tanári csomagból származik. A korábbi X-Meeting-Key alapú API helyett e-mailes bejelentkezést használunk.

1. Telepítsd az OmegaAI-t a tools/OmegaAI_Install_API/README_HU.md szerint. Windows alatt a mellékelt TELEPITES.bat és INDITAS_QWEN_8B.bat használható. Az AI-modellfájlokat első alkalommal külön le kell tölteni. A W04-hez kész átirat szükséges.
2. Macen az OmegaAI mappájában futtasd az alábbi parancsokat. Az FFmpeg legyen a PATH-on.

   ```sh
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r app/requirements-api.txt -r app/requirements-ai.txt
   HF_HUB_OFFLINE=0 HF_HUB_DISABLE_XET=1 .venv/bin/hf download Systran/faster-whisper-large-v3 --local-dir models/whisper-large-v3
   ./inditas-macos.sh
   ```

   A W04-hez elég a Whisper átirat, a feltöltésnél a beszélőszétválasztás és összegzés legyen kikapcsolva. A letöltés körülbelül 3 GB. A további modellek telepítését az oktatói README tartalmazza. Az új OmegaAI forrást használd a mellékelt új API-val.
3. A MeetingNotesAPI/private mappában hozz létre meetingnotes.secrets.json fájlt a private.example/meetingnotes.secrets.example.json alapján. Az OmegaAi.ApiKey az OmegaAI saját config/api-key.txt fájljából származik. Az OmegaAI 8768-as portja és kulcsa szerveroldali beállítás.
4. Fordítsd le az API-t:

   ```sh
   dotnet build MeetingNotesAPI
   ```

5. Hozz létre egy helyi felhasználót. Windows alatt a MeetingNotesAPI/09_UJ_FELHASZNALO.bat használható. Macen a MeetingNotesAPI mappájából:

   ```zsh
   read 'MEETINGNOTES_NEW_USER_EMAIL?E-mail: '
   read -rs 'MEETINGNOTES_NEW_USER_PASSWORD?Jelszó: '
   export MEETINGNOTES_NEW_USER_EMAIL MEETINGNOTES_NEW_USER_PASSWORD
   dotnet bin/Debug/net10.0/MeetingNotesAPI.dll --create-user
   unset MEETINGNOTES_NEW_USER_EMAIL MEETINGNOTES_NEW_USER_PASSWORD
   ```

   A jelszó legalább 10 karakter, kis- és nagybetűt, számot és speciális karaktert tartalmazzon. Ez a tanári API helyi fióklétrehozása. Részletek a MeetingNotesAPI/OLVASD_EL_SQLITE_HU.md fájlban.

6. Indítsd el az API-t külön terminálban:

   ```sh
   cd MeetingNotesAPI
   dotnet run --no-launch-profile -- --urls http://127.0.0.1:5200
   ```

7. A mellékelt Oktatoi_HTML5 kliens js/config.js fájlja localhost esetén automatikusan a helyi 5200-as API-portot választja. Szolgáld ki például a csomag gyökeréből a python3 -m http.server 5500 --directory Oktatoi_HTML5 paranccsal. A böngészőben a http://localhost:5500 címen jelentkezz be a létrehozott fiókkal, és tölts fel két saját vagy mesterséges hangot. A CORS engedélyezett eredeteit a MeetingNotesAPI/api-frontend-cors.json tartalmazza. A bemutato/teszthang.mp3 mesterséges magyar beszéd. A bejelentkezés a Blazorban is ugyanezzel a fiókkal történik.
8. A csomag gyökeréből indítsd el a Blazort:

   ```sh
   dotnet run --project BlazorW04
   ```

   Az alap API-cím http://127.0.0.1:5200. Más cím környezeti változóval adható meg, például zsh-ban export MEETING_API_URL=https://sajat-api.example. A Blazor címe http://127.0.0.1:3000.

A programokat külön terminálokban kell futtatni. Leállítás a Ctrl+C billentyűkkel. NuGet és modellletöltés az első telepítéskor internetet igényel.

## Működés és korlátok

A bejelentkezés GET /api/auth/csrf és POST /api/auth/login kéréseket használ. A saját lista GET /api/meetings, az állapot GET /api/meetings/{id}, az átirat GET /api/meetings/{id}/transcript. A cookie-t a Blazor szervere őrzi, minden munkamenetben külön HttpClientHandlerrel. Az API SQLite-tulajdonosi ellenőrzése védi a listát és a közvetlen átiratlekérést.

A TextComparison osztály szavanként hasonlít, a kis- és nagybetűket nem különbözteti meg. A szavak ismétlődésének darabszámát figyelembe veszi. A szórend, az írásjelek és a szóközök változását nem minősíti eltérésnek. Nagy szövegnél nem épít négyzetes diff-mátrixot.

A Razor normál szövegként jeleníti meg a szavakat, nyers HTML beszúrása nélkül. A HTML-kódnak látszó átirat ezért olvasható szöveg marad. Készülő, hiányzó, üres vagy hibás eredmény esetén nincs félkész összehasonlítás. Új kiválasztás törli az előző eredményt.

A Blazor újratöltése után újra be kell jelentkezni. A program a tanári fiók- és feltöltéskezelést használja, az új funkció az összehasonlítás.

## Függőségek és források

BlazorW04 célkeretrendszer net10.0, külön NuGet-csomag nélkül. A MeetingNotesAPI NuGet-verzióit a saját csproj rögzíti, az OmegaAI Python-verzióit a két requirements fájl. A models, .venv, bin, obj, adatbázisok és kulcsok helyben keletkeznek.

A saját változtatások részletei a MODOSITASOK.txt, a tényleges ellenőrzések a TESZTEK.txt fájlban vannak. A bemutato mappában három képernyőkép található.

A fejlesztéshez, teszteléshez és dokumentáláshoz OpenAI Codex AI-kódtámogatást használtam. A bemutatóban a működést és a forráskódot saját magamnak kell elmagyaráznom.
